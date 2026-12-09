using System.Collections.ObjectModel;
using System.Diagnostics;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using MauTheu.Application;
using MauTheu.Desktop.Composition;
using MauTheu.Desktop.Localization;
using MauTheu.Desktop.Playback;
using MauTheu.Desktop.Rendering;
using MauTheu.Domain;

namespace MauTheu.Desktop.ViewModels;

public sealed partial class MainWindowViewModel : ObservableObject, IDisposable
{
    private enum PendingDraftActionKind { SelectRegion, HideRegion }

    private sealed record PendingDraftAction(
        PendingDraftActionKind Kind,
        int? TargetRegionId,
        bool OpenInspector,
        bool FocusInspector);

    private sealed record DocumentSnapshot(
        IReadOnlyList<ObjectLayer> Layers,
        IReadOnlyDictionary<int, StitchSettings> RegionSettings,
        EmbroideryDocument? StitchDocument,
        IReadOnlyList<StitchPhase>? StitchPhases,
        int? SelectedRegionId,
        int SelectedBlockIndex,
        EmbroideryDocument? StitchScaleBaseline,
        decimal StitchScalePercent);

    private readonly DesktopServices services;
    private readonly IDesktopDialogService dialogs;
    private readonly IDesktopThemeService themeService;
    private readonly DesktopPromptDispatcher promptDispatcher;
    private readonly UndoHistory<DocumentSnapshot> history = new();

    private readonly Dictionary<int, StitchSettings> regionSettings = [];
    private List<ObjectLayer> objectLayers = [];
    private ReviewedDrawing? originalDrawing;
    private ReviewedDrawing? reviewedDrawing;
    private EmbroideryDocument? loadedObjectProject;
    private EmbroideryDocument? activeStitchDocument;
    private IReadOnlyList<StitchPhase>? activeStitchPhases;
    private EmbroideryDocument? stitchScaleBaseline;
    private ArtworkPreview? sourceArtwork;
    private string? artworkPath;
    private string? projectAssetsDirectory;
    private CancellationTokenSource? activeOperation;
    private CancellationTokenSource? activeSimulationCts;
    private long objectPlanVersion;
    private bool cancelling;
    private bool disposed;
    private bool suppressSetupChange;
    private bool suppressScaleApply;
    private bool syncingRegionSelection;
    private PendingDraftAction? pendingDraftAction;
    private bool isErrorStatus;
    private string statusMessage;
    private string? statusMessageKey;
    private object[]? statusMessageArgs;

    public MainWindowViewModel(
        DesktopServices services,
        LocalizationService localization,
        IDesktopDialogService dialogs,
        IDesktopThemeService themeService)
    {
        this.services = services;
        Loc = localization;
        this.dialogs = dialogs;
        this.themeService = themeService;
        promptDispatcher = new DesktopPromptDispatcher(() => !disposed && !IsClosing);

        Capabilities = new FormatCapabilitiesAdapter(localization);
        Canvas = new CanvasStateViewModel(localization);
        RegionInspector = new RegionInspectorViewModel(localization);
        RegionInspector.PropertyChanged += (_, e) =>
        {
            if (e.PropertyName is nameof(RegionInspectorViewModel.HasPendingChanges)
                or nameof(RegionInspectorViewModel.HasOverrides)
                or nameof(RegionInspectorViewModel.HasRegion))
            {
                if (!RegionInspector.HasPendingChanges && pendingDraftAction is not null)
                    ClearPendingDraftPrompt();
                OnPropertyChanged(nameof(HasPendingDraftPrompt));
                OnPropertyChanged(nameof(PendingDraftPromptText));
                OnPropertyChanged(nameof(CanApplyRegionInspector));
                OnPropertyChanged(nameof(CanResetRegionInspector));
            }
        };

        FabricPresets = FabricCatalog.TrialPresets;
        SelectedFabric = FabricPresets[0];
        FabricOptions = new ObservableCollection<FabricOption>(
            FabricPresets.Select(p => new FabricOption(p, localization.FormatFabricName(p))));
        SelectedFabricOption = FabricOptions[0];
        TargetSoftwareIndex = (int)TargetSoftware;
        WritableExportFormats = FormatCapabilitiesAdapter.WritableMachineFormats;
        SelectedExportFormat = WritableExportFormats.First(f => f.Format == SourceFormat.Pes);
        ThreadChartBrands = FormatCapabilitiesAdapter.ThreadChartBrands;
        SelectedThreadBrand = ThreadChartBrands[0];
        HoopPresets = new ObservableCollection<HoopOption>(FormatCapabilitiesAdapter.BuildHoopPresets(localization));
        SelectedHoopOption = HoopPresets[0];
        RefreshLocalizedChoiceLists();

        DocumentId = Guid.NewGuid();
        IsDarkTheme = themeService.IsDarkTheme;
        statusMessageKey = "StatusReady";
        statusMessage = localization["StatusReady"];

        localization.CultureChanged += (_, _) => OnLanguageChanged();
        UpdateMetrics();
    }

    public LocalizationService Loc { get; }
    public FormatCapabilitiesAdapter Capabilities { get; }
    public CanvasStateViewModel Canvas { get; }
    public RegionInspectorViewModel RegionInspector { get; }

    public IReadOnlyList<FabricPreset> FabricPresets { get; }
    public ObservableCollection<FabricOption> FabricOptions { get; }
    public IReadOnlyList<ExportFormatOption> WritableExportFormats { get; }
    public IReadOnlyList<string> ThreadChartBrands { get; }
    public ObservableCollection<HoopOption> HoopPresets { get; }
    public ObservableCollection<string> TargetSoftwareChoices { get; } = [];
    public ObservableCollection<string> StitchOverrideChoices { get; } = [];
    public ObservableCollection<string> PesVersionChoices { get; } = [];
    public ObservableCollection<string> CompanionChoices { get; } = [];

    public ObservableCollection<RegionRowViewModel> Regions { get; } = [];
    public ObservableCollection<StitchBlockRowViewModel> StitchBlocks { get; } = [];
    public ObservableCollection<JumpRowViewModel> SelectedBlockJumps { get; } = [];
    public ObservableCollection<ThreadMatchRowViewModel> ThreadMatches { get; } = [];
    public ObservableCollection<string> DocumentWarnings { get; } = [];
    public ObservableCollection<string> RedigitizeSummaryLines { get; } = [];

    // Core document identity & state (preserved across theme/locale switches)
    public Guid DocumentId { get; private set; }
    public bool IsClosing { get; private set; }
    public ArtworkPreview? SourceArtwork => sourceArtwork;
    public EmbroideryPlan? EffectivePlan => reviewedDrawing?.Plan;
    public EmbroideryDocument? ActiveStitchDocument => activeStitchDocument;
    public IReadOnlyList<ObjectLayer> ObjectLayers => objectLayers;
    public IReadOnlyDictionary<int, StitchSettings> RegionSettings => regionSettings;
    public IReadOnlyList<int> HiddenRegionIds =>
        objectLayers.Where(layer => !layer.Visible).Select(layer => layer.Region).ToArray();

    [ObservableProperty] private string documentDisplayName = "";
    [ObservableProperty] private bool hasDocument;
    [ObservableProperty] private bool isBusy;
    [ObservableProperty] private bool isDarkTheme;
    [ObservableProperty] private bool isPlanStale;
    [ObservableProperty] private bool isPlanSimplified;
    [ObservableProperty] private TargetSoftware targetSoftware = TargetSoftware.PeDesign;
    [ObservableProperty] private int targetSoftwareIndex = (int)TargetSoftware.PeDesign;
    [ObservableProperty] private decimal designWidthMm = 80m;
    [ObservableProperty] private FabricPreset selectedFabric;
    [ObservableProperty] private FabricOption? selectedFabricOption;
    [ObservableProperty] private int stitchOverrideIndex; // 0=Auto, 1=Tatami, 2=Satin, 3=Run
    [ObservableProperty] private bool useFixedAngle;
    [ObservableProperty] private decimal fixedAngleDegrees = 45m;
    [ObservableProperty] private ExportFormatOption selectedExportFormat;
    [ObservableProperty] private int selectedPesVersionIndex; // 0 = v6, 1 = v1
    [ObservableProperty] private int selectedCompanionIndex = 1; // 0 = None, 1 = EDR, 2 = INF
    [ObservableProperty] private HoopOption? selectedHoopOption;
    [ObservableProperty] private decimal stitchScalePercent = 100m;
    [ObservableProperty] private string selectedThreadBrand;
    [ObservableProperty] private int? selectedRegionId;
    [ObservableProperty] private RegionRowViewModel? selectedRegionRow;
    [ObservableProperty] private int selectedBlockIndex = -1;
    [ObservableProperty] private StitchBlockRowViewModel? selectedBlockRow;
    [ObservableProperty] private JumpRowViewModel? selectedJump;
    [ObservableProperty] private ThreadMatchRowViewModel? selectedThreadMatch;
    [ObservableProperty] private int rightPanelTabIndex; // 0 = Sequence, 1 = Inspector
    [ObservableProperty] private string statusBarMetrics = "";
    [ObservableProperty] private string hoopWarningText = "";
    [ObservableProperty] private string maxStitchWarningText = "";

    public string StatusMessage
    {
        get => statusMessage;
        private set => SetProperty(ref statusMessage, value);
    }

    public bool IsErrorStatus
    {
        get => isErrorStatus;
        private set => SetProperty(ref isErrorStatus, value);
    }

    public StitchKind? StitchOverride => StitchOverrideIndex switch
    {
        1 => StitchKind.Tatami,
        2 => StitchKind.Satin,
        3 => StitchKind.Run,
        _ => null
    };

    public decimal? FixedAngleOverride => StitchOverride != StitchKind.Run && UseFixedAngle ? FixedAngleDegrees : null;
    public int SelectedPesVersion => SelectedPesVersionIndex == 1 ? 1 : 6;
    public CompanionColors SelectedCompanion => SelectedCompanionIndex switch
    {
        1 => CompanionColors.Edr,
        2 => CompanionColors.Inf,
        _ => CompanionColors.None
    };

    public bool CanUndo => (!IsBusy || activeSimulationCts is not null) && history.CanUndo;
    public bool CanRedo => (!IsBusy || activeSimulationCts is not null) && history.CanRedo;
    public bool CanResetStitchScale => !IsBusy && Capabilities.CanEditStitchBlocks && StitchScalePercent != 100m;
    public bool CanAnalyze => !IsBusy && artworkPath is not null && Capabilities.CanEditRegionParams;
    public bool CanSaveProject => !IsBusy && (reviewedDrawing is not null || activeStitchDocument is not null);
    public bool CanExport => !IsBusy && (reviewedDrawing is not null || activeStitchDocument is not null);
    public bool CanExportSvgOutline => !IsBusy && reviewedDrawing is not null;
    public bool CanGenerateSimulation => !IsBusy && reviewedDrawing is not null;
    public bool CanExportProductionPdf => !IsBusy && activeStitchDocument is { Blocks.Count: > 0 };
    public bool IsTransferSupported => services.TransferService.IsSupported;
    public bool ShowTransferButton => Capabilities.CanEditRegionParams && IsTransferSupported;
    public bool CanTransfer => !IsBusy && IsTransferSupported && artworkPath is not null && Capabilities.CanEditRegionParams;
    public bool HasHiddenRegions => objectLayers.Any(l => !l.Visible);
    public int HiddenRegionCount => objectLayers.Count(l => !l.Visible);
    public string ShowAllRegionsLabel => Loc.Format("ShowAllRegions", HiddenRegionCount);
    public bool HasSelectedRegion => SelectedRegionId is not null;
    public bool CanApplyRegionInspector =>
        CanMutateObjectPlan && Capabilities.CanEditRegionParams && RegionInspector.HasRegion && RegionInspector.HasPendingChanges;
    public bool CanResetRegionInspector =>
        CanMutateObjectPlan && Capabilities.CanEditRegionParams && RegionInspector.HasRegion
        && (RegionInspector.HasOverrides || RegionInspector.HasPendingChanges);
    public bool HasPendingDraftPrompt =>
        pendingDraftAction is not null && RegionInspector.HasRegion && RegionInspector.HasPendingChanges;
    public string PendingDraftPromptText => pendingDraftAction is { } pending && RegionInspector.HasRegion
        ? pending.Kind switch
        {
            PendingDraftActionKind.HideRegion => Loc.Format("DraftHideRegionPrompt", RegionInspector.RegionId),
            _ when pending.TargetRegionId is { } nextId => Loc.Format("DraftSwitchRegionPrompt", RegionInspector.RegionId, nextId),
            _ => Loc.Format("DraftClearSelectionPrompt", RegionInspector.RegionId)
        }
        : string.Empty;
    public bool IsStitchScaleRisky => Capabilities.CanEditStitchBlocks && FormatCapabilitiesAdapter.IsStitchScaleRisky(StitchScalePercent);
    public string StitchScaleNoticeText => IsStitchScaleRisky
        ? Loc.Format("ScaleWarningExceeds", StitchScalePercent)
        : Loc["ScaleWarningSafe"];
    public bool HasHoopWarning => !string.IsNullOrEmpty(HoopWarningText);
    public bool HasMaxStitchWarning => !string.IsNullOrEmpty(MaxStitchWarningText);
    public bool HasThreadMatches => ThreadMatches.Count > 0;
    public bool HasRedigitizeSummary => RedigitizeSummaryLines.Count > 0;
    public bool HasDocumentWarnings => DocumentWarnings.Count > 0;
    public string JumpListHeadingText => Loc.Format("JumpListHeading", SelectedBlockJumps.Count);
    public string ThemeToggleLabel => IsDarkTheme ? Loc["LightMode"] : Loc["DarkMode"];
    public string FabricMetricsSummary => Loc.Format(
        "FabricMetrics",
        SelectedFabric.TrialTatamiSpacingMm,
        SelectedFabric.SatinSpacingMm,
        SelectedFabric.DefaultPullCompensationMm,
        SelectedFabric.SeamOverlapMm,
        SelectedFabric.UnderlayRowSpacingMm);
    public string FabricNoteText => Loc.FormatFabricNote(SelectedFabric);
    public string AnalyzeButtonLabel => IsBusy ? (cancelling ? Loc["StoppingAction"] : Loc["StopAction"]) : Loc["AnalyzeAction"];
    public bool CanEditFixedAngle => StitchOverride != StitchKind.Run;
    public bool CanEditAngleInput => CanEditFixedAngle && UseFixedAngle;

