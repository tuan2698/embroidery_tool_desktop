using MauTheu.Application;
using MauTheu.Desktop.Composition;
using MauTheu.Desktop.Localization;
using MauTheu.Desktop.ViewModels;
using MauTheu.Domain;
using MauTheu.Infrastructure;

namespace MauTheu.Desktop.Tests;

internal sealed class FakePreviewEngine : IPreviewEngine, IArtworkPreviewEngine
{
    public Func<PreviewRequest, CancellationToken, Task<EmbroideryPlan>>? OnAnalyze { get; set; }
    public Func<string, CancellationToken, Task<ArtworkPreview>>? OnLoadArtwork { get; set; }

    public Task<EmbroideryPlan> AnalyzeAsync(PreviewRequest request, CancellationToken cancellationToken) =>
        OnAnalyze is not null
            ? OnAnalyze(request, cancellationToken)
            : Task.FromResult(DesktopTestFixtures.CreateSamplePlan((float)request.WidthMm));

    public Task<ArtworkPreview> LoadArtworkAsync(string artworkPath, CancellationToken cancellationToken) =>
        OnLoadArtwork is not null
            ? OnLoadArtwork(artworkPath, cancellationToken)
            : Task.FromResult(new ArtworkPreview([0x89, 0x50, 0x4E, 0x47], new ArtworkFrame(0f, 0f, 1f, 1f)));
}

internal sealed class FakePesExportEngine : IPesExportEngine
{
    public List<bool> AllowPartialCalls { get; } = [];
    public Func<ReviewedDrawing, string, bool, CancellationToken, Task<DrawUpdate>>? OnExport { get; set; }

    public async Task<DrawUpdate> ExportAsync(ReviewedDrawing review, string outputFile,
        CancellationToken cancellationToken, bool allowPartialExport = false)
    {
        AllowPartialCalls.Add(allowPartialExport);
        if (OnExport is not null)
            return await OnExport(review, outputFile, allowPartialExport, cancellationToken);

        await File.WriteAllBytesAsync(outputFile, [0x23, 0x50, 0x45, 0x53], cancellationToken);
        return new DrawUpdate(DrawStage.Completed, Completed: review.Plan.Shapes.Count,
            TatamiRowSpacingMm: review.TatamiRowSpacingMm)
        {
            EditedRegionCount = review.EditedRegionCount
        };
    }
}

internal sealed class FakeEmbroideryCodec : IEmbroideryFileCodec
{
    public List<MachineExportOptions> ExportCalls { get; } = [];
    public Func<string, CancellationToken, Task<EmbroideryDocument>>? OnImport { get; set; }
    public Func<EmbroideryDocument, string, MachineExportOptions, CancellationToken, Task<CodecOutput>>? OnExport { get; set; }
    public Func<EmbroideryDocument, int, CancellationToken, Task<RedigitizeEstimate>>? OnRedigitize { get; set; }
    public Func<string, string, string?, CancellationToken, Task<IReadOnlyList<ThreadMatch>>>? OnMatch { get; set; }
    public Func<EmbroideryDocument, string, CancellationToken, Task<CodecOutput>>? OnProductionSheet { get; set; }

    public Task<EmbroideryDocument> ImportAsync(string path, CancellationToken cancellationToken) =>
        OnImport is not null
            ? OnImport(path, cancellationToken)
            : Task.FromResult(DesktopTestFixtures.CreateColoredStitchDocument(FormatCapabilities.FromPath(path)));

    public Task<CodecOutput> ExportAsync(EmbroideryDocument document, string path, MachineExportOptions options, CancellationToken cancellationToken)
    {
        ExportCalls.Add(options);
        if (OnExport is not null)
            return OnExport(document, path, options, cancellationToken);
        File.WriteAllBytes(path, [1, 2, 3]);
        return Task.FromResult(new CodecOutput([path], []));
    }

    public Task<RedigitizeEstimate> RedigitizeAsync(EmbroideryDocument document, int blockIndex, CancellationToken cancellationToken) =>
        OnRedigitize is not null
            ? OnRedigitize(document, blockIndex, cancellationToken)
            : Task.FromResult(new RedigitizeEstimate(
                [new EstimatedRegion(StitchKind.Tatami, [[new(0m, 0m), new(10m, 0m)]], [], new(45m, 3.0m, 0.35m, true, 0.25m))],
                []));

