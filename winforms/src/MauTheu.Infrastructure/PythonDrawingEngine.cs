using System.ComponentModel;
using System.Diagnostics;
using System.Text;
using System.Text.Json;
using MauTheu.Application;
using MauTheu.Domain;

namespace MauTheu.Infrastructure;

public sealed class PythonDrawingEngine(string runnerDirectory) : IDrawingEngine, IPesExportWithTraceEngine
{
    private static readonly Encoding Utf8 = new UTF8Encoding(encoderShouldEmitUTF8Identifier: false);
    private readonly string? pythonExecutable;

    internal PythonDrawingEngine(string runnerDirectory, string executable) : this(runnerDirectory)
    {
        pythonExecutable = executable;
    }

    public Task<DrawUpdate> DrawAsync(ReviewedDrawing review, DrawingOptions options,
        IProgress<DrawUpdate> progress, CancellationToken cancellationToken) =>
        RunAsync(review, options, null, progress, cancellationToken, allowPartialExport: false, includePhaseTrace: false)
            .ContinueWith(static task => task.GetAwaiter().GetResult().Update, TaskContinuationOptions.ExecuteSynchronously);

    public Task<DrawUpdate> ExportAsync(ReviewedDrawing review, string outputFile,
        CancellationToken cancellationToken, bool allowPartialExport = false) =>
        RunAsync(review, null, outputFile, null, cancellationToken, allowPartialExport, includePhaseTrace: false)
            .ContinueWith(static task => task.GetAwaiter().GetResult().Update, TaskContinuationOptions.ExecuteSynchronously);

    public Task<PesExportWithTraceResult> ExportWithPhaseTraceAsync(ReviewedDrawing review, string outputFile,
        CancellationToken cancellationToken, bool allowPartialExport = false) =>
        RunAsync(review, null, outputFile, null, cancellationToken, allowPartialExport, includePhaseTrace: true);