    public event EventHandler? SceneInvalidated;
    public event EventHandler? RegionInspectorFocusRequested;
    public event EventHandler<RegionRowViewModel?>? RegionListScrollRequested;

    partial void OnIsDarkThemeChanged(bool value)
    {
        themeService.SetDarkTheme(value);
        OnPropertyChanged(nameof(ThemeToggleLabel));
    }

    partial void OnTargetSoftwareChanged(TargetSoftware value)
    {
        if (TargetSoftwareIndex != (int)value)
            TargetSoftwareIndex = (int)value;
        MarkSetupDirty();
    }

    partial void OnTargetSoftwareIndexChanged(int value)
    {
        TargetSoftware mapped = Enum.IsDefined(typeof(TargetSoftware), value)
            ? (TargetSoftware)value
            : TargetSoftware.PeDesign;
        if (TargetSoftware != mapped)
            TargetSoftware = mapped;
    }

    partial void OnDesignWidthMmChanged(decimal value) => MarkSetupDirty();

    partial void OnSelectedFabricOptionChanged(FabricOption? value)
    {
        if (value is not null && SelectedFabric != value.Preset)
            SelectedFabric = value.Preset;
    }

    partial void OnSelectedFabricChanged(FabricPreset value)
    {
        if (FabricOptions is not null)
        {
            FabricOption? match = FabricOptions.FirstOrDefault(o => o.Preset.Id == value.Id);
            if (match is not null && !ReferenceEquals(SelectedFabricOption, match))
                SelectedFabricOption = match;
        }
        OnPropertyChanged(nameof(FabricMetricsSummary));
        OnPropertyChanged(nameof(FabricNoteText));
        RegionInspector.UpdateFabric(value);
        MarkSetupDirty();
    }

    partial void OnStitchOverrideIndexChanged(int value)
    {
        OnPropertyChanged(nameof(CanEditFixedAngle));
        OnPropertyChanged(nameof(CanEditAngleInput));
        MarkSetupDirty();
    }

    partial void OnUseFixedAngleChanged(bool value)
    {
        OnPropertyChanged(nameof(CanEditAngleInput));
        MarkSetupDirty();
    }

    partial void OnFixedAngleDegreesChanged(decimal value) => MarkSetupDirty();

    partial void OnSelectedExportFormatChanged(ExportFormatOption value)
    {
        if (value is null) return;
        Capabilities.UpdateTarget(value.Format, SelectedPesVersion);
        if (!value.Capabilities.SupportsCompanionColors)
            SelectedCompanionIndex = 0;
        else if (SelectedCompanionIndex == 0)
            SelectedCompanionIndex = 1;
        UpdateConstraintWarnings();
    }

    partial void OnSelectedPesVersionIndexChanged(int value)
    {
        if (SelectedExportFormat is not null)
            Capabilities.UpdateTarget(SelectedExportFormat.Format, SelectedPesVersion);
    }

    public Task WarmUpWorkerAsync(CancellationToken cancellationToken = default) =>
        services.WarmUpAsync(cancellationToken);

    partial void OnSelectedHoopOptionChanged(HoopOption? value)
    {
        Canvas.ActiveHoop = value?.Hoop;
        UpdateConstraintWarnings();
    }

    partial void OnStitchScalePercentChanged(decimal oldValue, decimal newValue)
    {
        decimal clamped = Math.Clamp(newValue, DocumentScaling.MinScalePercent, DocumentScaling.MaxScalePercent);
        if (clamped != newValue)
        {
            StitchScalePercent = clamped;
            return;
        }

        OnPropertyChanged(nameof(IsStitchScaleRisky));
        OnPropertyChanged(nameof(StitchScaleNoticeText));
        OnPropertyChanged(nameof(CanResetStitchScale));

        if (suppressScaleApply || IsBusy || !Capabilities.CanEditStitchBlocks || activeStitchDocument is null)
            return;

        EmbroideryDocument baseline = stitchScaleBaseline ?? activeStitchDocument;
        stitchScaleBaseline = baseline;
        try
        {
            EmbroideryDocument scaled = DocumentScaling.ScaleStitches(baseline, clamped);
            DocumentSnapshot previous = CaptureSnapshot() with { StitchScalePercent = oldValue };
            history.Record(previous);
            activeStitchDocument = scaled;
            activeStitchPhases = null;
            ConfigurePlaybackForDocument(activeStitchDocument, null);
            RebuildStitchBlockRows(preserveSelection: true);
            NotifySceneChanged();
            UpdateMetrics();
            UpdateConstraintWarnings();
            StitchBounds? bounds = scaled.Statistics.BoundsMm;
            SetLocalizedStatus("StatusStitchScaled", isError: false, clamped, bounds?.WidthMm ?? 0m, bounds?.HeightMm ?? 0m);
            RaiseCommandStates();
        }
        catch (Exception error) when (error is ArgumentException or InvalidOperationException or InvalidDataException)
        {
            SetStatus(error.Message, isError: true);
        }
    }

    [RelayCommand]
    public void ResetStitchScale()
    {
        if (!CanResetStitchScale) return;
        StitchScalePercent = 100m;
    }

    partial void OnSelectedRegionRowChanged(RegionRowViewModel? value)
    {
        if (syncingRegionSelection) return;
        int? id = value?.RegionId;
        if (SelectedRegionId == id) return;
        if (TryGuardUnsavedDraft(PendingDraftActionKind.SelectRegion, id, openInspector: RightPanelTabIndex == 1, focusInspector: false))
        {
            RestoreSelectedRegionRowToCurrent();
            return;
        }
        SelectRegionCore(id, openInspector: false, focusInspector: false);
    }

    partial void OnSelectedBlockRowChanged(StitchBlockRowViewModel? value)
    {
        int idx = value?.BlockIndex ?? -1;
        if (SelectedBlockIndex != idx)
            SelectBlock(idx);
    }

    private void MarkSetupDirty()
    {
        if (suppressSetupChange) return;
        if (reviewedDrawing is not null)
        {
            IsPlanStale = true;
            InvalidateObjectStitchTape(fallbackToVectorView: true);
        }
        UpdateConstraintWarnings();
    }

    // --- Theme & Locale switching (preserves DocumentId, selection, zoom/pan, and edits!) ---

    [RelayCommand]
    private void ToggleTheme()
    {
        IsDarkTheme = !IsDarkTheme;
    }

    [RelayCommand]
    private void ToggleLanguage()
    {
        if (Loc.ToggleLanguage(out string? persistenceError) && persistenceError is not null)
            SetStatus(persistenceError, isError: true);
    }

    public void SetLanguage(string cultureName)
    {
        if (Loc.TrySetLanguage(cultureName, out string? persistenceError) && persistenceError is not null)
            SetStatus(persistenceError, isError: true);
    }

    private void OnLanguageChanged()
    {
        int selectedHoopIndex = SelectedHoopOption is null ? 0 : Math.Max(0, HoopPresets.IndexOf(SelectedHoopOption));
        HoopPresets.Clear();
        foreach (HoopOption option in FormatCapabilitiesAdapter.BuildHoopPresets(Loc))
            HoopPresets.Add(option);
        SelectedHoopOption = HoopPresets[Math.Clamp(selectedHoopIndex, 0, HoopPresets.Count - 1)];

        string currentFabricId = SelectedFabric.Id;
        FabricOptions.Clear();
        foreach (FabricPreset preset in FabricPresets)
            FabricOptions.Add(new FabricOption(preset, Loc.FormatFabricName(preset)));
        SelectedFabricOption = FabricOptions.FirstOrDefault(o => o.Preset.Id == currentFabricId) ?? FabricOptions[0];

        RefreshLocalizedChoiceLists();
        RebuildRegionRows(preserveSelection: true);
        RebuildStitchBlockRows(preserveSelection: true);
        RegionInspector.RefreshLocalization();
        Canvas.RefreshLocalizedReadouts();
        if (statusMessageKey is not null)
            StatusMessage = statusMessageArgs is { Length: > 0 }
                ? Loc.Format(statusMessageKey, statusMessageArgs)
                : Loc[statusMessageKey];
        UpdateConstraintWarnings();
        UpdateMetrics();

        OnPropertyChanged(nameof(ThemeToggleLabel));
        OnPropertyChanged(nameof(FabricMetricsSummary));
        OnPropertyChanged(nameof(FabricNoteText));
        OnPropertyChanged(nameof(AnalyzeButtonLabel));
        OnPropertyChanged(nameof(ShowAllRegionsLabel));
        OnPropertyChanged(nameof(StitchScaleNoticeText));
        OnPropertyChanged(nameof(JumpListHeadingText));
        OnPropertyChanged(nameof(PendingDraftPromptText));
    }

    // --- Open Document (Artwork, .mtheu, Machine Stitch, .EMB handoff) ---

    [RelayCommand]
    public async Task OpenDocumentAsync()
    {
        if (IsBusy) return;
        string[] machinePatterns = FormatCapabilitiesAdapter.ReadableMachineFormats
            .Select(f => "*." + f.ToString().ToLowerInvariant()).ToArray();
        string[] artworkPatterns = FormatCapabilities.ArtworkPattern.Split(';');
        string[] allSupported = [.. new[] { "*.mtheu", "*.emb" }, .. machinePatterns, .. artworkPatterns];

        string? path = await dialogs.PickOpenFileAsync(
            Loc["OpenFile"],
            [
                new FileFilterSpec("Supported files", allSupported),
                new FileFilterSpec("Artwork", artworkPatterns),
                new FileFilterSpec("Embroidery & Projects", [.. new[] { "*.mtheu", "*.emb" }, .. machinePatterns])
            ],
            CancellationToken.None);

        if (!string.IsNullOrWhiteSpace(path))
            await OpenPathAsync(path);
    }

