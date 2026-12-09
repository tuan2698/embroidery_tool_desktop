using System.Collections.ObjectModel;
using Avalonia;
using CommunityToolkit.Mvvm.ComponentModel;
using MauTheu.Application;
using MauTheu.Desktop.Localization;
using MauTheu.Desktop.Playback;
using MauTheu.Desktop.Rendering;
using MauTheu.Domain;

namespace MauTheu.Desktop.ViewModels;

public sealed partial class CanvasStateViewModel : ObservableObject
{
    private readonly LocalizationService loc;
    private bool syncingViewport;
    private bool syncingSlider;

    public CanvasStateViewModel(LocalizationService loc)
    {
        this.loc = loc;
        loc.CultureChanged += (_, _) => RefreshLocalizedReadouts();
    }

    public PlaybackFrame? CurrentFrame { get; private set; }

    [ObservableProperty] private CanvasScene scene = CanvasScene.Create();
    [ObservableProperty] private CanvasViewMode viewMode = CanvasViewMode.Vector;
    [ObservableProperty] private CanvasViewport viewport = CanvasViewport.Fit;
    [ObservableProperty] private double zoom = 1.0;
    [ObservableProperty] private double panX;
    [ObservableProperty] private double panY;
    [ObservableProperty] private double splitPosition = 0.5;
    [ObservableProperty] private bool showDirections = true;
    [ObservableProperty] private bool showGrid;
    [ObservableProperty] private bool showTravel;
    [ObservableProperty] private EmbroideryHoop? activeHoop;
    [ObservableProperty] private bool isHideRegionToolActive;
    [ObservableProperty] private int playbackCommandCount = -1;
    [ObservableProperty] private int playbackSliderValue;
    [ObservableProperty] private int totalPlaybackCommands;
    [ObservableProperty] private int totalPlaybackStitches;
    [ObservableProperty] private int currentPlaybackStitch;
    [ObservableProperty] private bool isPlaying;
    [ObservableProperty] private double stitchesPerMinute = 750.0;
    [ObservableProperty] private int sceneVersion;
    [ObservableProperty] private bool hasActiveStop;
    [ObservableProperty] private int activeStopNumber;
    [ObservableProperty] private string activeStopDisplayRgb = "#8490A4";
    [ObservableProperty] private bool activeStopIsTemporary;
    [ObservableProperty] private StitchPhase currentPhase = StitchPhase.Unknown;
    [ObservableProperty] private TimeSpan currentDuration;
    [ObservableProperty] private TimeSpan totalDuration;

    public StitchTimeline? Timeline { get; private set; }
    public StitchPlayer? Player { get; private set; }

    public bool IsSourceMode => ViewMode == CanvasViewMode.Source;
    public bool IsVectorMode => ViewMode == CanvasViewMode.Vector;
    public bool IsTrueViewMode => ViewMode == CanvasViewMode.TrueView;
    public bool IsSplitMode => ViewMode == CanvasViewMode.Split;
    public string ZoomLabel => $"{Math.Round(Viewport.Zoom * 100):0}%";
    public bool HasPlaybackTimeline => Timeline is { CommandCount: > 0 };
    public string ActiveStopLabel => HasActiveStop
        ? loc.Format(ActiveStopIsTemporary ? "SimulatorStopTemp" : "SimulatorStop", ActiveStopNumber)
        : string.Empty;
    public string CurrentPhaseLabel => CurrentPhase switch
    {
        StitchPhase.Underlay => loc["SimulatorStageUnderlay"],
        StitchPhase.Cover => loc["SimulatorStageCover"],
        _ => loc["SimulatorStageUnknown"]
    };
    public string DurationText => $"{FormatDuration(CurrentDuration)} / {FormatDuration(TotalDuration)}";
    public string PlaybackProgressText =>
        $"{CurrentPlaybackStitch.ToString("N0", loc.CurrentCulture)} / {TotalPlaybackStitches.ToString("N0", loc.CurrentCulture)}";

