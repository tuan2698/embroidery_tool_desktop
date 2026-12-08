using MauTheu.Domain;

namespace MauTheu.Application;

public enum StitchPhaseTag
{
    Unknown,
    Underlay,
    Cover
}

public readonly record struct EmittedStitchPhaseEntry(
    int BlockIndex,
    int XUnits,
    int YUnits,
    StitchPhaseTag Phase);

public sealed record StitchPhaseTrace(
    int Version,
    int UnitsPerMm,
    IReadOnlyList<EmittedStitchPhaseEntry> Entries);

public sealed record StitchPhaseAlignmentSummary(
    bool Verified,
    int TotalCommands,
    int TotalStitches,
    int UnderlayStitches,
    int CoverStitches,
    int UnknownStitches,
    string? FallbackReason = null);

public sealed record PesExportWithTraceResult(
    DrawUpdate Update,
    StitchPhaseTrace? PhaseTrace);

public interface IPesExportWithTraceEngine : IPesExportEngine
{
    Task<PesExportWithTraceResult> ExportWithPhaseTraceAsync(
        ReviewedDrawing review,
        string outputFile,
        CancellationToken cancellationToken,
        bool allowPartialExport = false);
}

public static class StitchPhaseAligner
{
    public const int SupportedTraceVersion = 1;
    public const int ExpectedUnitsPerMm = 10;

    public static (IReadOnlyList<StitchPhaseTag>? CommandPhases, StitchPhaseAlignmentSummary Summary) Align(
        EmbroideryDocument document,
        StitchPhaseTrace? trace)
    {
        ArgumentNullException.ThrowIfNull(document);

        int totalCommands = 0;
        int totalStitches = 0;
        foreach (StitchBlock block in document.Blocks)
        {
            totalCommands += block.Stitches.Count;
            foreach (StitchPoint point in block.Stitches)
            {
                if (point.Command == StitchCommand.Stitch)
                    totalStitches++;
            }
        }

        if (trace is null)
            return Unverified(totalCommands, totalStitches, "No phase trace was provided.");
        if (trace.Version != SupportedTraceVersion || trace.UnitsPerMm != ExpectedUnitsPerMm || trace.Entries is null)
            return Unverified(totalCommands, totalStitches, "Unsupported phase trace version or coordinate scale.");

        StitchPhaseTag[] aligned = new StitchPhaseTag[totalCommands];
        int commandIndex = 0;
        int stitchIndex = 0;
        int traceCursor = 0;
        int underlayCount = 0;
        int coverCount = 0;
        int unknownCount = 0;

        for (int blockIndex = 0; blockIndex < document.Blocks.Count; blockIndex++)
        {
            StitchBlock block = document.Blocks[blockIndex];
            for (int i = 0; i < block.Stitches.Count; i++, commandIndex++)
            {
                StitchPoint point = block.Stitches[i];
                if (point.Command != StitchCommand.Stitch)
                {
                    aligned[commandIndex] = StitchPhaseTag.Unknown;
                    continue;
                }

                if (traceCursor >= trace.Entries.Count)
                    return Unverified(totalCommands, totalStitches,
                        $"Readback stitch count exceeded emitted trace at block {blockIndex}, stitch {stitchIndex}.");

                if (!TryToGridUnits(point.XMm, trace.UnitsPerMm, out int xUnits)
                    || !TryToGridUnits(point.YMm, trace.UnitsPerMm, out int yUnits))
                    return Unverified(totalCommands, totalStitches,
                        $"Readback stitch coordinate is off the PES grid at block {blockIndex}, stitch {stitchIndex}.");

                EmittedStitchPhaseEntry entry = trace.Entries[traceCursor];
                if (!Enum.IsDefined(entry.Phase)
                    || entry.BlockIndex != blockIndex
                    || entry.XUnits != xUnits
                    || entry.YUnits != yUnits)
                    return Unverified(totalCommands, totalStitches,
                        $"Authoritative stitch mismatch at block {blockIndex}, stitch {stitchIndex}: " +
                        $"readback=({blockIndex},{xUnits},{yUnits}) vs emitted=({entry.BlockIndex},{entry.XUnits},{entry.YUnits}).");

                aligned[commandIndex] = entry.Phase;
                switch (entry.Phase)
                {
                    case StitchPhaseTag.Underlay:
                        underlayCount++;
                        break;
                    case StitchPhaseTag.Cover:
                        coverCount++;
                        break;
                    default:
                        unknownCount++;
                        break;
                }
                traceCursor++;
                stitchIndex++;
            }
        }

        if (traceCursor != trace.Entries.Count)
            return Unverified(totalCommands, totalStitches,
                $"Emitted trace contained {trace.Entries.Count - traceCursor} unconsumed stitch entries.");

        return (
            Array.AsReadOnly(aligned),
            new StitchPhaseAlignmentSummary(
                Verified: true,
                TotalCommands: totalCommands,
                TotalStitches: totalStitches,
                UnderlayStitches: underlayCount,
                CoverStitches: coverCount,
                UnknownStitches: unknownCount));
    }

    private static bool TryToGridUnits(decimal millimeters, int unitsPerMm, out int units)
    {
        decimal scaled = millimeters * unitsPerMm;
        if (scaled is < int.MinValue or > int.MaxValue)
        {
            units = 0;
            return false;
        }
        decimal rounded = decimal.Round(scaled, 0, MidpointRounding.AwayFromZero);
        if (Math.Abs(scaled - rounded) > 0.001m)
        {
            units = 0;
            return false;
        }
        units = (int)rounded;
        return true;
    }

    private static (IReadOnlyList<StitchPhaseTag>?, StitchPhaseAlignmentSummary) Unverified(
        int totalCommands,
        int totalStitches,
        string reason) =>
        (null, new StitchPhaseAlignmentSummary(
            Verified: false,
            TotalCommands: totalCommands,
            TotalStitches: totalStitches,
            UnderlayStitches: 0,
            CoverStitches: 0,
            UnknownStitches: totalStitches,
            FallbackReason: reason));
}
