using System.ComponentModel;
using System.Diagnostics;
using System.Globalization;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace MauTheu.Infrastructure;

internal enum WorkerOperationMode
{
    ReadOnly,
    SideEffectful
}

internal sealed class WorkerTransportException(string message, bool dispatched, Exception? inner = null)
    : IOException(message, inner)
{
    public bool Dispatched { get; } = dispatched;
}

internal sealed record WorkerCallOutcome(WorkerResponseEnvelope Response, string StderrDiagnostics);

public sealed class PersistentPythonWorker : IAsyncDisposable, IDisposable
{
    private static readonly UTF8Encoding StrictUtf8 = new(encoderShouldEmitUTF8Identifier: false, throwOnInvalidBytes: true);
    private static readonly JsonSerializerOptions RequestJson = new()
    {
        DefaultIgnoreCondition = JsonIgnoreCondition.WhenWritingNull
    };

    private readonly PythonWorkerOptions options;
    private readonly SemaphoreSlim gate = new(1, 1);
    private readonly EventHandler processExitHandler;
    private WorkerSession? session;
    private long nextRequestId;
    private int disposed;

    public PersistentPythonWorker(PythonWorkerOptions options)
    {
        ArgumentNullException.ThrowIfNull(options);
        options.Validate();
        this.options = options;
        processExitHandler = (_, _) => TerminateActiveSessionSync();
        AppDomain.CurrentDomain.ProcessExit += processExitHandler;
    }

    public PythonWorkerOptions Options => options;

    public int? ActiveProcessId => Volatile.Read(ref session)?.ProcessId;

    public async Task WarmUpAsync(CancellationToken cancellationToken = default)
    {
        ThrowIfDisposed();
        WorkerCallOutcome outcome = await ExecuteAsync("ping", new { }, WorkerOperationMode.ReadOnly,
            cancellationToken, options.StartupTimeout).ConfigureAwait(false);
        if (!outcome.Response.Ok)
            throw new WorkerTransportException(
                outcome.Response.Error?.Message ?? "Persistent Python worker warmup failed.",
                dispatched: false);
    }

    internal async Task<WorkerCallOutcome> ExecuteAsync(
        string operation,
        object payload,
        WorkerOperationMode mode,
        CancellationToken cancellationToken,
        TimeSpan? timeout = null)
    {
        ThrowIfDisposed();
        ArgumentException.ThrowIfNullOrWhiteSpace(operation);
        cancellationToken.ThrowIfCancellationRequested();

        TimeSpan effectiveTimeout = timeout ?? options.DefaultRequestTimeout;
        if (effectiveTimeout <= TimeSpan.Zero)
            throw new ArgumentOutOfRangeException(nameof(timeout));

        await gate.WaitAsync(cancellationToken).ConfigureAwait(false);
        try
        {
            ThrowIfDisposed();
            return await ExecuteLockedAsync(operation, payload, mode, effectiveTimeout, cancellationToken)
                .ConfigureAwait(false);
        }
        finally
        {
            gate.Release();
        }
    }

