using System.Diagnostics;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Input;
using Avalonia.Media;
using Avalonia.Platform;
using Avalonia.Rendering.SceneGraph;
using Avalonia.Skia;
using Avalonia.Styling;
using MauTheu.Desktop.Rendering;
using MauTheu.Domain;
using SkiaSharp;

namespace MauTheu.Desktop.Controls;

public sealed class RegionPickedEventArgs(int? regionId) : EventArgs
{
    public int? RegionId { get; } = regionId;
}

public sealed class EmbroideryCanvas : Control
{
    public static readonly StyledProperty<CanvasScene?> SceneProperty =
        AvaloniaProperty.Register<EmbroideryCanvas, CanvasScene?>(nameof(Scene));
    public static readonly StyledProperty<CanvasViewMode> ViewModeProperty =
        AvaloniaProperty.Register<EmbroideryCanvas, CanvasViewMode>(nameof(ViewMode), CanvasViewMode.Source);
    public static readonly StyledProperty<int?> SelectedRegionIdProperty =
        AvaloniaProperty.Register<EmbroideryCanvas, int?>(nameof(SelectedRegionId));
    public static readonly StyledProperty<CanvasViewport> ViewportProperty =
        AvaloniaProperty.Register<EmbroideryCanvas, CanvasViewport>(nameof(Viewport), CanvasViewport.Fit,
            coerce: (_, viewport) => viewport.Validated());
    public static readonly StyledProperty<double> SplitPositionProperty =
        AvaloniaProperty.Register<EmbroideryCanvas, double>(nameof(SplitPosition), 0.5,
            coerce: (_, position) => double.IsFinite(position) ? Math.Clamp(position, 0, 1) : 0.5);
    public static readonly StyledProperty<bool> ShowTravelProperty =
        AvaloniaProperty.Register<EmbroideryCanvas, bool>(nameof(ShowTravel));
    public static readonly StyledProperty<bool> ShowDirectionsProperty =
        AvaloniaProperty.Register<EmbroideryCanvas, bool>(nameof(ShowDirections), true);
    public static readonly StyledProperty<bool> ShowGridProperty =
        AvaloniaProperty.Register<EmbroideryCanvas, bool>(nameof(ShowGrid));
    public static readonly StyledProperty<EmbroideryHoop?> HoopProperty =
        AvaloniaProperty.Register<EmbroideryCanvas, EmbroideryHoop?>(nameof(Hoop));
    public static readonly StyledProperty<int> PlaybackCommandCountProperty =
        AvaloniaProperty.Register<EmbroideryCanvas, int>(nameof(PlaybackCommandCount), -1);

    private static readonly CanvasScene EmptyScene = CanvasScene.Create();
    private static readonly Cursor PanCursor = new(StandardCursorType.SizeAll);
    private static readonly Cursor SplitCursor = new(StandardCursorType.SizeWestEast);
    private RenderCache? cache;
    private IPointer? activePointer;
    private Point downPoint;
    private Vector downPan;
    private bool dragging;
    private bool movingSplit;
    private bool canPick;

    static EmbroideryCanvas()
    {
        AffectsRender<EmbroideryCanvas>(SceneProperty, ViewModeProperty, SelectedRegionIdProperty, ViewportProperty,
            SplitPositionProperty, ShowTravelProperty, PlaybackCommandCountProperty, ShowDirectionsProperty, ShowGridProperty,
            HoopProperty);
    }

    public EmbroideryCanvas()
    {
        Focusable = true;
        ActualThemeVariantChanged += (_, _) => InvalidateVisual();
    }

    public CanvasScene? Scene { get => GetValue(SceneProperty); set => SetValue(SceneProperty, value); }
    public CanvasViewMode ViewMode { get => GetValue(ViewModeProperty); set => SetValue(ViewModeProperty, value); }
    public int? SelectedRegionId { get => GetValue(SelectedRegionIdProperty); set => SetValue(SelectedRegionIdProperty, value); }
    public CanvasViewport Viewport { get => GetValue(ViewportProperty); set => SetValue(ViewportProperty, value); }
    public double SplitPosition { get => GetValue(SplitPositionProperty); set => SetValue(SplitPositionProperty, value); }
    public bool ShowTravel { get => GetValue(ShowTravelProperty); set => SetValue(ShowTravelProperty, value); }
    public bool ShowDirections { get => GetValue(ShowDirectionsProperty); set => SetValue(ShowDirectionsProperty, value); }
    public bool ShowGrid { get => GetValue(ShowGridProperty); set => SetValue(ShowGridProperty, value); }
    public EmbroideryHoop? Hoop { get => GetValue(HoopProperty); set => SetValue(HoopProperty, value); }
    /// <summary>Number of processed tape commands. A negative value displays the complete tape.</summary>
    public int PlaybackCommandCount { get => GetValue(PlaybackCommandCountProperty); set => SetValue(PlaybackCommandCountProperty, value); }

