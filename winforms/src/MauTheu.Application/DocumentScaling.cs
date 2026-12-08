using MauTheu.Domain;

namespace MauTheu.Application;

/// <summary>
/// Scales stitch coordinates of a validated stitch document around its geometric center,
/// preserving command order, kinds, needle metadata, threads, hoop, and millimeter units.
/// </summary>
public static class DocumentScaling
{
    public const decimal MinScalePercent = 50m;
    public const decimal MaxScalePercent = 200m;

    public static EmbroideryDocument ScaleStitches(EmbroideryDocument baseDocument, decimal scalePercent)
    {
        ArgumentNullException.ThrowIfNull(baseDocument);
        DocumentEdits.Validate(baseDocument);
        if (!baseDocument.Capabilities.CanEditStitchBlocks)
            throw new InvalidOperationException("Stitch scaling requires a stitch document.");
        if (scalePercent < MinScalePercent || scalePercent > MaxScalePercent)
            throw new ArgumentOutOfRangeException(nameof(scalePercent),
                $"Scale percentage must be between {MinScalePercent} and {MaxScalePercent}.");
        if (scalePercent == 100m)
            return baseDocument;

        StitchBounds? bounds = baseDocument.Statistics.BoundsMm;
        if (bounds is null)
            return baseDocument;

        decimal centerX = (bounds.MinXMm + bounds.MaxXMm) / 2m;
        decimal centerY = (bounds.MinYMm + bounds.MaxYMm) / 2m;
        decimal factor = scalePercent / 100m;

        StitchBlock[] scaledBlocks = new StitchBlock[baseDocument.Blocks.Count];
        for (int b = 0; b < baseDocument.Blocks.Count; b++)
        {
            StitchBlock block = baseDocument.Blocks[b];
            StitchPoint[] scaledPoints = new StitchPoint[block.Stitches.Count];
            for (int i = 0; i < block.Stitches.Count; i++)
            {
                StitchPoint p = block.Stitches[i];
                decimal x = ScaleCoord(p.XMm, centerX, factor);
                decimal y = ScaleCoord(p.YMm, centerY, factor);
                scaledPoints[i] = p with { XMm = x, YMm = y };
            }

            StitchPosition? scaledEntry = block.Entry is { } entry
                ? new StitchPosition(ScaleCoord(entry.XMm, centerX, factor), ScaleCoord(entry.YMm, centerY, factor))
                : null;
            scaledBlocks[b] = block with { Stitches = scaledPoints, Entry = scaledEntry };
        }

        EmbroideryDocument scaled = baseDocument with { Blocks = scaledBlocks };
        DocumentEdits.Validate(scaled);
        return scaled;
    }

    private static decimal ScaleCoord(decimal value, decimal center, decimal factor) =>
        Math.Round(center + (value - center) * factor, 3, MidpointRounding.AwayFromZero);
}