    private async Task<WorkerCallOutcome> ExecuteLockedAsync(
        string operation,
        object payload,
        WorkerOperationMode mode,
        TimeSpan timeout,
        CancellationToken cancellationToken)
    {
        int maxAttempts = mode == WorkerOperationMode.ReadOnly ? 2 : 1;
        for (int attempt = 1; attempt <= maxAttempts; attempt++)
        {
            WorkerSession current = await EnsureSessionLockedAsync(cancellationToken).ConfigureAwait(false);
            string requestId = Interlocked.Increment(ref nextRequestId).ToString(CultureInfo.InvariantCulture);
            byte[] requestBytes = SerializeRequest(requestId, operation, payload);
            if (requestBytes.Length > options.MaxFrameBytes)
                throw new InvalidDataException(
                    $"Request frame ({requestBytes.Length} bytes) exceeds configured limit ({options.MaxFrameBytes} bytes).");

            string stderrBefore = current.DrainStderr();
            if (stderrBefore.Length > 0)
                Trace.TraceWarning(stderrBefore);

            bool dispatched = false;
            using CancellationTokenSource timeoutCts = new(timeout);
            using CancellationTokenSource linkedCts = CancellationTokenSource.CreateLinkedTokenSource(
                cancellationToken, timeoutCts.Token);
            using CancellationTokenRegistration killOnCancel = linkedCts.Token.Register(
                static state => ((WorkerSession)state!).KillProcessTree(),
                current);

            try
            {
                dispatched = true;
                await PythonWorkerFrameProtocol.WriteFrameAsync(
                    current.Stdin, requestBytes, options.MaxFrameBytes, linkedCts.Token).ConfigureAwait(false);

                WorkerResponseEnvelope response = await PythonWorkerFrameProtocol.ReadResponseForIdAsync(
                    current.Stdout, requestId, options.MaxFrameBytes, linkedCts.Token).ConfigureAwait(false);

                string stderr = current.DrainStderr();
                if (stderr.Length > 0)
                    Trace.TraceWarning(stderr);
                return new WorkerCallOutcome(response, stderr);
            }
            catch (Exception error) when (cancellationToken.IsCancellationRequested)
            {
                await RecycleSessionLockedAsync(current).ConfigureAwait(false);
                throw new OperationCanceledException("The persistent Python worker request was cancelled.", error, cancellationToken);
            }
            catch (Exception error) when (timeoutCts.IsCancellationRequested)
            {
                await RecycleSessionLockedAsync(current).ConfigureAwait(false);
                throw new TimeoutException($"Persistent Python worker timed out after {timeout.TotalSeconds:0.#}s on '{operation}'.", error);
            }
            catch (Exception error) when (error is IOException or InvalidDataException or JsonException or ObjectDisposedException)
            {
                string diagnostics = await RecycleSessionAndCollectStderrLockedAsync(current).ConfigureAwait(false);
                string message = diagnostics.Length > 0
                    ? $"Persistent Python worker transport failed on '{operation}': {error.Message} ({diagnostics})"
                    : $"Persistent Python worker transport failed on '{operation}': {error.Message}";

                if (mode == WorkerOperationMode.ReadOnly && attempt < maxAttempts)
                {
                    Trace.TraceWarning("{0} Retrying read-only operation on a fresh worker.", message);
                    continue;
                }

                throw new WorkerTransportException(message, dispatched, error);
            }
        }

        throw new WorkerTransportException($"Persistent Python worker exhausted attempts for '{operation}'.", dispatched: true);
    }

    private async Task<WorkerSession> EnsureSessionLockedAsync(CancellationToken cancellationToken)
    {
        if (session is { IsAlive: true } existing)
            return existing;

        if (session is not null)
            await RecycleSessionLockedAsync(session).ConfigureAwait(false);

        string python = options.ResolvePythonExecutable();
        string script = options.ResolveWorkerScriptPath();
        if (!File.Exists(python) || !File.Exists(script))
            throw new WorkerTransportException(
                "Python executable or python_worker.py is missing from the runner directory.",
                dispatched: false);

        ProcessStartInfo start = new(python)
        {
            WorkingDirectory = options.RunnerDirectory,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardInput = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            StandardErrorEncoding = StrictUtf8
        };
        start.ArgumentList.Add("-B");
        start.ArgumentList.Add("-X");
        start.ArgumentList.Add("utf8");
        start.ArgumentList.Add(script);
        start.ArgumentList.Add("--max-frame-bytes");
        start.ArgumentList.Add(options.MaxFrameBytes.ToString(CultureInfo.InvariantCulture));

        Process process;
        try
        {
            process = Process.Start(start)
                ?? throw new WorkerTransportException("The persistent Python worker did not start.", dispatched: false);
        }
        catch (Win32Exception error)
        {
            throw new WorkerTransportException($"Failed to start persistent Python worker: {error.Message}",
                dispatched: false, error);
        }

        WorkerSession created = new(process);
        using CancellationTokenSource startupCts = new(options.StartupTimeout);
        using CancellationTokenSource linkedCts = CancellationTokenSource.CreateLinkedTokenSource(
            cancellationToken, startupCts.Token);
        using CancellationTokenRegistration killOnCancel = linkedCts.Token.Register(
            static state => ((WorkerSession)state!).KillProcessTree(),
            created);

        try
        {
            string pingId = Interlocked.Increment(ref nextRequestId).ToString(CultureInfo.InvariantCulture);
            byte[] pingBytes = SerializeRequest(pingId, "ping", new { });
            await PythonWorkerFrameProtocol.WriteFrameAsync(
                created.Stdin, pingBytes, options.MaxFrameBytes, linkedCts.Token).ConfigureAwait(false);
            WorkerResponseEnvelope reply = await PythonWorkerFrameProtocol.ReadResponseForIdAsync(
                created.Stdout, pingId, options.MaxFrameBytes, linkedCts.Token).ConfigureAwait(false);
            if (!reply.Ok)
            {
                string detail = reply.Error?.Message ?? "Worker startup handshake rejected.";
                await created.TerminateAndWaitAsync().ConfigureAwait(false);
                throw new WorkerTransportException(detail, dispatched: false);
            }
            ValidateHandshakeResult(reply.Result);
        }
        catch (Exception error) when (cancellationToken.IsCancellationRequested)
        {
            await created.TerminateAndWaitAsync().ConfigureAwait(false);
            throw new OperationCanceledException("Persistent Python worker startup was cancelled.", error, cancellationToken);
        }
        catch (WorkerTransportException)
        {
            await created.TerminateAndWaitAsync().ConfigureAwait(false);
            throw;
        }
        catch (Exception error)
        {
            string stderr = await created.TerminateAndWaitAsync().ConfigureAwait(false);
            string detail = stderr.Length > 0 ? $"{error.Message} ({stderr})" : error.Message;
            throw new WorkerTransportException($"Persistent Python worker failed startup handshake: {detail}",
                dispatched: false, error);
        }

        Volatile.Write(ref session, created);
        return created;
    }

