using System.Collections.Immutable;
using MauTheu.Domain;
using SkiaSharp;

namespace MauTheu.Desktop.Rendering;

internal readonly record struct CanvasPalette(SKColor Background, SKColor Edge, SKColor Accent, SKColor Travel, SKColor Trim)
{
    public static CanvasPalette Light { get; } = new(new(244, 246, 248), new(38, 51, 64), new(15, 118, 110),
        new(34, 95, 178), new(180, 71, 22));
    public static CanvasPalette Dark { get; } = new(new(42, 47, 56), new(221, 228, 236), new(89, 224, 201),
        new(144, 193, 255), new(255, 159, 99));
}

internal readonly record struct CanvasRenderState(CanvasViewMode Mode, CanvasViewport Viewport, int? SelectedRegionId = null,
    double SplitPosition = 0.5, bool ShowTravel = false, int PlaybackCommandCount = -1, bool Dark = false,
    bool ShowDirections = true, bool ShowGrid = false, EmbroideryHoop? Hoop = null);

internal sealed class SceneRenderer(CanvasScene scene) : IDisposable
{
    private readonly SKPaint paint = new() { IsAntialias = true };
    private SKImage? artwork;
    private bool artworkDecoded;
    private VectorShape[]? shapes;
    private StitchMesh? mesh;

    public void Draw(SKCanvas canvas, SKRect viewport, CanvasRenderState state)
    {
        if (viewport.IsEmpty) return;
        CanvasPalette palette = state.Dark ? CanvasPalette.Dark : CanvasPalette.Light;
        int save = canvas.Save();
        try
        {
            canvas.ClipRect(viewport);
            paint.Style = SKPaintStyle.Fill;
            paint.Color = palette.Background;
            canvas.DrawRect(viewport, paint);
            CanvasTransform transform = CanvasTransform.Create(scene.Bounds, viewport, state.Viewport);
            if (state.Mode == CanvasViewMode.Split)
            {
                float divider = viewport.Left + viewport.Width * (float)Math.Clamp(state.SplitPosition, 0, 1);
                DrawLayer(canvas, new(viewport.Left, viewport.Top, divider, viewport.Bottom), transform,
                    CanvasViewMode.Source, state, palette);
                DrawLayer(canvas, new(divider, viewport.Top, viewport.Right, viewport.Bottom), transform,
                    scene.Timeline is { StitchCount: > 0 } ? CanvasViewMode.TrueView : CanvasViewMode.Vector, state, palette);
                DrawGuides(canvas, viewport, transform, state, palette);
                DrawDivider(canvas, viewport, divider, palette);
            }
            else
            {
                DrawLayer(canvas, viewport, transform, state.Mode, state, palette);
                DrawGuides(canvas, viewport, transform, state, palette);
            }
        }
        finally { canvas.RestoreToCount(save); }
    }

    private void DrawLayer(SKCanvas canvas, SKRect clip, CanvasTransform transform, CanvasViewMode mode,
        CanvasRenderState state, CanvasPalette palette)
    {
        if (clip.Width <= 0 || clip.Height <= 0) return;
        int save = canvas.Save();
        try
        {
            canvas.ClipRect(clip);
            transform.Apply(canvas);
            float pixel = 1 / transform.Scale;
            SKRect worldClip = transform.ToWorld(clip);
            switch (mode)
            {
                case CanvasViewMode.Source:
                    DrawSource(canvas);
                    break;
                case CanvasViewMode.Vector:
                    DrawVectors(canvas, worldClip, pixel, state.SelectedRegionId, state.ShowDirections, palette);
                    break;
                case CanvasViewMode.TrueView:
                    DrawStitches(canvas, worldClip, pixel, state, palette);
                    break;
            }
        }
        finally { canvas.RestoreToCount(save); }
    }

    private void DrawSource(SKCanvas canvas)
    {
        if (!scene.HasArtwork) return;
        if (!artworkDecoded)
        {
            artworkDecoded = true;
            artwork = SKImage.FromEncodedData(scene.ArtworkPng.ToArray());
        }
        if (artwork is not null)
        {
            paint.FilterQuality = SKFilterQuality.Medium;
            canvas.DrawImage(artwork, scene.SourceBounds, paint);
            paint.FilterQuality = SKFilterQuality.None;
        }
    }