    partial void OnViewModeChanged(CanvasViewMode value)
    {
        OnPropertyChanged(nameof(IsSourceMode));
        OnPropertyChanged(nameof(IsVectorMode));
        OnPropertyChanged(nameof(IsTrueViewMode));
        OnPropertyChanged(nameof(IsSplitMode));
    }

    partial void OnViewportChanged(CanvasViewport value)
    {
        if (syncingViewport) return;
        syncingViewport = true;
        try
        {
            Zoom = value.Zoom;
            PanX = value.Pan.X;
            PanY = value.Pan.Y;
            OnPropertyChanged(nameof(ZoomLabel));
        }
        finally { syncingViewport = false; }
    }

    partial void OnZoomChanged(double value)
    {
        double clamped = Math.Clamp(value, 0.25, 20.0);
        if (Math.Abs(clamped - value) > 1e-9)
        {
            Zoom = clamped;
            return;
        }
        if (!syncingViewport)
        {
            syncingViewport = true;
            try { Viewport = new CanvasViewport(clamped, new Vector(PanX, PanY)); }
            finally { syncingViewport = false; }
        }
        OnPropertyChanged(nameof(ZoomLabel));
    }

    partial void OnPanXChanged(double value)
    {
        if (syncingViewport) return;
        syncingViewport = true;
        try { Viewport = new CanvasViewport(Zoom, new Vector(value, PanY)); }
        finally { syncingViewport = false; }
    }

    partial void OnPanYChanged(double value)
    {
        if (syncingViewport) return;
        syncingViewport = true;
        try { Viewport = new CanvasViewport(Zoom, new Vector(PanX, value)); }
        finally { syncingViewport = false; }
    }

    partial void OnSplitPositionChanged(double value)
    {
        double clamped = double.IsFinite(value) ? Math.Clamp(value, 0.0, 1.0) : 0.5;
        if (Math.Abs(clamped - value) > 1e-9)
            SplitPosition = clamped;
    }

    partial void OnStitchesPerMinuteChanged(double value)
    {
        if (Player is not null && double.IsFinite(value) && value > 0)
        {
            Player.StitchesPerMinute = value;
            SyncFromPlayer();
        }
    }

    partial void OnPlaybackSliderValueChanged(int value)
    {
        if (syncingSlider || Player is null) return;
        Player.SeekCommandCount(value);
        SyncFromPlayer();
    }

    public void UpdateScene(EmbroideryPlan? plan, ArtworkPreview? artwork, IEnumerable<int>? hiddenRegionIds, float? sourceWidthMm)
    {
        Scene = CanvasScene.Create(plan, artwork, Timeline, hiddenRegionIds, sourceWidthMm);
        SceneVersion++;
    }

    public void ZoomBy(double factor) => Zoom = Math.Clamp(Viewport.Zoom * factor, 0.25, 20.0);

    public void ResetViewport() => Viewport = CanvasViewport.Fit;

    public void ConfigureTimeline(EmbroideryDocument? document, IReadOnlyList<StitchPhase>? phases = null)
    {
        if (document is null || document.Blocks.Count == 0)
        {
            Timeline = null;
            Player = null;
            CurrentFrame = null;
            TotalPlaybackCommands = 0;
            TotalPlaybackStitches = 0;
            CurrentPlaybackStitch = 0;
            PlaybackCommandCount = -1;
            syncingSlider = true;
            PlaybackSliderValue = 0;
            syncingSlider = false;
            IsPlaying = false;
            HasActiveStop = false;
            ActiveStopNumber = 0;
            ActiveStopDisplayRgb = "#8490A4";
            ActiveStopIsTemporary = false;
            CurrentPhase = StitchPhase.Unknown;
            CurrentDuration = TimeSpan.Zero;
            TotalDuration = TimeSpan.Zero;
            OnPropertyChanged(nameof(CurrentFrame));
            OnPropertyChanged(nameof(HasPlaybackTimeline));
            RefreshLocalizedReadouts();
            return;
        }

        IReadOnlyList<StitchPhase>? alignedPhases = phases is not null
            && phases.Count == document.Blocks.Sum(b => b.Stitches.Count)
            ? phases
            : null;
        Timeline = new StitchTimeline(document, alignedPhases);
        Player = new StitchPlayer(Timeline) { StitchesPerMinute = Math.Clamp(StitchesPerMinute, 60.0, 6000.0) };
        Player.SeekCommandCount(Timeline.CommandCount);
        TotalPlaybackCommands = Timeline.CommandCount;
        TotalPlaybackStitches = Timeline.StitchCount;
        SyncFromPlayer();
        OnPropertyChanged(nameof(HasPlaybackTimeline));
    }

