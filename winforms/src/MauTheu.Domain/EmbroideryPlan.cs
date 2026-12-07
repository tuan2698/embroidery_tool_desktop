namespace MauTheu.Domain;

public enum TargetSoftware { Wilcom, PeDesign }
public enum StitchKind { Run, Satin, Tatami }
public enum FillProgression { Automatic, LeftToRight, TopToBottom }

public readonly record struct DesignPoint(float X, float Y);
public sealed record EmbroideryShape(int Region, StitchKind Stitch, string ThreadColor,
    IReadOnlyList<DesignPoint> Outline, IReadOnlyList<IReadOnlyList<DesignPoint>> Holes, float AngleDegrees)
{
    public IReadOnlyList<DesignPoint> NeedlePath { get; init; } = [];
}
public sealed record StitchSettings(decimal? SpacingMm = null, decimal? PullCompensationMm = null,
    bool? Underlay = null, decimal? AngleDegrees = null, StitchKind? StitchOverride = null,
    FillProgression Progression = FillProgression.Automatic)
{
    public static StitchSettings Default { get; } = new();

    public static decimal DefaultSpacing(StitchKind stitch, FabricPreset? fabric, bool followsCurve) => stitch switch
    {
        StitchKind.Run => 1.90m,
        StitchKind.Tatami => fabric?.TrialTatamiSpacingMm ?? 0.35m,
        _ => fabric?.SatinSpacingMm ?? (followsCurve ? 0.38m : 0.36m)
    };

    public static decimal DefaultPullCompensation(StitchKind stitch, FabricPreset? fabric) =>
        stitch == StitchKind.Run ? 0m : (fabric?.DefaultPullCompensationMm ?? 0.25m);

    public static (decimal Min, decimal Max) SpacingRange(StitchKind stitch) =>
        stitch == StitchKind.Run ? (0.40m, 6m) : (0.20m, 2m);

    public bool IsValidFor(StitchKind stitch)
    {
        var (minimum, maximum) = SpacingRange(stitch);
        return Enum.IsDefined(stitch) && (SpacingMm is not { } spacing || spacing >= minimum && spacing <= maximum)
            && PullCompensationMm is null or (>= 0 and <= 1) && AngleDegrees is null or (>= 0 and < 180)
            && Enum.IsDefined(Progression) && (StitchOverride is null || StitchOverride == stitch)
            && (Progression == FillProgression.Automatic || AngleDegrees is null)
            && (stitch != StitchKind.Run || (PullCompensationMm is null or 0 && Underlay is null && AngleDegrees is null
                && Progression == FillProgression.Automatic));
    }
}

public sealed record RegionAdvice(int Region, StitchKind Prediction, StitchKind? Applied, string ThreadColor, int ShapeCount)
{
    public StitchSettings Settings { get; init; } = StitchSettings.Default;
    public IReadOnlyList<EmbroideryShape> FillGeometry { get; init; } = [];
    public StitchKind? OriginalStitch { get; init; }
}