    public async Task OpenPathAsync(string path)
    {
        if (IsBusy || string.IsNullOrWhiteSpace(path)) return;

        SourceFormat format;
        try
        {
            format = FormatCapabilities.FromPath(path);
        }
        catch (NotSupportedException error)
        {
            SetStatus(error.Message, isError: true);
            return;
        }

        FormatCapabilities caps = FormatCapabilities.For(format);
        if (!caps.CanRead)
        {
            await dialogs.ShowMessageAsync(Loc["WilcomWorkflow"], Loc["WilcomHandoffText"], CancellationToken.None);
            SetLocalizedStatus("WilcomHandoffText", isError: false);
            return;
        }

        await RunOperationAsync(async token =>
        {
            SetLocalizedStatus("StatusLoading", isError: false);
            if (format is SourceFormat.Image or SourceFormat.Svg)
            {
                await LoadArtworkInternalAsync(path, format, token);
                return;
            }

            EmbroideryDocument document = await services.DocumentService.OpenAsync(path, token);
            token.ThrowIfCancellationRequested();

            if (document.Capabilities.CanEditRegionParams)
                await RestoreObjectProjectInternalAsync(path, document, token);
            else
                LoadStitchDocumentInternal(path, document);
        });
    }

    private async Task LoadArtworkInternalAsync(string path, SourceFormat format, CancellationToken token)
    {
        ArtworkPreview preview = await services.ArtworkEngine.LoadArtworkAsync(path, token);
        token.ThrowIfCancellationRequested();

        ClearDocumentState(newDocumentIdentity: true);
        artworkPath = Path.GetFullPath(path);
        sourceArtwork = preview;
        DocumentDisplayName = Path.GetFileName(path);
        HasDocument = true;
        Capabilities.UpdateSource(format, DocumentMode.ParametricObject);
        Canvas.ViewMode = CanvasViewMode.Source;
        Canvas.ResetViewport();
        NotifySceneChanged();
        UpdateMetrics();
        SetLocalizedStatus("StatusReady", isError: false);
    }

    private async Task RestoreObjectProjectInternalAsync(string path, EmbroideryDocument document, CancellationToken token)
    {
        EmbroideryPlan plan = document.ObjectPlan!;
        ObjectProjectSettings settings = document.Settings ?? new(Math.Clamp((decimal)plan.WidthMm, 1m, 400m));

        string? tempDir = null;
        string? extractedSource = null;
        ArtworkPreview? preview = null;
        try
        {
            if (document.Artwork is { } asset)
            {
                tempDir = Directory.CreateTempSubdirectory("mautheu-desktop-project-").FullName;
                extractedSource = Path.Combine(tempDir, "original" + Path.GetExtension(asset.FileName));
                await File.WriteAllBytesAsync(extractedSource, asset.Bytes, token);
                try
                {
                    preview = await services.ArtworkEngine.LoadArtworkAsync(extractedSource, token);
                }
                catch (PreviewFailure)
                {
                    preview = null;
                }
            }

            token.ThrowIfCancellationRequested();
            ClearDocumentState(newDocumentIdentity: true);
            projectAssetsDirectory = tempDir;
            tempDir = null;

            suppressSetupChange = true;
            try
            {
                TargetSoftware = settings.Target;
                DesignWidthMm = Math.Clamp(settings.WidthMm, 1m, 400m);
                if (settings.Fabric is { } f)
                    SelectedFabric = FabricPresets.FirstOrDefault(p => p.Id == f.Id) ?? f;
                StitchOverrideIndex = settings.StitchOverride switch
                {
                    StitchKind.Tatami => 1,
                    StitchKind.Satin => 2,
                    StitchKind.Run => 3,
                    _ => 0
                };
                UseFixedAngle = settings.AngleOverride.HasValue;
                if (settings.AngleOverride is { } a) FixedAngleDegrees = a;
            }
            finally
            {
                suppressSetupChange = false;
            }

            loadedObjectProject = document;
            artworkPath = extractedSource;
            sourceArtwork = preview;
            DocumentDisplayName = document.Name ?? Path.GetFileNameWithoutExtension(path);
            HasDocument = true;

            regionSettings.Clear();
            foreach (var pair in document.RegionSettings)
                regionSettings[pair.Key] = pair.Value;

            objectLayers = document.Layers.Count > 0
                ? document.Layers.ToList()
                : plan.Regions.Select(r => new ObjectLayer(r.Region, Visible: true)).ToList();

            string syntheticPath = extractedSource ?? (path + ".svg");
            var request = new PreviewRequest(syntheticPath, settings.Target, settings.WidthMm,
                settings.StitchOverride, settings.AngleOverride, settings.Fabric);
            originalDrawing = new ReviewedDrawing(request, plan);
            RebuildEffectivePlan();

            if (document.Blocks.Count > 0)
            {
                activeStitchDocument = document;
                ConfigurePlaybackForDocument(document);
            }

            Capabilities.UpdateSource(document.SourceFormat, DocumentMode.ParametricObject);
            Canvas.ViewMode = CanvasViewMode.Vector;
            Canvas.ResetViewport();
            SyncWarnings(document.Warnings);
            RebuildRegionRows(preserveSelection: false);
            NotifySceneChanged();
            UpdateMetrics();
            UpdateConstraintWarnings();
            SetLocalizedStatus("StatusAnalysisComplete", isError: false);
        }
        finally
        {
            DeleteDirectoryQuietly(tempDir);
        }
    }

    private void LoadStitchDocumentInternal(string path, EmbroideryDocument document)
    {
        ClearDocumentState(newDocumentIdentity: true);
        activeStitchDocument = document;
        activeStitchPhases = null;
        stitchScaleBaseline = document;
        suppressScaleApply = true;
        try { StitchScalePercent = 100m; }
        finally { suppressScaleApply = false; }
        DocumentDisplayName = document.Name ?? Path.GetFileName(path);
        HasDocument = true;

        bool hasUnassigned = document.Threads.Any(t => t.Rgb is null || t.ColorOrigin == ThreadColorOrigin.Unknown);
        Capabilities.UpdateSource(document.SourceFormat, document.Mode, hasUnassigned);

        if (Capabilities.PreferredThreadChart is { } chart && ThreadChartBrands.Contains(chart))
            SelectedThreadBrand = chart;

        if (document.Hoop is { } hoop)
        {
            HoopOption? match = HoopPresets.FirstOrDefault(h =>
                h.Hoop is { } candidate && candidate.WidthMm == hoop.WidthMm && candidate.HeightMm == hoop.HeightMm);
            if (match is not null)
                SelectedHoopOption = match;
        }

        ConfigurePlaybackForDocument(document, null);
        Canvas.ViewMode = CanvasViewMode.TrueView;
        Canvas.ResetViewport();
        SyncWarnings(document.Warnings);
        RebuildStitchBlockRows(preserveSelection: false);
        if (StitchBlocks.Count > 0)
            SelectBlock(0);
        NotifySceneChanged();
        UpdateMetrics();
        UpdateConstraintWarnings();
        SetLocalizedStatus("StatusReady", isError: false);
    }

    /// <summary>
    /// Allows unit and headless UI tests to load an in-memory EmbroideryDocument directly without disk IO.
    /// </summary>
    public void LoadDocumentForTesting(EmbroideryDocument document, ArtworkPreview? artwork = null, string? sourcePath = null)
    {
        ClearDocumentState(newDocumentIdentity: true);
        HasDocument = true;
        DocumentDisplayName = document.Name ?? "test-document";
        sourceArtwork = artwork;
        artworkPath = sourcePath;

        if (document.Capabilities.CanEditRegionParams && document.ObjectPlan is { } plan)
        {
            loadedObjectProject = document;
            ObjectProjectSettings settings = document.Settings ?? new(Math.Clamp((decimal)plan.WidthMm, 1m, 400m));
            suppressSetupChange = true;
            try
            {
                DesignWidthMm = settings.WidthMm;
                TargetSoftware = settings.Target;
                if (settings.Fabric is { } f) SelectedFabric = f;
            }
            finally { suppressSetupChange = false; }

            foreach (var pair in document.RegionSettings)
                regionSettings[pair.Key] = pair.Value;
            objectLayers = document.Layers.Count > 0
                ? document.Layers.ToList()
                : plan.Regions.Select(r => new ObjectLayer(r.Region, Visible: true)).ToList();

            var request = new PreviewRequest(sourcePath ?? Path.Combine(Path.GetTempPath(), "sample.svg"),
                settings.Target, settings.WidthMm, settings.StitchOverride, settings.AngleOverride, settings.Fabric);
            originalDrawing = new ReviewedDrawing(request, plan);
            RebuildEffectivePlan();
            Capabilities.UpdateSource(document.SourceFormat, DocumentMode.ParametricObject);
            if (document.Blocks.Count > 0)
            {
                activeStitchDocument = document;
                activeStitchPhases = null;
                ConfigurePlaybackForDocument(document, null);
            }
            RebuildRegionRows(preserveSelection: false);
            Canvas.ViewMode = CanvasViewMode.Vector;
        }
        else
        {
            activeStitchDocument = document;
            activeStitchPhases = null;
            stitchScaleBaseline = document;
            suppressScaleApply = true;
            try { StitchScalePercent = 100m; }
            finally { suppressScaleApply = false; }
            bool hasUnassigned = document.Threads.Any(t => t.Rgb is null || t.ColorOrigin == ThreadColorOrigin.Unknown);
            Capabilities.UpdateSource(document.SourceFormat, document.Mode, hasUnassigned);
            if (Capabilities.PreferredThreadChart is { } chart && ThreadChartBrands.Contains(chart))
                SelectedThreadBrand = chart;
            ConfigurePlaybackForDocument(document, null);
            RebuildStitchBlockRows(preserveSelection: false);
            if (StitchBlocks.Count > 0)
                SelectBlock(0);
            Canvas.ViewMode = CanvasViewMode.TrueView;
        }

        SyncWarnings(document.Warnings);
        NotifySceneChanged();
        UpdateMetrics();
        UpdateConstraintWarnings();
        RaiseCommandStates();
    }

    // --- Analyze Artwork & Safe Cancel ---

    [RelayCommand]
    public async Task AnalyzeOrStopAsync()
    {
        if (IsBusy)
        {
            CancelActiveOperation();
            return;
        }

        if (artworkPath is null || !Capabilities.CanEditRegionParams) return;

        await RunOperationAsync(async token =>
        {
            SetLocalizedStatus("StatusAnalyzing", isError: false);
            PreviewRequest request = BuildCurrentPreviewRequest();
            EmbroideryPlan plan = await services.PreviewService.AnalyzeAsync(request, token);
            token.ThrowIfCancellationRequested();

            ApplyAnalyzedPlan(request, plan);
            SetLocalizedStatus("StatusAnalysisComplete", isError: false);
        });
    }

    [RelayCommand]
    public void CancelActiveOperation()
    {
        if (activeOperation is not { } running || cancelling) return;
        cancelling = true;
        SetLocalizedStatus("StatusCancelling", isError: false);
        OnPropertyChanged(nameof(AnalyzeButtonLabel));
        running.Cancel();
    }

    private void ApplyAnalyzedPlan(PreviewRequest request, EmbroideryPlan plan)
    {
        if (originalDrawing is { } previous
            && previous.Request.WidthMm == request.WidthMm
            && previous.Request.StitchOverride == request.StitchOverride
            && previous.Request.AngleOverride == request.AngleOverride)
        {
            var oldRegions = previous.Plan.Regions.ToDictionary(r => r.Region);
            foreach (int id in regionSettings.Keys.ToArray())
            {
                RegionAdvice? current = plan.Regions.FirstOrDefault(r => r.Region == id);
                if (current is null || !oldRegions.TryGetValue(id, out RegionAdvice? old)
                    || current.Applied != old.Applied || current.ThreadColor != old.ThreadColor
                    || current.ShapeCount != old.ShapeCount)
                    regionSettings.Remove(id);
            }
        }
        else
        {
            regionSettings.Clear();
            objectLayers = plan.Regions.Select(r => new ObjectLayer(r.Region, Visible: true)).ToList();
        }

        if (objectLayers.Count == 0 || objectLayers.Any(l => plan.Regions.All(r => r.Region != l.Region)))
            objectLayers = plan.Regions.Select(r => new ObjectLayer(r.Region, Visible: true)).ToList();

        originalDrawing = new ReviewedDrawing(request, plan);
        IsPlanStale = false;
        IsPlanSimplified = plan.Simplified;
        InvalidateObjectStitchTape(fallbackToVectorView: false);
        RebuildEffectivePlan();
        history.Clear();
        Canvas.ViewMode = CanvasViewMode.Vector;
        RebuildRegionRows(preserveSelection: false);
        NotifySceneChanged();
        UpdateMetrics();
        UpdateConstraintWarnings();
    }

    private PreviewRequest BuildCurrentPreviewRequest() =>
        new(artworkPath!, TargetSoftware, DesignWidthMm, StitchOverride, FixedAngleOverride, SelectedFabric);