    public void TogglePlayback()
    {
        if (Player is null || Timeline is null) return;
        if (Player.IsPlaying)
        {
            Player.Pause();
        }
        else
        {
            if (Player.Position.CommandCount >= Timeline.CommandCount)
                Player.SeekCommandCount(0);
            Player.Play();
        }
        SyncFromPlayer();
    }

    public void ResetPlayback()
    {
        if (Player is null) return;
        Player.SeekCommandCount(0);
        SyncFromPlayer();
    }

    public void StepForward()
    {
        if (Player is null) return;
        Player.StepForward();
        SyncFromPlayer();
    }

    public void StepBackward()
    {
        if (Player is null) return;
        Player.StepBackward();
        SyncFromPlayer();
    }

    public void StepColor(int direction)
    {
        if (Player is null) return;
        Player.StepColor(direction);
        SyncFromPlayer();
    }

    public bool AdvancePlayback(TimeSpan elapsed)
    {
        if (Player is null || !Player.IsPlaying)
        {
            if (IsPlaying) IsPlaying = false;
            return false;
        }
        bool advanced = Player.Advance(elapsed);
        SyncFromPlayer();
        return advanced;
    }

    private void SyncFromPlayer()
    {
        if (Player is null || Timeline is null) return;
        PlaybackFrame frame = Player.Frame;
        CurrentFrame = frame;
        PlaybackPosition pos = frame.Position;
        IsPlaying = Player.IsPlaying;
        CurrentPlaybackStitch = pos.StitchCount;
        // Renderer contract: -1 renders complete tape; otherwise Position.CommandCount.
        PlaybackCommandCount = pos.CommandCount >= Timeline.CommandCount && !Player.IsPlaying
            ? -1
            : pos.CommandCount;
        syncingSlider = true;
        PlaybackSliderValue = pos.CommandCount;
        syncingSlider = false;

        if (frame.ActiveStop is { } stop)
        {
            HasActiveStop = true;
            ActiveStopNumber = stop.Number;
            ActiveStopDisplayRgb = stop.DisplayRgb;
            ActiveStopIsTemporary = stop.IsTemporary;
        }
        else
        {
            HasActiveStop = false;
            ActiveStopNumber = 0;
            ActiveStopDisplayRgb = "#8490A4";
            ActiveStopIsTemporary = false;
        }

        CurrentPhase = pos.Phase;
        CurrentDuration = frame.CurrentDuration;
        TotalDuration = frame.TotalDuration;
        OnPropertyChanged(nameof(CurrentFrame));
        RefreshLocalizedReadouts();
    }

    public void RefreshLocalizedReadouts()
    {
        OnPropertyChanged(nameof(ActiveStopLabel));
        OnPropertyChanged(nameof(CurrentPhaseLabel));
        OnPropertyChanged(nameof(DurationText));
        OnPropertyChanged(nameof(PlaybackProgressText));
    }

    private static string FormatDuration(TimeSpan duration)
    {
        int totalSeconds = (int)Math.Round(Math.Max(0, duration.TotalSeconds));
        return totalSeconds >= 3600
            ? $"{totalSeconds / 3600}:{(totalSeconds % 3600) / 60:D2}:{totalSeconds % 60:D2}"
            : $"{totalSeconds / 60}:{totalSeconds % 60:D2}";
    }
}

