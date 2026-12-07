using System.ComponentModel;
using System.Diagnostics;
using System.Globalization;
using System.Text;
using System.Text.Json;
using MauTheu.Application;
using MauTheu.Domain;

namespace MauTheu.Infrastructure;

public sealed class PythonPreviewEngine(string runnerDirectory) : IPreviewEngine, IArtworkPreviewEngine
{
    private readonly string? pythonExecutable;

    internal PythonPreviewEngine(string runnerDirectory, string? pythonExecutable) : this(runnerDirectory)
    {
        this.pythonExecutable = pythonExecutable;
    }

    public async Task<EmbroideryPlan> AnalyzeAsync(PreviewRequest request, CancellationToken cancellationToken)
    {
        string json = await RunAsync(request.ArtworkPath, BuildCommand(runnerDirectory, request, pythonExecutable),
            cancellationToken).ConfigureAwait(false);
        try { return PythonPlanContract.Decode(json); }
        catch (Exception error) when (error is JsonException or InvalidDataException)
        {
            throw new PreviewFailure(PreviewError.InvalidResult, error.Message, inner: error);
        }
    }

    public async Task<ArtworkPreview> LoadArtworkAsync(string artworkPath, CancellationToken cancellationToken)
    {
        ProcessStartInfo start = CreateCommand(runnerDirectory, artworkPath, pythonExecutable);
        start.ArgumentList.Add("--source-preview");
        string json = await RunAsync(artworkPath, start, cancellationToken).ConfigureAwait(false);
        try
        {
            using JsonDocument response = JsonDocument.Parse(json);
            JsonElement root = response.RootElement;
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

    private async Task<string> RunAsync(string artworkPath, ProcessStartInfo start, CancellationToken cancellationToken)
    {
        cancellationToken.ThrowIfCancellationRequested();
        if (!File.Exists(artworkPath))
            throw new PreviewFailure(PreviewError.ImageMissing, $"Artwork file is unavailable: {artworkPath}",
                Path.GetFileName(artworkPath));
        if (!File.Exists(start.FileName) || !File.Exists(Path.Combine(runnerDirectory, "ve_theu.py")))
            throw new PreviewFailure(PreviewError.RunnerUnavailable, "Python or ve_theu.py is missing.");

        using Process process = StartRunner(start);
        Task<string> stdout = process.StandardOutput.ReadToEndAsync();
        Task<string> stderr = process.StandardError.ReadToEndAsync();
        try
        {
            await process.WaitForExitAsync(cancellationToken).ConfigureAwait(false);
        }
        catch (OperationCanceledException)
        {
            if (!process.HasExited)
            {
                try { process.Kill(entireProcessTree: true); }
                catch (InvalidOperationException) when (process.HasExited) { }
                catch (Win32Exception) when (process.HasExited) { }
            }
            await process.WaitForExitAsync().ConfigureAwait(false);
            await Task.WhenAll(stdout, stderr).ConfigureAwait(false);
            throw;
        }

        string json = await stdout.ConfigureAwait(false);
        string diagnostics = (await stderr.ConfigureAwait(false)).Trim();
        cancellationToken.ThrowIfCancellationRequested();
        if (process.ExitCode != 0)
            throw DecodeFailure(json, diagnostics, process.ExitCode, Path.GetFileName(artworkPath));
        if (diagnostics.Length > 0)
            Trace.TraceWarning(diagnostics);
        return json;
    }

    private static Process StartRunner(ProcessStartInfo start)
    {
        try
        {
            return Process.Start(start)
                ?? throw new PreviewFailure(PreviewError.RunnerUnavailable, "The local preview process did not start.");
        }
        catch (Win32Exception error)
        {
            throw new PreviewFailure(PreviewError.RunnerUnavailable, error.Message, inner: error);
        }
    }

    private static PreviewFailure DecodeFailure(string json, string diagnostic, int exitCode, string fileName)
    {
        string detail = diagnostic.Length > 0 ? diagnostic : $"Python exited with code {exitCode}.";
        try
        {
            using JsonDocument response = JsonDocument.Parse(json);
            JsonElement root = response.RootElement;
            PreviewError code = root.GetProperty("code").GetString() switch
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
            JsonElement parameters = root.GetProperty("parameters");
            if (parameters.TryGetProperty("file", out JsonElement file) && file.ValueKind == JsonValueKind.String)
                fileName = file.GetString() ?? fileName;
            // The current runner retains its existing JSON error code and reports this gate on stderr.
            if (code == PreviewError.ImageUnreadable && string.Equals(Path.GetExtension(fileName), ".svg", StringComparison.OrdinalIgnoreCase)
                && diagnostic.Contains("Bộ đọc vector SVG chưa được bật trong bản này.", StringComparison.Ordinal))
                code = PreviewError.SvgVectorUnavailable;
            int? limit = parameters.TryGetProperty("limit", out JsonElement value) && value.ValueKind == JsonValueKind.Number
                && value.TryGetInt32(out int number) ? number : null;
            return new PreviewFailure(code, detail, fileName, limit);
        }
        catch (Exception error) when (error is JsonException or KeyNotFoundException or InvalidOperationException)
        {
            return new PreviewFailure(PreviewError.AnalysisFailed, detail, fileName);
        }
    }

    private static ProcessStartInfo CreateCommand(string runner, string artworkPath, string? pythonExecutable)
    {
        ProcessStartInfo start = new(pythonExecutable ?? Path.Combine(runner, "runtime", "python.exe"))
        {
            WorkingDirectory = runner,
            UseShellExecute = false,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8,
            StandardErrorEncoding = Encoding.UTF8,
            CreateNoWindow = true
        };
        foreach (string argument in new[] { "-B", "-X", "utf8", Path.Combine(runner, "ve_theu.py"), artworkPath, "--json-errors" })
            start.ArgumentList.Add(argument);
        return start;
    }

    internal static ProcessStartInfo BuildCommand(string runner, PreviewRequest request, string? pythonExecutable = null)
    {
        ProcessStartInfo start = CreateCommand(runner, request.ArtworkPath, pythonExecutable);
        string software = request.Software == TargetSoftware.Wilcom ? "wilcom" : "pe-design";
        string stitch = request.StitchOverride?.ToString().ToUpperInvariant() ?? "auto";
        foreach (string argument in new[] { "--app", software, "--width-mm",
                     request.WidthMm.ToString(CultureInfo.InvariantCulture), "--stitch", stitch, "--plan", "--plan-for-pes" })
            start.ArgumentList.Add(argument);

        if (request.AngleOverride is { } angle)
        {
            start.ArgumentList.Add("--fill-angle");
            start.ArgumentList.Add(angle.ToString(CultureInfo.InvariantCulture));
        }
        if (request.Fabric is { } fabric)
        {
            start.ArgumentList.Add("--seam-overlap-mm");
            start.ArgumentList.Add(fabric.SeamOverlapMm.ToString(CultureInfo.InvariantCulture));
        }
        return start;
    }
}