    // --- Canvas Region Pick & Undoable Hide / Reorder / Region Settings ---

    public void HandleCanvasRegionPicked(int? regionId)
    {
        if (!Capabilities.CanEditRegionParams || originalDrawing is null)
            return;

        if (Canvas.IsHideRegionToolActive)
        {
            if (regionId is { } hideId && CanMutateObjectPlan)
            {
                if (TryGuardUnsavedDraft(PendingDraftActionKind.HideRegion, hideId, openInspector: false, focusInspector: false))
                    return;
                HideRegion(hideId);
                return;
            }
            if (regionId is null)
            {
                if (TryGuardUnsavedDraft(PendingDraftActionKind.SelectRegion, null, openInspector: false, focusInspector: false))
                    return;
                SelectRegionCore(null, openInspector: false, focusInspector: false);
            }
            return;
        }

        if (regionId is { } id)
        {
            // Never pick or open a hidden region from a canvas click.
            if (!IsRegionVisible(id))
                return;

            if (TryGuardUnsavedDraft(PendingDraftActionKind.SelectRegion, id, openInspector: true, focusInspector: true))
                return;

            SelectRegionCore(id, openInspector: true, focusInspector: true);
            return;
        }

        // Missed/empty canvas click clears selection safely and never opens Inspector or edits another region.
        if (TryGuardUnsavedDraft(PendingDraftActionKind.SelectRegion, null, openInspector: false, focusInspector: false))
            return;
        SelectRegionCore(null, openInspector: false, focusInspector: false);
    }

    [RelayCommand]
    public void ActivateSelectRegionTool() => Canvas.IsHideRegionToolActive = false;

    [RelayCommand]
    public void OpenRegionInspector(int regionId)
    {
        if (!Capabilities.CanEditRegionParams || originalDrawing is null) return;
        if (TryGuardUnsavedDraft(PendingDraftActionKind.SelectRegion, regionId, openInspector: true, focusInspector: true))
            return;
        SelectRegionCore(regionId, openInspector: true, focusInspector: true);
    }

    [RelayCommand]
    public void OpenSelectedRegionInspector()
    {
        if (SelectedRegionId is { } id)
            OpenRegionInspector(id);
    }

    [RelayCommand]
    public void ShowSequenceTab()
    {
        RightPanelTabIndex = 0;
        if (SelectedRegionRow is not null)
            RegionListScrollRequested?.Invoke(this, SelectedRegionRow);
    }

    [RelayCommand]
    public void ApplyPendingDraftAndSwitch()
    {
        PendingDraftAction? action = pendingDraftAction;
        ClearPendingDraftPrompt();
        ApplyRegionInspectorSettings();
        if (action is not null)
            ExecutePendingDraftAction(action);
    }

    [RelayCommand]
    public void DiscardPendingDraftAndSwitch()
    {
        PendingDraftAction? action = pendingDraftAction;
        ClearPendingDraftPrompt();
        RegionInspector.RevertDraft();
        if (action is not null)
            ExecutePendingDraftAction(action);
    }

    [RelayCommand]
    public void StayOnDraft()
    {
        ClearPendingDraftPrompt();
    }

    private bool TryGuardUnsavedDraft(PendingDraftActionKind kind, int? targetRegionId, bool openInspector, bool focusInspector)
    {
        if (!RegionInspector.HasRegion || !RegionInspector.HasPendingChanges)
            return false;
        if (kind == PendingDraftActionKind.SelectRegion && targetRegionId == RegionInspector.RegionId)
            return false;
        if (kind == PendingDraftActionKind.HideRegion && targetRegionId != RegionInspector.RegionId)
            return false;

        pendingDraftAction = new PendingDraftAction(kind, targetRegionId, openInspector, focusInspector);
        RightPanelTabIndex = 1;
        OnPropertyChanged(nameof(HasPendingDraftPrompt));
        OnPropertyChanged(nameof(PendingDraftPromptText));
        return true;
    }

    private void ExecutePendingDraftAction(PendingDraftAction action)
    {
        if (action.Kind == PendingDraftActionKind.HideRegion && action.TargetRegionId is { } hideId)
        {
            HideRegion(hideId);
            return;
        }
        SelectRegionCore(action.TargetRegionId, action.OpenInspector, action.FocusInspector);
    }

    private void ClearPendingDraftPrompt()
    {
        if (pendingDraftAction is null) return;
        pendingDraftAction = null;
        OnPropertyChanged(nameof(HasPendingDraftPrompt));
        OnPropertyChanged(nameof(PendingDraftPromptText));
    }

    private bool IsRegionVisible(int regionId) =>
        objectLayers.Count == 0
            ? originalDrawing?.Plan.Regions.Any(r => r.Region == regionId) == true
            : objectLayers.Any(l => l.Region == regionId && l.Visible);

    private void RestoreSelectedRegionRowToCurrent()
    {
        RegionRowViewModel? current = SelectedRegionId is { } id
            ? Regions.FirstOrDefault(r => r.RegionId == id)
            : null;
        syncingRegionSelection = true;
        try
        {
            SelectedRegionRow = current;
        }
        finally
        {
            syncingRegionSelection = false;
        }
    }

    private bool CanMutateObjectPlan => !IsBusy || activeSimulationCts is not null;

    private void InvalidateObjectStitchTape(bool fallbackToVectorView)
    {
        objectPlanVersion++;
        if (activeSimulationCts is { } simCts)
        {
            try { simCts.Cancel(); }
            catch (ObjectDisposedException) { }
        }
        activeStitchDocument = null;
        activeStitchPhases = null;
        ConfigurePlaybackForDocument(null, null);
        if (fallbackToVectorView && Capabilities.CanEditRegionParams
            && Canvas.ViewMode is CanvasViewMode.TrueView or CanvasViewMode.Split)
        {
            Canvas.ViewMode = CanvasViewMode.Vector;
        }
    }

    public void SelectRegion(int? regionId) =>
        SelectRegionCore(regionId, openInspector: false, focusInspector: false);

    private void SelectRegionCore(int? regionId, bool openInspector, bool focusInspector, bool preservePendingDraft = false)
    {
        if (!preservePendingDraft)
            ClearPendingDraftPrompt();
        SelectedRegionId = regionId;
        OnPropertyChanged(nameof(HasSelectedRegion));

        RegionRowViewModel? match = regionId is { } id ? Regions.FirstOrDefault(r => r.RegionId == id) : null;
        syncingRegionSelection = true;
        try
        {
            if (!ReferenceEquals(SelectedRegionRow, match))
                SelectedRegionRow = match;
        }
        finally
        {
            syncingRegionSelection = false;
        }

        if (match is not null)
            RegionListScrollRequested?.Invoke(this, match);

        bool alreadyDraftingSameRegion = regionId is { } sameId
            && RegionInspector.HasRegion
            && RegionInspector.RegionId == sameId
            && RegionInspector.HasPendingChanges;

        if (!alreadyDraftingSameRegion)
        {
            RegionAdvice? advice = regionId is { } selected && originalDrawing is not null
                ? EffectivePlan?.Regions.FirstOrDefault(r => r.Region == selected)
                  ?? originalDrawing.Plan.Regions.FirstOrDefault(r => r.Region == selected)
                : null;
            bool isHidden = regionId is { } selectedId && !IsRegionVisible(selectedId);
            RegionInspector.Load(advice, EffectivePlan ?? originalDrawing?.Plan, SelectedFabric, TargetSoftware, isHidden);
        }
        else if (regionId is { } sameRegionId)
        {
            RegionInspector.UpdateHiddenState(!IsRegionVisible(sameRegionId));
        }

        if (openInspector && regionId is not null && RegionInspector.HasRegion)
        {
            RightPanelTabIndex = 1;
            if (focusInspector)
                RegionInspectorFocusRequested?.Invoke(this, EventArgs.Empty);
        }

        OnPropertyChanged(nameof(CanApplyRegionInspector));
        OnPropertyChanged(nameof(CanResetRegionInspector));
    }

    [RelayCommand]
    public void ToggleHideRegionTool() => Canvas.IsHideRegionToolActive = !Canvas.IsHideRegionToolActive;

    public bool HideRegion(int regionId)
    {
        if (!CanMutateObjectPlan || !Capabilities.CanEditRegionParams || originalDrawing is null) return false;
        int index = objectLayers.FindIndex(l => l.Region == regionId);
        if (index < 0 || !objectLayers[index].Visible) return false;

        RecordUndoSnapshot();
        objectLayers[index] = objectLayers[index] with { Visible = false };
        if (SelectedRegionId == regionId)
            SelectedRegionId = null;

        InvalidateObjectStitchTape(fallbackToVectorView: true);
        RebuildEffectivePlan();
        RebuildRegionRows(preserveSelection: true);
        NotifySceneChanged();
        UpdateMetrics();
        UpdateConstraintWarnings();
        SetLocalizedStatus("StatusRegionHidden", isError: false, regionId);
        RaiseCommandStates();
        return true;
    }

    [RelayCommand]
    public void ToggleRegionVisibility(int regionId)
    {
        if (!CanMutateObjectPlan || !Capabilities.CanEditRegionParams || originalDrawing is null) return;
        int index = objectLayers.FindIndex(l => l.Region == regionId);
        if (index < 0) return;

        bool nextVisible = !objectLayers[index].Visible;
        RecordUndoSnapshot();
        objectLayers[index] = objectLayers[index] with { Visible = nextVisible };
        InvalidateObjectStitchTape(fallbackToVectorView: true);
        RebuildEffectivePlan();
        RebuildRegionRows(preserveSelection: true);
        NotifySceneChanged();
        UpdateMetrics();
        UpdateConstraintWarnings();
        SetLocalizedStatus(nextVisible ? "StatusRegionShown" : "StatusRegionHidden", isError: false, regionId);
        RaiseCommandStates();
    }

    [RelayCommand]
    public void ShowAllHiddenRegions()
    {
        if (!CanMutateObjectPlan || !Capabilities.CanEditRegionParams || !HasHiddenRegions) return;
        RecordUndoSnapshot();
        objectLayers = objectLayers.Select(l => l with { Visible = true }).ToList();
        InvalidateObjectStitchTape(fallbackToVectorView: true);
        RebuildEffectivePlan();
        RebuildRegionRows(preserveSelection: true);
        NotifySceneChanged();
        UpdateMetrics();
        UpdateConstraintWarnings();
        SetLocalizedStatus("StatusAllRegionsShown", isError: false);
        RaiseCommandStates();
    }

    [RelayCommand]
    public void MoveSelectedRegionUp() => MoveSelectedRegion(-1);

    [RelayCommand]
    public void MoveSelectedRegionDown() => MoveSelectedRegion(+1);

    private void MoveSelectedRegion(int delta)
    {
        if (!CanMutateObjectPlan || !Capabilities.CanEditRegionParams || SelectedRegionId is not { } id) return;
        int index = objectLayers.FindIndex(l => l.Region == id);
        int target = index + delta;
        if (index < 0 || target < 0 || target >= objectLayers.Count) return;

        RecordUndoSnapshot();
        (objectLayers[index], objectLayers[target]) = (objectLayers[target], objectLayers[index]);
        InvalidateObjectStitchTape(fallbackToVectorView: true);
        RebuildEffectivePlan();
        RebuildRegionRows(preserveSelection: true);
        NotifySceneChanged();
        UpdateMetrics();
        UpdateConstraintWarnings();
        RaiseCommandStates();
    }

    [RelayCommand]
    public void ApplyRegionInspectorSettings()
    {
        if (!CanMutateObjectPlan || !Capabilities.CanEditRegionParams || originalDrawing is null || !RegionInspector.HasRegion) return;
        int id = RegionInspector.RegionId;
        StitchSettings updated = RegionInspector.BuildSettings();
        regionSettings.TryGetValue(id, out StitchSettings? existing);
        if (updated == (existing ?? StitchSettings.Default)) return;

        RecordUndoSnapshot();
        if (updated == StitchSettings.Default)
            regionSettings.Remove(id);
        else
            regionSettings[id] = updated;

        InvalidateObjectStitchTape(fallbackToVectorView: true);
        RebuildEffectivePlan();
        RebuildRegionRows(preserveSelection: true);
        ForceReloadInspectorForRegion(id);
        NotifySceneChanged();
        UpdateMetrics();
        UpdateConstraintWarnings();
        SetLocalizedStatus("RegionSettingsApplied", isError: false);
        RaiseCommandStates();
    }