    private async Task<PesExportWithTraceResult> RunAsync(ReviewedDrawing review, DrawingOptions? options, string? outputFile,
        IProgress<DrawUpdate>? progress, CancellationToken cancellationToken, bool allowPartialExport, bool includePhaseTrace)
    {
        ProcessStartInfo command = BuildCommand(runnerDirectory, review.Request.Software, pythonExecutable);
        if (outputFile is not null)
        {
            command.ArgumentList.Add("--export-pes");
            command.ArgumentList.Add(outputFile);
        }
        if (!File.Exists(command.FileName) || !File.Exists(Path.Combine(runnerDirectory, "approved_drawing.py")))
            return new PesExportWithTraceResult(new DrawUpdate(DrawStage.Failed, Issue: DrawIssue.RunnerUnavailable), null);

        Process? started;
        try { started = Process.Start(command); }
        catch (Win32Exception)
        {
            return new PesExportWithTraceResult(new DrawUpdate(DrawStage.Failed, Issue: DrawIssue.RunnerUnavailable), null);
        }
        if (started is null)
            return new PesExportWithTraceResult(new DrawUpdate(DrawStage.Failed, Issue: DrawIssue.RunnerUnavailable), null);

        using Process process = started;
        Task<string> diagnostics = process.StandardError.ReadToEndAsync();
        using CancellationTokenSource finished = new();
        Task? stopping = null;
        DrawUpdate last = new(DrawStage.Checking);
        try
        {
            string encodedPayload = Encode(review, options, allowPartialExport);
            if (includePhaseTrace && outputFile is not null)
                encodedPayload = StitchPhaseTraceContract.WithIncludePhaseTrace(encodedPayload);
            await process.StandardInput.WriteLineAsync(encodedPayload.AsMemory(), cancellationToken).ConfigureAwait(false);
            await process.StandardInput.FlushAsync(cancellationToken).ConfigureAwait(false);
            stopping = StopOnRequestAsync(process, cancellationToken, finished.Token);

            DrawUpdate? terminal = null;
            StitchPhaseTrace? terminalTrace = null;
            while (await process.StandardOutput.ReadLineAsync().ConfigureAwait(false) is { } line)
            {
                if (terminal is not null)
                    throw new InvalidDataException("Unexpected message after the drawing result.");
                DrawUpdate next = Decode(line, last, review.Plan.Shapes.Count);
                if (next.Stage is DrawStage.Completed or DrawStage.Stopped or DrawStage.Failed)
                {
                    terminal = next;
                    if (includePhaseTrace && next.Stage == DrawStage.Completed)
                    {
                        using JsonDocument traceDoc = JsonDocument.Parse(line);
                        terminalTrace = StitchPhaseTraceContract.DecodeOptional(traceDoc.RootElement);
                    }
                }
                else
                {
                    last = next;
                    progress?.Report(next);
                }
            }
            await process.WaitForExitAsync().ConfigureAwait(false);
            if (terminal is not null && (process.ExitCode == 0) == (terminal.Stage != DrawStage.Failed))
            {
                if (outputFile is not null && terminal.Stage == DrawStage.Completed
                    && terminal.TatamiRowSpacingMm != review.TatamiRowSpacingMm)
                    return new PesExportWithTraceResult(new DrawUpdate(DrawStage.Failed, Issue: DrawIssue.PesPresetMismatch), null);
                if (outputFile is not null && terminal.Stage == DrawStage.Completed
                    && terminal.EditedRegionCount != review.EditedRegionCount)
                    return new PesExportWithTraceResult(new DrawUpdate(DrawStage.Failed, Issue: DrawIssue.PesRegionSettingsMismatch), null);
                return new PesExportWithTraceResult(terminal, terminalTrace);
            }

            return new PesExportWithTraceResult(last with
            {
                Stage = cancellationToken.IsCancellationRequested ? DrawStage.Stopped : DrawStage.Failed,
                Issue = cancellationToken.IsCancellationRequested ? DrawIssue.None : DrawIssue.AutomationFailed,
                Partial = last.Partial || last.Stage is DrawStage.ConfirmBlank or DrawStage.Drawing
            }, null);
        }
        catch (OperationCanceledException) when (cancellationToken.IsCancellationRequested)
        {
            return new PesExportWithTraceResult(last with { Stage = DrawStage.Stopped }, null);
        }
        catch (Exception error) when (error is IOException or InvalidDataException or JsonException
                                      or InvalidOperationException or KeyNotFoundException or FormatException)
        {
            Trace.TraceWarning("Drawing protocol failure after {0} objects: {1}", last.Completed, error.GetType().Name);
            return new PesExportWithTraceResult(last with
            {
                Stage = DrawStage.Failed, Issue = DrawIssue.AutomationFailed,
                Partial = last.Partial || last.Stage is DrawStage.ConfirmBlank or DrawStage.Drawing
            }, null);
        }
        finally
        {
            finished.Cancel();
            if (stopping is not null)
                await stopping.ConfigureAwait(false);
            if (!process.HasExited)
                StopProcess(process);
            await process.WaitForExitAsync().ConfigureAwait(false);
            if ((await diagnostics.ConfigureAwait(false)).Length != 0)
                Trace.TraceWarning("Drawing worker reported diagnostics. Exit code {0}.", process.ExitCode);
        }
    }

    internal static ProcessStartInfo BuildCommand(string runner, TargetSoftware target, string? executable = null)
    {
        ProcessStartInfo start = new(executable ?? Path.Combine(runner, "runtime", "python.exe"))
        {
            WorkingDirectory = runner, UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
            StandardInputEncoding = Utf8, StandardOutputEncoding = Utf8, StandardErrorEncoding = Utf8
        };
        foreach (string argument in new[] { "-B", "-X", "utf8", Path.Combine(runner, "approved_drawing.py"),
                     "--app", Target(target) })
            start.ArgumentList.Add(argument);
        return start;
    }

