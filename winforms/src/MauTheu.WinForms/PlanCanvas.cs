using System.Drawing.Drawing2D;
using MauTheu.Application;
using MauTheu.Domain;

namespace MauTheu.WinForms;

internal sealed class PlanCanvas : Control
{
    private static readonly float[] DirectionProbes = [0.5f, 0.25f, 0.75f, 0.125f, 0.875f];
    private const float ZoomStep = 1.25f;
    private readonly List<ShapeGeometry> shapes = [];
    private RectangleF planBounds;
    private RectangleF sourceBounds;
    private Bitmap? source;
    private bool original = true;
    private bool directions;
    private int? selectedRegion;
    private float zoom = 1;
    private PointF offset;
    private Point down;
    private PointF downOffset;
    private bool dragging;
    private bool panning;
    private string instruction = "";

    internal event Action<int?>? RegionPicked;
    internal event Action<float>? ZoomChanged;

    public PlanCanvas()
    {
        SetStyle(ControlStyles.Selectable, true);
        TabStop = true;
        BackColor = Style.Surface;
        DoubleBuffered = true;
        Dock = DockStyle.Fill;
        ResizeRedraw = true;
    }

    internal void SetSource(ArtworkPreview? artwork)
    {
        Bitmap? bitmap = null;
        RectangleF bounds = RectangleF.Empty;
        if (artwork is not null)
        {
            using MemoryStream stream = new(artwork.Png, writable: false);
            using Image decoded = Image.FromStream(stream);
            bitmap = new Bitmap(decoded);
            bounds = PreviewTransform.SourceBounds(artwork.Frame, bitmap.Size);
        }
        source?.Dispose();
        source = bitmap;
        sourceBounds = bounds;
        Invalidate();
    }

    internal void SetPlan(EmbroideryPlan? plan)
    {
        shapes.Clear();
        planBounds = RectangleF.Empty;
        if (plan is not null)
        {
            float aspect = plan.HeightMm / plan.WidthMm;
            planBounds = new RectangleF(-0.5f, -aspect / 2, 1, aspect);
            var settings = plan.Regions.ToDictionary(region => region.Region, region => region.Settings);
            foreach (EmbroideryShape shape in plan.Shapes)
                shapes.Add(new ShapeGeometry(shape, plan.WidthMm, settings.GetValueOrDefault(shape.Region, StitchSettings.Default)));
        }
        Invalidate();
    }

    internal void SetMode(bool showOriginal, bool showDirections, string emptyMessage)
    {
        original = showOriginal;
        directions = showDirections;
        instruction = emptyMessage;
        Invalidate();
    }

    internal void SelectRegion(int? region)
    {
        selectedRegion = region;
        Invalidate();
    }

    internal void Fit()
    {
        zoom = 1;
        offset = PointF.Empty;
        ZoomChanged?.Invoke(zoom);
        Invalidate();
    }

    internal void Zoom(bool zoomIn) => ZoomAt(zoomIn ? ZoomStep : 1 / ZoomStep, new Point(Width / 2, Height / 2));

    private void ZoomAt(float factor, Point anchor)
    {
        float next = Math.Clamp(zoom * factor, 0.25f, 20f);
        float ratio = next / zoom;
        if (ratio == 1) return;

        offset = PreviewTransform.ZoomOffset(offset, anchor, ClientSize, DeviceScale, ratio);
        zoom = next;
        ZoomChanged?.Invoke(zoom);
        Invalidate();
    }

    private float DeviceScale => DeviceDpi / 96f;

    private PreviewTransform View() => PreviewTransform.Fit(sourceBounds, planBounds, ClientSize,
        Style.Xl * DeviceScale, zoom, new PointF(offset.X * DeviceScale, offset.Y * DeviceScale));

    protected override void OnPaint(PaintEventArgs e)
    {
        base.OnPaint(e);
        bool hasContent = original ? source is not null : shapes.Count > 0;
        if (!hasContent)
        {
            Rectangle textBounds = Rectangle.Inflate(ClientRectangle, -Style.Dip(this, Style.Lg), 0);
            TextRenderer.DrawText(e.Graphics, instruction, Font, textBounds, Style.Note,
                TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.WordBreak
                | TextFormatFlags.NoPrefix);
        }
        else
        {
            (float scale, PointF origin) = View();
            GraphicsState state = e.Graphics.Save();
            using Matrix transform = new(scale, 0, 0, scale, origin.X, origin.Y);
            e.Graphics.Transform = transform;
            if (original)
            {
                e.Graphics.InterpolationMode = InterpolationMode.HighQualityBicubic;
                e.Graphics.PixelOffsetMode = PixelOffsetMode.HighQuality;
                e.Graphics.DrawImage(source!, sourceBounds);
            }
            else
            {
                Rectangle clip = e.ClipRectangle;
                RectangleF worldClip = new((clip.X - origin.X) / scale, (clip.Y - origin.Y) / scale,
                    clip.Width / scale, clip.Height / scale);
                PaintPlan(e.Graphics, worldClip, DeviceScale / scale);
            }
            e.Graphics.Restore(state);
        }

        if (Focused && ShowFocusCues)
            ControlPaint.DrawFocusRectangle(e.Graphics, Rectangle.Inflate(ClientRectangle, -2, -2));
    }