    [RelayCommand]
    public void ResetRegionInspectorSettings()
    {
        if (!CanMutateObjectPlan || !Capabilities.CanEditRegionParams || originalDrawing is null || !RegionInspector.HasRegion) return;
        ClearPendingDraftPrompt();
        RegionInspector.ResetInputsToDefault();
        int id = RegionInspector.RegionId;
        if (regionSettings.ContainsKey(id))
        {
            RecordUndoSnapshot();
            regionSettings.Remove(id);
            InvalidateObjectStitchTape(fallbackToVectorView: true);
            RebuildEffectivePlan();
            RebuildRegionRows(preserveSelection: true);
            ForceReloadInspectorForRegion(id);
            NotifySceneChanged();
            UpdateMetrics();
            UpdateConstraintWarnings();
            SetLocalizedStatus("RegionSettingsApplied", isError: false);
            RaiseCommandStates();
        }
    }

    private void ForceReloadInspectorForRegion(int regionId)
    {
        ClearPendingDraftPrompt();
        RegionAdvice? advice = originalDrawing is not null
            ? EffectivePlan?.Regions.FirstOrDefault(r => r.Region == regionId)
              ?? originalDrawing.Plan.Regions.FirstOrDefault(r => r.Region == regionId)
            : null;
        RegionInspector.Load(advice, EffectivePlan ?? originalDrawing?.Plan, SelectedFabric, TargetSoftware, !IsRegionVisible(regionId));
        OnPropertyChanged(nameof(CanApplyRegionInspector));
        OnPropertyChanged(nameof(CanResetRegionInspector));
    }

    // --- Stitch Block Edits (Colored & Industrial Stitch Modes) ---

    public void SelectBlock(int index)
    {
        if (activeStitchDocument is null || index < 0 || index >= activeStitchDocument.Blocks.Count)
        {
            SelectedBlockIndex = -1;
            SelectedBlockRow = null;
            SelectedBlockJumps.Clear();
            SelectedJump = null;
            OnPropertyChanged(nameof(JumpListHeadingText));
            return;
        }
        SelectedBlockIndex = index;
        StitchBlockRowViewModel? match = StitchBlocks.FirstOrDefault(b => b.BlockIndex == index);
        if (!ReferenceEquals(SelectedBlockRow, match))
            SelectedBlockRow = match;

        SelectedBlockJumps.Clear();
        IReadOnlyList<StitchPoint> stitches = activeStitchDocument.Blocks[index].Stitches;
        for (int i = 0; i < stitches.Count; i++)
        {
            if (stitches[i].Command == StitchCommand.Jump)
                SelectedBlockJumps.Add(new JumpRowViewModel(i, stitches[i]));
        }
        SelectedJump = SelectedBlockJumps.FirstOrDefault();
        OnPropertyChanged(nameof(JumpListHeadingText));
    }

    [RelayCommand]
    public void MoveSelectedBlockUp() => MoveSelectedBlock(-1);

    [RelayCommand]
    public void MoveSelectedBlockDown() => MoveSelectedBlock(+1);

    private void MoveSelectedBlock(int delta)
    {
        if (IsBusy || activeStitchDocument is null || !Capabilities.CanEditStitchBlocks) return;
        int from = SelectedBlockIndex;
        int to = from + delta;
        if (from < 0 || to < 0 || to >= activeStitchDocument.Blocks.Count) return;

        try
        {
            EmbroideryDocument edited = DocumentEdits.MoveBlock(activeStitchDocument, from, to);
            EmbroideryDocument? editedBaseline = stitchScaleBaseline is not null
                ? DocumentEdits.MoveBlock(stitchScaleBaseline, from, to)
                : null;
            RecordUndoSnapshot();
            activeStitchDocument = edited;
            activeStitchPhases = null;
            stitchScaleBaseline = StitchScalePercent == 100m ? edited : editedBaseline ?? edited;
            ConfigurePlaybackForDocument(edited, null);
            RebuildStitchBlockRows(preserveSelection: false);
            SelectBlock(to);
            NotifySceneChanged();
            UpdateMetrics();
            UpdateConstraintWarnings();
            RaiseCommandStates();
        }
        catch (Exception error) when (error is ArgumentException or InvalidOperationException or InvalidDataException)
        {
            SetStatus(error.Message, isError: true);
        }
    }

    [RelayCommand]
    public async Task AssignSelectedBlockColorAsync()
    {
        if (IsBusy || activeStitchDocument is null || !Capabilities.CanEditStitchBlocks || SelectedBlockIndex < 0) return;
        EmbroideryThread current = activeStitchDocument.Threads[activeStitchDocument.Blocks[SelectedBlockIndex].ThreadIndex];
        string? hex = await dialogs.PromptColorHexAsync(Loc["AssignColorTitle"], current.Rgb ?? "#0F766E", CancellationToken.None);
        if (string.IsNullOrWhiteSpace(hex)) return;
        AssignBlockColor(SelectedBlockIndex, hex.Trim());
    }

    public bool AssignBlockColor(int blockIndex, string rgbHex, string? brand = null, string? number = null, string? name = null)
    {
        if (IsBusy || activeStitchDocument is null || !Capabilities.CanEditStitchBlocks) return false;
        try
        {
            EmbroideryDocument edited = DocumentEdits.AssignColor(activeStitchDocument, blockIndex, rgbHex, brand, number, name);
            EmbroideryDocument? editedBaseline = stitchScaleBaseline is not null
                ? DocumentEdits.AssignColor(stitchScaleBaseline, blockIndex, rgbHex, brand, number, name)
                : null;
            RecordUndoSnapshot();
            activeStitchDocument = edited;
            stitchScaleBaseline = StitchScalePercent == 100m ? edited : editedBaseline ?? edited;
            bool hasUnassigned = edited.Threads.Any(t => t.Rgb is null || t.ColorOrigin == ThreadColorOrigin.Unknown);
            Capabilities.UpdateSource(edited.SourceFormat, edited.Mode, hasUnassigned);
            ConfigurePlaybackForDocument(edited, activeStitchPhases);
            RebuildStitchBlockRows(preserveSelection: true);
            NotifySceneChanged();
            UpdateMetrics();
            RaiseCommandStates();
            return true;
        }
        catch (Exception error) when (error is ArgumentException or InvalidOperationException or InvalidDataException)
        {
            SetStatus(error.Message, isError: true);
            return false;
        }
    }

    [RelayCommand]
    public void RemoveSelectedJump()
    {
        if (IsBusy || activeStitchDocument is null || !Capabilities.CanEditStitchBlocks
            || SelectedBlockIndex < 0 || SelectedJump is null) return;
        try
        {
            EmbroideryDocument edited = DocumentEdits.RemoveJump(activeStitchDocument, SelectedBlockIndex, SelectedJump.CommandIndex);
            EmbroideryDocument? editedBaseline = stitchScaleBaseline is not null
                ? DocumentEdits.RemoveJump(stitchScaleBaseline, SelectedBlockIndex, SelectedJump.CommandIndex)
                : null;
            RecordUndoSnapshot();
            activeStitchDocument = edited;
            activeStitchPhases = null;
            stitchScaleBaseline = StitchScalePercent == 100m ? edited : editedBaseline ?? edited;
            ConfigurePlaybackForDocument(edited, null);
            RebuildStitchBlockRows(preserveSelection: true);
            SelectBlock(SelectedBlockIndex);
            NotifySceneChanged();
            UpdateMetrics();
            UpdateConstraintWarnings();
            RaiseCommandStates();
        }
        catch (Exception error) when (error is ArgumentException or InvalidOperationException or InvalidDataException)
        {
            SetStatus(error.Message, isError: true);
        }
    }

    [RelayCommand]
    public async Task MatchSelectedBlockThreadAsync()
    {
        if (IsBusy || activeStitchDocument is null || SelectedBlockIndex < 0) return;
        EmbroideryThread thread = activeStitchDocument.Threads[activeStitchDocument.Blocks[SelectedBlockIndex].ThreadIndex];
        string? rgb = thread.Rgb ?? thread.DisplayRgb;
        if (!EmbroideryDocument.IsRgb(rgb))
        {
            SetLocalizedStatus("UnknownThread", isError: true);
            return;
        }
        await RunOperationAsync(async token =>
        {
            IReadOnlyList<ThreadMatch> matches = await services.EmbroideryCodec.MatchAsync(
                rgb!, SelectedThreadBrand, catalogPath: null, token);
            ThreadMatches.Clear();
            foreach (ThreadMatch m in matches)
                ThreadMatches.Add(new ThreadMatchRowViewModel(m));
            SelectedThreadMatch = ThreadMatches.FirstOrDefault();
            OnPropertyChanged(nameof(HasThreadMatches));
            SetLocalizedStatus("StatusReady", isError: false);
        });
    }

    [RelayCommand]
    public void ApplySelectedThreadMatch()
    {
        if (SelectedThreadMatch is not { Match: { } m } || SelectedBlockIndex < 0) return;
        AssignBlockColor(SelectedBlockIndex, m.Rgb, m.Brand, m.Number, m.Name);
    }

    [RelayCommand]
    public async Task RedigitizeSelectedBlockAsync()
    {
        if (IsBusy || activeStitchDocument is null || !Capabilities.CanEditStitchBlocks || SelectedBlockIndex < 0) return;
        await RunOperationAsync(async token =>
        {
            RedigitizeEstimate estimate = await services.DocumentService.RedigitizeAsync(
                activeStitchDocument, SelectedBlockIndex, token);
            RedigitizeSummaryLines.Clear();
            foreach (EstimatedRegion region in estimate.Regions)
                RedigitizeSummaryLines.Add(Loc.Format("RegionEstimateSummary", region.Stitch, region.Paths.Count, region.Rings.Count));
            foreach (string warning in estimate.Warnings)
                RedigitizeSummaryLines.Add(warning);
            OnPropertyChanged(nameof(HasRedigitizeSummary));
            RightPanelTabIndex = 1;
            SetLocalizedStatus("StatusReady", isError: false);
        });
    }

    // --- Undo / Redo ---

    [RelayCommand]
    public void Undo()
    {
        if (!CanUndo) return;
        if (!history.TryUndo(CaptureSnapshot(), out DocumentSnapshot previous)) return;
        RestoreSnapshot(previous);
        RaiseCommandStates();
    }

    [RelayCommand]
    public void Redo()
    {
        if (!CanRedo) return;
        if (!history.TryRedo(CaptureSnapshot(), out DocumentSnapshot next)) return;
        RestoreSnapshot(next);
        RaiseCommandStates();
    }

    private void RecordUndoSnapshot()
    {
        history.Record(CaptureSnapshot());
        OnPropertyChanged(nameof(CanUndo));
        OnPropertyChanged(nameof(CanRedo));
    }

    private DocumentSnapshot CaptureSnapshot() => new(
        objectLayers.ToArray(),
        new Dictionary<int, StitchSettings>(regionSettings),
        activeStitchDocument,
        activeStitchPhases,
        SelectedRegionId,
        SelectedBlockIndex,
        stitchScaleBaseline,
        StitchScalePercent);

    private void RestoreSnapshot(DocumentSnapshot snapshot)
    {
        objectPlanVersion++;
        if (activeSimulationCts is { } simCts)
        {
            try { simCts.Cancel(); }
            catch (ObjectDisposedException) { }
        }

        objectLayers = snapshot.Layers.ToList();
        regionSettings.Clear();
        foreach (var pair in snapshot.RegionSettings)
            regionSettings[pair.Key] = pair.Value;
        activeStitchDocument = snapshot.StitchDocument;
        activeStitchPhases = snapshot.StitchPhases;
        stitchScaleBaseline = snapshot.StitchScaleBaseline;

        suppressScaleApply = true;
        try { StitchScalePercent = snapshot.StitchScalePercent; }
        finally { suppressScaleApply = false; }

        if (originalDrawing is not null)
        {
            ClearPendingDraftPrompt();
            RebuildEffectivePlan();
            RebuildRegionRows(preserveSelection: false);
            SelectRegionCore(snapshot.SelectedRegionId, openInspector: false, focusInspector: false);
            if (snapshot.SelectedRegionId is { } restoredId)
                ForceReloadInspectorForRegion(restoredId);
        }

        // Always sync playback timeline (including null -> clears stale timeline cleanly) without changing Viewport.
        ConfigurePlaybackForDocument(activeStitchDocument, activeStitchPhases);

        if (Capabilities.CanEditRegionParams && activeStitchDocument is null
            && Canvas.ViewMode is CanvasViewMode.TrueView or CanvasViewMode.Split)
        {
            Canvas.ViewMode = CanvasViewMode.Vector;
        }

        if (activeStitchDocument is not null && Capabilities.CanEditStitchBlocks)
        {
            bool hasUnassigned = activeStitchDocument.Threads.Any(t => t.Rgb is null || t.ColorOrigin == ThreadColorOrigin.Unknown);
            Capabilities.UpdateSource(activeStitchDocument.SourceFormat, activeStitchDocument.Mode, hasUnassigned);
            RebuildStitchBlockRows(preserveSelection: false);
            SelectBlock(snapshot.SelectedBlockIndex);
        }

        NotifySceneChanged();
        UpdateMetrics();
        UpdateConstraintWarnings();
    }