public sealed record RegionRowViewModel(
    int RegionId,
    string ThreadColor,
    string RegionLabel,
    string PredictionLabel,
    string AppliedLabel,
    int ShapeCount,
    bool IsVisible,
    bool IsEdited,
    string VisibilityActionLabel);

public sealed record StitchBlockRowViewModel(
    int BlockIndex,
    string StopLabel,
    string SwatchHex,
    string ColorLabel,
    string BrandCodeLabel,
    int StitchCount,
    int? NeedleNumber,
    string? NeedleLabel,
    bool IsUnassignedColor);

public sealed record JumpRowViewModel(int CommandIndex, StitchPoint Point)
{
    public string DisplayLabel => $"#{CommandIndex + 1}: ({Point.XMm:0.##}, {Point.YMm:0.##}) mm";
    public override string ToString() => DisplayLabel;
}

public sealed record ThreadMatchRowViewModel(ThreadMatch Match)
{
    public string Rgb => Match.Rgb;
    public string DisplayLabel =>
        $"{Match.Brand} {Match.Number} — {Match.Name}" + (Match.DeltaE is { } de ? $" (ΔE {de:0.0})" : "");
    public override string ToString() => DisplayLabel;
}

public sealed record StitchKindOption(StitchKind Kind, string Label)
{
    public override string ToString() => Label;
}

public sealed record FabricOption(FabricPreset Preset, string Label)
{
    public override string ToString() => Label;
}

public sealed partial class RegionInspectorViewModel : ObservableObject
{
    private readonly LocalizationService loc;
    private RegionAdvice? currentRegion;
    private StitchKind originalStitch;
    private StitchSettings committedSettings = StitchSettings.Default;
    private FabricPreset? currentFabric;
    private bool currentCurved;
    private decimal? currentPlannedAngle;
    private TargetSoftware currentTarget;
    private bool loading;

    public RegionInspectorViewModel(LocalizationService loc)
    {
        this.loc = loc;
        AvailableStitches = [];
        RefreshChoiceLists();
    }

    [ObservableProperty] private bool hasRegion;
    [ObservableProperty] private int regionId;
    [ObservableProperty] private string threadColor = "#000000";
    [ObservableProperty] private string headerText = "";
    [ObservableProperty] private string regionNameLabel = "";
    [ObservableProperty] private string appliedStitchLabel = "";
    [ObservableProperty] private string shapeCountLabel = "";
    [ObservableProperty] private bool isHiddenRegion;
    [ObservableProperty] private bool hasOverrides;
    [ObservableProperty] private bool hasPendingChanges;
    [ObservableProperty] private StitchKind selectedStitch = StitchKind.Tatami;
    [ObservableProperty] private StitchKindOption? selectedStitchOption;
    [ObservableProperty] private bool canChangeStitchType;
    [ObservableProperty] private bool useCustomSpacing;
    [ObservableProperty] private decimal spacingMm = 0.35m;
    [ObservableProperty] private decimal minSpacingMm = 0.20m;
    [ObservableProperty] private decimal maxSpacingMm = 2.00m;
    [ObservableProperty] private decimal pullCompensationMm = 0.25m;
    [ObservableProperty] private int underlayIndex; // 0 = Auto, 1 = On, 2 = Off
    [ObservableProperty] private FillProgression progression = FillProgression.Automatic;
    [ObservableProperty] private int progressionIndex;
    [ObservableProperty] private bool useCustomAngle;
    [ObservableProperty] private decimal angleDegrees = 45m;
    [ObservableProperty] private bool isFillStitch = true;
    [ObservableProperty] private bool canEditAngle = true;

    public ObservableCollection<StitchKindOption> AvailableStitches { get; }
    public ObservableCollection<string> UnderlayChoices { get; } = [];
    public ObservableCollection<string> ProgressionChoices { get; } = [];

