using MauTheu.Application;
using MauTheu.Domain;
using MauTheu.Infrastructure;

namespace MauTheu.Desktop.Composition;

public sealed class NullExternalEmbroideryTransfer : IExternalEmbroideryTransfer
{
    public bool IsSupported => false;
    public IReadOnlyList<ExternalEmbroideryWindow> FindWindows(TargetSoftware target) => [];
    public Task<DrawIssue> ImportAsync(ExternalEmbroideryWindow destination, TargetSoftware target, string pesPath,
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
    Task<ExternalEmbroideryWindow?> PickTransferWindowAsync(string title, IReadOnlyList<ExternalEmbroideryWindow> windows,
        CancellationToken cancellationToken);
}

public interface IDesktopThemeService
{
    bool IsDarkTheme { get; }
    void SetDarkTheme(bool isDark);
}

/// <summary>
/// Composition root wiring Domain/Application/Infrastructure (including PersistentPythonWorker,
/// ObjectStitchTapeService, and WindowsEmbroideryTransferAdapter) into MauTheu.Desktop via constructor DI.
/// </summary>
public sealed class DesktopServices : IDisposable
{
    private readonly List<IDisposable> ownedDisposables = [];
    private readonly Func<CancellationToken, Task>? warmUpAsync;

    public DesktopServices(
        PreviewService previewService,
        IArtworkPreviewEngine artworkEngine,
        IPesExportEngine pesExportEngine,
        EmbroideryDocumentService documentService,
        IEmbroideryFileCodec embroideryCodec,
        IObjectStitchTapeService? objectStitchTapeService = null,
        LanguagePreference? languagePreference = null,
        IExternalEmbroideryTransfer? transferService = null,
        Func<CancellationToken, Task>? warmUpAsync = null,
        IEnumerable<IDisposable>? disposables = null)
    {
        PreviewService = previewService;
        ArtworkEngine = artworkEngine;
        PesExportEngine = pesExportEngine;
        DocumentService = documentService;
        EmbroideryCodec = embroideryCodec;
        ObjectStitchTapeService = objectStitchTapeService ?? new ObjectStitchTapeService(pesExportEngine, embroideryCodec);
        LanguagePreference = languagePreference;
        TransferService = transferService ?? new NullExternalEmbroideryTransfer();
        this.warmUpAsync = warmUpAsync;
        if (disposables is not null)
            ownedDisposables.AddRange(disposables);
    }

    public PreviewService PreviewService { get; }
    public IArtworkPreviewEngine ArtworkEngine { get; }
    public IPesExportEngine PesExportEngine { get; }
    public EmbroideryDocumentService DocumentService { get; }
    public IEmbroideryFileCodec EmbroideryCodec { get; }
    public IObjectStitchTapeService ObjectStitchTapeService { get; }
    public LanguagePreference? LanguagePreference { get; }
    public IExternalEmbroideryTransfer TransferService { get; }

    public Task WarmUpAsync(CancellationToken cancellationToken = default) =>
        warmUpAsync is not null ? warmUpAsync(cancellationToken) : Task.CompletedTask;

    public static DesktopServices CreateDefault(string? runnerDirectory = null, string? pythonExecutable = null,
        string? userDataDirectory = null, IExternalEmbroideryTransfer? transferService = null)
    {
        string userData = userDataDirectory
            ?? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "MauTheu");
        string runner = ResolveRunnerDirectory(runnerDirectory);
        string? python = ResolvePythonExecutable(runner, pythonExecutable);

        var languagePreference = new LanguagePreference(Path.Combine(userData, "language.txt"));
        var runtime = new DesktopRuntimeServices(runner, python);

        return new DesktopServices(
            runtime.PreviewService,
            runtime.ArtworkPreviewEngine,
            runtime.PesExportEngine,
            runtime.DocumentService,
            runtime.EmbroideryCodec,
            runtime.ObjectStitchTapeService,
            languagePreference,
            transferService ?? runtime.ExternalTransfer,
            runtime.WarmUpAsync,
            [runtime]);
    }

    internal static string ResolveRunnerDirectory(string? explicitDirectory)
    {
        if (!string.IsNullOrWhiteSpace(explicitDirectory))
            return Path.GetFullPath(explicitDirectory);

        string? envRunner = Environment.GetEnvironmentVariable("MAUTHEU_RUNNER_DIR")
            ?? Environment.GetEnvironmentVariable("MAUTHEU_PHASE1_RUNNER");
        if (!string.IsNullOrWhiteSpace(envRunner) && File.Exists(Path.Combine(envRunner, "ve_theu.py")))
            return Path.GetFullPath(envRunner);

        string bundled = Path.Combine(AppContext.BaseDirectory, "runner");
        if (File.Exists(Path.Combine(bundled, "ve_theu.py")))
            return bundled;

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

        string? envPython = Environment.GetEnvironmentVariable("MAUTHEU_PYTHON")
            ?? Environment.GetEnvironmentVariable("MAUTHEU_PHASE1_PYTHON");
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
