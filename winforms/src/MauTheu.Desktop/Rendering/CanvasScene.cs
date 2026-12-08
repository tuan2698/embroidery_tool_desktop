using System.Buffers.Binary;
using System.Collections.Immutable;
using MauTheu.Application;
using MauTheu.Desktop.Playback;
using MauTheu.Domain;
using SkiaSharp;

namespace MauTheu.Desktop.Rendering;

public enum CanvasViewMode { Source, Vector, TrueView, Split }

/// <summary>A presentation snapshot. Its geometry uses the Phase C millimeter coordinate frame.</summary>
public sealed class CanvasScene
{
    private CanvasScene(ImmutableArray<CanvasRegionShape> shapes, ImmutableArray<byte> artworkPng,
        SKRect sourceBounds, SKRect bounds, StitchTimeline? timeline)
    {
        Shapes = shapes;
        ArtworkPng = artworkPng;
        SourceBounds = sourceBounds;
        Bounds = bounds;
        Timeline = timeline;
    }

    internal ImmutableArray<CanvasRegionShape> Shapes { get; }
    internal ImmutableArray<byte> ArtworkPng { get; }
    internal SKRect SourceBounds { get; }
    internal SKRect Bounds { get; }
    public StitchTimeline? Timeline { get; }
    public bool HasArtwork => !ArtworkPng.IsEmpty;
    public bool HasRegions => !Shapes.IsEmpty;

    public static CanvasScene Create(EmbroideryPlan? plan = null, ArtworkPreview? artwork = null,
        StitchTimeline? timeline = null, IEnumerable<int>? hiddenRegionIds = null, float? sourceWidthMm = null)
    {
        float width = sourceWidthMm ?? plan?.WidthMm ?? 100;
        if (!float.IsFinite(width) || width <= 0)
            throw new ArgumentOutOfRangeException(nameof(sourceWidthMm));

        ImmutableArray<CanvasRegionShape> shapes = [];
        SKRect bounds = SKRect.Empty;
        if (plan is not null)
        {
            bounds = new(-plan.WidthMm / 2, -plan.HeightMm / 2, plan.WidthMm / 2, plan.HeightMm / 2);
            var settings = plan.Regions.ToDictionary(region => region.Region, region => region.Settings);
            var hidden = hiddenRegionIds?.ToHashSet();
            shapes = plan.Shapes.Where(shape => hidden?.Contains(shape.Region) != true)
                .Select(shape => new CanvasRegionShape(shape, settings.GetValueOrDefault(shape.Region, StitchSettings.Default)))
                .ToImmutableArray();
            foreach (CanvasRegionShape shape in shapes)
                bounds = GeometryBounds.Include(bounds, shape.Bounds);
        }

        if (timeline is not null)
        {
            bool fitStitches = timeline.StitchCount > 0;
            foreach (TimelineCommand command in timeline.Commands)
            {
                if (command.Command == StitchCommand.Stitch || !fitStitches && command.Command == StitchCommand.Jump)
                    bounds = GeometryBounds.Include(bounds, GeometryBounds.Segment(command.From, command.To, 0.25f));
            }
        }

        ImmutableArray<byte> png = artwork?.Png.ToImmutableArray() ?? [];
        SKRect source = SourceFrame(png.AsSpan(), artwork?.Frame ?? default, width);
        if (!source.IsEmpty) bounds = GeometryBounds.Include(bounds, source);
        else png = [];

        return new(shapes, png, source, bounds, timeline);
    }

    // The artwork preview contract is PNG. Read its dimensions without decoding pixels on the UI thread.
    private static SKRect SourceFrame(ReadOnlySpan<byte> png, ArtworkFrame frame, float widthMm)
    {
        if (png.Length < 24 || !png.Slice(12, 4).SequenceEqual("IHDR"u8)
            || frame.Width <= 0 || frame.Height <= 0)
            return SKRect.Empty;
        int pixelWidth = BinaryPrimitives.ReadInt32BigEndian(png[16..]);
        int pixelHeight = BinaryPrimitives.ReadInt32BigEndian(png[20..]);
        if (pixelWidth <= 0 || pixelHeight <= 0) return SKRect.Empty;

        float width = widthMm / frame.Width;
        float height = width * pixelHeight / pixelWidth;
        if (!float.IsFinite(width) || !float.IsFinite(height)) return SKRect.Empty;
        return SKRect.Create(-widthMm / 2 - frame.X * width, -(frame.Y + frame.Height / 2) * height, width, height);
    }