    private void DrawVectors(SKCanvas canvas, SKRect clip, float pixel, int? selected, bool directions, CanvasPalette palette)
    {
        shapes ??= scene.Shapes.Select(shape => new VectorShape(shape)).ToArray();
        SKRect margin = GeometryBounds.Inflate(clip, 4 * pixel);
        paint.StrokeJoin = SKStrokeJoin.Round;
        foreach (VectorShape shape in shapes)
        {
            if (!Intersects(shape, margin)) continue;
            if (!shape.Geometry.IsRun)
            {
                paint.Style = SKPaintStyle.Fill;
                paint.Color = shape.Geometry.Color.WithAlpha(165);
                canvas.DrawPath(shape.Outline, paint);
            }
            paint.Style = SKPaintStyle.Stroke;
            paint.Color = shape.Geometry.IsRun ? shape.Geometry.Color : palette.Edge;
            paint.StrokeWidth = (shape.Geometry.IsRun ? 2 : 1) * pixel;
            canvas.DrawPath(shape.Outline, paint);
            if (directions) DrawDirection(canvas, shape, pixel, palette);
        }

        if (selected is not null)
            DrawSelectedRegionHighlight(canvas, margin, pixel, selected.Value, palette);
    }

    private void DrawSelectedRegionHighlight(SKCanvas canvas, SKRect margin, float pixel, int selected, CanvasPalette palette)
    {
        shapes ??= scene.Shapes.Select(shape => new VectorShape(shape)).ToArray();
        paint.Style = SKPaintStyle.Stroke;
        paint.StrokeJoin = SKStrokeJoin.Round;
        paint.StrokeCap = SKStrokeCap.Round;
        foreach (VectorShape shape in shapes)
        {
            if (shape.Geometry.RegionId != selected || !Intersects(shape, margin)) continue;
            // Contrast halo under accent stroke so selection pops on any thread or background color.
            paint.StrokeWidth = 5.5f * pixel;
            paint.Color = palette.Background.WithAlpha(220);
            canvas.DrawPath(shape.Outline, paint);
            paint.StrokeWidth = 3f * pixel;
            paint.Color = palette.Accent;
            canvas.DrawPath(shape.Outline, paint);
        }
    }

    private void DrawDirection(SKCanvas canvas, VectorShape shape, float pixel, CanvasPalette palette)
    {
        if (shape.Geometry.IsRun) return;
        SKRect bounds = shape.Geometry.Bounds;
        paint.Style = SKPaintStyle.Stroke;
        paint.Color = palette.Edge;
        paint.StrokeWidth = pixel;
        int save = canvas.Save();
        try
        {
            canvas.ClipPath(shape.Outline, antialias: true);
            if (shape.NeedlePath is not null)
                canvas.DrawPath(shape.NeedlePath, paint);
            else if (shape.Anchor is { } anchor && Math.Min(bounds.Width, bounds.Height) >= 10 * pixel)
            {
                float length = Math.Min(9 * pixel, Math.Min(bounds.Width, bounds.Height) / 4);
                float direction = shape.Geometry.AngleDegrees * MathF.PI / 180;
                float dx = MathF.Cos(direction);
                float dy = MathF.Sin(direction);
                SKPoint end = new(anchor.X + dx * length, anchor.Y + dy * length);
                SKPoint start = new(anchor.X - dx * length, anchor.Y - dy * length);
                float head = Math.Min(4 * pixel, length / 2);
                canvas.DrawLine(start, end, paint);
                canvas.DrawLine(end, new(end.X - (dx - dy) * head, end.Y - (dy + dx) * head), paint);
                canvas.DrawLine(end, new(end.X - (dx + dy) * head, end.Y - (dy - dx) * head), paint);
            }
        }
        finally { canvas.RestoreToCount(save); }
    }

    private void DrawStitches(SKCanvas canvas, SKRect clip, float pixel, CanvasRenderState state, CanvasPalette palette)
    {
        if (scene.Timeline is not { } timeline) return;
        mesh ??= new(timeline);
        int limit = state.PlaybackCommandCount < 0 ? timeline.CommandCount
            : Math.Clamp(state.PlaybackCommandCount, 0, timeline.CommandCount);
        mesh.Draw(canvas, clip, limit, state.ShowTravel, pixel, palette, paint);
        if (state.SelectedRegionId is { } selectedId && scene.HasRegions)
        {
            SKRect margin = GeometryBounds.Inflate(clip, 4 * pixel);
            DrawSelectedRegionHighlight(canvas, margin, pixel, selectedId, palette);
        }
        if (state.PlaybackCommandCount < 0) return;
        var cursor = timeline.AtCommand(limit).NeedlePosition;
        float x = (float)cursor.XMm;
        float y = (float)cursor.YMm;
        paint.Style = SKPaintStyle.Fill;
        paint.Color = palette.Background;
        canvas.DrawCircle(x, y, 4.5f * pixel, paint);
        paint.Style = SKPaintStyle.Stroke;
        paint.StrokeWidth = 1.5f * pixel;
        paint.Color = palette.Accent;
        canvas.DrawCircle(x, y, 4.5f * pixel, paint);
    }

