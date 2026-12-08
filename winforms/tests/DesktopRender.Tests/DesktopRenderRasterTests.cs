using Avalonia;
using MauTheu.Application;
using MauTheu.Desktop.Playback;
using MauTheu.Desktop.Rendering;
using MauTheu.Domain;
using SkiaSharp;
using Xunit;

namespace DesktopRender.Tests;

public sealed class DesktopRenderRasterTests
{
    private static readonly SKRect View = SKRect.Create(640, 480);

    [Fact]
    public void VisibleVectorHitTestingMatchesEvenOddRasterAndRespectsPaintOrder()
    {
        EmbroideryPlan plan = Plan(
            Shape(1, "#C02D36", Ring(9)),
            Shape(2, "#1B9E61", Ring(8), [Ring(5), Ring(2)]));
        CanvasScene scene = CanvasScene.Create(plan);
        Assert.Equal(2, scene.HitTest(new(7, 1), 0));
        Assert.Equal(1, scene.HitTest(new(4, 1), 0));
        Assert.Equal(2, scene.HitTest(new(1, 1), 0));
        Assert.Null(scene.HitTest(new(11, 1), 0));
        using SKBitmap vector = Draw(scene, new(CanvasViewMode.Vector, CanvasViewport.Fit));
        SKColor island = Pixel(vector, scene, 1, 1);
        SKColor opening = Pixel(vector, scene, 4, 1);
        Assert.True(island.Green > island.Red);
        Assert.True(opening.Red > opening.Green);

        CanvasScene hidden = CanvasScene.Create(plan, hiddenRegionIds: [2]);
        Assert.Equal(1, hidden.HitTest(new(7, 1), 0));
        using SKBitmap hiddenImage = Draw(hidden, new(CanvasViewMode.Vector, CanvasViewport.Fit));
        SKColor revealed = Pixel(hiddenImage, hidden, 1, 1);
        Assert.True(revealed.Red > revealed.Green);
    }

    [Fact]
    public void OpenRunUsesStrokeToleranceWithoutClosingAnImaginaryPolygon()
    {
        var run = new EmbroideryShape(1, StitchKind.Run, "#24998A", [new(-4, -4), new(-4, 4), new(4, 4)], [], 0);
        CanvasScene scene = CanvasScene.Create(Plan(run));
        Assert.Equal(1, scene.HitTest(new(-3.8f, 0), 0.3f));
        Assert.Null(scene.HitTest(new(0, 0), 0.3f));
    }

    [Fact]
    public void SourceAndSplitVectorShareSourceFrameAndViewport()
    {
        using var bitmap = new SKBitmap(100, 100);
        bitmap.Erase(new SKColor(220, 59, 66));
        using SKImage image = SKImage.FromBitmap(bitmap);
        using SKData png = image.Encode(SKEncodedImageFormat.Png, 100);
        var artwork = new ArtworkPreview(png.ToArray(), new(0.25f, 0.25f, 0.5f, 0.5f));
        CanvasScene scene = CanvasScene.Create(Plan(Shape(1, "#259760", Ring(9))), artwork);
        Assert.Equal(new SKRect(-20, -20, 20, 20), scene.SourceBounds);
        artwork.Png.AsSpan().Clear();

        CanvasViewport viewport = new(1.3, new Vector(22, -17));
        using SKBitmap source = Draw(scene, new(CanvasViewMode.Source, viewport));
        using SKBitmap vector = Draw(scene, new(CanvasViewMode.Vector, viewport));
        using SKBitmap split = Draw(scene, new(CanvasViewMode.Split, viewport));
        Assert.Equal(source.GetPixel(260, 212), split.GetPixel(260, 212));
        Assert.Equal(vector.GetPixel(365, 212), split.GetPixel(365, 212));
        Assert.NotEqual(split.GetPixel(260, 212), split.GetPixel(365, 212));
    }

    [Fact]
    public void ZoomKeepsTheWorldPointUnderAnOffCenterPointer()
    {
        SKRect world = new(-40, -10, 20, 30);
        var state = new CanvasViewport(1.25, new Vector(62, -45));
        var anchor = new Point(170, 212);
        CanvasTransform before = CanvasTransform.Create(world, View, state);
        CanvasViewport zoomed = state.ZoomAt(2, anchor, new Size(View.Width, View.Height));
        CanvasTransform after = CanvasTransform.Create(world, View, zoomed);
        SKPoint initial = before.ToWorld((float)anchor.X, (float)anchor.Y);
        SKPoint actual = after.ToWorld((float)anchor.X, (float)anchor.Y);
        Assert.Equal(initial.X, actual.X, 4);
        Assert.Equal(initial.Y, actual.Y, 4);
    }

