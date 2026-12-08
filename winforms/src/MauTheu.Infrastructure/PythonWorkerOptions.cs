namespace MauTheu.Infrastructure;

public sealed record PythonWorkerOptions
{
    public const int DefaultMaxFrameBytes = 64 * 1024 * 1024;
    public const int MinimumMaxFrameBytes = 1024;

    public string RunnerDirectory { get; }
    public string? PythonExecutable { get; }
    public TimeSpan StartupTimeout { get; init; } = TimeSpan.FromSeconds(30);
    public TimeSpan DefaultRequestTimeout { get; init; } = TimeSpan.FromMinutes(2);
    public TimeSpan ShutdownTimeout { get; init; } = TimeSpan.FromSeconds(2);
    public int MaxFrameBytes { get; init; } = DefaultMaxFrameBytes;
    public bool EnableOneShotFallback { get; init; } = true;
    internal string WorkerScriptName { get; init; } = "python_worker.py";

    public PythonWorkerOptions(string runnerDirectory, string? pythonExecutable = null)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(runnerDirectory);
        RunnerDirectory = Path.GetFullPath(runnerDirectory);
        PythonExecutable = string.IsNullOrWhiteSpace(pythonExecutable) ? null : pythonExecutable;
    }

    internal string ResolvePythonExecutable() =>
        PythonExecutable ?? Path.Combine(RunnerDirectory, "runtime", "python.exe");

    internal string ResolveWorkerScriptPath() =>
        Path.Combine(RunnerDirectory, WorkerScriptName);

    internal void Validate()
    {
        if (StartupTimeout <= TimeSpan.Zero)
            throw new ArgumentOutOfRangeException(nameof(StartupTimeout), "StartupTimeout must be positive.");
        if (DefaultRequestTimeout <= TimeSpan.Zero)
            throw new ArgumentOutOfRangeException(nameof(DefaultRequestTimeout), "DefaultRequestTimeout must be positive.");
        if (ShutdownTimeout <= TimeSpan.Zero)
            throw new ArgumentOutOfRangeException(nameof(ShutdownTimeout), "ShutdownTimeout must be positive.");
        if (MaxFrameBytes is < MinimumMaxFrameBytes or > DefaultMaxFrameBytes)
            throw new ArgumentOutOfRangeException(nameof(MaxFrameBytes),
                $"MaxFrameBytes must be between {MinimumMaxFrameBytes} and {DefaultMaxFrameBytes}.");
        if (string.IsNullOrWhiteSpace(WorkerScriptName))
            throw new ArgumentException("WorkerScriptName must be non-empty.", nameof(WorkerScriptName));
    }
}