    public Task<IReadOnlyList<ThreadMatch>> MatchAsync(string rgb, string brand, string? catalogPath, CancellationToken cancellationToken) =>
        OnMatch is not null
            ? OnMatch(rgb, brand, catalogPath, cancellationToken)
            : Task.FromResult<IReadOnlyList<ThreadMatch>>([new ThreadMatch("#0F766E", brand, "1801", "Teal", 1.2m)]);

    public Task<CodecOutput> ProductionSheetAsync(EmbroideryDocument document, string path, CancellationToken cancellationToken)
    {
        if (OnProductionSheet is not null)
            return OnProductionSheet(document, path, cancellationToken);
        File.WriteAllBytes(path, "%PDF-1.4\n"u8.ToArray());
        return Task.FromResult(new CodecOutput([path], []));
    }
}

internal sealed class FakeDialogService : IDesktopDialogService
{
    public List<(string Title, string Message)> ShownMessages { get; } = [];
    public List<(string Title, string Message)> ConfirmPrompts { get; } = [];
    public Func<string, string, CancellationToken, Task<bool>>? OnConfirm { get; set; }
    public string? NextOpenPath { get; set; }
    public string? NextSavePath { get; set; }
    public string? NextColorHex { get; set; }

    public Task<string?> PickOpenFileAsync(string title, IReadOnlyList<FileFilterSpec> filters, CancellationToken cancellationToken) =>
        Task.FromResult(NextOpenPath);

    public Task<string?> PickSaveFileAsync(string title, string suggestedFileName, string defaultExtension,
        IReadOnlyList<FileFilterSpec> filters, CancellationToken cancellationToken) =>
        Task.FromResult(NextSavePath);

    public Task<bool> ConfirmAsync(string title, string message, CancellationToken cancellationToken)
    {
        ConfirmPrompts.Add((title, message));
        return OnConfirm is not null ? OnConfirm(title, message, cancellationToken) : Task.FromResult(false);
    }

    public Task ShowMessageAsync(string title, string message, CancellationToken cancellationToken)
    {
        ShownMessages.Add((title, message));
        return Task.CompletedTask;
    }

    public Task<string?> PromptColorHexAsync(string title, string currentHex, CancellationToken cancellationToken) =>
        Task.FromResult(NextColorHex);

    public Task<ExternalEmbroideryWindow?> PickTransferWindowAsync(string title,
        IReadOnlyList<ExternalEmbroideryWindow> windows, CancellationToken cancellationToken) =>
        Task.FromResult(windows.FirstOrDefault());
}

internal sealed class FakeThemeService : IDesktopThemeService
{
    public bool IsDarkTheme { get; private set; }
    public void SetDarkTheme(bool isDark) => IsDarkTheme = isDark;
}

internal sealed class FakeTransferService(bool isSupported, IReadOnlyList<ExternalEmbroideryWindow>? windows = null) : IExternalEmbroideryTransfer
{
    public List<(ExternalEmbroideryWindow Window, TargetSoftware Target, string PesPath)> Imports { get; } = [];
    public bool IsSupported { get; } = isSupported;
    public IReadOnlyList<ExternalEmbroideryWindow> FindWindows(TargetSoftware target) => windows ?? [];
    public Task<DrawIssue> ImportAsync(ExternalEmbroideryWindow destination, TargetSoftware target, string pesFile, CancellationToken cancellationToken)
    {
        Imports.Add((destination, target, pesFile));
        return Task.FromResult(File.Exists(pesFile) ? DrawIssue.None : DrawIssue.PesUnavailable);
    }
}

internal static class DesktopTestFixtures
{
    public static EmbroideryPlan CreateSamplePlan(float widthMm = 80f)
    {
        DesignPoint[] rect1 = [new(-20f, -15f), new(20f, -15f), new(20f, 15f), new(-20f, 15f)];
        DesignPoint[] rect2 = [new(-10f, -8f), new(10f, -8f), new(10f, 8f), new(-10f, 8f)];
        EmbroideryShape s1 = new(1, StitchKind.Tatami, "#0F766E", rect1, [], 45f);
        EmbroideryShape s2 = new(2, StitchKind.Satin, "#DC2626", rect2, [], 90f);
        RegionAdvice r1 = new(1, StitchKind.Tatami, StitchKind.Tatami, "#0F766E", 1);
        RegionAdvice r2 = new(2, StitchKind.Satin, StitchKind.Satin, "#DC2626", 1);
        return new EmbroideryPlan(widthMm, widthMm * 0.75f, [s1, s2], [r1, r2]);
    }

