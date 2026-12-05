namespace MauTheu.Domain;

public enum TargetSoftware { Wilcom, PeDesign }
public enum StitchKind { Run, Satin, Tatami }

public readonly record struct DesignPoint(float X, float Y);
public sealed record EmbroideryShape(int Region, StitchKind Stitch, string ThreadColor,
    IReadOnlyList<DesignPoint> Outline, IReadOnlyList<IReadOnlyList<DesignPoint>> Holes, float AngleDegrees)
{
    public IReadOnlyList<DesignPoint> NeedlePath { get; init; } = [];
}
public sealed record RegionAdvice(int Region, StitchKind Prediction, StitchKind? Applied, string ThreadColor, int ShapeCount);

public sealed record EmbroideryPlan(float WidthMm, float HeightMm,
    IReadOnlyList<EmbroideryShape> Shapes, IReadOnlyList<RegionAdvice> Regions)
{
    public bool Simplified { get; init; }
    public int ColorCount => Shapes.Select(shape => shape.ThreadColor).Distinct(StringComparer.OrdinalIgnoreCase).Count();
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

public sealed record FabricPreset(string Id, decimal TrialTatamiSpacingMm);