    internal static string Encode(ReviewedDrawing review, DrawingOptions? options, bool allowPartialExport = false) =>
        JsonSerializer.Serialize(new
        {
            schema_version = 1,
            target = Target(review.Request.Software),
            width_mm = review.Plan.WidthMm,
            height_mm = review.Plan.HeightMm,
            frame_mm = options is null ? null : new[] { options.FrameWidthMm, options.FrameHeightMm },
            wilcom_angle_only = options?.WilcomAngleOnly,
            tatami_row_spacing_mm = options is null ? review.TatamiRowSpacingMm : null,
            satin_row_spacing_mm = options is null ? review.SatinRowSpacingMm : null,
            pull_compensation_mm = options is null ? review.DefaultPullCompensationMm : null,
            underlay_row_spacing_mm = options is null ? review.UnderlayRowSpacingMm : null,
            underlay_angle_offset_deg = options is null ? review.UnderlayAngleOffsetDegrees : null,
            satin_underlay = options is null ? review.SatinUnderlay : null,
            fabric_id = options is null ? review.Request.Fabric?.Id : null,
            export_diagnostics = options is null,
            allow_partial_export = options is null && allowPartialExport,
            regions = review.Plan.Regions.Select(region => new
            {
                region = region.Region, shapes = region.ShapeCount,
                settings = region.Settings == StitchSettings.Default ? null : new
                {
                    spacing_mm = region.Settings.SpacingMm,
                    pull_compensation_mm = region.Settings.PullCompensationMm,
                    underlay = region.Settings.Underlay,
                    angle_degrees = region.Settings.AngleDegrees,
                    progression = region.Settings.Progression switch
                    {
                        FillProgression.LeftToRight => "left_to_right",
                        FillProgression.TopToBottom => "top_to_bottom",
                        _ => "auto"
                    }
                }
            }),
            shapes = review.Plan.Shapes.Select(shape => new
            {
                region = shape.Region, stitch = shape.Stitch.ToString().ToUpperInvariant(),
                color = shape.ThreadColor, angle = shape.AngleDegrees,
                outline = Coordinates(shape.Outline), holes = shape.Holes.Select(Coordinates),
                needle_path = Coordinates(shape.NeedlePath)
            })
        });

    private static IEnumerable<float[]> Coordinates(IReadOnlyList<DesignPoint> points) =>
        points.Select(point => new[] { point.X, point.Y });

    private static string Target(TargetSoftware software) => software switch
    {
        TargetSoftware.Wilcom => "wilcom",
        TargetSoftware.PeDesign => "pe-design",
        _ => throw new ArgumentOutOfRangeException(nameof(software))
    };

    private static async Task StopOnRequestAsync(Process process, CancellationToken cancellation, CancellationToken finished)
    {
        using CancellationTokenSource signal = CancellationTokenSource.CreateLinkedTokenSource(cancellation, finished);
        try { await Task.Delay(Timeout.Infinite, signal.Token).ConfigureAwait(false); }
        catch (OperationCanceledException) when (signal.IsCancellationRequested) { }
        if (!cancellation.IsCancellationRequested || finished.IsCancellationRequested || process.HasExited)
            return;

        // Closing the command stream makes the worker stop before sending its next input.
        try { process.StandardInput.Close(); }
        catch (IOException) { }
        Task exited = process.WaitForExitAsync();
        if (await Task.WhenAny(exited, Task.Delay(TimeSpan.FromSeconds(5), finished)).ConfigureAwait(false) != exited
            && !finished.IsCancellationRequested)
            StopProcess(process);
    }

    private static void StopProcess(Process process)
    {
        try { process.Kill(entireProcessTree: true); }
        catch (InvalidOperationException) when (process.HasExited) { }
        catch (Win32Exception) when (process.HasExited) { }
    }

