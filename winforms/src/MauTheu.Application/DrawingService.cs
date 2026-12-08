using MauTheu.Domain;

namespace MauTheu.Application;

public sealed record ReviewedDrawing(PreviewRequest Request, EmbroideryPlan Plan)
{
    public decimal? TatamiRowSpacingMm => Plan.Shapes.Any(shape => shape.Stitch == StitchKind.Tatami)
        ? Request.Fabric?.TrialTatamiSpacingMm : null;
    public decimal? SatinRowSpacingMm => Plan.Shapes.Any(shape => shape.Stitch == StitchKind.Satin)
        ? Request.Fabric?.SatinSpacingMm : null;
    public decimal? DefaultPullCompensationMm => Request.Fabric?.DefaultPullCompensationMm;
    public decimal? UnderlayRowSpacingMm => Request.Fabric?.UnderlayRowSpacingMm;
    public int? UnderlayAngleOffsetDegrees => Request.Fabric?.UnderlayAngleOffsetDegrees;
    public string? SatinUnderlay => Request.Fabric?.SatinUnderlay;
    public int EditedRegionCount => Plan.Regions.Count(region => region.Settings != StitchSettings.Default);

    public bool Matches(PreviewRequest current) =>
        string.Equals(Request.ArtworkPath, current.ArtworkPath, StringComparison.Ordinal)
        && Request.Software == current.Software && Request.WidthMm == current.WidthMm
        && Request.StitchOverride == current.StitchOverride && Request.AngleOverride == current.AngleOverride
        && Request.Fabric == current.Fabric;
}

public sealed record DrawingOptions(decimal FrameWidthMm, decimal FrameHeightMm, bool BlankDesignConfirmed, bool WilcomAngleOnly);

public enum DrawStage { Checking, MarkTopLeft, MarkBottomRight, ConfirmBlank, Drawing, Completed, Stopped, Failed }

public enum DrawIssue
{
    None, Stale, BlankRequired, PlanLimit, InvalidPlan, FrameInvalid, PeAngle,
    RunnerUnavailable, WindowsRequired, CalibrationMissing, CalibrationMismatch, ColorMissing,
    TargetWindow, FocusLost, WindowMoved, HotkeysBusy, InputBlocked, PositionBlocked,
    ConfirmationTimeout, AutomationFailed, PesUnavailable, ImportUnavailable, TransferNotConfirmed,
    PesPresetMismatch, PesEmptyTatami, PesSaveFailed, PesRegionSettingsMismatch, PesEmptyEditedRegion,
    PesNoValidStitches, PesPartialExportBlocked
}

public sealed record ExportDiagnostic(string Code, int Region, string Color, string Stitch,
    string? EffectiveStitch, string Reason, string Action)
{
    public const string RegionOmittedCode = "pes_region_omitted";
    public const string StitchFallbackCode = "pes_stitch_fallback";

    public bool IsOmission => string.Equals(Code, RegionOmittedCode, StringComparison.Ordinal);
    public bool IsFallback => string.Equals(Code, StitchFallbackCode, StringComparison.Ordinal);
}

public sealed record DrawUpdate(DrawStage Stage, int Completed = 0, int Region = 0, bool Partial = false,
    DrawIssue Issue = DrawIssue.None, string? Color = null, bool IsRunColor = false, decimal? TatamiRowSpacingMm = null)
{
    public int EditedRegionCount { get; init; }
    public IReadOnlyList<ExportDiagnostic> ExportDiagnostics { get; init; } = [];
    public IReadOnlyList<ExportDiagnostic> OmittedDiagnostics =>
        ExportDiagnostics.Where(diagnostic => diagnostic.IsOmission).ToArray();
    public IReadOnlyList<ExportDiagnostic> FallbackDiagnostics =>
        ExportDiagnostics.Where(diagnostic => diagnostic.IsFallback).ToArray();
    public bool HasOmittedRegions => ExportDiagnostics.Any(diagnostic => diagnostic.IsOmission);
    public bool HasFallbackNotices => ExportDiagnostics.Any(diagnostic => diagnostic.IsFallback);
}

public interface IDrawingEngine
{
    Task<DrawUpdate> DrawAsync(ReviewedDrawing review, DrawingOptions options,
        IProgress<DrawUpdate> progress, CancellationToken cancellationToken);
}

public interface IPesExportEngine
{
    Task<DrawUpdate> ExportAsync(ReviewedDrawing review, string outputFile,
        CancellationToken cancellationToken, bool allowPartialExport = false);
}

public sealed record PesPartialExportPrompt(
    ReviewedDrawing Review,
    DrawIssue Issue,
    IReadOnlyList<ExportDiagnostic> OmittedRegions,
    IReadOnlyList<ExportDiagnostic> FallbackNotices);

public sealed record PesExportOutcome(
    DrawUpdate Update,
    bool PartialExportConfirmed = false);