    private void PaintPlan(Graphics graphics, RectangleF clip, float pixel)
    {
        graphics.SmoothingMode = SmoothingMode.AntiAlias;
        clip.Inflate(4 * pixel, 4 * pixel);
        bool contrast = SystemInformation.HighContrast;
        using SolidBrush fill = new(Style.Surface);
        using Pen edge = new(Style.Text, pixel);
        using Pen run = new(Style.Text, 2 * pixel) { LineJoin = LineJoin.Round };
        using Pen selection = new(Style.Accent, 3 * pixel) { LineJoin = LineJoin.Round };
        using Pen direction = new(Style.Text, 1.5f * pixel) { EndCap = LineCap.ArrowAnchor };

        foreach (ShapeGeometry shape in shapes)
        {
            if (!shape.InView(clip)) continue;
            if (shape.Shape.Stitch == StitchKind.Run)
            {
                run.Color = contrast ? Style.Text : shape.Color;
                graphics.DrawLines(run, shape.Outline);
                continue;
            }

            using GraphicsPath path = shape.CreatePath();
            fill.Color = contrast ? Style.Surface : Color.FromArgb(155, shape.Color);
            graphics.FillPath(fill, path);
            graphics.DrawPath(edge, path);
            if (directions && shape.NeedlePath.Length > 1)
            {
                using Pen thread = new(contrast ? Style.Text : shape.Color, pixel);
                graphics.DrawLines(thread, shape.NeedlePath);
            }
            else if (directions && selectedRegion is null)
                DrawDirection(graphics, path, shape, direction, pixel);
        }

        if (selectedRegion is null) return;
        foreach (ShapeGeometry shape in shapes)
        {
            if (shape.Shape.Region != selectedRegion || !shape.InView(clip)) continue;
            if (shape.Shape.Stitch == StitchKind.Run)
            {
                graphics.DrawLines(selection, shape.Outline);
                continue;
            }

            using GraphicsPath path = shape.CreatePath();
            graphics.DrawPath(selection, path);
            if (directions && shape.NeedlePath.Length == 0)
                DrawDirection(graphics, path, shape, direction, pixel);
        }
    }

    private static void DrawDirection(Graphics graphics, GraphicsPath path, ShapeGeometry shape, Pen pen, float pixel)
    {
        RectangleF bounds = shape.Bounds;
        if (bounds.Width < 10 * pixel || bounds.Height < 10 * pixel) return;

        float distance = Math.Min(7 * pixel, Math.Min(bounds.Width, bounds.Height) / 3);
        double radians = shape.AngleDegrees * Math.PI / 180;
        float dx = distance * (float)Math.Cos(radians);
        float dy = distance * (float)Math.Sin(radians);
        foreach (float vertical in DirectionProbes)
        foreach (float horizontal in DirectionProbes)
        {
            float cx = bounds.Left + bounds.Width * horizontal;
            float cy = bounds.Top + bounds.Height * vertical;
            if (!path.IsVisible(cx, cy) || !path.IsVisible(cx - dx, cy - dy) || !path.IsVisible(cx + dx, cy + dy))
                continue;
            GraphicsState state = graphics.Save();
            graphics.SetClip(path, CombineMode.Intersect);
            graphics.DrawLine(pen, cx - dx, cy - dy, cx + dx, cy + dy);
            graphics.Restore(state);
            return;
        }
    }

    private int? HitTest(Point location)
    {
        PreviewTransform view = View();
        PointF world = view.ToWorld(location);
        float tolerance = 5 * DeviceScale / view.Scale;
        using Pen hitWidth = new(Color.Black, tolerance * 2);
        for (int index = shapes.Count - 1; index >= 0; index--)
        {
            ShapeGeometry shape = shapes[index];
            RectangleF bounds = shape.Bounds;
            bounds.Inflate(tolerance, tolerance);
            if (!bounds.Contains(world)) continue;
            using GraphicsPath path = shape.CreatePath();
            bool hit = shape.Shape.Stitch == StitchKind.Run ? path.IsOutlineVisible(world, hitWidth) : path.IsVisible(world);
            if (hit) return shape.Shape.Region;
        }
        return null;
    }

    private bool CanNavigate => source is not null || shapes.Count > 0;