    // --- Save Project (.mtheu) ---

    [RelayCommand]
    public async Task SaveProjectAsync()
    {
        if (!CanSaveProject) return;
        string suggested = Path.GetFileNameWithoutExtension(DocumentDisplayName);
        string? output = await dialogs.PickSaveFileAsync(
            Loc["SaveProject"],
            string.IsNullOrWhiteSpace(suggested) ? "pattern" : suggested,
            "mtheu",
            [new FileFilterSpec("Mẫu Thêu Project (*.mtheu)", ["*.mtheu"])],
            CancellationToken.None);
        if (string.IsNullOrWhiteSpace(output)) return;
        await SaveProjectToPathAsync(output, overwrite: File.Exists(output));
    }

    public async Task SaveProjectToPathAsync(string destinationPath, bool overwrite)
    {
        if (!CanSaveProject) return;
        await RunOperationAsync(async token =>
        {
            EmbroideryDocument document = await BuildProjectDocumentForSaveAsync(destinationPath, token);
            await services.DocumentService.SaveProjectAsync(document, destinationPath, overwrite, token);
            if (document.Capabilities.CanEditRegionParams)
                loadedObjectProject = document;
            else
                activeStitchDocument = document;
            SetLocalizedStatus("StatusProjectSaved", isError: false, Path.GetFileName(destinationPath));
        });
    }

    private async Task<EmbroideryDocument> BuildProjectDocumentForSaveAsync(string destinationPath, CancellationToken token)
    {
        string name = Path.GetFileNameWithoutExtension(destinationPath);
        if (Capabilities.CanEditRegionParams && originalDrawing is { } original)
        {
            ProjectArtwork? artwork = loadedObjectProject?.Artwork;
            if (artwork is null && artworkPath is { } src && File.Exists(src))
            {
                byte[] bytes = await File.ReadAllBytesAsync(src, token);
                artwork = new ProjectArtwork(Path.GetFileName(src), bytes);
            }
            PreviewRequest req = original.Request;
            bool hasFreshTape = activeStitchDocument is not null && !IsPlanStale;
            return (loadedObjectProject ?? new EmbroideryDocument(
                DocumentMode.ParametricObject,
                artwork is null ? SourceFormat.Mtheu : FormatCapabilities.FromPath(artwork.FileName))) with
            {
                Name = name,
                ObjectPlan = original.Plan,
                Artwork = artwork,
                Settings = new ObjectProjectSettings(req.WidthMm, req.Software, req.Fabric, req.StitchOverride, req.AngleOverride),
                Layers = objectLayers.Count > 0
                    ? objectLayers.ToArray()
                    : original.Plan.Regions.Select(r => new ObjectLayer(r.Region, Visible: true)).ToArray(),
                RegionSettings = new Dictionary<int, StitchSettings>(regionSettings),
                Hoop = SelectedHoopOption?.Hoop ?? loadedObjectProject?.Hoop,
                Threads = hasFreshTape ? activeStitchDocument!.Threads : [],
                Blocks = hasFreshTape ? activeStitchDocument!.Blocks : []
            };
        }

        if (activeStitchDocument is not null)
        {
            return activeStitchDocument with
            {
                Name = name,
                Hoop = SelectedHoopOption?.Hoop ?? activeStitchDocument.Hoop
            };
        }

        throw new InvalidOperationException("No document available to save.");
    }

    // --- Generate Stitches for TrueView / Stitch Simulator via IObjectStitchTapeService ---

    [RelayCommand]
    public async Task GenerateStitchesForSimulationAsync()
    {
        if (!CanGenerateSimulation || reviewedDrawing is not { } review) return;
        long capturedVersion = objectPlanVersion;
        Guid capturedDocId = DocumentId;

        await RunOperationAsync(async token =>
        {
            using var linkedCts = CancellationTokenSource.CreateLinkedTokenSource(token);
            activeSimulationCts = linkedCts;
            OnPropertyChanged(nameof(CanUndo));
            OnPropertyChanged(nameof(CanRedo));
            try
            {
                ObjectStitchTapeResult tape = await services.ObjectStitchTapeService.GenerateAsync(
                    review, ConfirmPartialPesExportAsync, linkedCts.Token, DocumentDisplayName);
                if (linkedCts.IsCancellationRequested || capturedVersion != objectPlanVersion || capturedDocId != DocumentId)
                    return;

                if (!tape.Succeeded || tape.Document is null)
                {
                    DrawIssue failedIssue = tape.ExportUpdate.Issue == DrawIssue.None
                        ? DrawIssue.AutomationFailed
                        : tape.ExportUpdate.Issue;
                    string msg = FormatDrawIssue(failedIssue);
                    string details = DesktopPesDiagnosticFormatter.FormatFailureDetails(tape.ExportUpdate, Loc.GetString, Loc.CurrentCulture);
                    SetStatus(string.IsNullOrEmpty(details) ? msg : $"{msg} {details}", isError: true);
                    return;
                }

                activeStitchDocument = tape.Document;
                activeStitchPhases = MapStitchPhases(tape.CommandPhases);
                ConfigurePlaybackForDocument(activeStitchDocument, activeStitchPhases);
                Canvas.ViewMode = CanvasViewMode.TrueView;
                NotifySceneChanged();
                UpdateMetrics();
                UpdateConstraintWarnings();

                string notice = DesktopPesDiagnosticFormatter.FormatCompletedNotice(
                    tape.ExportUpdate, tape.PartialExportConfirmed, Loc.GetString, Loc.CurrentCulture);
                if (string.IsNullOrEmpty(notice))
                    SetLocalizedStatus("StatusReady", isError: false);
                else
                    SetStatus(notice, isError: tape.PartialExportConfirmed);
            }
            catch (OperationCanceledException) when (linkedCts.IsCancellationRequested && !token.IsCancellationRequested)
            {
                // Object plan mutated mid-simulation; silently discard stale simulation without overwriting new state/status.
            }
            finally
            {
                if (ReferenceEquals(activeSimulationCts, linkedCts))
                    activeSimulationCts = null;
            }
        });
    }

    // --- Format-Aware Export (PES with Phase C one-shot consent, Machine multi-format with one-shot lossy consent, SVG, Production PDF) ---

    [RelayCommand]
    public async Task ExportAsync()
    {
        if (!CanExport || SelectedExportFormat is null) return;
        SourceFormat target = SelectedExportFormat.Format;
        string ext = target.ToString().ToLowerInvariant();
        string suggested = Path.GetFileNameWithoutExtension(DocumentDisplayName);

        string? destination = await dialogs.PickSaveFileAsync(
            Loc["ExportAction"],
            string.IsNullOrWhiteSpace(suggested) ? "pattern" : suggested,
            ext,
            [new FileFilterSpec($"{target.ToString().ToUpperInvariant()} (*.{ext})", [$"*.{ext}"])],
            CancellationToken.None);
        if (string.IsNullOrWhiteSpace(destination)) return;

        await ExportToPathAsync(destination, overwrite: File.Exists(destination));
    }

    public async Task ExportToPathAsync(string destinationPath, bool overwrite)
    {
        if (!CanExport) return;
        SourceFormat targetFormat = FormatCapabilities.FromPath(destinationPath);
        FormatCapabilities targetCaps = FormatCapabilities.For(targetFormat);
        if (!targetCaps.CanWrite)
        {
            SetLocalizedStatus("WilcomHandoffText", isError: true);
            return;
        }

        await RunOperationAsync(async token =>
        {
            // Object Mode direct PES v6 export uses Phase C PesExportWorkflow (strict per-export partial consent).
            if (Capabilities.CanEditRegionParams && reviewedDrawing is not null && targetFormat == SourceFormat.Pes && SelectedPesVersion == 6)
            {
                ReviewedDrawing review = await EnsureFreshReviewedDrawingAsync(token);
                DrawIssue issue = DrawingService.CheckPlan(review, review.Request, forTransfer: true);
                if (issue != DrawIssue.None)
                {
                    SetStatus(FormatDrawIssue(issue), isError: true);
                    return;
                }

                PesExportOutcome outcome = await PesExportWorkflow.ExportToFileAsync(
                    services.PesExportEngine, review, destinationPath, overwrite, ConfirmPartialPesExportAsync, token);
                token.ThrowIfCancellationRequested();

                if (outcome.Update.Stage != DrawStage.Completed)
                {
                    DrawIssue failedIssue = outcome.Update.Issue == DrawIssue.None ? DrawIssue.AutomationFailed : outcome.Update.Issue;
                    string msg = FormatDrawIssue(failedIssue);
                    string details = DesktopPesDiagnosticFormatter.FormatFailureDetails(outcome.Update, Loc.GetString, Loc.CurrentCulture);
                    SetStatus(string.IsNullOrEmpty(details) ? msg : $"{msg} {details}", isError: true);
                    return;
                }

                string notice = DesktopPesDiagnosticFormatter.FormatCompletedNotice(
                    outcome.Update, outcome.PartialExportConfirmed, Loc.GetString, Loc.CurrentCulture);
                string saved = Loc.Format("StatusExported", Path.GetFileName(destinationPath));
                SetStatus(string.IsNullOrEmpty(notice) ? saved : $"{saved} {notice}", isError: outcome.PartialExportConfirmed);
                return;
            }

            // Object Mode exporting to another machine format (DST/JEF/EXP/VP3/XXX/U01/PEC/PES v1):
            // First generate authoritative stitches via PesExportWorkflow (preserving Phase C consent), then convert via codec.
            EmbroideryDocument stitchSource;
            if (Capabilities.CanEditRegionParams && reviewedDrawing is not null)
            {
                ReviewedDrawing review = await EnsureFreshReviewedDrawingAsync(token);
                string tempDir = Directory.CreateTempSubdirectory("mautheu-desktop-conv-").FullName;
                try
                {
                    string stagedPes = Path.Combine(tempDir, "staged.pes");
                    PesExportOutcome outcome = await PesExportWorkflow.ExportReviewedAsync(
                        services.PesExportEngine, review, stagedPes, ConfirmPartialPesExportAsync, token);
                    token.ThrowIfCancellationRequested();
                    if (outcome.Update.Stage != DrawStage.Completed || !File.Exists(stagedPes))
                    {
                        DrawIssue failedIssue = outcome.Update.Issue == DrawIssue.None ? DrawIssue.AutomationFailed : outcome.Update.Issue;
                        string msg = FormatDrawIssue(failedIssue);
                        string details = DesktopPesDiagnosticFormatter.FormatFailureDetails(outcome.Update, Loc.GetString, Loc.CurrentCulture);
                        SetStatus(string.IsNullOrEmpty(details) ? msg : $"{msg} {details}", isError: true);
                        return;
                    }
                    stitchSource = await services.DocumentService.OpenAsync(stagedPes, token);
                }
                finally
                {
                    DeleteDirectoryQuietly(tempDir);
                }
            }
            else if (activeStitchDocument is not null)
            {
                stitchSource = activeStitchDocument;
            }
            else
            {
                throw new InvalidOperationException("No stitch data available for machine export.");
            }

            CompanionColors sidecar = targetCaps.SupportsCompanionColors ? SelectedCompanion : CompanionColors.None;
            MachineExportOptions options = new(
                AllowLossy: false,
                PesVersion: SelectedPesVersion,
                Sidecar: sidecar,
                Hoop: SelectedHoopOption?.Hoop ?? stitchSource.Hoop,
                Overwrite: overwrite);

            CodecOutput result;
            try
            {
                result = await services.DocumentService.ExportAsync(stitchSource, destinationPath, options, token);
            }
            catch (EmbroideryCodecException error) when (string.Equals(error.Code, "lossy_conversion", StringComparison.Ordinal))
            {
                string detail = string.Join(Environment.NewLine, error.Warnings.Prepend(error.Message).Distinct());
                bool approved = await promptDispatcher.ConfirmAsync(
                    ct => dialogs.ConfirmAsync(Loc["ConfirmLossyTitle"], Loc.Format("ConfirmLossyBody", detail), ct),
                    token);
                if (!approved)
                {
                    SetLocalizedStatus("StatusCancelled", isError: false);
                    return;
                }
                result = await services.DocumentService.ExportAsync(
                    stitchSource, destinationPath, options with { AllowLossy = true }, token);
            }

            SyncWarnings(result.Warnings);
            SetLocalizedStatus("StatusExported", isError: false, string.Join(", ", result.Paths.Select(Path.GetFileName)));
        });
    }