public static class PesExportWorkflow
{
    public static bool CanConfirmPartialExport(ReviewedDrawing review, DrawUpdate update)
    {
        if (update.Stage == DrawStage.Completed && update.HasOmittedRegions)
            return true;
        if (update.Stage != DrawStage.Failed)
            return false;
        if (update.Issue == DrawIssue.PesPartialExportBlocked)
            return true;
        if (update.Issue == DrawIssue.PesEmptyTatami)
        {
            int omittedCount = Math.Max(1, update.OmittedDiagnostics.Count);
            return review.Plan.Regions.Count(region => region.ShapeCount > 0) > omittedCount;
        }
        return false;
    }

    public static Task<PesExportOutcome> ExportReviewedAsync(
        IPesExportEngine engine,
        ReviewedDrawing review,
        string stagedPesFile,
        Func<PesPartialExportPrompt, bool>? confirmPartialExport,
        CancellationToken cancellationToken) =>
        ExportReviewedAsync(
            engine,
            review,
            stagedPesFile,
            confirmPartialExport is null ? null : (prompt, _) => Task.FromResult(confirmPartialExport(prompt)),
            cancellationToken);

    public static async Task<PesExportOutcome> ExportReviewedAsync(
        IPesExportEngine engine,
        ReviewedDrawing review,
        string stagedPesFile,
        Func<PesPartialExportPrompt, CancellationToken, Task<bool>>? confirmPartialExportAsync,
        CancellationToken cancellationToken)
    {
        DrawUpdate first = await engine.ExportAsync(review, stagedPesFile, cancellationToken, allowPartialExport: false)
            .ConfigureAwait(false);
        cancellationToken.ThrowIfCancellationRequested();

        bool unapprovedCompletedOmission = first.Stage == DrawStage.Completed && first.HasOmittedRegions;
        if (first.Stage == DrawStage.Completed && !unapprovedCompletedOmission)
        {
            if (!File.Exists(stagedPesFile))
                return new PesExportOutcome(first with { Stage = DrawStage.Failed, Issue = DrawIssue.AutomationFailed });
            return new PesExportOutcome(first, PartialExportConfirmed: false);
        }

        DeleteIfPresent(stagedPesFile);
        DrawIssue effectiveIssue = unapprovedCompletedOmission
            ? DrawIssue.PesPartialExportBlocked
            : (first.Issue == DrawIssue.None ? DrawIssue.AutomationFailed : first.Issue);
        DrawUpdate refused = first with { Stage = DrawStage.Failed, Issue = effectiveIssue };

        if (!CanConfirmPartialExport(review, first) || confirmPartialExportAsync is null)
            return new PesExportOutcome(refused, PartialExportConfirmed: false);

        IReadOnlyList<ExportDiagnostic> omitted = first.OmittedDiagnostics;
        if (omitted.Count == 0 && first.Region > 0)
        {
            omitted =
            [
                new ExportDiagnostic(
                    ExportDiagnostic.RegionOmittedCode,
                    first.Region,
                    first.Color ?? "",
                    effectiveIssue == DrawIssue.PesEmptyTatami ? "TATAMI" : "",
                    null,
                    "no_fill_rows",
                    "increase_size_or_edit_region")
            ];
        }

        PesPartialExportPrompt prompt = new(review, effectiveIssue, omitted, first.FallbackDiagnostics);
        bool approved = await confirmPartialExportAsync(prompt, cancellationToken).ConfigureAwait(false);
        if (!approved)
            return new PesExportOutcome(refused, PartialExportConfirmed: false);

        cancellationToken.ThrowIfCancellationRequested();
        DrawUpdate retry = await engine.ExportAsync(review, stagedPesFile, cancellationToken, allowPartialExport: true)
            .ConfigureAwait(false);
        cancellationToken.ThrowIfCancellationRequested();

        if (retry.Stage != DrawStage.Completed || !File.Exists(stagedPesFile))
        {
            DeleteIfPresent(stagedPesFile);
            DrawIssue retryIssue = retry.Stage == DrawStage.Completed || retry.Issue == DrawIssue.None
                ? DrawIssue.AutomationFailed : retry.Issue;
            return new PesExportOutcome(retry with { Stage = DrawStage.Failed, Issue = retryIssue },
                PartialExportConfirmed: false);
        }

        return new PesExportOutcome(retry, PartialExportConfirmed: true);
    }

    public static Task<PesExportOutcome> ExportToFileAsync(
        IPesExportEngine engine,
        ReviewedDrawing review,
        string destinationPath,
        bool overwrite,
        Func<PesPartialExportPrompt, bool>? confirmPartialExport,
        CancellationToken cancellationToken) =>
        ExportToFileAsync(
            engine,
            review,
            destinationPath,
            overwrite,
            confirmPartialExport is null ? null : (prompt, _) => Task.FromResult(confirmPartialExport(prompt)),
            cancellationToken);

