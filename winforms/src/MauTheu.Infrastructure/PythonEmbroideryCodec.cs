using System.ComponentModel;
using System.Diagnostics;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;
using MauTheu.Application;
using MauTheu.Domain;

namespace MauTheu.Infrastructure;

public sealed class PythonEmbroideryCodec(string runnerDirectory, string? pythonExecutable = null) : IEmbroideryFileCodec
{
    private const int Version = 1;
    private static readonly UTF8Encoding Utf8 = new(encoderShouldEmitUTF8Identifier: false, throwOnInvalidBytes: true);
    private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web)
    {
        DefaultIgnoreCondition = JsonIgnoreCondition.WhenWritingNull,
        AllowDuplicateProperties = false
    };

    private sealed record Request(int Version, string Command, string? Path, WireDocument? Document, object? Options);
    private sealed record Response(int Version, bool Ok, string? ErrorCode, string? Error, string[]? Warnings,
        WireDocument? Document, string[]? OutputPaths, WireEstimate? Estimate, ThreadMatch[]? Matches);
    private sealed record WireDocument(string SourceFormat, WireThread[] Threads, WireBlock[] Blocks,
        EmbroideryHoop? Hoop, decimal[]? BoundsMm);
    private sealed record WireThread(string? Rgb, string? Brand, string? Number, string? Name, string? Provenance, int? PaletteIndex);
    private sealed record WireBlock(int Thread, WireCommand[] Commands, decimal[]? Entry);
    private sealed record WireCommand(string Cmd, decimal X, decimal Y, int? Needle);
    private sealed record WireEstimate(WireRegion[] Regions);
    private sealed record WireRegion(string StitchKind, WireGeometry Geometry, EstimatedStitchSettings Settings);
    private sealed record WireGeometry(decimal[][][] Paths, decimal[][][] Rings);

    public async Task<EmbroideryDocument> ImportAsync(string path, CancellationToken cancellationToken)
    {
        string fullPath = Path.GetFullPath(path);
        Response reply = await RunAsync(new(Version, "import", fullPath, null, null), cancellationToken).ConfigureAwait(false);
        WireDocument source = reply.Document ?? throw new InvalidDataException("The codec returned no document.");
        SourceFormat format = FormatCapabilities.FromPath(fullPath);
        if (!string.Equals(source.SourceFormat, format.ToString(), StringComparison.OrdinalIgnoreCase)
            || source.Threads is null || source.Blocks is null)
            throw new InvalidDataException("The codec document is incomplete or has the wrong source format.");
        FormatCapabilities capabilities = FormatCapabilities.For(format);
        EmbroideryDocument document = new(capabilities.Mode, format)
        {
            Name = Path.GetFileNameWithoutExtension(path), Hoop = source.Hoop, Warnings = reply.Warnings ?? [],
            Threads = source.Threads.Select(thread => DecodeThread(thread, capabilities)).ToArray(),
            Blocks = source.Blocks.Select(DecodeBlock).ToArray()
        };
        DocumentEdits.Validate(document);
        return document;
    }

    public async Task<CodecOutput> ExportAsync(EmbroideryDocument document, string path, MachineExportOptions options,
        CancellationToken cancellationToken)
    {
        Response reply = await RunAsync(new(Version, "export", Path.GetFullPath(path), Encode(document), new
        {
            options.AllowLossy, options.PesVersion, Sidecar = options.Sidecar.ToString().ToLowerInvariant(), options.Hoop,
            options.Overwrite
        }), cancellationToken).ConfigureAwait(false);
        return Output(reply);
    }

    public async Task<RedigitizeEstimate> RedigitizeAsync(EmbroideryDocument document, int blockIndex,
        CancellationToken cancellationToken)
    {
        Response reply = await RunAsync(new(Version, "redigitize", null, Encode(document), new { BlockIndex = blockIndex }),
            cancellationToken).ConfigureAwait(false);
        WireEstimate estimate = reply.Estimate ?? throw new InvalidDataException("The codec returned no geometry estimate.");
        return new(estimate.Regions.Select(region => new EstimatedRegion(region.StitchKind switch
        {
            "RUN" => StitchKind.Run, "SATIN" => StitchKind.Satin, "TATAMI" => StitchKind.Tatami,
            _ => throw new InvalidDataException("The codec estimated an unknown stitch type.")
        }, DecodeGeometry(region.Geometry.Paths), DecodeGeometry(region.Geometry.Rings), region.Settings)).ToArray(),
            reply.Warnings ?? []);
    }

    public async Task<IReadOnlyList<ThreadMatch>> MatchAsync(string rgb, string brand, string? catalogPath,
        CancellationToken cancellationToken)
    {
        if (!EmbroideryDocument.IsRgb(rgb)) throw new ArgumentException("Use #RRGGBB.", nameof(rgb));
        ArgumentException.ThrowIfNullOrWhiteSpace(brand);
        Response reply = await RunAsync(new(Version, "match", null, null, new
        {
            Rgb = rgb, Brand = brand, CatalogPath = catalogPath is null ? null : Path.GetFullPath(catalogPath)
        }), cancellationToken).ConfigureAwait(false);
        return reply.Matches ?? throw new InvalidDataException("The codec returned no match list.");
    }

    public async Task<CodecOutput> ProductionSheetAsync(EmbroideryDocument document, string path, CancellationToken cancellationToken)
    {
        Response reply = await RunAsync(new(Version, "production-sheet", Path.GetFullPath(path), Encode(document), new { Overwrite = false }),
            cancellationToken).ConfigureAwait(false);
        return Output(reply);
    }

    private static CodecOutput Output(Response reply) => new(reply.OutputPaths is { Length: > 0 } paths
        ? paths : throw new InvalidDataException("The codec returned no output paths."), reply.Warnings ?? []);

    private async Task<Response> RunAsync(Request request, CancellationToken token)
    {
        token.ThrowIfCancellationRequested();
        string runner = Path.GetFullPath(runnerDirectory);
        string script = Path.Combine(runner, "embroidery_codec.py");
        string executable = pythonExecutable ?? Path.Combine(runner, "runtime", "python.exe");
        if (!File.Exists(script)) throw new FileNotFoundException("The embroidery codec is missing from the runner.", script);
        var start = new ProcessStartInfo(executable)
        {
            WorkingDirectory = runner, UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
            StandardInputEncoding = Utf8, StandardOutputEncoding = Utf8, StandardErrorEncoding = Utf8
        };
        foreach (string argument in new[] { "-B", "-X", "utf8", script }) start.ArgumentList.Add(argument);
        using Process process = Start(start);
        Task<string> stdout = process.StandardOutput.ReadToEndAsync();
        Task<string> stderr = process.StandardError.ReadToEndAsync();
        try
        {
            try
            {
                await JsonSerializer.SerializeAsync(process.StandardInput.BaseStream, request, Json, token).ConfigureAwait(false);
                process.StandardInput.Close();
            }
            catch (IOException) when (!token.IsCancellationRequested)
            {
                // An early startup failure can close stdin. Capture the codec diagnostics below.
                process.StandardInput.BaseStream.Close();
            }
            await process.WaitForExitAsync(token).ConfigureAwait(false);
        }
        catch
        {
            if (!process.HasExited)
            {
                try { process.Kill(entireProcessTree: true); }
                catch (InvalidOperationException) when (process.HasExited) { }
                catch (Win32Exception) when (process.HasExited) { }
            }
            await process.WaitForExitAsync().ConfigureAwait(false);
            await Task.WhenAll(stdout, stderr).ConfigureAwait(false);
            throw;
        }

        string output = await stdout.ConfigureAwait(false);
        string diagnostics = (await stderr.ConfigureAwait(false)).Trim();
        token.ThrowIfCancellationRequested();
        Response response;
        try
        {
            response = JsonSerializer.Deserialize<Response>(output, Json)
                ?? throw new JsonException("Empty codec response.");
        }
        catch (JsonException error)
        {
            throw new InvalidDataException(diagnostics.Length > 0 ? diagnostics : "Invalid response from the embroidery codec.", error);
        }
        if (response.Version != Version) throw new InvalidDataException("Unsupported embroidery codec version.");
        if (!response.Ok || process.ExitCode != 0)
            throw new EmbroideryCodecException(response.Error ?? diagnostics, response.ErrorCode, response.Warnings ?? []);
        if (diagnostics.Length > 0) Trace.TraceWarning(diagnostics);
        return response;
    }

    private static Process Start(ProcessStartInfo start)
    {
        try { return Process.Start(start) ?? throw new IOException("The embroidery codec did not start."); }
        catch (Win32Exception error) { throw new IOException("The embroidery codec could not start.", error); }
    }

    private static EmbroideryThread DecodeThread(WireThread thread, FormatCapabilities capabilities)
    {
        if (thread is null) throw new InvalidDataException("The codec returned an empty thread.");
        ThreadColorOrigin origin = thread.Rgb is null ? ThreadColorOrigin.Unknown : thread.Provenance switch
        {
            "native_rgb" => ThreadColorOrigin.NativeRgb,
            "native_palette" => ThreadColorOrigin.NativePalette,
            "companion" => ThreadColorOrigin.Companion,
            "assigned" => ThreadColorOrigin.Assigned,
            _ => capabilities.NativeColors switch
            {
                NativeThreadColor.None => ThreadColorOrigin.Companion,
                NativeThreadColor.Palette => ThreadColorOrigin.NativePalette,
                _ => ThreadColorOrigin.Unknown
            }
        };
        return new(thread.Rgb, origin, thread.Brand, thread.Number, thread.Name, PaletteIndex: thread.PaletteIndex);
    }

    private static StitchBlock DecodeBlock(WireBlock block)
    {
        if (block?.Commands is null) throw new InvalidDataException("The codec returned an incomplete stitch block.");
        return new(block.Thread, block.Commands.Select(command => command is null
            ? throw new InvalidDataException("The codec returned an empty stitch command.")
            : new StitchPoint(command.X, command.Y, DecodeCommand(command.Cmd), command.Needle)).ToArray(),
            block.Entry is null ? null : DecodePosition(block.Entry));
    }

    private static StitchPosition DecodePosition(decimal[] position) => position is [var x, var y]
        ? new(x, y) : throw new InvalidDataException("The codec returned an invalid position.");

    private static IReadOnlyList<IReadOnlyList<StitchPosition>> DecodeGeometry(decimal[][][] lines) =>
        lines.Select(line => line.Select(DecodePosition).ToArray()).ToArray();

    private static WireDocument Encode(EmbroideryDocument document)
    {
        DocumentEdits.Validate(document);
        return new(document.SourceFormat.ToString().ToLowerInvariant(),
            document.Threads.Select(thread => new WireThread(thread.Rgb, thread.Brand, thread.Code, thread.Name,
                JsonNamingPolicy.SnakeCaseLower.ConvertName(thread.ColorOrigin.ToString()), thread.PaletteIndex)).ToArray(),
            document.Blocks.Select(block => new WireBlock(block.ThreadIndex, block.Stitches.Select(point =>
                new WireCommand(JsonNamingPolicy.SnakeCaseUpper.ConvertName(point.Command.ToString()),
                    point.XMm, point.YMm, point.Needle)).ToArray(),
                block.Entry is { } entry ? [entry.XMm, entry.YMm] : null)).ToArray(), document.Hoop,
            document.Statistics.BoundsMm is { } bounds ? [bounds.MinXMm, bounds.MinYMm, bounds.MaxXMm, bounds.MaxYMm] : null);
    }

    private static StitchCommand DecodeCommand(string command) => command switch
    {
        "STITCH" => StitchCommand.Stitch, "JUMP" => StitchCommand.Jump, "TRIM" => StitchCommand.Trim,
        "STOP" => StitchCommand.Stop, "COLOR_CHANGE" => StitchCommand.ColorChange,
        "NEEDLE_SET" => StitchCommand.NeedleSet, "END" => StitchCommand.End,
        _ => throw new InvalidDataException($"Unsupported machine command: {command}")
    };
}
