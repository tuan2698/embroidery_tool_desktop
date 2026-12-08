using System.Text.Json;
using MauTheu.Application;
using MauTheu.Domain;

namespace MauTheu.Infrastructure;

public sealed class PersistentPythonPreviewEngine : IPreviewEngine, IArtworkPreviewEngine
{
    private readonly PersistentPythonWorker worker;
    private readonly PythonPreviewEngine? fallback;

    public PersistentPythonPreviewEngine(PersistentPythonWorker worker, PythonPreviewEngine? fallback = null)
    {
        this.worker = worker ?? throw new ArgumentNullException(nameof(worker));
        this.fallback = fallback ?? (worker.Options.EnableOneShotFallback
            ? new PythonPreviewEngine(worker.Options.RunnerDirectory, worker.Options.PythonExecutable)
            : null);
    }

    public async Task<EmbroideryPlan> AnalyzeAsync(PreviewRequest request, CancellationToken cancellationToken)
    {
        ArgumentNullException.ThrowIfNull(request);
        cancellationToken.ThrowIfCancellationRequested();
        if (!File.Exists(request.ArtworkPath))
            throw new PreviewFailure(PreviewError.ImageMissing, $"Artwork file is unavailable: {request.ArtworkPath}",
                Path.GetFileName(request.ArtworkPath));

        object payload = new
        {
            image = request.ArtworkPath,
            app = request.Software == TargetSoftware.Wilcom ? "wilcom" : "pe-design",
            width_mm = (double)request.WidthMm,
            stitch = request.StitchOverride?.ToString().ToUpperInvariant() ?? "auto",
            fill_angle = request.AngleOverride is { } angle ? (double?)angle : null,
            seam_overlap_mm = request.Fabric is { } fabric ? (double?)fabric.SeamOverlapMm : null,
            plan_for_pes = true
        };

        WorkerCallOutcome outcome;
        try
        {
            outcome = await worker.ExecuteAsync("plan", payload, WorkerOperationMode.ReadOnly, cancellationToken)
                .ConfigureAwait(false);
        }
        catch (WorkerTransportException error)
        {
            if (fallback is not null)
                return await fallback.AnalyzeAsync(request, cancellationToken).ConfigureAwait(false);
            throw new PreviewFailure(PreviewError.RunnerUnavailable, error.Message,
                Path.GetFileName(request.ArtworkPath), inner: error);
        }
        catch (TimeoutException error)
        {
            throw new OperationCanceledException(error.Message, error);
        }

        if (!outcome.Response.Ok)
            throw DecodeFailure(outcome.Response.Error!, outcome.StderrDiagnostics, Path.GetFileName(request.ArtworkPath));

        try
        {
            return PythonPlanContract.Decode(outcome.Response.Result.GetRawText());
        }
        catch (Exception error) when (error is JsonException or InvalidDataException)
        {
            throw new PreviewFailure(PreviewError.InvalidResult, error.Message, inner: error);
        }
    }

    public async Task<ArtworkPreview> LoadArtworkAsync(string artworkPath, CancellationToken cancellationToken)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(artworkPath);
        cancellationToken.ThrowIfCancellationRequested();
        if (!File.Exists(artworkPath))
            throw new PreviewFailure(PreviewError.ImageMissing, $"Artwork file is unavailable: {artworkPath}",
                Path.GetFileName(artworkPath));

        WorkerCallOutcome outcome;
        try
        {
            outcome = await worker.ExecuteAsync(
                "source_preview",
                new { image = Path.GetFullPath(artworkPath) },
                WorkerOperationMode.ReadOnly,
                cancellationToken).ConfigureAwait(false);
        }
        catch (WorkerTransportException error)
        {
            if (fallback is not null)
                return await fallback.LoadArtworkAsync(artworkPath, cancellationToken).ConfigureAwait(false);
            throw new PreviewFailure(PreviewError.RunnerUnavailable, error.Message,
                Path.GetFileName(artworkPath), inner: error);
        }
        catch (TimeoutException error)
        {
            throw new OperationCanceledException(error.Message, error);
        }

        if (!outcome.Response.Ok)
            throw DecodeFailure(outcome.Response.Error!, outcome.StderrDiagnostics, Path.GetFileName(artworkPath));

        try
        {
            JsonElement root = outcome.Response.Result;
            byte[] png = root.GetProperty("png").GetBytesFromBase64();
            float[] frame = root.GetProperty("frame").EnumerateArray().Select(value => value.GetSingle()).ToArray();
            if (png.Length == 0 || frame is not [var x, var y, var width, var height]
                || frame.Any(value => !float.IsFinite(value) || value is < 0 or > 1)
                || width <= 0 || height <= 0 || x + width > 1.00001f || y + height > 1.00001f)
                throw new InvalidDataException("Invalid source preview frame.");
            return new ArtworkPreview(png, new ArtworkFrame(x, y, width, height));
        }
        catch (Exception error) when (error is JsonException or InvalidDataException or FormatException
                                      or KeyNotFoundException or InvalidOperationException)
        {
            throw new PreviewFailure(PreviewError.InvalidResult, error.Message, inner: error);
        }
    }

    private static PreviewFailure DecodeFailure(WorkerErrorPayload error, string stderrDiagnostics, string fileName)
    {
        string detail = !string.IsNullOrWhiteSpace(error.Message)
            ? error.Message
            : !string.IsNullOrWhiteSpace(stderrDiagnostics)
                ? stderrDiagnostics
                : $"Worker failed with code {error.Code}.";

        PreviewError code = error.Code switch
        {
            "image_format" => PreviewError.ImageFormat,
            "image_missing" => PreviewError.ImageMissing,
            "image_unreadable" => PreviewError.ImageUnreadable,
            "image_empty" => PreviewError.ImageEmpty,
            "image_too_small" => PreviewError.ImageTooSmall,
            "height_limit" => PreviewError.HeightLimit,
            "no_regions" => PreviewError.NoRegions,
            "model_unavailable" => PreviewError.ModelUnavailable,
            _ => PreviewError.AnalysisFailed
        };

        JsonElement parameters = error.Parameters;
        if (parameters.ValueKind == JsonValueKind.Object)
        {
            if (parameters.TryGetProperty("file", out JsonElement file) && file.ValueKind == JsonValueKind.String)
                fileName = file.GetString() ?? fileName;
        }

        string combinedDiagnostic = string.IsNullOrEmpty(stderrDiagnostics)
            ? detail
            : $"{detail}\n{stderrDiagnostics}";

        if (code == PreviewError.ImageUnreadable
            && string.Equals(Path.GetExtension(fileName), ".svg", StringComparison.OrdinalIgnoreCase)
            && combinedDiagnostic.Contains("Bộ đọc vector SVG chưa được bật trong bản này.", StringComparison.Ordinal))
            code = PreviewError.SvgVectorUnavailable;

        int? limit = parameters.ValueKind == JsonValueKind.Object
            && parameters.TryGetProperty("limit", out JsonElement value)
            && value.ValueKind == JsonValueKind.Number
            && value.TryGetInt32(out int number)
            ? number
            : null;

        return new PreviewFailure(code, detail, fileName, limit);
    }
}
