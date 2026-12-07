namespace MauTheu.Application;

public readonly record struct ArtworkFrame(float X, float Y, float Width, float Height);
public sealed record ArtworkPreview(byte[] Png, ArtworkFrame Frame);

public interface IArtworkPreviewEngine
{
    Task<ArtworkPreview> LoadArtworkAsync(string artworkPath, CancellationToken cancellationToken);
}

public enum PreviewError
{
    ImageFormat, ImageMissing, ImageUnreadable, ImageEmpty, ImageTooSmall,
    HeightLimit, NoRegions, ModelUnavailable, RunnerUnavailable, InvalidResult, AnalysisFailed,
    SvgVectorUnavailable
}

public sealed class PreviewFailure(PreviewError code, string diagnostic,
    string? fileName = null, int? limit = null, Exception? inner = null)
    : InvalidOperationException(diagnostic, inner)
{
    public PreviewError Code { get; } = code;
    public string? FileName { get; } = fileName;
    public int? Limit { get; } = limit;
}