    public event EventHandler<RegionPickedEventArgs>? RegionPicked;
    internal Action<CanvasFrameTiming>? FrameRendered { get; set; }
    internal Action<SKSurface, SKMatrix, CanvasViewport>? InspectFrame { get; set; }

    public void Fit() => SetCurrentValue(ViewportProperty, CanvasViewport.Fit);

    public void ZoomAt(double factor, Point anchor) => SetCurrentValue(ViewportProperty, Viewport.ZoomAt(factor, anchor, Bounds.Size));

    public void PanBy(Vector delta) => SetCurrentValue(ViewportProperty, Viewport with { Pan = Viewport.Pan + delta });

    public int? HitTestRegion(Point position)
    {
        if (Scene is not { HasRegions: true } scene || !IsRegionPickableAt(position)) return null;
        CanvasTransform transform = CanvasTransform.Create(scene.Bounds, LocalBounds(), Viewport);
        return scene.HitTest(transform.ToWorld((float)position.X, (float)position.Y), 5 / transform.Scale);
    }

    public override void Render(DrawingContext context)
    {
        base.Render(context);
        cache ??= new(Scene ?? EmptyScene);
        CanvasRenderState state = new(ViewMode, Viewport, SelectedRegionId, SplitPosition, ShowTravel,
            PlaybackCommandCount, ActualThemeVariant == ThemeVariant.Dark, ShowDirections, ShowGrid, Hoop);
        context.Custom(new DrawOperation(new(Bounds.Size), cache, state, FrameRendered, InspectFrame));
    }

    protected override void OnPropertyChanged(AvaloniaPropertyChangedEventArgs change)
    {
        base.OnPropertyChanged(change);
        if (change.Property == SceneProperty) ReleaseCache();
    }

    protected override void OnDetachedFromVisualTree(VisualTreeAttachmentEventArgs e)
    {
        ReleaseCache();
        base.OnDetachedFromVisualTree(e);
    }

    protected override void OnPointerWheelChanged(PointerWheelEventArgs e)
    {
        base.OnPointerWheelChanged(e);
        if (Scene is null || e.Delta.Y == 0) return;
        ZoomAt(Math.Pow(1.25, e.Delta.Y), e.GetPosition(this));
        e.Handled = true;
    }

    protected override void OnPointerPressed(PointerPressedEventArgs e)
    {
        base.OnPointerPressed(e);
        PointerPoint point = e.GetCurrentPoint(this);
        if (Scene is null || activePointer is not null
            || !(point.Properties.IsLeftButtonPressed || point.Properties.IsMiddleButtonPressed)) return;
        Focus();
        activePointer = e.Pointer;
        downPoint = point.Position;
        downPan = Viewport.Pan;
        canPick = point.Properties.IsLeftButtonPressed;
        movingSplit = canPick && ViewMode == CanvasViewMode.Split
            && Math.Abs(downPoint.X - Bounds.Width * SplitPosition) <= 10;
        activePointer.Capture(this);
        e.Handled = true;
    }

    protected override void OnPointerMoved(PointerEventArgs e)
    {
        base.OnPointerMoved(e);
        if (e.Pointer != activePointer) return;
        Point point = e.GetPosition(this);
        if (movingSplit && Bounds.Width > 0)
        {
            SetCurrentValue(CursorProperty, SplitCursor);
            SetCurrentValue(SplitPositionProperty, point.X / Bounds.Width);
        }
        else
        {
            Vector delta = point - downPoint;
            if (!dragging && Math.Abs(delta.X) < 4 && Math.Abs(delta.Y) < 4) return;
            dragging = true;
            SetCurrentValue(CursorProperty, PanCursor);
            SetCurrentValue(ViewportProperty, Viewport with { Pan = downPan + delta });
        }
        e.Handled = true;
    }

    protected override void OnPointerReleased(PointerReleasedEventArgs e)
    {
        base.OnPointerReleased(e);
        if (e.Pointer != activePointer) return;
        bool pick = canPick && !dragging && !movingSplit;
        e.Pointer.Capture(null);
        ResetGesture();
        Point position = e.GetPosition(this);
        if (pick && IsRegionPickableAt(position)) RegionPicked?.Invoke(this, new(HitTestRegion(position)));
        e.Handled = true;
    }