    [Fact]
    public void TrueViewShadesThreadAndTheLaterStitchOccludesTheEarlierOne()
    {
        StitchBlock horizontal = new(0,
            [new(-6, 0, StitchCommand.Jump), new(6, 0, StitchCommand.Stitch)]);
        StitchBlock vertical = new(1,
            [new(6, 0, StitchCommand.ColorChange), new(0, -6, StitchCommand.Jump), new(0, 6, StitchCommand.Stitch),
                new(0, 6, StitchCommand.End)]);
        CanvasScene scene = CanvasScene.Create(timeline: Tape(horizontal, vertical));
        CanvasRenderState trueView = new(CanvasViewMode.TrueView, CanvasViewport.Fit);
        using SKBitmap full = Draw(scene, trueView);
        using SKBitmap prefix = Draw(scene, trueView with { PlaybackCommandCount = 2 });
        SKColor stitch = Pixel(prefix, scene, 0, 0);
        SKColor crossing = Pixel(full, scene, 0, 0);
        Assert.True(stitch.Red > 2 * stitch.Blue);
        Assert.True(crossing.Blue > 2 * crossing.Red);
        Assert.NotEqual(Pixel(full, scene, -2, -0.04f), Pixel(full, scene, -2, 0.14f));
        Assert.NotEqual(Pixel(full, scene, -2, 0), Pixel(full, scene, -5.95f, 0));
    }

    [Fact]
    public void TravelAndTrimUseTheirOwnOverlayAndAJumpNeverCreatesThread()
    {
        CanvasScene scene = CanvasScene.Create(timeline: Tape(new StitchBlock(0,
        [
            new(-7, 0, StitchCommand.Jump), new(-4, 0, StitchCommand.Stitch), new(-4, 0, StitchCommand.Trim),
            new(4, 0, StitchCommand.Jump), new(7, 0, StitchCommand.Stitch), new(7, 0, StitchCommand.End)
        ])));
        CanvasRenderState state = new(CanvasViewMode.TrueView, CanvasViewport.Fit);
        using SKBitmap stitches = Draw(scene, state);
        using SKBitmap travel = Draw(scene, state with { ShowTravel = true });
        Assert.Equal(CanvasPalette.Light.Background, Pixel(stitches, scene, 0, 0));
        Assert.Equal(CanvasPalette.Light.Trim, Pixel(travel, scene, -4, 0));
        CanvasTransform transform = CanvasTransform.Create(scene.Bounds, View, state.Viewport);
        int centerY = (int)transform.Origin.Y;
        var gap = Enumerable.Range((int)transform.Origin.X - 30, 60).Select(x => travel.GetPixel(x, centerY)).ToArray();
        Assert.Contains(gap, color => color.Blue > color.Red && color != CanvasPalette.Light.Background);
        Assert.Contains(CanvasPalette.Light.Background, gap);
    }

    [Fact]
    public void SeekingBackwardAcrossAMeshBatchDropsLaterThread()
    {
        var commands = new List<StitchPoint> { new(-8, 0, StitchCommand.Jump) };
        for (int index = 0; index < 511; index++)
            commands.Add(new(-8 + (index + 1) / 100m, 0, StitchCommand.Stitch));
        commands.AddRange([new(2, 0, StitchCommand.Jump), new(7, 0, StitchCommand.Stitch)]);
        CanvasScene scene = CanvasScene.Create(timeline: Tape(new StitchBlock(0, commands)));
        var state = new CanvasRenderState(CanvasViewMode.TrueView, CanvasViewport.Fit);
        using var renderer = new SceneRenderer(scene);
        using SKBitmap full = Draw(scene, state, renderer);
        using SKBitmap rewound = Draw(scene, state with { PlaybackCommandCount = 512 }, renderer);
        Assert.NotEqual(CanvasPalette.Light.Background, Pixel(full, scene, 5, 0));
        Assert.Equal(CanvasPalette.Light.Background, Pixel(rewound, scene, 5, 0));
        Assert.Equal(Pixel(full, scene, -5, 0), Pixel(rewound, scene, -5, 0));
    }

    private static StitchTimeline Tape(params StitchBlock[] blocks) => new(new(DocumentMode.ColoredStitch, SourceFormat.Pes)
    {
        Threads = [new("#D64235", ThreadColorOrigin.NativeRgb), new("#315BD4", ThreadColorOrigin.NativeRgb)],
        Blocks = blocks
    });

    private static EmbroideryPlan Plan(params EmbroideryShape[] shapes) => new(20, 20, shapes,
        shapes.Select(shape => new RegionAdvice(shape.Region, shape.Stitch, shape.Stitch, shape.ThreadColor, 1)).ToArray());

    private static EmbroideryShape Shape(int id, string color, IReadOnlyList<DesignPoint> outer,
        IReadOnlyList<IReadOnlyList<DesignPoint>>? holes = null) => new(id, StitchKind.Tatami, color, outer, holes ?? [], 0);

    private static DesignPoint[] Ring(float radius) =>
        [new(-radius, -radius), new(radius, -radius), new(radius, radius), new(-radius, radius)];

    private static SKBitmap Draw(CanvasScene scene, CanvasRenderState state)
    {
        using var renderer = new SceneRenderer(scene);
        return Draw(scene, state, renderer);
    }

    private static SKBitmap Draw(CanvasScene scene, CanvasRenderState state, SceneRenderer renderer)
    {
        var bitmap = new SKBitmap((int)View.Width, (int)View.Height);
        using var canvas = new SKCanvas(bitmap);
        renderer.Draw(canvas, View, state);
        return bitmap;
    }

    private static SKColor Pixel(SKBitmap bitmap, CanvasScene scene, float x, float y)
    {
        CanvasTransform transform = CanvasTransform.Create(scene.Bounds, View, CanvasViewport.Fit);
        return bitmap.GetPixel((int)(x * transform.Scale + transform.Origin.X), (int)(y * transform.Scale + transform.Origin.Y));
    }
}