    private void DrawDivider(SKCanvas canvas, SKRect viewport, float x, CanvasPalette palette)
    {
        paint.Style = SKPaintStyle.Stroke;
        paint.StrokeWidth = 3;
        paint.Color = palette.Background;
        canvas.DrawLine(x, viewport.Top, x, viewport.Bottom, paint);
        paint.StrokeWidth = 1;
        paint.Color = palette.Accent;
        canvas.DrawLine(x, viewport.Top, x, viewport.Bottom, paint);
        paint.Style = SKPaintStyle.Fill;
        paint.Color = palette.Background;
        canvas.DrawRoundRect(x - 9, viewport.MidY - 13, 18, 26, 5, 5, paint);
        paint.Color = palette.Accent;
        paint.Style = SKPaintStyle.Stroke;
        canvas.DrawLine(x - 2, viewport.MidY - 5, x - 2, viewport.MidY + 5, paint);
        canvas.DrawLine(x + 2, viewport.MidY - 5, x + 2, viewport.MidY + 5, paint);
    }

    private void DrawGuides(SKCanvas canvas, SKRect viewport, CanvasTransform transform, CanvasRenderState state, CanvasPalette palette)
    {
        if (!state.ShowGrid && state.Hoop is null) return;
        int save = canvas.Save();
        try
        {
            float pixel = 1 / transform.Scale;
            SKRect world = transform.ToWorld(viewport);
            transform.Apply(canvas);
            paint.Style = SKPaintStyle.Stroke;
            paint.StrokeWidth = pixel;
            if (state.ShowGrid)
            {
                double step = Math.Pow(10, Math.Max(0, Math.Ceiling(Math.Log10(12 * pixel))));
                paint.Color = palette.Edge.WithAlpha(45);
                for (double x = Math.Ceiling(world.Left / step) * step; x < world.Right; x += step)
                    canvas.DrawLine((float)x, world.Top, (float)x, world.Bottom, paint);
                for (double y = Math.Ceiling(world.Top / step) * step; y < world.Bottom; y += step)
                    canvas.DrawLine(world.Left, (float)y, world.Right, (float)y, paint);
            }
            if (state.Hoop is { WidthMm: > 0, HeightMm: > 0 } hoop)
            {
                float halfWidth = (float)hoop.WidthMm / 2;
                float halfHeight = (float)hoop.HeightMm / 2;
                paint.Color = palette.Accent;
                canvas.DrawRect(new SKRect(-halfWidth, -halfHeight, halfWidth, halfHeight), paint);
            }
        }
        finally { canvas.RestoreToCount(save); }
    }

    private static bool Intersects(VectorShape shape, SKRect clip)
    {
        SKRect bounds = shape.Geometry.Bounds;
        return bounds.Left <= clip.Right && bounds.Right >= clip.Left && bounds.Top <= clip.Bottom && bounds.Bottom >= clip.Top;
    }

    public void Dispose()
    {
        mesh?.Dispose();
        artwork?.Dispose();
        paint.Dispose();
        if (shapes is null) return;
        foreach (VectorShape shape in shapes) shape.Dispose();
    }

    private sealed class VectorShape : IDisposable
    {
        public VectorShape(CanvasRegionShape geometry)
        {
            Geometry = geometry;
            Outline = new() { FillType = SKPathFillType.EvenOdd };
            Append(Outline, geometry.Outline, !geometry.IsRun);
            foreach (var hole in geometry.Holes) Append(Outline, hole, close: true);
            if (geometry.NeedlePath.Length > 1)
            {
                NeedlePath = new();
                Append(NeedlePath, geometry.NeedlePath, close: false);
            }
            else if (!geometry.IsRun)
                Anchor = FindAnchor();
        }

        public CanvasRegionShape Geometry { get; }
        public SKPath Outline { get; }
        public SKPath? NeedlePath { get; }
        public SKPoint? Anchor { get; }

        private SKPoint? FindAnchor()
        {
            ReadOnlySpan<float> probes = [0.5f, 0.25f, 0.75f, 0.125f, 0.875f];
            SKRect bounds = Geometry.Bounds;
            foreach (float y in probes)
            foreach (float x in probes)
            {
                SKPoint point = new(bounds.Left + bounds.Width * x, bounds.Top + bounds.Height * y);
                if (Outline.Contains(point.X, point.Y)) return point;
            }
            return null;
        }

        private static void Append(SKPath path, ImmutableArray<SKPoint> points, bool close)
        {
            path.MoveTo(points[0]);
            foreach (SKPoint point in points.AsSpan()[1..]) path.LineTo(point);
            if (close) path.Close();
        }

        public void Dispose()
        {
            Outline.Dispose();
            NeedlePath?.Dispose();
        }
    }
}
