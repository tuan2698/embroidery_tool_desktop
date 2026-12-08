using System.Globalization;
using MauTheu.Application;
using MauTheu.Domain;
using MauTheu.Infrastructure;

namespace MauTheu.Desktop.Composition;

public sealed record DesktopTransferWindow(nint Handle, int ProcessId, string Title, string Executable);

/// <summary>
/// Cross-platform transfer port for sending a staged PES file to PE-DESIGN / Wilcom on Windows.
/// Keeps MauTheu.Desktop free of Win32 P/Invoke on macOS and allows unit/headless testing.
/// </summary>
public interface IDesktopTransferService
{
    bool IsSupported { get; }
    IReadOnlyList<DesktopTransferWindow> FindWindows(TargetSoftware target);
    Task<DrawIssue> ImportAsync(DesktopTransferWindow destination, TargetSoftware target, string pesFile,
        CancellationToken cancellationToken);
}

public sealed class NullDesktopTransferService : IDesktopTransferService
{
    public bool IsSupported => false;
    public IReadOnlyList<DesktopTransferWindow> FindWindows(TargetSoftware target) => [];
    public Task<DrawIssue> ImportAsync(DesktopTransferWindow destination, TargetSoftware target, string pesFile,
        CancellationToken cancellationToken) => Task.FromResult(DrawIssue.WindowsRequired);
}

public sealed record FileFilterSpec(string Name, IReadOnlyList<string> Patterns);

public interface IDesktopDialogService
{
    Task<string?> PickOpenFileAsync(string title, IReadOnlyList<FileFilterSpec> filters, CancellationToken cancellationToken);
    Task<string?> PickSaveFileAsync(string title, string suggestedFileName, string defaultExtension,
        IReadOnlyList<FileFilterSpec> filters, CancellationToken cancellationToken);
    Task<bool> ConfirmAsync(string title, string message, CancellationToken cancellationToken);
    Task ShowMessageAsync(string title, string message, CancellationToken cancellationToken);
    Task<string?> PromptColorHexAsync(string title, string currentHex, CancellationToken cancellationToken);
    Task<DesktopTransferWindow?> PickTransferWindowAsync(string title, IReadOnlyList<DesktopTransferWindow> windows,
        CancellationToken cancellationToken);
}

public interface IDesktopThemeService
{
    bool IsDarkTheme { get; }
    void SetDarkTheme(bool isDark);
}

/// <summary>
/// Composition root wiring Domain/Application/Infrastructure into MauTheu.Desktop via constructor DI.
/// </summary>
public sealed class DesktopServices : IDisposable
{
    private readonly List<IDisposable> ownedDisposables = [];

    public DesktopServices(
        PreviewService previewService,
        IArtworkPreviewEngine artworkEngine,
        IPesExportEngine pesExportEngine,
        EmbroideryDocumentService documentService,
        IEmbroideryFileCodec embroideryCodec,
        LanguagePreference? languagePreference = null,
        IDesktopTransferService? transferService = null,
        IEnumerable<IDisposable>? disposables = null)
    {
        PreviewService = previewService;
        ArtworkEngine = artworkEngine;
        PesExportEngine = pesExportEngine;
        DocumentService = documentService;
        EmbroideryCodec = embroideryCodec;
        LanguagePreference = languagePreference;
        TransferService = transferService ?? new NullDesktopTransferService();
        if (disposables is not null)
            ownedDisposables.AddRange(disposables);
    }

    public PreviewService PreviewService { get; }
    public IArtworkPreviewEngine ArtworkEngine { get; }
    public IPesExportEngine PesExportEngine { get; }
    public EmbroideryDocumentService DocumentService { get; }
    public IEmbroideryFileCodec EmbroideryCodec { get; }
    public LanguagePreference? LanguagePreference { get; }
    public IDesktopTransferService TransferService { get; }

    public static DesktopServices CreateDefault(string? runnerDirectory = null, string? pythonExecutable = null,
        string? userDataDirectory = null, IDesktopTransferService? transferService = null)
    {
        string userData = userDataDirectory
            ?? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "MauTheu");
        string runner = ResolveRunnerDirectory(runnerDirectory);
        string? python = ResolvePythonExecutable(runner, pythonExecutable);

        var languagePreference = new LanguagePreference(Path.Combine(userData, "language.txt"));
        PythonPreviewEngine previewEngine = new(runner);
        PythonDrawingEngine drawingEngine = new(runner);
        var codec = new PythonEmbroideryCodec(runner, python);
        var projectStore = new ZipEmbroideryProjectStore();
        var documentService = new EmbroideryDocumentService(codec, projectStore);

        return new DesktopServices(
            new PreviewService(previewEngine),
            previewEngine,
            drawingEngine,
            documentService,
            codec,
            languagePreference,
            transferService);
    }

    internal static string ResolveRunnerDirectory(string? explicitDirectory)
    {
        if (!string.IsNullOrWhiteSpace(explicitDirectory))
            return Path.GetFullPath(explicitDirectory);

        string? envRunner = Environment.GetEnvironmentVariable("MAUTHEU_RUNNER_DIR");
        if (!string.IsNullOrWhiteSpace(envRunner) && File.Exists(Path.Combine(envRunner, "ve_theu.py")))
            return Path.GetFullPath(envRunner);

        string bundled = Path.Combine(AppContext.BaseDirectory, "runner");
        if (File.Exists(Path.Combine(bundled, "ve_theu.py")))
            return bundled;

        // Development checkout fallback: walk up from bin/Debug/net10.0 to repository root containing ve_theu.py.
        DirectoryInfo? probe = new(AppContext.BaseDirectory);
        while (probe is not null)
        {
            if (File.Exists(Path.Combine(probe.FullName, "ve_theu.py")))
                return probe.FullName;
            probe = probe.Parent;
        }

        return bundled;
    }

    internal static string? ResolvePythonExecutable(string runnerDirectory, string? explicitExecutable)
    {
        if (!string.IsNullOrWhiteSpace(explicitExecutable))
            return explicitExecutable;

        string? envPython = Environment.GetEnvironmentVariable("MAUTHEU_PYTHON");
        if (!string.IsNullOrWhiteSpace(envPython) && File.Exists(envPython))
            return envPython;

        if (OperatingSystem.IsWindows())
        {
            string bundledWin = Path.Combine(runnerDirectory, "runtime", "python.exe");
            if (File.Exists(bundledWin))
                return bundledWin;
        }

        string venvUnix = Path.Combine(runnerDirectory, ".venv", "bin", "python");
        if (File.Exists(venvUnix))
            return venvUnix;

        string venvWin = Path.Combine(runnerDirectory, ".venv", "Scripts", "python.exe");
        if (File.Exists(venvWin))
            return venvWin;

        if (!OperatingSystem.IsWindows())
        {
            foreach (string candidate in new[] { "/opt/homebrew/bin/python3.13", "/opt/homebrew/bin/python3", "/usr/bin/python3" })
            {
                if (File.Exists(candidate))
                    return candidate;
            }
        }

        return null;
    }

    public void Dispose()
    {
        foreach (IDisposable item in ownedDisposables)
            item.Dispose();
        ownedDisposables.Clear();
    }
}