    internal int? HitTest(SKPoint point, float tolerance)
    {
        for (int index = Shapes.Length - 1; index >= 0; index--)
        {
            CanvasRegionShape shape = Shapes[index];
            if (shape.HitTest(point, tolerance)) return shape.RegionId;
        }
        return null;
    }
}

internal sealed class CanvasRegionShape
{
    public CanvasRegionShape(EmbroideryShape shape, StitchSettings settings)
    {
        RegionId = shape.Region;
        IsRun = shape.Stitch == StitchKind.Run;
        Color = SKColor.Parse(shape.ThreadColor);
        Outline = shape.Outline.Select(ToPoint).ToImmutableArray();
        Holes = shape.Holes.Select(ring => ring.Select(ToPoint).ToImmutableArray()).ToImmutableArray();
        NeedlePath = settings == StitchSettings.Default ? shape.NeedlePath.Select(ToPoint).ToImmutableArray() : [];
        AngleDegrees = settings.AngleDegrees is { } angle ? (float)angle : settings.Progression switch
        {
            FillProgression.LeftToRight => 90,
            FillProgression.TopToBottom => 0,
            _ => shape.AngleDegrees
        };
        Bounds = new(Outline.Min(point => point.X), Outline.Min(point => point.Y),
            Outline.Max(point => point.X), Outline.Max(point => point.Y));
    }

    public int RegionId { get; }
    public bool IsRun { get; }
    public SKColor Color { get; }
    public ImmutableArray<SKPoint> Outline { get; }
    public ImmutableArray<ImmutableArray<SKPoint>> Holes { get; }
    public ImmutableArray<SKPoint> NeedlePath { get; }
    public float AngleDegrees { get; }
    public SKRect Bounds { get; }

    public bool HitTest(SKPoint point, float tolerance)
    {
        if (!GeometryBounds.Inflate(Bounds, IsRun ? tolerance : 0).Contains(point.X, point.Y)) return false;
        if (IsRun)
        {
            for (int index = 1; index < Outline.Length; index++)
            {
                SKPoint start = Outline[index - 1];
                SKPoint end = Outline[index];
                float dx = end.X - start.X;
                float dy = end.Y - start.Y;
                float lengthSquared = dx * dx + dy * dy;
                float along = lengthSquared == 0 ? 0 : Math.Clamp(((point.X - start.X) * dx + (point.Y - start.Y) * dy)
                    / lengthSquared, 0, 1);
                float x = point.X - (start.X + along * dx);
                float y = point.Y - (start.Y + along * dy);
                if (x * x + y * y <= tolerance * tolerance) return true;
            }
            return false;
        }

        bool inside = InRing(Outline, point);
        foreach (ImmutableArray<SKPoint> hole in Holes)
            inside ^= InRing(hole, point);
        return inside;
    }

    private static bool InRing(ImmutableArray<SKPoint> ring, SKPoint point)
    {
        bool inside = false;
        SKPoint start = ring[^1];
        foreach (SKPoint end in ring)
        {
            if ((start.Y > point.Y) != (end.Y > point.Y)
                && point.X < start.X + (point.Y - start.Y) * (end.X - start.X) / (end.Y - start.Y))
                inside = !inside;
            start = end;
        }
        return inside;
    }

    private static SKPoint ToPoint(DesignPoint point) => new(point.X, point.Y);
}

internal static class GeometryBounds
{
    public static SKRect Include(SKRect bounds, SKRect next) => bounds.IsEmpty ? next : new(
        Math.Min(bounds.Left, next.Left), Math.Min(bounds.Top, next.Top),
        Math.Max(bounds.Right, next.Right), Math.Max(bounds.Bottom, next.Bottom));

    public static SKRect Segment(StitchPosition from, StitchPosition to, float margin) => new(
        (float)Math.Min(from.XMm, to.XMm) - margin, (float)Math.Min(from.YMm, to.YMm) - margin,
        (float)Math.Max(from.XMm, to.XMm) + margin, (float)Math.Max(from.YMm, to.YMm) + margin);

    public static SKRect Inflate(SKRect bounds, float margin) => new(
        bounds.Left - margin, bounds.Top - margin, bounds.Right + margin, bounds.Bottom + margin);
}