    public string SpacingLabel => IsFillStitch ? loc["RegionSpacing"] : loc["RegionRunLength"];
    public bool CanEditAngleInput => CanEditAngle && UseCustomAngle;

    public void RefreshChoiceLists()
    {
        int prevUnderlay = UnderlayIndex;
        UnderlayChoices.Clear();
        UnderlayChoices.Add(loc["RegionUnderlayAuto"]);
        UnderlayChoices.Add(loc["RegionUnderlayOn"]);
        UnderlayChoices.Add(loc["RegionUnderlayOff"]);
        UnderlayIndex = Math.Clamp(prevUnderlay, 0, UnderlayChoices.Count - 1);

        int prevProg = ProgressionIndex;
        ProgressionChoices.Clear();
        ProgressionChoices.Add(loc["FillAutomatic"]);
        ProgressionChoices.Add(loc["FillLeftToRight"]);
        ProgressionChoices.Add(loc["FillTopToBottom"]);
        ProgressionIndex = Math.Clamp(prevProg, 0, ProgressionChoices.Count - 1);
    }

    public void Load(RegionAdvice? region, EmbroideryPlan? plan, FabricPreset? fabric, TargetSoftware target, bool isHidden = false)
    {
        loading = true;
        try
        {
            currentRegion = region;
            currentFabric = fabric;
            currentTarget = target;
            IsHiddenRegion = isHidden;
            if (region is null || region.Applied is not { } applied || plan is null)
            {
                HasRegion = false;
                RegionId = 0;
                HeaderText = "";
                RegionNameLabel = "";
                AppliedStitchLabel = "";
                ShapeCountLabel = "";
                committedSettings = StitchSettings.Default;
                HasOverrides = false;
                HasPendingChanges = false;
                AvailableStitches.Clear();
                SelectedStitchOption = null;
                return;
            }

            HasRegion = true;
            RegionId = region.Region;
            ThreadColor = region.ThreadColor;
            originalStitch = region.OriginalStitch ?? applied;
            committedSettings = region.Settings;
            UpdateHeaderLabels(region, applied);

            EmbroideryShape[] shapes = plan.Shapes.Where(s => s.Region == region.Region).ToArray();
            currentCurved = shapes.Any(s => s.NeedlePath.Count > 0);
            currentPlannedAngle = shapes.Length > 0 && shapes.All(s => s.AngleDegrees == shapes[0].AngleDegrees)
                ? (decimal)shapes[0].AngleDegrees : null;

            RebuildAvailableStitches(applied);

            StitchSettings settings = region.Settings;
            ApplyRangeForStitch(applied);
            UseCustomSpacing = settings.SpacingMm.HasValue;
            SpacingMm = settings.SpacingMm ?? StitchSettings.DefaultSpacing(applied, fabric, currentCurved);
            PullCompensationMm = settings.PullCompensationMm ?? StitchSettings.DefaultPullCompensation(applied, fabric);
            UnderlayIndex = settings.Underlay switch { true => 1, false => 2, null => 0 };
            Progression = settings.Progression;
            ProgressionIndex = (int)settings.Progression;
            UseCustomAngle = settings.AngleDegrees.HasValue;
            AngleDegrees = settings.AngleDegrees ?? Math.Min(179.9m, currentPlannedAngle ?? 45m);
            UpdateFillDependentState();
        }
        finally
        {
            loading = false;
        }
        UpdateDraftState();
    }

    public void UpdateHiddenState(bool isHidden) => IsHiddenRegion = isHidden;

    public void UpdateFabric(FabricPreset? fabric)
    {
        currentFabric = fabric;
        if (!HasRegion || currentRegion is null) return;
        if (!HasPendingChanges)
        {
            loading = true;
            try
            {
                if (!UseCustomSpacing)
                    SpacingMm = StitchSettings.DefaultSpacing(SelectedStitch, fabric, currentCurved && SelectedStitch == currentRegion.Applied);
                if (!committedSettings.PullCompensationMm.HasValue)
                    PullCompensationMm = StitchSettings.DefaultPullCompensation(SelectedStitch, fabric);
            }
            finally
            {
                loading = false;
            }
        }
        UpdateDraftState();
    }

