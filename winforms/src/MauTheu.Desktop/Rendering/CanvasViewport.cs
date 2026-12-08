using Avalonia;
using SkiaSharp;

namespace MauTheu.Desktop.Rendering;

public readonly record struct CanvasViewport(double Zoom, Vector Pan)
{
    public static CanvasViewport Fit { get; } = new(1, default);

    internal CanvasViewport Validated() => new(double.IsFinite(Zoom) && Zoom > 0 ? Math.Clamp(Zoom, 0.25, 20) : 1,
        double.IsFinite(Pan.X) && double.IsFinite(Pan.Y) ? Pan : default);

    internal CanvasViewport ZoomAt(double factor, Point anchor, Size size)
    {
        CanvasViewport current = Validated();
        if (!double.IsFinite(factor) || factor <= 0) return current;
        double zoom = Math.Clamp(current.Zoom * factor, 0.25, 20);
        Vector offset = anchor - new Point(size.Width / 2, size.Height / 2);
        return new(zoom, offset + (current.Pan - offset) * (zoom / current.Zoom));
    }
}

internal readonly record struct CanvasTransform(float Scale, SKPoint Origin)
{
    public static CanvasTransform Create(SKRect world, SKRect viewport, CanvasViewport state)
    {
        const float margin = 24;
        state = state.Validated();
        float fit = world.IsEmpty ? 1 : Math.Min(Math.Max(1, viewport.Width - 2 * margin) / world.Width,
            Math.Max(1, viewport.Height - 2 * margin) / world.Height);
        float scale = fit * (float)state.Zoom;
        return new(scale, new(viewport.MidX + (float)state.Pan.X - world.MidX * scale,
            viewport.MidY + (float)state.Pan.Y - world.MidY * scale));
    }

    public SKPoint ToWorld(float x, float y) => new((x - Origin.X) / Scale, (y - Origin.Y) / Scale);

    public SKRect ToWorld(SKRect rect)
    {
        SKPoint topLeft = ToWorld(rect.Left, rect.Top);
        SKPoint bottomRight = ToWorld(rect.Right, rect.Bottom);
        return new(topLeft.X, topLeft.Y, bottomRight.X, bottomRight.Y);
    }

    public void Apply(SKCanvas canvas)
    {
        canvas.Translate(Origin.X, Origin.Y);
        canvas.Scale(Scale);
    }
}
