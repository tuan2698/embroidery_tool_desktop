using System.Diagnostics;
using System.Text.Json;
using System.Text.Json.Nodes;
using MauTheu.Application;
using MauTheu.Domain;

namespace MauTheu.Infrastructure;

public sealed class PersistentPythonDrawingEngine : IDrawingEngine, IPesExportWithTraceEngine
{
    private readonly PersistentPythonWorker worker;
    private readonly PythonDrawingEngine oneShot;
    private readonly bool allowPreDispatchFallback;

    public PersistentPythonDrawingEngine(PersistentPythonWorker worker, PythonDrawingEngine? fallback = null)
    {
        this.worker = worker ?? throw new ArgumentNullException(nameof(worker));
        oneShot = fallback ?? CreateOneShot(worker.Options);
        allowPreDispatchFallback = fallback is not null || worker.Options.EnableOneShotFallback;
    }

    // Interactive GUI drawing uses global hotkeys, stdin-EOF cancellation, and live streaming progress;
    // keep it on the original one-shot worker so GUI cancel semantics remain unchanged.
    public Task<DrawUpdate> DrawAsync(ReviewedDrawing review, DrawingOptions options,
        IProgress<DrawUpdate> progress, CancellationToken cancellationToken) =>
        oneShot.DrawAsync(review, options, progress, cancellationToken);

    public async Task<DrawUpdate> ExportAsync(ReviewedDrawing review, string outputFile,
        CancellationToken cancellationToken, bool allowPartialExport = false) =>
        (await ExportCoreAsync(review, outputFile, cancellationToken, allowPartialExport, includePhaseTrace: false)
            .ConfigureAwait(false)).Update;

    public Task<PesExportWithTraceResult> ExportWithPhaseTraceAsync(ReviewedDrawing review, string outputFile,
        CancellationToken cancellationToken, bool allowPartialExport = false) =>
        ExportCoreAsync(review, outputFile, cancellationToken, allowPartialExport, includePhaseTrace: true);

    private async Task<PesExportWithTraceResult> ExportCoreAsync(ReviewedDrawing review, string outputFile,
        CancellationToken cancellationToken, bool allowPartialExport, bool includePhaseTrace)
    {
        ArgumentNullException.ThrowIfNull(review);
        ArgumentException.ThrowIfNullOrWhiteSpace(outputFile);

        string encodedReview = PythonDrawingEngine.Encode(review, options: null, allowPartialExport);
        if (includePhaseTrace)
            encodedReview = StitchPhaseTraceContract.WithIncludePhaseTrace(encodedReview);
        using JsonDocument reviewDoc = JsonDocument.Parse(encodedReview);
        object payload = new
        {
            target = review.Request.Software == TargetSoftware.Wilcom ? "wilcom" : "pe-design",
            output_path = Path.GetFullPath(outputFile),
            review = reviewDoc.RootElement.Clone()
        };

        WorkerCallOutcome outcome;
        try
        {
            outcome = await worker.ExecuteAsync(
                "export_pes",
                payload,
                WorkerOperationMode.SideEffectful,
                cancellationToken).ConfigureAwait(false);
        }
        catch (OperationCanceledException) when (cancellationToken.IsCancellationRequested)
        {
            return new PesExportWithTraceResult(new DrawUpdate(DrawStage.Stopped), null);
        }
        catch (TimeoutException error)
        {
            Trace.TraceWarning("Persistent PES export timed out: {0}", error.Message);
            return new PesExportWithTraceResult(new DrawUpdate(DrawStage.Failed, Issue: DrawIssue.AutomationFailed), null);
        }
        catch (WorkerTransportException error)
        {
            // Never retry or fall back a side-effectful file write after it has been dispatched.
            if (!error.Dispatched && allowPreDispatchFallback)
            {
                if (includePhaseTrace)
                    return await oneShot.ExportWithPhaseTraceAsync(review, outputFile, cancellationToken, allowPartialExport)
                        .ConfigureAwait(false);
                DrawUpdate fallbackUpdate = await oneShot.ExportAsync(review, outputFile, cancellationToken, allowPartialExport)
                    .ConfigureAwait(false);
                return new PesExportWithTraceResult(fallbackUpdate, null);
            }
            Trace.TraceWarning("Persistent PES export transport failure (dispatched={0}): {1}", error.Dispatched, error.Message);
            return new PesExportWithTraceResult(
                new DrawUpdate(DrawStage.Failed, Issue: error.Dispatched ? DrawIssue.AutomationFailed : DrawIssue.RunnerUnavailable),
                null);
        }

        DrawUpdate initial = new(DrawStage.Checking);
        try
        {
            if (outcome.Response.Ok)
            {
                DrawUpdate completed = PythonDrawingEngine.Decode(
                    outcome.Response.Result.GetRawText(),
                    initial,
                    review.Plan.Shapes.Count);
                if (completed.Stage == DrawStage.Completed && completed.TatamiRowSpacingMm != review.TatamiRowSpacingMm)
                    return new PesExportWithTraceResult(new DrawUpdate(DrawStage.Failed, Issue: DrawIssue.PesPresetMismatch), null);
                if (completed.Stage == DrawStage.Completed && completed.EditedRegionCount != review.EditedRegionCount)
                    return new PesExportWithTraceResult(new DrawUpdate(DrawStage.Failed, Issue: DrawIssue.PesRegionSettingsMismatch), null);
                StitchPhaseTrace? trace = includePhaseTrace && completed.Stage == DrawStage.Completed
                    ? StitchPhaseTraceContract.DecodeOptional(outcome.Response.Result)
                    : null;
                return new PesExportWithTraceResult(completed, trace);
            }

            return new PesExportWithTraceResult(DecodeFailedExport(outcome.Response.Error!, initial, review.Plan.Shapes.Count), null);
        }
        catch (Exception error) when (error is InvalidDataException or JsonException or KeyNotFoundException or FormatException)
        {
            Trace.TraceWarning("Persistent PES export decode failure: {0}", error.Message);
            return new PesExportWithTraceResult(new DrawUpdate(DrawStage.Failed, Issue: DrawIssue.AutomationFailed), null);
        }
    }

    private static DrawUpdate DecodeFailedExport(WorkerErrorPayload error, DrawUpdate initial, int total)
    {
        JsonObject eventObj = new()
        {
            ["stage"] = "failed",
            ["completed"] = 0,
            ["partial"] = false,
            ["code"] = error.Code
        };

        if (error.Parameters.ValueKind == JsonValueKind.Object)
        {
            foreach (JsonProperty property in error.Parameters.EnumerateObject())
            {
                if (property.Name is "stage" or "completed" or "partial" or "code")
                    continue;
                eventObj[property.Name] = JsonNode.Parse(property.Value.GetRawText());
            }
        }

        return PythonDrawingEngine.Decode(eventObj.ToJsonString(), initial, total);
    }

    private static PythonDrawingEngine CreateOneShot(PythonWorkerOptions options) =>
        options.PythonExecutable is { } executable
            ? new PythonDrawingEngine(options.RunnerDirectory, executable)
            : new PythonDrawingEngine(options.RunnerDirectory);
}
