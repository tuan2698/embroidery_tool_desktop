using System.Drawing;
using MauTheu.Application;

namespace MauTheu.WinForms;

internal readonly record struct PreviewTransform(float Scale, PointF Origin)
{
    public static RectangleF SourceBounds(ArtworkFrame frame, Size image)
    {
        float worldWidth = 1 / frame.Width;
        float worldHeight = worldWidth * image.Height / image.Width;
        return new RectangleF(-0.5f - frame.X * worldWidth,
            -(frame.Y + frame.Height / 2) * worldHeight, worldWidth, worldHeight);
    }

    public static PreviewTransform Fit(RectangleF source, RectangleF plan, Size client,
        float margin, float zoom, PointF offsetPixels)
    {
        RectangleF bounds = source.IsEmpty ? plan : plan.IsEmpty ? source : RectangleF.Union(source, plan);
        float fit = bounds.IsEmpty ? 1 : Math.Min(Math.Max(1, client.Width - 2 * margin) / bounds.Width,
                                                Math.Max(1, client.Height - 2 * margin) / bounds.Height);
        float scale = fit * zoom;
        return new PreviewTransform(scale,
            new PointF(client.Width / 2f + offsetPixels.X - (bounds.X + bounds.Width / 2) * scale,
                       client.Height / 2f + offsetPixels.Y - (bounds.Y + bounds.Height / 2) * scale));
    }

    public PointF ToWorld(PointF point) =>
        new((point.X - Origin.X) / Scale, (point.Y - Origin.Y) / Scale);

    public static PointF ZoomOffset(PointF offset, PointF anchor, Size client, float deviceScale, float ratio)
    {
        PointF delta = new((anchor.X - client.Width / 2f) / deviceScale, (anchor.Y - client.Height / 2f) / deviceScale);
        return new PointF(delta.X + (offset.X - delta.X) * ratio, delta.Y + (offset.Y - delta.Y) * ratio);
    }
}