    public static EmbroideryDocument CreateObjectDocument(float widthMm = 80f)
    {
        EmbroideryPlan plan = CreateSamplePlan(widthMm);
        return new EmbroideryDocument(DocumentMode.ParametricObject, SourceFormat.Mtheu)
        {
            Name = "logo-sample",
            ObjectPlan = plan,
            Settings = new ObjectProjectSettings((decimal)widthMm, TargetSoftware.PeDesign, FabricCatalog.TrialPresets[0]),
            Layers = [new ObjectLayer(1, true), new ObjectLayer(2, true)]
        };
    }

    public static EmbroideryDocument CreateColoredStitchDocument(SourceFormat format = SourceFormat.Pes)
    {
        StitchPoint[] block0 =
        [
            new(0m, 0m, StitchCommand.Jump),
            new(0m, 0m, StitchCommand.Stitch),
            new(5m, 0m, StitchCommand.Stitch),
            new(5m, 5m, StitchCommand.Stitch),
            new(5m, 5m, StitchCommand.Trim)
        ];
        StitchPoint[] block1 =
        [
            new(10m, 10m, StitchCommand.Jump),
            new(10m, 10m, StitchCommand.Stitch),
            new(15m, 10m, StitchCommand.Stitch),
            new(15m, 10m, StitchCommand.End)
        ];
        return new EmbroideryDocument(DocumentMode.ColoredStitch, format)
        {
            Name = "colored-sample",
            Threads =
            [
                new EmbroideryThread("#0F766E", ThreadColorOrigin.NativeRgb, "Brother", "513", "Teal"),
                new EmbroideryThread("#DC2626", ThreadColorOrigin.NativeRgb, "Brother", "800", "Red")
            ],
            Blocks = [new StitchBlock(0, block0), new StitchBlock(1, block1)],
            Hoop = new EmbroideryHoop(100m, 100m, "100x100")
        };
    }

    public static EmbroideryDocument CreateIndustrialStitchDocument(SourceFormat format = SourceFormat.Dst, bool unassignedColors = true, bool includeLongStitch = false)
    {
        List<StitchPoint> block0 =
        [
            new(0m, 0m, StitchCommand.Jump),
            new(0m, 0m, StitchCommand.Stitch),
            new(includeLongStitch ? 15m : 4m, 0m, StitchCommand.Stitch),
            new(includeLongStitch ? 15m : 4m, 4m, StitchCommand.Stop)
        ];
        StitchPoint[] block1 =
        [
            new(10m, 10m, StitchCommand.NeedleSet, Needle: 2),
            new(10m, 10m, StitchCommand.Jump),
            new(10m, 10m, StitchCommand.Stitch),
            new(14m, 10m, StitchCommand.Stitch),
            new(14m, 10m, StitchCommand.End)
        ];
        return new EmbroideryDocument(DocumentMode.IndustrialStitch, format)
        {
            Name = "industrial-sample",
            Threads = unassignedColors
                ? [new EmbroideryThread(null, ThreadColorOrigin.Unknown), new EmbroideryThread(null, ThreadColorOrigin.Unknown)]
                : [new EmbroideryThread("#2563EB", ThreadColorOrigin.Companion), new EmbroideryThread("#16A34A", ThreadColorOrigin.Companion)],
            Blocks = [new StitchBlock(0, block0), new StitchBlock(1, block1)]
        };
    }

    public static (MainWindowViewModel Vm, FakePreviewEngine Preview, FakePesExportEngine Pes, FakeEmbroideryCodec Codec, FakeDialogService Dialogs, FakeThemeService Theme)
        CreateTestRig(string initialLanguage = "en", IExternalEmbroideryTransfer? transfer = null)
    {
        var preview = new FakePreviewEngine();
        var pes = new FakePesExportEngine();
        var codec = new FakeEmbroideryCodec();
        var store = new ZipEmbroideryProjectStore();
        var docService = new EmbroideryDocumentService(codec, store);
        var tapeService = new ObjectStitchTapeService(pes, codec);
        var services = new DesktopServices(new PreviewService(preview), preview, pes, docService, codec, tapeService, null, transfer);
        var loc = new LocalizationService(preference: null, initialLanguage: initialLanguage);
        var dialogs = new FakeDialogService();
        var theme = new FakeThemeService();
        var vm = new MainWindowViewModel(services, loc, dialogs, theme);
        return (vm, preview, pes, codec, dialogs, theme);
    }
}
