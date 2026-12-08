using CommunityToolkit.Mvvm.ComponentModel;
using MauTheu.Application;
using MauTheu.Desktop.Localization;
using MauTheu.Domain;

namespace MauTheu.Desktop.ViewModels;

public sealed record HoopOption(string Label, EmbroideryHoop? Hoop)
{
    public override string ToString() => Label;
}

public sealed record ExportFormatOption(SourceFormat Format, FormatCapabilities Capabilities)
{
    public string Code => Format.ToString().ToUpperInvariant();
    public string Extension => "." + Format.ToString().ToLowerInvariant();
    public string Label => $"{Code} ({Extension})";
    public override string ToString() => Label;
}

/// <summary>
/// Typed adapter over Domain.FormatCapabilities for both the currently open source document
/// and the selected target export format. Eliminates scattered extension checks in Views/ViewModels.
/// </summary>
public sealed partial class FormatCapabilitiesAdapter : ObservableObject
{
    public static IReadOnlyList<ExportFormatOption> WritableMachineFormats { get; } =
        Enum.GetValues<SourceFormat>()
            .Select(format => new ExportFormatOption(format, FormatCapabilities.For(format)))
            .Where(option => option.Capabilities.CanWrite && option.Capabilities.CanEditStitchBlocks)
            .ToArray();

    public static IReadOnlyList<SourceFormat> ReadableMachineFormats { get; } =
        Enum.GetValues<SourceFormat>()
            .Where(format =>
            {
                FormatCapabilities caps = FormatCapabilities.For(format);
                return caps.CanRead && caps.CanEditStitchBlocks;
            })
            .ToArray();

    public static IReadOnlyList<string> ThreadChartBrands { get; } =
        ["madeira", "isacord", "brother", "janome"];

    private readonly LocalizationService loc;

    public FormatCapabilitiesAdapter(LocalizationService loc)
    {
        this.loc = loc;
        loc.CultureChanged += (_, _) => RaiseLocalizedChanged();
        SourceFormat = SourceFormat.Mtheu;
        SourceCapabilities = FormatCapabilities.For(SourceFormat.Mtheu);
        TargetFormat = SourceFormat.Pes;
        TargetCapabilities = FormatCapabilities.For(SourceFormat.Pes);
    }

    public SourceFormat SourceFormat { get; private set; }
    public FormatCapabilities SourceCapabilities { get; private set; }
    public SourceFormat TargetFormat { get; private set; }
    public FormatCapabilities TargetCapabilities { get; private set; }
    public bool HasUnassignedColors { get; private set; }
    public int SelectedPesVersion { get; private set; } = 6;

    public DocumentMode Mode => SourceCapabilities.Mode;
    public bool IsObjectMode => Mode == DocumentMode.ParametricObject;
    public bool IsColoredStitchMode => Mode == DocumentMode.ColoredStitch;
    public bool IsIndustrialStitchMode => Mode == DocumentMode.IndustrialStitch;

    public bool CanEditRegionParams => SourceCapabilities.CanEditRegionParams;
    public bool CanEditStitchBlocks => SourceCapabilities.CanEditStitchBlocks;
    public bool HasNativeColors => SourceCapabilities.HasNativeColors;
    public bool IsReadOnlySourceFormat => SourceCapabilities.CanRead && !SourceCapabilities.CanWrite && SourceFormat != SourceFormat.Image;
    public bool ShowsCompanionMissingNotice => !SourceCapabilities.HasNativeColors && SourceCapabilities.SupportsCompanionColors && HasUnassignedColors;
    public string PreferredThreadChart => SourceCapabilities.PreferredThreadChart ?? "madeira";

    public string ModeBadgeText => Mode switch
    {
        DocumentMode.ParametricObject => loc["BadgeObject"],
        DocumentMode.ColoredStitch => loc["BadgeColoredStitch"],
        DocumentMode.IndustrialStitch => loc["BadgeIndustrialStitch"],
        _ => loc["BadgeObject"]
    };

    public string ModeBannerText => Mode switch
    {
        DocumentMode.ParametricObject => loc["BannerObject"],
        DocumentMode.ColoredStitch => loc.Format("BannerColoredStitch", SourceFormat.ToString().ToUpperInvariant()),
        DocumentMode.IndustrialStitch => loc.Format("BannerIndustrialStitch", SourceFormat.ToString().ToUpperInvariant()),
        _ => loc["BannerObject"]
    };

    public string ReadOnlySourceNotice => IsReadOnlySourceFormat
        ? loc.Format("ReadOnlyFormatNotice", "." + SourceFormat.ToString().ToUpperInvariant())
        : string.Empty;

    public string CompanionMissingNotice => ShowsCompanionMissingNotice
        ? loc["CompanionMissingNotice"]
        : string.Empty;

