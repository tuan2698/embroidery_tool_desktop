namespace MauTheu.Domain;

public enum DocumentMode { ParametricObject, ColoredStitch, IndustrialStitch }
public enum SourceFormat { Mtheu, Image, Svg, Pes, Dst, Jef, Exp, Vp3, Hus, Xxx, U01, Pec, Emb }
public enum NativeThreadColor { None, Palette, Rgb }

public sealed record FormatCapabilities(DocumentMode Mode, bool CanRead, bool CanWrite,
    NativeThreadColor NativeColors = NativeThreadColor.None, bool SupportsCompanionColors = false,
    decimal? MaxStitchLengthMm = null, string? PreferredThreadChart = null)
{
    public bool HasNativeColors => NativeColors != NativeThreadColor.None;
    public bool CanEditRegionParams => CanRead && Mode == DocumentMode.ParametricObject;
    public bool CanEditStitchBlocks => CanRead && Mode != DocumentMode.ParametricObject;

    public static FormatCapabilities For(SourceFormat format) => format switch
    {
        SourceFormat.Mtheu or SourceFormat.Svg => new(DocumentMode.ParametricObject, true, true, NativeThreadColor.Rgb),
        SourceFormat.Image => new(DocumentMode.ParametricObject, true, false, NativeThreadColor.Rgb),
        SourceFormat.Pes => new(DocumentMode.ColoredStitch, true, true, NativeThreadColor.Rgb, PreferredThreadChart: "brother"),
        SourceFormat.Pec => new(DocumentMode.ColoredStitch, true, true, NativeThreadColor.Palette, PreferredThreadChart: "brother"),
        SourceFormat.Jef => new(DocumentMode.ColoredStitch, true, true, NativeThreadColor.Palette, PreferredThreadChart: "janome"),
        SourceFormat.Hus => new(DocumentMode.ColoredStitch, true, false, NativeThreadColor.Palette),
        SourceFormat.Vp3 or SourceFormat.Xxx => new(DocumentMode.ColoredStitch, true, true, NativeThreadColor.Rgb),
        SourceFormat.Dst => new(DocumentMode.IndustrialStitch, true, true, SupportsCompanionColors: true, MaxStitchLengthMm: 12.1m),
        SourceFormat.Exp => new(DocumentMode.IndustrialStitch, true, true, SupportsCompanionColors: true, MaxStitchLengthMm: 12.7m),
        SourceFormat.U01 => new(DocumentMode.IndustrialStitch, true, true, SupportsCompanionColors: true, MaxStitchLengthMm: 12.7m),
        SourceFormat.Emb => new(DocumentMode.ParametricObject, false, false),
        _ => throw new ArgumentOutOfRangeException(nameof(format))
    };

    public const string ArtworkPattern = "*.png;*.jpg;*.jpeg;*.webp;*.bmp;*.tif;*.tiff;*.gif;*.svg;*.pdf;*.ai;*.dxf";

    public static bool IsArtwork(string path) => ArtworkPattern.Split(';').Any(pattern =>
        string.Equals(pattern[1..], Path.GetExtension(path), StringComparison.OrdinalIgnoreCase));

    public static SourceFormat FromPath(string path)
    {
        string extension = Path.GetExtension(path);
        if (extension.Length > 1 && Enum.TryParse(extension[1..], true, out SourceFormat format)
            && Enum.IsDefined(format) && string.Equals(extension[1..], format.ToString(), StringComparison.OrdinalIgnoreCase)
            && format != SourceFormat.Image)
            return format;
        if (IsArtwork(path)) return SourceFormat.Image;
        throw new NotSupportedException($"Unsupported file extension: {extension}");
    }
}
