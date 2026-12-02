using System.Drawing.Drawing2D;
using MauTheu.Domain;

namespace MauTheu.WinForms;

internal sealed class PlanCanvas : Control
{
    private static readonly float[] DirectionProbeOffsets = [0.5f, 0.25f, 0.75f, 0.125f, 0.875f];
    private EmbroideryPlan? plan;

    public void SetPlan(EmbroideryPlan? value)
    {
        plan = value;
        Invalidate();
    }

    public PlanCanvas()
    {
        BackColor = Color.White;
        DoubleBuffered = true;
        Dock = DockStyle.Fill;
        AccessibleName = "Xem trước biên vùng và hướng mũi";
        ResizeRedraw = true;
    }

    protected override void OnPaint(PaintEventArgs e)
    {
        base.OnPaint(e);
        if (plan is not { Shapes.Count: > 0 } data)
        {
            TextRenderer.DrawText(e.Graphics, "Chọn ảnh rồi bấm Phân tích ảnh.", Font, ClientRectangle,
                Color.FromArgb(82, 92, 101), TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter);
            return;
        }

        e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
        float margin = 32f * DeviceDpi / 96;
        float scale = Math.Min(Math.Max(1, Width - 2 * margin) / data.WidthMm,
                               Math.Max(1, Height - 2 * margin) / data.HeightMm);
        PointF Map(DesignPoint point) => new(Width / 2f + point.X * scale, Height / 2f + point.Y * scale);

        foreach (EmbroideryShape shape in data.Shapes)
        {
            PointF[] points = shape.Outline.Select(Map).ToArray();
            Color thread = ColorTranslator.FromHtml(shape.ThreadColor);
            if (shape.Stitch == StitchKind.Run)
            {
                using Pen runPen = new(thread, 2f);
                if (points.Length > 1)
                    e.Graphics.DrawLines(runPen, points);
                continue;
            }
            if (points.Length < 3)
                continue;

            using GraphicsPath contour = new(FillMode.Alternate);
            contour.AddPolygon(points);
            foreach (IReadOnlyList<DesignPoint> hole in shape.Holes)
            {
                if (hole.Count > 2)
                    contour.AddPolygon(hole.Select(Map).ToArray());
            }
            using SolidBrush fill = new(Color.FromArgb(135, thread));
            using Pen outline = new(Color.FromArgb(145, 50, 61, 69), 1f);
            e.Graphics.FillPath(fill, contour);
            e.Graphics.DrawPath(outline, contour);
            DrawDirection(e.Graphics, contour, shape.AngleDegrees);
        }
    }

    private static void DrawDirection(Graphics graphics, GraphicsPath contour, float degrees)
    {
        RectangleF bounds = contour.GetBounds();
        if (bounds.Width < 10 || bounds.Height < 10)
            return;
        float distance = Math.Min(6f, Math.Min(bounds.Width, bounds.Height) / 3);
        double radians = degrees * Math.PI / 180;
        float dx = distance * (float)Math.Cos(radians);
        float dy = distance * (float)Math.Sin(radians);
        foreach (float vertical in DirectionProbeOffsets)
        foreach (float horizontal in DirectionProbeOffsets)
        {
            float cx = bounds.Left + bounds.Width * horizontal;
            float cy = bounds.Top + bounds.Height * vertical;
            if (!contour.IsVisible(cx, cy) || !contour.IsVisible(cx - dx, cy - dy)
                                           || !contour.IsVisible(cx + dx, cy + dy))
                continue;

            using Pen arrow = new(Color.FromArgb(210, 37, 51, 56), 1.7f) { EndCap = LineCap.ArrowAnchor };
            GraphicsState state = graphics.Save();
            graphics.SetClip(contour, CombineMode.Intersect);
            graphics.DrawLine(arrow, cx - dx, cy - dy, cx + dx, cy + dy);
            graphics.Restore(state);
            return;
        }
    }
}