    protected override void OnPointerCaptureLost(PointerCaptureLostEventArgs e)
    {
        base.OnPointerCaptureLost(e);
        ResetGesture();
    }

    protected override void OnKeyDown(KeyEventArgs e)
    {
        base.OnKeyDown(e);
        if (Scene is null || e.Handled) return;
        if (ViewMode == CanvasViewMode.Split && e.KeyModifiers == KeyModifiers.Shift && e.Key is Key.Left or Key.Right)
        {
            SetCurrentValue(SplitPositionProperty, SplitPosition + (e.Key == Key.Left ? -0.05 : 0.05));
            e.Handled = true;
            return;
        }
        if (e.KeyModifiers != KeyModifiers.None) return;
        Point center = new(Bounds.Width / 2, Bounds.Height / 2);
        switch (e.Key)
        {
            case Key.Left: PanBy(new(-24, 0)); break;
            case Key.Right: PanBy(new(24, 0)); break;
            case Key.Up: PanBy(new(0, -24)); break;
            case Key.Down: PanBy(new(0, 24)); break;
            case Key.Add or Key.OemPlus: ZoomAt(1.25, center); break;
            case Key.Subtract or Key.OemMinus: ZoomAt(0.8, center); break;
            case Key.Home: Fit(); break;
            default: return;
        }
        e.Handled = true;
    }

    private SKRect LocalBounds() => SKRect.Create((float)Bounds.Width, (float)Bounds.Height);

    // Object-mode region hits use the exact millimeter region geometry shared by Vector,
    // Split (right pane), and Object TrueView. Imported stitch files have Scene.HasRegions == false.
    private bool IsRegionPickableAt(Point position) => new Rect(Bounds.Size).Contains(position)
        && Scene is { HasRegions: true }
        && (ViewMode is CanvasViewMode.Vector or CanvasViewMode.TrueView
            || ViewMode == CanvasViewMode.Split && position.X >= Bounds.Width * SplitPosition);

    private void ResetGesture()
    {
        activePointer = null;
        dragging = movingSplit = canPick = false;
        SetCurrentValue(CursorProperty, null);
    }

    private void ReleaseCache()
    {
        cache?.Release();
        cache = null;
    }

    // Avalonia can retain operations on its compositor after the UI replaces a scene.
    private sealed class RenderCache(CanvasScene scene)
    {
        private readonly Lazy<SceneRenderer> renderer = new(() => new(scene));
        private int owners = 1;

        public SceneRenderer Renderer => renderer.Value;

        public void Retain() => Interlocked.Increment(ref owners);

        public void Release()
        {
            if (Interlocked.Decrement(ref owners) == 0 && renderer.IsValueCreated)
                renderer.Value.Dispose();
        }
    }

    private sealed class DrawOperation : ICustomDrawOperation
    {
        private readonly RenderCache cache;
        private readonly CanvasRenderState state;
        private readonly Action<CanvasFrameTiming>? frameRendered;
        private readonly Action<SKSurface, SKMatrix, CanvasViewport>? inspectFrame;

        public DrawOperation(Rect bounds, RenderCache cache, CanvasRenderState state, Action<CanvasFrameTiming>? frameRendered,
            Action<SKSurface, SKMatrix, CanvasViewport>? inspectFrame)
        {
            Bounds = bounds;
            this.cache = cache;
            this.state = state;
            this.frameRendered = frameRendered;
            this.inspectFrame = inspectFrame;
            cache.Retain();
        }

        public Rect Bounds { get; }
        public bool HitTest(Point point) => Bounds.Contains(point);
        public bool Equals(ICustomDrawOperation? other) => false;

        public void Render(ImmediateDrawingContext context)
        {
            var feature = context.TryGetFeature<ISkiaSharpApiLeaseFeature>();
            if (feature is null) return;
            using var lease = feature.Lease();
            long start = frameRendered is null ? 0 : Stopwatch.GetTimestamp();
            cache.Renderer.Draw(lease.SkCanvas, SKRect.Create((float)Bounds.Width, (float)Bounds.Height), state);
            frameRendered?.Invoke(new(lease.GrContext?.Backend, start, Stopwatch.GetTimestamp(), state.PlaybackCommandCount));
            if (inspectFrame is not null && lease.GrContext is not null && lease.SkSurface is { } surface)
                inspectFrame(surface, lease.SkCanvas.TotalMatrix, state.Viewport);
        }

        public void Dispose() => cache.Release();
    }
}

internal readonly record struct CanvasFrameTiming(GRBackend? Backend, long StartTicks, long EndTicks, int PlaybackCommandCount);
