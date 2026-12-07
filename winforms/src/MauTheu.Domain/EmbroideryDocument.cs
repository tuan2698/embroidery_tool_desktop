namespace MauTheu.Domain;

public enum StitchCommand { Stitch, Jump, Trim, Stop, ColorChange, NeedleSet, End }
public enum ThreadColorOrigin { Unknown, NativeRgb, NativePalette, Companion, Assigned }

public readonly record struct StitchPoint(decimal XMm, decimal YMm, StitchCommand Command, int? Needle = null);
public readonly record struct StitchPosition(decimal XMm, decimal YMm);
public sealed record EmbroideryThread(string? Rgb, ThreadColorOrigin ColorOrigin = ThreadColorOrigin.Unknown,
    string? Brand = null, string? Code = null, string? Name = null, string? DisplayRgb = null, int? PaletteIndex = null);
public sealed record StitchBlock(int ThreadIndex, IReadOnlyList<StitchPoint> Stitches, StitchPosition? Entry = null);
public sealed record EmbroideryHoop(decimal WidthMm, decimal HeightMm, string? Name = null);
public sealed record StitchBounds(decimal MinXMm, decimal MinYMm, decimal MaxXMm, decimal MaxYMm)
{
    public decimal WidthMm => MaxXMm - MinXMm;
    public decimal HeightMm => MaxYMm - MinYMm;
}

public sealed record StitchStatistics(int StitchCount, int JumpCount, int TrimCount,
    int StopCount, int ColorChangeCount, int NeedleSetCount, StitchBounds? BoundsMm)
{
    public static StitchStatistics Calculate(IEnumerable<StitchPoint> stitches)
    {
        int[] counts = new int[Enum.GetValues<StitchCommand>().Length];
        StitchBounds? bounds = null;
        foreach (StitchPoint point in stitches)
        {
            counts[(int)point.Command]++;
            if (point.Command is not (StitchCommand.Stitch or StitchCommand.Jump)) continue;
            bounds = bounds is null
                ? new(point.XMm, point.YMm, point.XMm, point.YMm)
                : new(Math.Min(bounds.MinXMm, point.XMm), Math.Min(bounds.MinYMm, point.YMm),
                    Math.Max(bounds.MaxXMm, point.XMm), Math.Max(bounds.MaxYMm, point.YMm));
        }
        return new(counts[(int)StitchCommand.Stitch], counts[(int)StitchCommand.Jump], counts[(int)StitchCommand.Trim],
            counts[(int)StitchCommand.Stop], counts[(int)StitchCommand.ColorChange], counts[(int)StitchCommand.NeedleSet], bounds);
    }
}

public sealed record ProjectArtwork(string FileName, ReadOnlyMemory<byte> Bytes);
public sealed record ObjectLayer(int Region, bool Visible = true);
public sealed record ObjectProjectSettings(decimal WidthMm, TargetSoftware Target = TargetSoftware.PeDesign,
    FabricPreset? Fabric = null, StitchKind? StitchOverride = null, decimal? AngleOverride = null);

public sealed record EmbroideryDocument(DocumentMode Mode, SourceFormat SourceFormat)
{
    public string? Name { get; init; }
    public EmbroideryPlan? ObjectPlan { get; init; }
    public ObjectProjectSettings? Settings { get; init; }
    public IReadOnlyDictionary<int, StitchSettings> RegionSettings { get; init; } = new Dictionary<int, StitchSettings>();
    public ProjectArtwork? Artwork { get; init; }
    public IReadOnlyList<ObjectLayer> Layers { get; init; } = [];
    public IReadOnlyList<EmbroideryThread> Threads { get; init; } = [];
    public IReadOnlyList<StitchBlock> Blocks { get; init; } = [];
    public EmbroideryHoop? Hoop { get; init; }
    public IReadOnlyList<string> Warnings { get; init; } = [];

    public FormatCapabilities Capabilities => FormatCapabilities.For(SourceFormat) with { Mode = Mode };
    public StitchStatistics Statistics => StitchStatistics.Calculate(Blocks.SelectMany(block => block.Stitches));

    public static bool IsRgb(string? rgb) => rgb is { Length: 7 } && rgb[0] == '#' && rgb.Skip(1).All(Uri.IsHexDigit);
}
