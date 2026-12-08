using MauTheu.Domain;

namespace MauTheu.Desktop.Playback;

/// <summary>Resolves a swatch for presentation without assigning a document thread color.</summary>
public static class StitchDisplayColor
{
    private static readonly string[] StopPalette =
        ["#2563EB", "#DC2626", "#16A34A", "#D97706", "#7C3AED", "#0891B2", "#DB2777", "#4F46E5"];

    /// <param name="thread">The original thread from the document.</param>
    /// <param name="blockIndex">The zero-based index of the block in sewing order.</param>
    public static string Resolve(EmbroideryThread thread, int blockIndex)
    {
        ArgumentOutOfRangeException.ThrowIfNegative(blockIndex);
        return thread.Rgb ?? thread.DisplayRgb ?? StopPalette[blockIndex % StopPalette.Length];
    }
}