    private async Task RecycleSessionLockedAsync(WorkerSession target)
    {
        if (ReferenceEquals(session, target))
            Volatile.Write(ref session, null);
        await target.TerminateAndWaitAsync().ConfigureAwait(false);
    }

    private async Task<string> RecycleSessionAndCollectStderrLockedAsync(WorkerSession target)
    {
        if (ReferenceEquals(session, target))
            Volatile.Write(ref session, null);
        return await target.TerminateAndWaitAsync().ConfigureAwait(false);
    }

    private static void ValidateHandshakeResult(JsonElement result)
    {
        if (result.ValueKind != JsonValueKind.Object)
            throw new InvalidDataException("Worker startup handshake returned a non-object result.");
        if (!result.TryGetProperty("protocol_version", out JsonElement versionEl)
            || !versionEl.TryGetInt32(out int version)
            || version != PythonWorkerFrameProtocol.ProtocolVersion)
            throw new InvalidDataException("Worker startup handshake reported an incompatible protocol_version.");
        if (!result.TryGetProperty("capabilities", out JsonElement capsEl) || capsEl.ValueKind != JsonValueKind.Array)
            throw new InvalidDataException("Worker startup handshake is missing capabilities.");
        HashSet<string> capabilities = new(StringComparer.Ordinal);
        foreach (JsonElement item in capsEl.EnumerateArray())
        {
            if (item.ValueKind == JsonValueKind.String && item.GetString() is { } name)
                capabilities.Add(name);
        }
        foreach (string required in new[] { "ping", "shutdown", "source_preview", "plan", "export_pes", "codec" })
        {
            if (!capabilities.Contains(required))
                throw new InvalidDataException($"Worker startup handshake is missing required capability '{required}'.");
        }
    }

    private static byte[] SerializeRequest(string id, string operation, object payload) =>
        JsonSerializer.SerializeToUtf8Bytes(new
        {
            protocol_version = PythonWorkerFrameProtocol.ProtocolVersion,
            id,
            op = operation,
            payload
        }, RequestJson);

    private void ThrowIfDisposed()
    {
        ObjectDisposedException.ThrowIf(Volatile.Read(ref disposed) != 0, this);
    }

    public async ValueTask DisposeAsync()
    {
        if (Interlocked.Exchange(ref disposed, 1) != 0)
            return;

        AppDomain.CurrentDomain.ProcessExit -= processExitHandler;
        bool idle = gate.Wait(0);
        try
        {
            WorkerSession? current = Interlocked.Exchange(ref session, null);
            if (current is not null)
            {
                if (idle)
                    await GracefulShutdownAsync(current).ConfigureAwait(false);
                else
                    await current.TerminateAndWaitAsync().ConfigureAwait(false);
            }
        }
        finally
        {
            if (idle)
                gate.Release();
        }
        gate.Dispose();
    }