    protected override void OnMouseWheel(MouseEventArgs e)
    {
        base.OnMouseWheel(e);
        if (CanNavigate && e.Delta != 0)
            ZoomAt(MathF.Pow(ZoomStep, e.Delta / (float)SystemInformation.MouseWheelScrollDelta), e.Location);
    }

    protected override void OnMouseDown(MouseEventArgs e)
    {
        base.OnMouseDown(e);
        if (!CanNavigate || e.Button is not (MouseButtons.Left or MouseButtons.Middle)) return;

        Focus();
        down = e.Location;
        downOffset = offset;
        panning = true;
        Capture = true;
    }

    protected override void OnMouseMove(MouseEventArgs e)
    {
        base.OnMouseMove(e);
        if (!panning) return;
        float dx = (e.X - down.X) / DeviceScale;
        float dy = (e.Y - down.Y) / DeviceScale;
        if (!dragging && Math.Abs(dx) < 4 && Math.Abs(dy) < 4) return;
        dragging = true;
        Cursor = Cursors.SizeAll;
        offset = new PointF(downOffset.X + dx, downOffset.Y + dy);
        Invalidate();
    }

    protected override void OnMouseUp(MouseEventArgs e)
    {
        base.OnMouseUp(e);
        if (!panning) return;
        bool select = !dragging && e.Button == MouseButtons.Left && !original;
        Capture = false;
        EndDrag();
        if (select) RegionPicked?.Invoke(HitTest(e.Location));
    }

    protected override void OnMouseCaptureChanged(EventArgs e)
    {
        base.OnMouseCaptureChanged(e);
        if (!Capture) EndDrag();
    }

    private void EndDrag()
    {
        panning = dragging = false;
        Cursor = Cursors.Default;
    }

    protected override bool IsInputKey(Keys keyData) => (keyData & Keys.KeyCode) is Keys.Left or Keys.Right or Keys.Up or Keys.Down
        || base.IsInputKey(keyData);

    protected override void OnKeyDown(KeyEventArgs e)
    {
        base.OnKeyDown(e);
        if (!CanNavigate || e.Modifiers != Keys.None) return;
        Point delta = e.KeyCode switch
        {
            Keys.Left => new Point(-Style.Xl, 0), Keys.Right => new Point(Style.Xl, 0),
            Keys.Up => new Point(0, -Style.Xl), Keys.Down => new Point(0, Style.Xl), _ => Point.Empty
        };
        if (delta.IsEmpty) return;
        offset = new PointF(offset.X + delta.X, offset.Y + delta.Y);
        e.Handled = true;
        Invalidate();
    }

    protected override void OnGotFocus(EventArgs e) { base.OnGotFocus(e); Invalidate(); }
    protected override void OnLostFocus(EventArgs e) { base.OnLostFocus(e); Invalidate(); }

    protected override void Dispose(bool disposing)
    {
        if (disposing) source?.Dispose();
        base.Dispose(disposing);
    }

    private sealed class ShapeGeometry
    {
        public EmbroideryShape Shape { get; }
        public PointF[] Outline { get; }
        public PointF[] NeedlePath { get; }
        public float AngleDegrees { get; }
        public Color Color { get; }
        public RectangleF Bounds { get; }
        private readonly PointF[][] holes;

        public ShapeGeometry(EmbroideryShape shape, float width, StitchSettings settings)
        {
            Shape = shape;
            AngleDegrees = settings.AngleDegrees is { } angle ? (float)angle : settings.Progression switch
            {
                FillProgression.LeftToRight => 90,
                FillProgression.TopToBottom => 0,
                _ => shape.AngleDegrees
            };
            PointF[] Convert(IReadOnlyList<DesignPoint> points) =>
                points.Select(point => new PointF(point.X / width, point.Y / width)).ToArray();
            Outline = Convert(shape.Outline);
            NeedlePath = settings == StitchSettings.Default ? Convert(shape.NeedlePath) : [];
            holes = shape.Holes.Select(Convert).ToArray();
            Color = ColorTranslator.FromHtml(shape.ThreadColor);
            Bounds = RectangleF.FromLTRB(Outline.Min(point => point.X), Outline.Min(point => point.Y),
                                         Outline.Max(point => point.X), Outline.Max(point => point.Y));
        }

        public bool InView(RectangleF clip) => Bounds.Left <= clip.Right && Bounds.Right >= clip.Left
            && Bounds.Top <= clip.Bottom && Bounds.Bottom >= clip.Top;

        public GraphicsPath CreatePath()
        {
            GraphicsPath path = new(FillMode.Alternate);
            if (Shape.Stitch == StitchKind.Run)
                path.AddLines(Outline);
            else
            {
                path.AddPolygon(Outline);
                foreach (PointF[] hole in holes)
                    path.AddPolygon(hole);
            }
            return path;
        }
    }
}