    public void RevertDraft()
    {
        if (!HasRegion || currentRegion is null || currentRegion.Applied is not { } applied) return;
        loading = true;
        try
        {
            RebuildAvailableStitches(applied);
            ApplyRangeForStitch(applied);
            UseCustomSpacing = committedSettings.SpacingMm.HasValue;
            SpacingMm = committedSettings.SpacingMm ?? StitchSettings.DefaultSpacing(applied, currentFabric, currentCurved);
            PullCompensationMm = committedSettings.PullCompensationMm ?? StitchSettings.DefaultPullCompensation(applied, currentFabric);
            UnderlayIndex = committedSettings.Underlay switch { true => 1, false => 2, null => 0 };
            Progression = committedSettings.Progression;
            ProgressionIndex = (int)committedSettings.Progression;
            UseCustomAngle = committedSettings.AngleDegrees.HasValue;
            AngleDegrees = committedSettings.AngleDegrees ?? Math.Min(179.9m, currentPlannedAngle ?? 45m);
            UpdateFillDependentState();
        }
        finally
        {
            loading = false;
        }
        UpdateDraftState();
    }

    private void UpdateHeaderLabels(RegionAdvice region, StitchKind stitch)
    {
        RegionNameLabel = loc.Format("RegionLabel", region.Region);
        AppliedStitchLabel = loc.FormatStitch(stitch, currentTarget);
        ShapeCountLabel = loc.Format("ShapeCountFormat", region.ShapeCount);
        HeaderText = $"{RegionNameLabel} · {region.ThreadColor}";
    }

    private void RebuildAvailableStitches(StitchKind selectKind)
    {
        AvailableStitches.Clear();
        StitchKind[] allowed = originalStitch == StitchKind.Run && (currentRegion?.FillGeometry.Count ?? 0) == 0
            ? [StitchKind.Run]
            : [StitchKind.Tatami, StitchKind.Satin, StitchKind.Run];
        foreach (StitchKind kind in allowed)
            AvailableStitches.Add(new StitchKindOption(kind, loc.FormatStitch(kind, currentTarget)));
        CanChangeStitchType = allowed.Length > 1;
        SelectedStitch = selectKind;
        SelectedStitchOption = AvailableStitches.FirstOrDefault(o => o.Kind == selectKind) ?? AvailableStitches.FirstOrDefault();
    }

    partial void OnSelectedStitchOptionChanged(StitchKindOption? value)
    {
        if (value is not null && SelectedStitch != value.Kind)
            SelectedStitch = value.Kind;
    }

    partial void OnSelectedStitchChanged(StitchKind value)
    {
        StitchKindOption? match = AvailableStitches.FirstOrDefault(o => o.Kind == value);
        if (match is not null && !ReferenceEquals(SelectedStitchOption, match))
            SelectedStitchOption = match;
        if (!loading)
        {
            ApplyRangeForStitch(value);
            if (!UseCustomSpacing)
                SpacingMm = StitchSettings.DefaultSpacing(value, currentFabric, currentCurved && value == currentRegion?.Applied);
            PullCompensationMm = StitchSettings.DefaultPullCompensation(value, currentFabric);
        }
        if (currentRegion is not null)
            AppliedStitchLabel = loc.FormatStitch(value, currentTarget);
        UpdateFillDependentState();
        UpdateDraftState();
    }

    partial void OnUseCustomSpacingChanged(bool value) => UpdateDraftState();
    partial void OnSpacingMmChanged(decimal value) => UpdateDraftState();
    partial void OnPullCompensationMmChanged(decimal value) => UpdateDraftState();
    partial void OnUnderlayIndexChanged(int value) => UpdateDraftState();

