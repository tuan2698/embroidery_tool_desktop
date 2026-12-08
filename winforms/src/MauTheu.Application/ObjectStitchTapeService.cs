using MauTheu.Domain;

namespace MauTheu.Application;

public sealed record ObjectStitchTapeResult(
    EmbroideryDocument? Document,
    DrawUpdate ExportUpdate,
    bool PartialExportConfirmed = false)
{
    public bool Succeeded => Document is not null && ExportUpdate.Stage == DrawStage.Completed;

    /// <summary>
    /// Verified per-command phase tags aligned 1:1 with Document.Blocks.SelectMany(b => b.Stitches)
    /// in playback order. Non-STITCH commands and ambiguous/untraced stitches are StitchPhaseTag.Unknown.
    /// Null when Document is null or authoritative coordinate/block alignment was unavailable/unverified.
    /// </summary>
    public IReadOnlyList<StitchPhaseTag>? CommandPhases { get; init; }

    /// <summary>
    /// Authoritative verification summary for CommandPhases alignment against the read-back EmbroideryDocument.
    /// </summary>
    public StitchPhaseAlignmentSummary? PhaseAlignment { get; init; }
}

public interface IObjectStitchTapeService
{
    Task<ObjectStitchTapeResult> GenerateAsync(
        ReviewedDrawing review,
        Func<PesPartialExportPrompt, CancellationToken, Task<bool>>? confirmPartialExportAsync,
        CancellationToken cancellationToken,
        string? documentName = null);
}

public sealed class ObjectStitchTapeService(IPesExportEngine pesExportEngine, IEmbroideryFileCodec codec)
    : IObjectStitchTapeService
{
    private readonly IPesExportEngine pesExportEngine = pesExportEngine ?? throw new ArgumentNullException(nameof(pesExportEngine));
    private readonly IEmbroideryFileCodec codec = codec ?? throw new ArgumentNullException(nameof(codec));

    public async Task<ObjectStitchTapeResult> GenerateAsync(
        ReviewedDrawing review,
        Func<PesPartialExportPrompt, CancellationToken, Task<bool>>? confirmPartialExportAsync,
        CancellationToken cancellationToken,
        string? documentName = null)
    {
        ArgumentNullException.ThrowIfNull(review);
        cancellationToken.ThrowIfCancellationRequested();

        DrawIssue issue = DrawingService.CheckPlan(review, review.Request, forTransfer: true);
        if (issue != DrawIssue.None)
            return new ObjectStitchTapeResult(null, new DrawUpdate(DrawStage.Failed, Issue: issue));

        string staging = Directory.CreateTempSubdirectory("mautheu-tape-").FullName;
        string stagedPes = Path.Combine(staging, "pattern.pes");
        try
        {
            TracingPesExportAdapter? tracingAdapter = pesExportEngine is IPesExportWithTraceEngine traced
                ? new TracingPesExportAdapter(traced)
                : null;
            IPesExportEngine effectiveEngine = tracingAdapter ?? pesExportEngine;

            PesExportOutcome outcome = await PesExportWorkflow.ExportReviewedAsync(
                effectiveEngine,
                review,
                stagedPes,
                confirmPartialExportAsync,
                cancellationToken).ConfigureAwait(false);
            cancellationToken.ThrowIfCancellationRequested();

            if (outcome.Update.Stage != DrawStage.Completed || !File.Exists(stagedPes))
            {
                DrawIssue failedIssue = outcome.Update.Issue == DrawIssue.None
                    ? DrawIssue.AutomationFailed
                    : outcome.Update.Issue;
                return new ObjectStitchTapeResult(
                    null,
                    outcome.Update with { Stage = DrawStage.Failed, Issue = failedIssue },
                    outcome.PartialExportConfirmed);
            }

            EmbroideryDocument generated = await codec.ImportAsync(stagedPes, cancellationToken).ConfigureAwait(false);
            cancellationToken.ThrowIfCancellationRequested();

            string resolvedName = !string.IsNullOrWhiteSpace(documentName)
                ? documentName
                : Path.GetFileNameWithoutExtension(review.Request.ArtworkPath) is { Length: > 0 } stem
                    ? stem
                    : "pattern";
            EmbroideryDocument named = generated with { Name = resolvedName };
            DocumentEdits.Validate(named);

            var (commandPhases, alignment) = StitchPhaseAligner.Align(named, tracingAdapter?.LastPhaseTrace);
            return new ObjectStitchTapeResult(named, outcome.Update, outcome.PartialExportConfirmed)
            {
                CommandPhases = commandPhases,
                PhaseAlignment = alignment
            };
        }
        finally
        {
            DeleteDirectoryIfPresent(staging);
        }
    }

    private sealed class TracingPesExportAdapter(IPesExportWithTraceEngine inner) : IPesExportEngine
    {
        public StitchPhaseTrace? LastPhaseTrace { get; private set; }

        public async Task<DrawUpdate> ExportAsync(
            ReviewedDrawing review,
            string outputFile,
            CancellationToken cancellationToken,
            bool allowPartialExport = false)
        {
            LastPhaseTrace = null;
            PesExportWithTraceResult result = await inner.ExportWithPhaseTraceAsync(
                review, outputFile, cancellationToken, allowPartialExport).ConfigureAwait(false);
            LastPhaseTrace = result.PhaseTrace;
            return result.Update;
        }
    }

    private static void DeleteDirectoryIfPresent(string directory)
    {
        try
        {
            if (Directory.Exists(directory))
                Directory.Delete(directory, recursive: true);
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException)
        {
            // Temp staging cleanup is best-effort.
        }
    }
}