public sealed record EmbroideryPlan(float WidthMm, float HeightMm,
    IReadOnlyList<EmbroideryShape> Shapes, IReadOnlyList<RegionAdvice> Regions)
{
    public bool Simplified { get; init; }
    public int ColorCount => Shapes.Select(shape => shape.ThreadColor).Distinct(StringComparer.OrdinalIgnoreCase).Count();

    public EmbroideryPlan ApplyRegionSettings(IReadOnlyDictionary<int, StitchSettings> settings)
    {
        if (settings.Count == 0) return this;
        var original = Shapes.ToLookup(shape => shape.Region);
        var replacements = new Dictionary<int, EmbroideryShape[]>();
        RegionAdvice[] regions = Regions.Select(region =>
        {
            if (!settings.TryGetValue(region.Region, out StitchSettings? edit) || region.Applied is not { } kind)
                return region;
            StitchKind stitch = edit.StitchOverride ?? kind;
            if (!edit.IsValidFor(stitch) || (kind == StitchKind.Run && stitch != kind && region.FillGeometry.Count == 0))
                return region;
            if (stitch == kind) return region with { Settings = edit };
            EmbroideryShape[] shapes;
            if (stitch == StitchKind.Run)
            {
                shapes = original[region.Region].SelectMany(shape => shape.Holes.Prepend(shape.Outline))
                    .Select(loop => new EmbroideryShape(region.Region, stitch, region.ThreadColor,
                        loop.Append(loop[0]).ToArray(), [], 0)).ToArray();
            }
            else
            {
                IEnumerable<EmbroideryShape> fills = kind == StitchKind.Run ? region.FillGeometry : original[region.Region];
                shapes = fills.Select(shape => shape with
                {
                    Stitch = stitch, NeedlePath = [],
                    AngleDegrees = shape.Stitch == stitch ? shape.AngleDegrees : (shape.AngleDegrees + 90) % 180
                }).ToArray();
            }
            replacements.Add(region.Region, shapes);
            return region with { Applied = stitch, OriginalStitch = kind, ShapeCount = shapes.Length, Settings = edit };
        }).ToArray();

        List<EmbroideryShape> effective = [];
        var emitted = new HashSet<int>();
        foreach (EmbroideryShape shape in Shapes)
        {
            if (!replacements.TryGetValue(shape.Region, out EmbroideryShape[]? replacement))
                effective.Add(shape);
            else if (emitted.Add(shape.Region))
                effective.AddRange(replacement);
        }
        return this with { Regions = regions, Shapes = effective };
    }
}

public sealed class PreviewRequest
{
    public PreviewRequest(string artworkPath, TargetSoftware software, decimal widthMm,
                          StitchKind? stitchOverride, decimal? angleOverride, FabricPreset? fabric = null)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(artworkPath);
        if (!Enum.IsDefined(software))
            throw new ArgumentOutOfRangeException(nameof(software));
        string extension = Path.GetExtension(artworkPath);
        if (!extension.Equals(".png", StringComparison.OrdinalIgnoreCase)
            && !extension.Equals(".svg", StringComparison.OrdinalIgnoreCase))
            throw new ArgumentException("Hãy chọn ảnh PNG hoặc SVG.", nameof(artworkPath));
        if (widthMm is <= 0 or > 400)
            throw new ArgumentOutOfRangeException(nameof(widthMm), "Chiều rộng phải lớn hơn 0 và tối đa 400 mm.");
        if (stitchOverride is { } stitch && !Enum.IsDefined(stitch))
            throw new ArgumentOutOfRangeException(nameof(stitchOverride));
        if (angleOverride is < 0 or >= 180)
            throw new ArgumentOutOfRangeException(nameof(angleOverride), "Hướng phủ phải từ 0 đến dưới 180°.");
        if (stitchOverride is StitchKind.Run && angleOverride is not null)
            throw new ArgumentException("Mũi chạy theo đường nét. Bỏ hướng phủ cố định.", nameof(angleOverride));

        ArtworkPath = Path.GetFullPath(artworkPath);
        Software = software;
        WidthMm = widthMm;
        StitchOverride = stitchOverride;
        AngleOverride = angleOverride;
        Fabric = fabric;
    }

    public string ArtworkPath { get; }
    public TargetSoftware Software { get; }
    public decimal WidthMm { get; }
    public StitchKind? StitchOverride { get; }
    public decimal? AngleOverride { get; }
    public FabricPreset? Fabric { get; }
}

public sealed record FabricPreset(
    string Id,
    decimal TrialTatamiSpacingMm,
    decimal SatinSpacingMm = 0.36m,
    decimal DefaultPullCompensationMm = 0.25m,
    decimal SeamOverlapMm = 0.45m,
    decimal UnderlayRowSpacingMm = 2.00m,
    int UnderlayAngleOffsetDegrees = 90,
    string SatinUnderlay = "auto");