    partial void OnProgressionIndexChanged(int value)
    {
        FillProgression mapped = Enum.IsDefined(typeof(FillProgression), value) ? (FillProgression)value : FillProgression.Automatic;
        if (Progression != mapped)
            Progression = mapped;
    }

    partial void OnProgressionChanged(FillProgression value)
    {
        if (ProgressionIndex != (int)value)
            ProgressionIndex = (int)value;
        UpdateFillDependentState();
        UpdateDraftState();
    }

    partial void OnUseCustomAngleChanged(bool value)
    {
        OnPropertyChanged(nameof(CanEditAngleInput));
        UpdateDraftState();
    }

    partial void OnAngleDegreesChanged(decimal value) => UpdateDraftState();

    public StitchSettings BuildSettings()
    {
        bool fill = SelectedStitch != StitchKind.Run;
        decimal defaultPull = StitchSettings.DefaultPullCompensation(SelectedStitch, currentFabric);
        decimal? spacing = UseCustomSpacing ? Math.Clamp(SpacingMm, MinSpacingMm, MaxSpacingMm) : null;
        decimal? pull = fill && PullCompensationMm != defaultPull ? Math.Clamp(PullCompensationMm, 0m, 1m) : null;
        bool? underlay = fill ? UnderlayIndex switch { 1 => true, 2 => false, _ => null } : null;
        FillProgression prog = fill ? Progression : FillProgression.Automatic;
        decimal? angle = fill && prog == FillProgression.Automatic && UseCustomAngle
            ? Math.Clamp(AngleDegrees, 0m, 179.9m) : null;
        StitchKind? stitchOverride = SelectedStitch == originalStitch ? null : SelectedStitch;

        StitchSettings candidate = new(spacing, pull, underlay, angle, stitchOverride, prog);
        return candidate.IsValidFor(SelectedStitch) ? candidate : StitchSettings.Default;
    }

    public void ResetInputsToDefault()
    {
        if (currentRegion is null) return;
        loading = true;
        try
        {
            SelectedStitch = originalStitch;
            UseCustomSpacing = false;
            ApplyRangeForStitch(originalStitch);
            SpacingMm = StitchSettings.DefaultSpacing(originalStitch, currentFabric, currentCurved);
            PullCompensationMm = StitchSettings.DefaultPullCompensation(originalStitch, currentFabric);
            UnderlayIndex = 0;
            Progression = FillProgression.Automatic;
            UseCustomAngle = false;
            AngleDegrees = Math.Min(179.9m, currentPlannedAngle ?? 45m);
            UpdateFillDependentState();
        }
        finally
        {
            loading = false;
        }
        UpdateDraftState();
    }

    private void ApplyRangeForStitch(StitchKind stitch)
    {
        var (min, max) = StitchSettings.SpacingRange(stitch);
        MinSpacingMm = min;
        MaxSpacingMm = max;
        SpacingMm = Math.Clamp(SpacingMm, min, max);
    }

    private void UpdateFillDependentState()
    {
        IsFillStitch = SelectedStitch != StitchKind.Run;
        CanEditAngle = IsFillStitch && Progression == FillProgression.Automatic;
        OnPropertyChanged(nameof(CanEditAngleInput));
        OnPropertyChanged(nameof(SpacingLabel));
    }

    private void UpdateDraftState()
    {
        if (loading) return;
        if (!HasRegion || currentRegion is null)
        {
            HasOverrides = false;
            HasPendingChanges = false;
            return;
        }
        HasOverrides = committedSettings != StitchSettings.Default;
        HasPendingChanges = BuildSettings() != committedSettings;
    }

    public void RefreshLocalization()
    {
        bool prevLoading = loading;
        loading = true;
        try
        {
            RefreshChoiceLists();
            if (currentRegion is not null)
            {
                UpdateHeaderLabels(currentRegion, SelectedStitch);
                RebuildAvailableStitches(SelectedStitch);
            }
            OnPropertyChanged(nameof(SpacingLabel));
        }
        finally
        {
            loading = prevLoading;
        }
    }
}