    [RelayCommand]
    public async Task ExportSvgOutlinesAsync()
    {
        if (!CanExportSvgOutline || reviewedDrawing is null) return;
        string suggested = Path.GetFileNameWithoutExtension(DocumentDisplayName);
        string? output = await dialogs.PickSaveFileAsync(
            Loc["ExportSvgOutlines"],
            string.IsNullOrWhiteSpace(suggested) ? "pattern" : suggested,
            "svg",
            [new FileFilterSpec("SVG Outlines (*.svg)", ["*.svg"])],
            CancellationToken.None);
        if (string.IsNullOrWhiteSpace(output)) return;
        if (artworkPath is not null && string.Equals(Path.GetFullPath(artworkPath), Path.GetFullPath(output), StringComparison.OrdinalIgnoreCase))
        {
            SetLocalizedStatus("PickNewOutput", isError: true);
            return;
        }

        await RunOperationAsync(async token =>
        {
            ReviewedDrawing review = await EnsureFreshReviewedDrawingAsync(token);
            string pending = Path.Combine(Path.GetDirectoryName(output)!, $".mautheu-{Guid.NewGuid():N}.tmp");
            try
            {
                PeOutlineExport.Write(review.Plan, pending);
                File.Move(pending, output, overwrite: true);
                SetLocalizedStatus("StatusExported", isError: false, Path.GetFileName(output));
            }
            finally
            {
                if (File.Exists(pending)) File.Delete(pending);
            }
        });
    }

    [RelayCommand]
    public async Task ExportProductionSheetAsync()
    {
        if (!CanExportProductionPdf || activeStitchDocument is null) return;
        string suggested = Path.GetFileNameWithoutExtension(DocumentDisplayName) + "-sheet";
        string? output = await dialogs.PickSaveFileAsync(
            Loc["ProductionSheetPdf"],
            suggested,
            "pdf",
            [new FileFilterSpec("PDF (*.pdf)", ["*.pdf"])],
            CancellationToken.None);
        if (string.IsNullOrWhiteSpace(output)) return;

        await RunOperationAsync(async token =>
        {
            CodecOutput result = await services.DocumentService.ProductionSheetAsync(activeStitchDocument, output, token);
            SyncWarnings(result.Warnings);
            SetLocalizedStatus("StatusProductionSheetSaved", isError: false, Path.GetFileName(output));
        });
    }

    // --- Windows-Guarded Direct Transfer (PE-DESIGN / Wilcom) ---

    [RelayCommand]
    public async Task TransferToSoftwareAsync()
    {
        if (IsBusy) return;
        if (!services.TransferService.IsSupported)
        {
            SetLocalizedStatus("TransferWindowsOnly", isError: false);
            return;
        }
        if (artworkPath is null || !Capabilities.CanEditRegionParams) return;

        IReadOnlyList<ExternalEmbroideryWindow> windows = services.TransferService.FindWindows(TargetSoftware);
        if (windows.Count == 0)
        {
            SetStatus(FormatDrawIssue(DrawIssue.TargetWindow), isError: true);
            return;
        }

        ExternalEmbroideryWindow? destination = windows.Count == 1
            ? windows[0]
            : await dialogs.PickTransferWindowAsync(Loc["TransferToSoftware"], windows, CancellationToken.None);
        if (destination is null) return;

        await RunOperationAsync(async token =>
        {
            ReviewedDrawing review = await EnsureFreshReviewedDrawingAsync(token);
            DrawIssue issue = DrawingService.CheckPlan(review, review.Request, forTransfer: true);
            if (issue != DrawIssue.None)
            {
                SetStatus(FormatDrawIssue(issue), isError: true);
                return;
            }

            string tempDir = Directory.CreateTempSubdirectory("mautheu-desktop-transfer-").FullName;
            try
            {
                string stagedPes = Path.Combine(tempDir, "transfer.pes");
                PesExportOutcome outcome = await PesExportWorkflow.ExportReviewedAsync(
                    services.PesExportEngine, review, stagedPes, ConfirmPartialPesExportAsync, token);
                token.ThrowIfCancellationRequested();

                if (outcome.Update.Stage != DrawStage.Completed || !File.Exists(stagedPes))
                {
                    DrawIssue failedIssue = outcome.Update.Issue == DrawIssue.None ? DrawIssue.AutomationFailed : outcome.Update.Issue;
                    string msg = FormatDrawIssue(failedIssue);
                    string details = DesktopPesDiagnosticFormatter.FormatFailureDetails(outcome.Update, Loc.GetString, Loc.CurrentCulture);
                    SetStatus(string.IsNullOrEmpty(details) ? msg : $"{msg} {details}", isError: true);
                    return;
                }

                DrawIssue transferResult = await services.TransferService.ImportAsync(destination, TargetSoftware, stagedPes, token);
                if (transferResult == DrawIssue.None)
                    SetStatus(Loc.Format("StatusTransferSuccess", Loc.FormatTarget(TargetSoftware)), isError: false);
                else
                    SetStatus(FormatDrawIssue(transferResult), isError: true);
            }
            finally
            {
                DeleteDirectoryQuietly(tempDir);
            }
        });
    }

    [RelayCommand]
    public Task ShowWilcomGuideAsync() =>
        dialogs.ShowMessageAsync(Loc["WilcomWorkflow"], Loc["WilcomHandoffText"], CancellationToken.None);

    // --- Canvas View & Simulator Controls ---

    [RelayCommand]
    private void SetViewMode(string modeName)
    {
        if (Enum.TryParse(modeName, ignoreCase: true, out CanvasViewMode parsed))
            Canvas.ViewMode = parsed;
    }

    [RelayCommand] private void ZoomIn() => Canvas.ZoomBy(1.25);
    [RelayCommand] private void ZoomOut() => Canvas.ZoomBy(0.8);
    [RelayCommand] private void FitCanvas() => Canvas.ResetViewport();

    [RelayCommand] private void TogglePlayback() => Canvas.TogglePlayback();
    [RelayCommand] private void ResetPlayback() => Canvas.ResetPlayback();
    [RelayCommand] private void StepPlaybackForward() => Canvas.StepForward();
    [RelayCommand] private void StepPlaybackBackward() => Canvas.StepBackward();
    [RelayCommand] private void StepPlaybackColorPrev() => Canvas.StepColor(-1);
    [RelayCommand] private void StepPlaybackColorNext() => Canvas.StepColor(1);

    // --- Internals & Lifecycle ---

    private async Task<ReviewedDrawing> EnsureFreshReviewedDrawingAsync(CancellationToken token)
    {
        if (reviewedDrawing is { } existing && !IsPlanStale && (artworkPath is null || existing.Matches(BuildCurrentPreviewRequest())))
            return existing;
        PreviewRequest request = BuildCurrentPreviewRequest();
        EmbroideryPlan plan = await services.PreviewService.AnalyzeAsync(request, token);
        token.ThrowIfCancellationRequested();
        ApplyAnalyzedPlan(request, plan);
        return reviewedDrawing!;
    }

    private Task<bool> ConfirmPartialPesExportAsync(PesPartialExportPrompt prompt, CancellationToken cancellationToken) =>
        promptDispatcher.ConfirmAsync(ct =>
        {
            string title = Loc["PesConfirmPartialTitle"];
            string body = DesktopPesDiagnosticFormatter.FormatConfirmationBody(prompt, Loc.GetString, Loc.CurrentCulture);
            return dialogs.ConfirmAsync(title, body, ct);
        }, cancellationToken);

    private async Task RunOperationAsync(Func<CancellationToken, Task> operation)
    {
        if (IsBusy || disposed || IsClosing) return;
        using var cts = new CancellationTokenSource(TimeSpan.FromMinutes(2));
        activeOperation = cts;
        cancelling = false;
        IsBusy = true;
        RaiseCommandStates();
        try
        {
            await operation(cts.Token);
        }
        catch (OperationCanceledException) when (cts.IsCancellationRequested)
        {
            SetLocalizedStatus(cancelling ? "StatusCancelled" : "StatusTimeout", isError: !cancelling);
        }
        catch (PreviewFailure error)
        {
            Trace.TraceError(error.ToString());
            SetStatus(Loc.FormatPreviewFailure(error), isError: true);
        }
        catch (EmbroideryCodecException error)
        {
            Trace.TraceError(error.ToString());
            SyncWarnings(error.Warnings);
            SetStatus(error.Message, isError: true);
        }
        catch (Exception error) when (error is IOException or InvalidDataException or ArgumentException
                                      or UnauthorizedAccessException or NotSupportedException or InvalidOperationException)
        {
            Trace.TraceError(error.ToString());
            SetStatus(error.Message, isError: true);
        }
        finally
        {
            activeOperation = null;
            cancelling = false;
            IsBusy = false;
            RaiseCommandStates();
        }
    }

    private void RebuildEffectivePlan()
    {
        if (originalDrawing is null)
        {
            reviewedDrawing = null;
            return;
        }
        EmbroideryPlan edited = originalDrawing.Plan.ApplyRegionSettings(regionSettings);
        EmbroideryPlan layered = ApplyLayerVisibility(edited, objectLayers);
        reviewedDrawing = originalDrawing with { Plan = layered };
    }

    private static EmbroideryPlan ApplyLayerVisibility(EmbroideryPlan plan, IReadOnlyList<ObjectLayer> layers)
    {
        if (layers.Count == 0) return plan;
        var order = layers.Select((layer, index) => (layer.Region, index))
            .ToDictionary(pair => pair.Region, pair => pair.index);
        var hidden = layers.Where(layer => !layer.Visible).Select(layer => layer.Region).ToHashSet();
        return plan with
        {
            Shapes = plan.Shapes
                .Where(shape => !hidden.Contains(shape.Region))
                .OrderBy(shape => order.GetValueOrDefault(shape.Region, int.MaxValue))
                .ToArray(),
            Regions = plan.Regions
                .Where(region => !hidden.Contains(region.Region))
                .OrderBy(region => order.GetValueOrDefault(region.Region, int.MaxValue))
                .ToArray()
        };
    }

    private void RebuildRegionRows(bool preserveSelection)
    {
        int? previousId = preserveSelection ? SelectedRegionId : null;
        syncingRegionSelection = true;
        try
        {
            Regions.Clear();
            if (originalDrawing is not null)
            {
                EmbroideryPlan fullWithEdits = originalDrawing.Plan.ApplyRegionSettings(regionSettings);
                var regionMap = fullWithEdits.Regions.ToDictionary(r => r.Region);
                IEnumerable<ObjectLayer> orderedLayers = objectLayers.Count > 0
                    ? objectLayers
                    : fullWithEdits.Regions.Select(r => new ObjectLayer(r.Region, Visible: true));

                foreach (ObjectLayer layer in orderedLayers)
                {
                    if (!regionMap.TryGetValue(layer.Region, out RegionAdvice? region)) continue;
                    Regions.Add(new RegionRowViewModel(
                        region.Region,
                        region.ThreadColor,
                        Loc.Format("RegionLabel", region.Region),
                        Loc.FormatStitch(region.Prediction, TargetSoftware),
                        Loc.FormatStitch(region.Applied, TargetSoftware),
                        region.ShapeCount,
                        layer.Visible,
                        regionSettings.ContainsKey(region.Region),
                        layer.Visible ? Loc["VisibleAction"] : Loc["ShowAction"]));
                }
            }
        }
        finally
        {
            syncingRegionSelection = false;
        }
        if (previousId is { } id)
            SelectRegionCore(id, openInspector: false, focusInspector: false, preservePendingDraft: true);
        else
            SelectRegionCore(null, openInspector: false, focusInspector: false);
        OnPropertyChanged(nameof(HasHiddenRegions));
        OnPropertyChanged(nameof(HiddenRegionCount));
        OnPropertyChanged(nameof(ShowAllRegionsLabel));
    }

