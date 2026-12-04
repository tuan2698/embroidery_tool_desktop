using MauTheu.Domain;

namespace MauTheu.Application;

public interface IPreviewEngine
{
    Task<EmbroideryPlan> AnalyzeAsync(PreviewRequest request, CancellationToken cancellationToken);
}

public sealed class PreviewService(IPreviewEngine engine)
{
    public Task<EmbroideryPlan> AnalyzeAsync(string artworkPath, TargetSoftware software, decimal widthMm,
        StitchKind? stitchOverride, decimal? angleOverride, CancellationToken cancellationToken)
    {
        cancellationToken.ThrowIfCancellationRequested();
        PreviewRequest request = new(artworkPath, software, widthMm, stitchOverride, angleOverride);
        return AnalyzeAsync(request, cancellationToken);
    }

    public Task<EmbroideryPlan> AnalyzeAsync(PreviewRequest request, CancellationToken cancellationToken)
    {
        cancellationToken.ThrowIfCancellationRequested();
        return engine.AnalyzeAsync(request, cancellationToken);
    }
}