    public static async Task<PesExportOutcome> ExportToFileAsync(
        IPesExportEngine engine,
        ReviewedDrawing review,
        string destinationPath,
        bool overwrite,
        Func<PesPartialExportPrompt, CancellationToken, Task<bool>>? confirmPartialExportAsync,
        CancellationToken cancellationToken)
    {
        string staging = Directory.CreateTempSubdirectory("MauTheu-").FullName;
        string stagedPes = Path.Combine(staging, Path.GetFileName(staging) + ".pes");
        try
        {
            PesExportOutcome outcome = await ExportReviewedAsync(
                engine, review, stagedPes, confirmPartialExportAsync, cancellationToken).ConfigureAwait(false);
            if (outcome.Update.Stage != DrawStage.Completed || !File.Exists(stagedPes))
                return outcome;
            DrawIssue saveIssue = SaveStagedPes(stagedPes, destinationPath, overwrite);
            if (saveIssue != DrawIssue.None)
                return new PesExportOutcome(outcome.Update with { Stage = DrawStage.Failed, Issue = saveIssue },
                    PartialExportConfirmed: false);
            return outcome;
        }
        finally
        {
            DeleteIfPresent(stagedPes);
            try { Directory.Delete(staging); }
            catch (Exception error) when (error is IOException or UnauthorizedAccessException) { }
        }
    }

    public static DrawIssue SaveStagedPes(string source, string destination, bool overwrite)
    {
        string pending = Path.Combine(Path.GetDirectoryName(destination)!, $".mautheu-{Guid.NewGuid():N}.tmp");
        try
        {
            // Stage next to the destination so a failed write never truncates an existing design.
            File.Copy(source, pending);
            File.Move(pending, destination, overwrite);
            return DrawIssue.None;
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException)
        {
            return DrawIssue.PesSaveFailed;
        }
        finally
        {
            DeleteIfPresent(pending);
        }
    }

    private static void DeleteIfPresent(string path)
    {
        try
        {
            if (File.Exists(path))
                File.Delete(path);
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException) { }
    }
}

public sealed class DrawingService(IDrawingEngine engine)
{
    public const int MaxObjects = 350;
    public const int MaxPoints = 10_000;
    public const int MaxPesObjects = 1_000;
    public const int MaxPesPoints = 50_000;
    private int running;

    public static DrawIssue CheckPlan(ReviewedDrawing review, PreviewRequest current, bool forTransfer = false)
    {
        if (!review.Matches(current))
            return DrawIssue.Stale;
        EmbroideryPlan plan = review.Plan;
        if (!float.IsFinite(plan.WidthMm) || !float.IsFinite(plan.HeightMm)
            || plan.WidthMm != (float)current.WidthMm || plan.HeightMm is <= 0 or > 400 || plan.Shapes.Count == 0
            || plan.Regions.Any(region => region.Settings != StitchSettings.Default
                && (!forTransfer || region.ShapeCount == 0 || region.Applied is not { } stitch
                    || !region.Settings.IsValidFor(stitch)))
            || (!forTransfer && current.Software == TargetSoftware.PeDesign
                && plan.Shapes.Any(shape => shape.Holes.Count > 0 && shape.NeedlePath.Count == 0)))
            return DrawIssue.InvalidPlan;
        int maxObjects = forTransfer ? MaxPesObjects : MaxObjects;
        int maxPoints = forTransfer ? MaxPesPoints : MaxPoints;
        if (plan.Shapes.Count > maxObjects || plan.Shapes.Sum(shape =>
                (long)shape.Outline.Count + shape.NeedlePath.Count + shape.Holes.Sum(hole => (long)hole.Count)) > maxPoints)
            return DrawIssue.PlanLimit;
        if (!forTransfer && current.Software == TargetSoftware.PeDesign && current.AngleOverride.HasValue)
            return DrawIssue.PeAngle;
        return DrawIssue.None;
    }

    public static DrawIssue CheckOptions(ReviewedDrawing review, DrawingOptions options)
    {
        if (!options.BlankDesignConfirmed)
            return DrawIssue.BlankRequired;
        if (options.FrameWidthMm is < 1 or > 800 || options.FrameHeightMm is < 1 or > 800
            || (float)options.FrameWidthMm <= review.Plan.WidthMm || (float)options.FrameHeightMm <= review.Plan.HeightMm)
            return DrawIssue.FrameInvalid;
        if (options.WilcomAngleOnly && review.Request.Software != TargetSoftware.Wilcom)
            return DrawIssue.InvalidPlan;
        return DrawIssue.None;
    }

    public async Task<DrawUpdate> DrawAsync(ReviewedDrawing review, PreviewRequest current, DrawingOptions options,
        IProgress<DrawUpdate> progress, CancellationToken cancellationToken)
    {
        DrawIssue issue = CheckPlan(review, current);
        if (issue == DrawIssue.None)
            issue = CheckOptions(review, options);
        if (issue != DrawIssue.None)
            return new DrawUpdate(DrawStage.Failed, Issue: issue);
        if (cancellationToken.IsCancellationRequested)
            return new DrawUpdate(DrawStage.Stopped);
        if (Interlocked.Exchange(ref running, 1) != 0)
            return new DrawUpdate(DrawStage.Failed, Issue: DrawIssue.HotkeysBusy);
        try { return await engine.DrawAsync(review, options, progress, cancellationToken).ConfigureAwait(false); }
        finally { Volatile.Write(ref running, 0); }
    }
}