    private void RebuildStitchBlockRows(bool preserveSelection)
    {
        int previousIndex = preserveSelection ? SelectedBlockIndex : -1;
        StitchBlocks.Clear();
        if (activeStitchDocument is not null)
        {
            for (int i = 0; i < activeStitchDocument.Blocks.Count; i++)
            {
                StitchBlock block = activeStitchDocument.Blocks[i];
                EmbroideryThread thread = activeStitchDocument.Threads[block.ThreadIndex];
                bool unassigned = thread.Rgb is null || thread.ColorOrigin == ThreadColorOrigin.Unknown;
                string swatch = StitchDisplayColor.Resolve(thread, i);
                string colorLabel = thread.Rgb ?? Loc["UnknownThread"];
                string brandCode = string.Join(' ', new[] { thread.Brand, thread.Code }.Where(v => !string.IsNullOrWhiteSpace(v)));
                int stitches = block.Stitches.Count(p => p.Command == StitchCommand.Stitch);
                int? needle = block.Stitches.FirstOrDefault(p => p.Command == StitchCommand.NeedleSet).Needle;
                string? needleLabel = needle is { } n ? Loc.Format("NeedleLabel", n) : null;
                StitchBlocks.Add(new StitchBlockRowViewModel(
                    i, Loc.Format("BlockLabel", i + 1), swatch, colorLabel, brandCode, stitches, needle, needleLabel, unassigned));
            }
        }
        if (previousIndex >= 0 && previousIndex < StitchBlocks.Count)
            SelectBlock(previousIndex);
        else if (!preserveSelection)
            SelectBlock(-1);
    }

    private void ConfigurePlaybackForDocument(EmbroideryDocument? document, IReadOnlyList<StitchPhase>? phases = null) =>
        Canvas.ConfigureTimeline(document, phases);

    private void RefreshLocalizedChoiceLists()
    {
        bool prevSuppress = suppressSetupChange;
        suppressSetupChange = true;
        try
        {
            int targetIdx = TargetSoftwareIndex;
            TargetSoftwareChoices.Clear();
            TargetSoftwareChoices.Add(Loc["Wilcom"]);
            TargetSoftwareChoices.Add(Loc["PeDesign"]);
            TargetSoftwareIndex = -1;
            TargetSoftwareIndex = Math.Clamp(targetIdx, 0, TargetSoftwareChoices.Count - 1);

            int stitchIdx = StitchOverrideIndex;
            StitchOverrideChoices.Clear();
            StitchOverrideChoices.Add(Loc["Automatic"]);
            StitchOverrideChoices.Add(Loc["Tatami"]);
            StitchOverrideChoices.Add(Loc["Satin"]);
            StitchOverrideChoices.Add(Loc["Run"]);
            StitchOverrideIndex = -1;
            StitchOverrideIndex = Math.Clamp(stitchIdx, 0, StitchOverrideChoices.Count - 1);

            int pesIdx = SelectedPesVersionIndex;
            PesVersionChoices.Clear();
            PesVersionChoices.Add(Loc["PesV6Label"]);
            PesVersionChoices.Add(Loc["PesV1Label"]);
            SelectedPesVersionIndex = -1;
            SelectedPesVersionIndex = Math.Clamp(pesIdx, 0, PesVersionChoices.Count - 1);

            int compIdx = SelectedCompanionIndex;
            CompanionChoices.Clear();
            CompanionChoices.Add(Loc["CompanionNone"]);
            CompanionChoices.Add(Loc["CompanionEdr"]);
            CompanionChoices.Add(Loc["CompanionInf"]);
            SelectedCompanionIndex = -1;
            SelectedCompanionIndex = Math.Clamp(compIdx, 0, CompanionChoices.Count - 1);
        }
        finally
        {
            suppressSetupChange = prevSuppress;
        }
    }

    private void UpdateMetrics()
    {
        if (activeStitchDocument is { Blocks.Count: > 0 } doc)
        {
            StitchStatistics stats = doc.Statistics;
            string size = stats.BoundsMm is { } b
                ? $"{b.WidthMm.ToString("0.#", Loc.CurrentCulture)} × {b.HeightMm.ToString("0.#", Loc.CurrentCulture)} mm"
                : Loc["Dash"];
            double minutes = stats.StitchCount / 750.0;
            string est = Loc.Format("EstimatedMinutes", Math.Max(0.1, minutes));
            StatusBarMetrics = Loc.Format("MetricsSummary",
                size,
                stats.StitchCount.ToString("N0", Loc.CurrentCulture),
                doc.Blocks.Count.ToString("N0", Loc.CurrentCulture),
                stats.TrimCount.ToString("N0", Loc.CurrentCulture),
                stats.JumpCount.ToString("N0", Loc.CurrentCulture),
                est);
            return;
        }

        if (EffectivePlan is { } plan)
        {
            StatusBarMetrics = Loc.Format("MetricsRegionsSummary",
                plan.WidthMm, plan.HeightMm, plan.Regions.Count, plan.Shapes.Count, plan.ColorCount);
            return;
        }

        StatusBarMetrics = Loc["StatusReady"];
    }

    private void UpdateConstraintWarnings()
    {
        // Hoop check
        if (SelectedHoopOption?.Hoop is { } hoop)
        {
            (decimal w, decimal h)? bounds = activeStitchDocument?.Statistics.BoundsMm is { } sb
                ? (sb.WidthMm, sb.HeightMm)
                : EffectivePlan is { } plan
                    ? ((decimal)plan.WidthMm, (decimal)plan.HeightMm)
                    : null;
            HoopWarningText = bounds is { } b && (b.w > hoop.WidthMm || b.h > hoop.HeightMm)
                ? Loc.Format("HoopExceededWarning", b.w, b.h, hoop.WidthMm, hoop.HeightMm)
                : "";
        }
        else
        {
            HoopWarningText = "";
        }

        // Max stitch length check for industrial targets (DST 12.1mm, EXP/U01 12.7mm)
        int violations = FormatCapabilitiesAdapter.CountMaxStitchViolations(activeStitchDocument, Capabilities.TargetMaxStitchLengthMm);
        MaxStitchWarningText = violations > 0 && Capabilities.TargetMaxStitchLengthMm is { } limit
            ? Loc.Format("MaxStitchExceededWarning", violations, limit)
            : "";

        OnPropertyChanged(nameof(HasHoopWarning));
        OnPropertyChanged(nameof(HasMaxStitchWarning));
    }

    private void SyncWarnings(IReadOnlyList<string> warnings)
    {
        DocumentWarnings.Clear();
        foreach (string warning in warnings)
            DocumentWarnings.Add(warning);
        OnPropertyChanged(nameof(HasDocumentWarnings));
    }

    private void ClearDocumentState(bool newDocumentIdentity)
    {
        if (newDocumentIdentity)
            DocumentId = Guid.NewGuid();
        objectPlanVersion++;
        if (activeSimulationCts is { } simCts)
        {
            try { simCts.Cancel(); }
            catch (ObjectDisposedException) { }
        }
        history.Clear();
        regionSettings.Clear();
        objectLayers.Clear();
        originalDrawing = null;
        reviewedDrawing = null;
        loadedObjectProject = null;
        activeStitchDocument = null;
        activeStitchPhases = null;
        stitchScaleBaseline = null;
        sourceArtwork = null;
        artworkPath = null;
        IsPlanStale = false;
        IsPlanSimplified = false;
        suppressScaleApply = true;
        try { StitchScalePercent = 100m; }
        finally { suppressScaleApply = false; }
        syncingRegionSelection = true;
        try { Regions.Clear(); }
        finally { syncingRegionSelection = false; }
        StitchBlocks.Clear();
        SelectedBlockJumps.Clear();
        ThreadMatches.Clear();
        DocumentWarnings.Clear();
        RedigitizeSummaryLines.Clear();
        OnPropertyChanged(nameof(HasThreadMatches));
        OnPropertyChanged(nameof(HasRedigitizeSummary));
        OnPropertyChanged(nameof(HasDocumentWarnings));
        OnPropertyChanged(nameof(JumpListHeadingText));
        SelectedRegionId = null;
        SelectedRegionRow = null;
        OnPropertyChanged(nameof(HasSelectedRegion));
        ClearPendingDraftPrompt();
        RegionInspector.Load(null, null, SelectedFabric, TargetSoftware);
        if (newDocumentIdentity)
            RightPanelTabIndex = 0;
        SelectedBlockIndex = -1;
        SelectedBlockRow = null;
        SelectedJump = null;
        Canvas.ConfigureTimeline(null);
        Canvas.IsHideRegionToolActive = false;
        DeleteDirectoryQuietly(projectAssetsDirectory);
        projectAssetsDirectory = null;
        RaiseCommandStates();
    }

    private void NotifySceneChanged()
    {
        Canvas.UpdateScene(EffectivePlan, sourceArtwork, HiddenRegionIds, (float)DesignWidthMm);
        SceneInvalidated?.Invoke(this, EventArgs.Empty);
    }

    private void SetStatus(string text, bool isError)
    {
        statusMessageKey = null;
        statusMessageArgs = null;
        StatusMessage = text;
        IsErrorStatus = isError;
    }

    private void SetLocalizedStatus(string key, bool isError, params object[] args)
    {
        statusMessageKey = key;
        statusMessageArgs = args;
        StatusMessage = args.Length > 0 ? Loc.Format(key, args) : Loc[key];
        IsErrorStatus = isError;
    }

    private string FormatDrawIssue(DrawIssue issue)
    {
        string key = "DrawIssue" + issue;
        string template = Loc[key];
        return issue == DrawIssue.TargetWindow
            ? string.Format(Loc.CurrentCulture, template, Loc.FormatTarget(TargetSoftware))
            : template;
    }

    private void RaiseCommandStates()
    {
        OnPropertyChanged(nameof(CanUndo));
        OnPropertyChanged(nameof(CanRedo));
        OnPropertyChanged(nameof(CanResetStitchScale));
        OnPropertyChanged(nameof(CanAnalyze));
        OnPropertyChanged(nameof(CanSaveProject));
        OnPropertyChanged(nameof(CanExport));
        OnPropertyChanged(nameof(CanExportSvgOutline));
        OnPropertyChanged(nameof(CanGenerateSimulation));
        OnPropertyChanged(nameof(CanExportProductionPdf));
        OnPropertyChanged(nameof(ShowTransferButton));
        OnPropertyChanged(nameof(CanTransfer));
        OnPropertyChanged(nameof(AnalyzeButtonLabel));
        OnPropertyChanged(nameof(HasHiddenRegions));
        OnPropertyChanged(nameof(HiddenRegionCount));
        OnPropertyChanged(nameof(ShowAllRegionsLabel));
        OnPropertyChanged(nameof(HasSelectedRegion));
        OnPropertyChanged(nameof(CanApplyRegionInspector));
        OnPropertyChanged(nameof(CanResetRegionInspector));
        OnPropertyChanged(nameof(HasPendingDraftPrompt));
    }

    public bool PrepareForClose()
    {
        IsClosing = true;
        promptDispatcher.Invalidate();
        if (activeOperation is { } running)
        {
            cancelling = true;
            running.Cancel();
            return false;
        }
        return true;
    }

    public void Dispose()
    {
        if (disposed) return;
        disposed = true;
        IsClosing = true;
        promptDispatcher.Invalidate();
        activeOperation?.Cancel();
        DeleteDirectoryQuietly(projectAssetsDirectory);
        projectAssetsDirectory = null;
        services.Dispose();
    }

    private static IReadOnlyList<StitchPhase>? MapStitchPhases(IReadOnlyList<StitchPhaseTag>? tags) =>
        tags?.Select(tag => tag switch
        {
            StitchPhaseTag.Underlay => StitchPhase.Underlay,
            StitchPhaseTag.Cover => StitchPhase.Cover,
            _ => StitchPhase.Unknown
        }).ToArray();

    private static void DeleteDirectoryQuietly(string? path)
    {
        if (string.IsNullOrWhiteSpace(path)) return;
        try { Directory.Delete(path, recursive: true); }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException)
        {
            Trace.TraceWarning("Cleanup of temporary directory failed: {0}", error.Message);
        }
    }
}
