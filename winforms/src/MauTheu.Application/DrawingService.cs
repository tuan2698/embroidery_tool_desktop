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
    PesNoValidStitches
}

public sealed record ExportDiagnostic(string Code, int Region, string Color, string Stitch,
    string? EffectiveStitch, string Reason, string Action);

public sealed record DrawUpdate(DrawStage Stage, int Completed = 0, int Region = 0, bool Partial = false,
    DrawIssue Issue = DrawIssue.None, string? Color = null, bool IsRunColor = false, decimal? TatamiRowSpacingMm = null)
{
    public int EditedRegionCount { get; init; }
    public IReadOnlyList<ExportDiagnostic> ExportDiagnostics { get; init; } = [];
}

public interface IDrawingEngine
{
    Task<DrawUpdate> DrawAsync(ReviewedDrawing review, DrawingOptions options,
        IProgress<DrawUpdate> progress, CancellationToken cancellationToken);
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
