using Avalonia;
using MauTheu.Application;
using MauTheu.Desktop.Playback;
using MauTheu.Desktop.Rendering;
using MauTheu.Domain;
using MauTheu.Infrastructure;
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

    [Theory]
    [InlineData(ThreadColorOrigin.NativeRgb)]
    [InlineData(ThreadColorOrigin.Assigned)]
    public void KnownRgbWinsOverTheDisplayHintAndPaletteInTrueView(ThreadColorOrigin origin)
    {
        EmbroideryThread known = new("#D347AF", origin, DisplayRgb: "#39AA24");
        EmbroideryDocument document = HorizontalStops([known]);
        var timeline = new StitchTimeline(document);
        Assert.Equal("#D347AF", StitchDisplayColor.Resolve(known, 0));
        Assert.False(Assert.Single(timeline.Stops).IsTemporary);
        Assert.Equal("#39AA24", StitchDisplayColor.Resolve(new(null, DisplayRgb: "#39AA24"), 0));
        CanvasScene scene = CanvasScene.Create(timeline: timeline);
        using SKBitmap image = Draw(scene, new(CanvasViewMode.TrueView, CanvasViewport.Fit));
        SKColor swatch = Pixel(image, scene, 4, 0);
        Assert.True(swatch.Red > swatch.Green + 40 && swatch.Blue > swatch.Green + 40, swatch.ToString());
    }

    [Fact]
    public void ObjectTrueViewDrawsSelectedRegionOutlineWithoutAffectingImportedStitchFiles()
    {
        EmbroideryPlan plan = Plan(Shape(1, "#C02D36", Ring(8)));
        StitchTimeline tape = Tape(new StitchBlock(0,
            [new(-5, 0, StitchCommand.Jump), new(5, 0, StitchCommand.Stitch), new(5, 0, StitchCommand.End)]));

        CanvasScene objectScene = CanvasScene.Create(plan, timeline: tape);
        using SKBitmap unselected = Draw(objectScene, new(CanvasViewMode.TrueView, CanvasViewport.Fit, SelectedRegionId: null));
        using SKBitmap selected = Draw(objectScene, new(CanvasViewMode.TrueView, CanvasViewport.Fit, SelectedRegionId: 1));
        Assert.NotEqual(Pixel(unselected, objectScene, 8, 0), Pixel(selected, objectScene, 8, 0));

        // Imported stitch scene (no ObjectPlan) ignores SelectedRegionId cleanly
        CanvasScene importedScene = CanvasScene.Create(timeline: tape);
        using SKBitmap importedPlain = Draw(importedScene, new(CanvasViewMode.TrueView, CanvasViewport.Fit, SelectedRegionId: null));
        using SKBitmap importedWithId = Draw(importedScene, new(CanvasViewMode.TrueView, CanvasViewport.Fit, SelectedRegionId: 1));
        Assert.Equal(Pixel(importedPlain, importedScene, 5, 0), Pixel(importedWithId, importedScene, 5, 0));
    }

    [DesktopRenderCodecFact]
    public async Task ImportedDstWithoutSidecarsUsesStopSwatchesInTrueViewAndSplitWithoutAssigningRgb()
    {
        DirectoryInfo temp = Directory.CreateTempSubdirectory("desktop-render-dst-");
        await using var worker = new PersistentPythonWorker(new PythonWorkerOptions(
            Environment.GetEnvironmentVariable("MAUTHEU_PHASE1_RUNNER")!,
            Environment.GetEnvironmentVariable("MAUTHEU_PHASE1_PYTHON")) { EnableOneShotFallback = false });
        var codec = new PersistentPythonEmbroideryCodec(worker);
        try
        {
            string path = Path.Combine(temp.FullName, "unknown.dst");
            string[] expected = ["#2563EB", "#DC2626", "#16A34A", "#D97706", "#7C3AED", "#0891B2"];
            EmbroideryDocument seed = HorizontalStops(expected.Select(_ => new EmbroideryThread(null)).ToArray());
            var files = await codec.ExportAsync(seed, path, new(), CancellationToken.None);
            Assert.Equal(path, Assert.Single(files.Paths));
            Assert.False(File.Exists(Path.ChangeExtension(path, ".edr")));
            Assert.False(File.Exists(Path.ChangeExtension(path, ".inf")));
            EmbroideryDocument imported = await codec.ImportAsync(path, CancellationToken.None);
            var timeline = new StitchTimeline(imported);
            Assert.Equal(expected, timeline.Stops.Select(stop => stop.DisplayRgb));
            Assert.All(timeline.Commands, command => Assert.Equal(StitchPhase.Unknown, command.Phase));

            CanvasScene scene = CanvasScene.Create(timeline: timeline);
            CanvasRenderState trueView = new(CanvasViewMode.TrueView, CanvasViewport.Fit);
            using SKBitmap image = Draw(scene, trueView);
            using SKBitmap split = Draw(scene, trueView with { Mode = CanvasViewMode.Split, SplitPosition = 0.1 });
            EmbroideryDocument known = imported with
            {
                Threads = expected.Select(color => new EmbroideryThread(color, ThreadColorOrigin.Assigned)).ToArray()
            };
            CanvasScene reference = CanvasScene.Create(timeline: new(known));
            using SKBitmap referenceImage = Draw(reference, trueView);
            for (int stop = 0; stop < expected.Length; stop++)
            {
                SKColor pixel = Pixel(image, scene, 4, stop * 2);
                Assert.NotEqual(CanvasPalette.Light.Background, pixel);
                Assert.Equal(Pixel(referenceImage, reference, 4, stop * 2), pixel);
                Assert.Equal(pixel, Pixel(split, scene, 4, stop * 2));
            }

            var projectStore = new ZipEmbroideryProjectStore();
            string projectPath = Path.Combine(temp.FullName, "roundtrip.mtheu");
            await projectStore.SaveAsync(imported, projectPath, false, CancellationToken.None);
            EmbroideryDocument reopened = await projectStore.LoadAsync(projectPath, CancellationToken.None);
            Assert.All(reopened.Threads, thread => { Assert.Null(thread.Rgb); Assert.Null(thread.DisplayRgb); });
            string exportPath = Path.Combine(temp.FullName, "color-export.dst");
            var error = await Assert.ThrowsAsync<EmbroideryCodecException>(() => codec.ExportAsync(imported, exportPath,
                new(Sidecar: CompanionColors.Edr), CancellationToken.None));
            Assert.Contains(error.Warnings, warning => warning.Contains("no assigned RGB", StringComparison.Ordinal));
            Assert.False(File.Exists(exportPath));
            Assert.False(File.Exists(Path.ChangeExtension(exportPath, ".edr")));
        }
        finally { temp.Delete(recursive: true); }
    }

    private static EmbroideryDocument HorizontalStops(IReadOnlyList<EmbroideryThread> threads)
    {
        var blocks = new StitchBlock[threads.Count];
        for (int stop = 0; stop < blocks.Length; stop++)
        {
            decimal y = stop * 2;
            var commands = new List<StitchPoint>();
            if (stop > 0) commands.Add(new(8, y - 2, StitchCommand.ColorChange));
            commands.AddRange([new(0, y, StitchCommand.Jump), new(8, y, StitchCommand.Stitch)]);
            if (stop == blocks.Length - 1) commands.Add(new(8, y, StitchCommand.End));
            blocks[stop] = new(stop, commands);
        }
        return new(DocumentMode.IndustrialStitch, SourceFormat.Dst) { Threads = threads, Blocks = blocks };
    }

    private sealed class DesktopRenderCodecFactAttribute : FactAttribute
    {
        public DesktopRenderCodecFactAttribute()
        {
            if (string.IsNullOrWhiteSpace(Environment.GetEnvironmentVariable("MAUTHEU_PHASE1_RUNNER")))
                Skip = "Set MAUTHEU_PHASE1_RUNNER to exercise the real DST codec fixture.";
        }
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