    // Target export capability projections
    public bool TargetSupportsCompanionColors => TargetCapabilities.SupportsCompanionColors;
    public bool TargetSupportsPesVersion => TargetFormat == SourceFormat.Pes;
    public bool TargetShowsPaletteWarning =>
        TargetCapabilities.NativeColors == NativeThreadColor.Palette
        || (TargetFormat == SourceFormat.Pes && SelectedPesVersion == 1);
    public bool TargetHasMaxStitchLimit => TargetCapabilities.MaxStitchLengthMm is not null;
    public decimal? TargetMaxStitchLengthMm => TargetCapabilities.MaxStitchLengthMm;
    public string TargetMaxStitchNotice => TargetCapabilities.MaxStitchLengthMm is { } maxMm
        ? loc.Format("MaxStitchLengthNotice", maxMm)
        : string.Empty;
    public string TargetPaletteWarningText => TargetFormat == SourceFormat.Pes && SelectedPesVersion == 1
        ? loc["PesV1Warning"]
        : TargetCapabilities.NativeColors == NativeThreadColor.Palette
            ? loc["PaletteQuantizationWarning"]
            : string.Empty;

    public void UpdateSource(SourceFormat format, DocumentMode mode, bool hasUnassignedColors = false)
    {
        SourceFormat = format;
        SourceCapabilities = FormatCapabilities.For(format) with { Mode = mode };
        HasUnassignedColors = hasUnassignedColors;
        RaiseAllChanged();
    }

    public void UpdateTarget(SourceFormat format, int pesVersion)
    {
        FormatCapabilities caps = FormatCapabilities.For(format);
        if (!caps.CanWrite)
            throw new ArgumentException($"Format {format} is not writable.", nameof(format));
        TargetFormat = format;
        TargetCapabilities = caps;
        SelectedPesVersion = pesVersion;
        RaiseTargetChanged();
    }

    public static bool IsStitchScaleRisky(decimal scalePercent) => Math.Abs(scalePercent - 100m) > 20m;

    public static int CountMaxStitchViolations(EmbroideryDocument? document, decimal? maxStitchLengthMm)
    {
        if (document is null || maxStitchLengthMm is not { } limit || limit <= 0)
            return 0;
        int violations = 0;
        double maxSq = (double)(limit * limit);
        StitchPoint? previous = null;
        foreach (StitchBlock block in document.Blocks)
        {
            foreach (StitchPoint point in block.Stitches)
            {
                if (point.Command == StitchCommand.Stitch && previous is { Command: StitchCommand.Stitch or StitchCommand.Jump } prev)
                {
                    double dx = (double)(point.XMm - prev.XMm);
                    double dy = (double)(point.YMm - prev.YMm);
                    if (dx * dx + dy * dy > maxSq + 1e-6)
                        violations++;
                }
                if (point.Command is StitchCommand.Stitch or StitchCommand.Jump)
                    previous = point;
            }
        }
        return violations;
    }

    public static IReadOnlyList<HoopOption> BuildHoopPresets(LocalizationService loc) =>
    [
        new(loc["HoopNone"], null),
        new("100 × 100 mm", new EmbroideryHoop(100m, 100m, "100x100")),
        new("130 × 180 mm", new EmbroideryHoop(130m, 180m, "130x180")),
        new("160 × 260 mm", new EmbroideryHoop(160m, 260m, "160x260")),
        new("200 × 300 mm", new EmbroideryHoop(200m, 300m, "200x300"))
    ];

    private void RaiseAllChanged()
    {
        OnPropertyChanged(nameof(SourceFormat));
        OnPropertyChanged(nameof(SourceCapabilities));
        OnPropertyChanged(nameof(Mode));
        OnPropertyChanged(nameof(IsObjectMode));
        OnPropertyChanged(nameof(IsColoredStitchMode));
        OnPropertyChanged(nameof(IsIndustrialStitchMode));
        OnPropertyChanged(nameof(CanEditRegionParams));
        OnPropertyChanged(nameof(CanEditStitchBlocks));
        OnPropertyChanged(nameof(HasNativeColors));
        OnPropertyChanged(nameof(IsReadOnlySourceFormat));
        OnPropertyChanged(nameof(ShowsCompanionMissingNotice));
        OnPropertyChanged(nameof(PreferredThreadChart));
        RaiseLocalizedChanged();
    }

    private void RaiseTargetChanged()
    {
        OnPropertyChanged(nameof(TargetFormat));
        OnPropertyChanged(nameof(TargetCapabilities));
        OnPropertyChanged(nameof(SelectedPesVersion));
        OnPropertyChanged(nameof(TargetSupportsCompanionColors));
        OnPropertyChanged(nameof(TargetSupportsPesVersion));
        OnPropertyChanged(nameof(TargetShowsPaletteWarning));
        OnPropertyChanged(nameof(TargetHasMaxStitchLimit));
        OnPropertyChanged(nameof(TargetMaxStitchLengthMm));
        OnPropertyChanged(nameof(TargetMaxStitchNotice));
        OnPropertyChanged(nameof(TargetPaletteWarningText));
    }

    private void RaiseLocalizedChanged()
    {
        OnPropertyChanged(nameof(ModeBadgeText));
        OnPropertyChanged(nameof(ModeBannerText));
        OnPropertyChanged(nameof(ReadOnlySourceNotice));
        OnPropertyChanged(nameof(CompanionMissingNotice));
        OnPropertyChanged(nameof(TargetMaxStitchNotice));
        OnPropertyChanged(nameof(TargetPaletteWarningText));
    }
}
