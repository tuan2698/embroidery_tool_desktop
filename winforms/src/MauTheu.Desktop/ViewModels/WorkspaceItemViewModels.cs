using System.Collections.ObjectModel;
using CommunityToolkit.Mvvm.ComponentModel;
using MauTheu.Application;
using MauTheu.Desktop.Localization;
using MauTheu.Domain;

namespace MauTheu.Desktop.ViewModels;

public enum ShellCanvasViewMode { Source, Vector, TrueView, Split }

public sealed partial class CanvasStateViewModel : ObservableObject
{
    [ObservableProperty] private ShellCanvasViewMode viewMode = ShellCanvasViewMode.Vector;
    [ObservableProperty] private double zoom = 1.0;
    [ObservableProperty] private double panX;
    [ObservableProperty] private double panY;
    [ObservableProperty] private double splitPosition = 0.5;
    [ObservableProperty] private bool showDirections = true;
    [ObservableProperty] private bool showGrid;
    [ObservableProperty] private bool showTravel;
    [ObservableProperty] private bool isHideRegionToolActive;
    [ObservableProperty] private int playbackCommandCount = -1;
    [ObservableProperty] private int totalPlaybackCommands;
    [ObservableProperty] private int totalPlaybackStitches;
    [ObservableProperty] private int currentPlaybackStitch;
    [ObservableProperty] private bool isPlaying;
    [ObservableProperty] private double stitchesPerMinute = 750.0;
    [ObservableProperty] private int sceneVersion;

    public bool IsSourceMode => ViewMode == ShellCanvasViewMode.Source;
    public bool IsVectorMode => ViewMode == ShellCanvasViewMode.Vector;
    public bool IsTrueViewMode => ViewMode == ShellCanvasViewMode.TrueView;
    public bool IsSplitMode => ViewMode == ShellCanvasViewMode.Split;
    public string ZoomLabel => $"{Math.Round(Zoom * 100):0}%";
    public bool HasPlaybackTimeline => TotalPlaybackCommands > 0;

    partial void OnViewModeChanged(ShellCanvasViewMode value)
    {
        OnPropertyChanged(nameof(IsSourceMode));
        OnPropertyChanged(nameof(IsVectorMode));
        OnPropertyChanged(nameof(IsTrueViewMode));
        OnPropertyChanged(nameof(IsSplitMode));
    }

    partial void OnZoomChanged(double value)
    {
        double clamped = Math.Clamp(value, 0.1, 20.0);
        if (Math.Abs(clamped - value) > 1e-9)
        {
            Zoom = clamped;
            return;
        }
        OnPropertyChanged(nameof(ZoomLabel));
    }

    partial void OnSplitPositionChanged(double value)
    {
        double clamped = Math.Clamp(value, 0.0, 1.0);
        if (Math.Abs(clamped - value) > 1e-9)
            SplitPosition = clamped;
    }

    partial void OnTotalPlaybackCommandsChanged(int value)
    {
        OnPropertyChanged(nameof(HasPlaybackTimeline));
    }

    public void BumpScene() => SceneVersion++;

    public void ZoomBy(double factor) => Zoom = Math.Clamp(Zoom * factor, 0.1, 20.0);

    public void ResetViewport()
    {
        Zoom = 1.0;
        PanX = 0.0;
        PanY = 0.0;
    }

    public void ConfigureTimeline(int totalCommands, int totalStitches)
    {
        TotalPlaybackCommands = Math.Max(0, totalCommands);
        TotalPlaybackStitches = Math.Max(0, totalStitches);
        PlaybackCommandCount = totalCommands > 0 ? totalCommands : -1;
        CurrentPlaybackStitch = totalStitches;
        IsPlaying = false;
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
    private FabricPreset? currentFabric;
    private bool currentCurved;
    private decimal? currentPlannedAngle;
    private TargetSoftware currentTarget;

    public RegionInspectorViewModel(LocalizationService loc)
    {
        this.loc = loc;
        AvailableStitches = [];
    }

    [ObservableProperty] private bool hasRegion;
    [ObservableProperty] private int regionId;
    [ObservableProperty] private string threadColor = "#000000";
    [ObservableProperty] private string headerText = "";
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

    public string SpacingLabel => IsFillStitch ? loc["RegionSpacing"] : loc["RegionRunLength"];

    public void Load(RegionAdvice? region, EmbroideryPlan? plan, FabricPreset? fabric, TargetSoftware target)
    {
        currentRegion = region;
        currentFabric = fabric;
        currentTarget = target;
        if (region is null || region.Applied is not { } applied || plan is null)
        {
            HasRegion = false;
            HeaderText = "";
            AvailableStitches.Clear();
            SelectedStitchOption = null;
            return;
        }

        HasRegion = true;
        RegionId = region.Region;
        ThreadColor = region.ThreadColor;
        originalStitch = region.OriginalStitch ?? applied;
        HeaderText = $"{loc.Format("RegionLabel", region.Region)} · {region.ThreadColor}";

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
        ApplyRangeForStitch(value);
        if (!UseCustomSpacing)
            SpacingMm = StitchSettings.DefaultSpacing(value, currentFabric, currentCurved && value == currentRegion?.Applied);
        PullCompensationMm = StitchSettings.DefaultPullCompensation(value, currentFabric);
        UpdateFillDependentState();
    }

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
    }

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
        OnPropertyChanged(nameof(SpacingLabel));
    }

    public void RefreshLocalization()
    {
        if (currentRegion is not null)
        {
            HeaderText = $"{loc.Format("RegionLabel", currentRegion.Region)} · {currentRegion.ThreadColor}";
            RebuildAvailableStitches(SelectedStitch);
        }
        OnPropertyChanged(nameof(SpacingLabel));
    }
}