    public void Dispose()
    {
        if (Interlocked.Exchange(ref disposed, 1) != 0)
            return;

        AppDomain.CurrentDomain.ProcessExit -= processExitHandler;
        bool idle = gate.Wait(0);
        try
        {
            WorkerSession? current = Interlocked.Exchange(ref session, null);
            if (current is not null)
            {
                try
                {
                    if (idle)
                        GracefulShutdownAsync(current).GetAwaiter().GetResult();
                    else
                        current.TerminateAndWaitAsync().GetAwaiter().GetResult();
                }
                catch
                {
                    current.KillProcessTree();
                }
            }
        }
        finally
        {
            if (idle)
                gate.Release();
        }
        gate.Dispose();
    }

    private async Task GracefulShutdownAsync(WorkerSession target)
    {
        try
        {
            if (target.IsAlive)
            {
                using CancellationTokenSource shutdownCts = new(options.ShutdownTimeout);
                string reqId = Interlocked.Increment(ref nextRequestId).ToString(CultureInfo.InvariantCulture);
                byte[] frame = SerializeRequest(reqId, "shutdown", new { });
                await PythonWorkerFrameProtocol.WriteFrameAsync(
                    target.Stdin, frame, options.MaxFrameBytes, shutdownCts.Token).ConfigureAwait(false);
                try { target.Process.StandardInput.Close(); }
                catch (IOException) { }
                catch (ObjectDisposedException) { }

                Task exitTask = target.Process.WaitForExitAsync(shutdownCts.Token);
                await exitTask.ConfigureAwait(false);
            }
        }
        catch
        {
            // Fall through to hard kill & reap.
        }
        finally
        {
            await target.TerminateAndWaitAsync().ConfigureAwait(false);
        }
    }

    private void TerminateActiveSessionSync()
    {
        WorkerSession? current = Interlocked.Exchange(ref session, null);
        current?.KillProcessTree();
    }

    private sealed class WorkerSession
    {
        private const int MaxStderrChars = 64 * 1024;
        private readonly object stderrLock = new();
        private readonly StringBuilder stderrBuffer = new();
        private readonly Task stderrPump;

        public WorkerSession(Process process)
        {
            Process = process;
            ProcessId = process.Id;
            Stdin = process.StandardInput.BaseStream;
            Stdout = process.StandardOutput.BaseStream;
            stderrPump = Task.Run(() => PumpStderrAsync(process.StandardError));
        }

        public Process Process { get; }
        public int ProcessId { get; }
        public Stream Stdin { get; }
        public Stream Stdout { get; }

        public bool IsAlive
        {
            get
            {
                try { return !Process.HasExited; }
                catch (InvalidOperationException) { return false; }
            }
        }

        public string DrainStderr()
        {
            lock (stderrLock)
            {
                if (stderrBuffer.Length == 0)
                    return "";
                string text = stderrBuffer.ToString().Trim();
                stderrBuffer.Clear();
                return text;
            }
        }

        public void KillProcessTree()
        {
            try
            {
                if (!Process.HasExited)
                    Process.Kill(entireProcessTree: true);
            }
            catch (InvalidOperationException) { }
            catch (Win32Exception) { }
        }

        public async Task<string> TerminateAndWaitAsync()
        {
            try { Process.StandardInput.Close(); }
            catch (IOException) { }
            catch (InvalidOperationException) { }

            KillProcessTree();
            try { await Process.WaitForExitAsync().ConfigureAwait(false); }
            catch (InvalidOperationException) { }

            try { await stderrPump.WaitAsync(TimeSpan.FromSeconds(2)).ConfigureAwait(false); }
            catch { }

            string diagnostics = DrainStderr();
            try { Process.Dispose(); }
            catch { }
            return diagnostics;
        }

        private async Task PumpStderrAsync(StreamReader reader)
        {
            try
            {
                while (await reader.ReadLineAsync().ConfigureAwait(false) is { } line)
                {
                    if (line.Length == 0)
                        continue;
                    lock (stderrLock)
                    {
                        if (stderrBuffer.Length > 0)
                            stderrBuffer.AppendLine();
                        stderrBuffer.Append(line);
                        if (stderrBuffer.Length > MaxStderrChars)
                            stderrBuffer.Remove(0, stderrBuffer.Length - MaxStderrChars);
                    }
                }
            }
            catch (IOException) { }
            catch (ObjectDisposedException) { }
        }
    }
}