    internal static DrawUpdate Decode(string line, DrawUpdate last, int total)
    {
        using JsonDocument document = JsonDocument.Parse(line);
        JsonElement root = document.RootElement;
        DrawStage stage = root.GetProperty("stage").GetString() switch
        {
            "mark_top_left" => DrawStage.MarkTopLeft,
            "mark_bottom_right" => DrawStage.MarkBottomRight,
            "confirm_blank" => DrawStage.ConfirmBlank,
            "drawing" or "object_sent" => DrawStage.Drawing,
            "completed" => DrawStage.Completed,
            "stopped" => DrawStage.Stopped,
            "failed" => DrawStage.Failed,
            _ => throw new InvalidDataException("Unknown drawing progress event.")
        };
        int completed = root.GetProperty("completed").GetInt32();
        bool partial = root.GetProperty("partial").GetBoolean();
        if (completed < last.Completed || completed > total
            || (stage == DrawStage.Completed && (completed != total || partial)))
            throw new InvalidDataException("Invalid number of objects sent.");
        int region = root.TryGetProperty("region", out JsonElement regionValue) ? regionValue.GetInt32() : last.Region;
        DrawIssue issue = stage == DrawStage.Failed ? Issue(root.GetProperty("code").GetString()) : DrawIssue.None;
        string? color = root.TryGetProperty("color", out JsonElement colorValue) ? colorValue.GetString() : null;
        bool run = root.TryGetProperty("kind", out JsonElement kind) && kind.GetString() == "run";
        decimal? spacing = root.TryGetProperty("tatami_row_spacing_mm", out JsonElement rowSpacing)
            ? rowSpacing.GetDecimal() : null;
        return new DrawUpdate(stage, completed, region, partial, issue, color, run, spacing)
        {
            EditedRegionCount = root.TryGetProperty("edited_region_count", out JsonElement edits) ? edits.GetInt32() : 0,
            ExportDiagnostics = DecodeDiagnostics(root)
        };
    }

    private static IReadOnlyList<ExportDiagnostic> DecodeDiagnostics(JsonElement root)
    {
        if (!root.TryGetProperty("export_diagnostics", out JsonElement list) || list.ValueKind != JsonValueKind.Array)
            return [];
        List<ExportDiagnostic> result = [];
        foreach (JsonElement item in list.EnumerateArray())
        {
            if (item.ValueKind != JsonValueKind.Object)
                throw new InvalidDataException("Invalid export diagnostic entry.");
            string code = item.GetProperty("code").GetString() ?? "";
            int diagRegion = item.GetProperty("region").GetInt32();
            string diagColor = item.GetProperty("color").GetString() ?? "";
            string stitch = item.GetProperty("stitch").GetString() ?? "";
            string? effectiveStitch = item.TryGetProperty("effective_stitch", out JsonElement eff)
                && eff.ValueKind == JsonValueKind.String ? eff.GetString() : null;
            string reason = item.GetProperty("reason").GetString() ?? "";
            string action = item.GetProperty("action").GetString() ?? "";
            result.Add(new ExportDiagnostic(code, diagRegion, diagColor, stitch, effectiveStitch, reason, action));
        }
        return result;
    }

    private static DrawIssue Issue(string? code) => code switch
    {
        "invalid_plan" => DrawIssue.InvalidPlan,
        "frame_invalid" => DrawIssue.FrameInvalid,
        "plan_limit" => DrawIssue.PlanLimit,
        "windows_required" => DrawIssue.WindowsRequired,
        "calibration_missing" => DrawIssue.CalibrationMissing,
        "calibration_mismatch" => DrawIssue.CalibrationMismatch,
        "color_missing" => DrawIssue.ColorMissing,
        "target_window" => DrawIssue.TargetWindow,
        "focus_lost" => DrawIssue.FocusLost,
        "window_moved" => DrawIssue.WindowMoved,
        "hotkeys_busy" => DrawIssue.HotkeysBusy,
        "input_blocked" => DrawIssue.InputBlocked,
        "position_blocked" => DrawIssue.PositionBlocked,
        "confirmation_timeout" => DrawIssue.ConfirmationTimeout,
        "pes_export_unavailable" => DrawIssue.PesUnavailable,
        "pes_empty_tatami" => DrawIssue.PesEmptyTatami,
        "pes_empty_edited_region" => DrawIssue.PesEmptyEditedRegion,
        "pes_no_valid_stitches" => DrawIssue.PesNoValidStitches,
        "pes_partial_export_blocked" => DrawIssue.PesPartialExportBlocked,
        _ => DrawIssue.AutomationFailed
    };
}
