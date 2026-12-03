using MauTheu.Application;
using MauTheu.Domain;
using MauTheu.Infrastructure;
using Xunit;

namespace MauTheu.Tests;

public sealed class PythonIntegrationTests
{
    private const string FixturePng = "vi_du.png";
    private const string FixtureSvg = "vi_du.svg";
    private const string RunnerVariable = "MAUTHEU_PHASE1_RUNNER";
    private const string PythonVariable = "MAUTHEU_PHASE1_PYTHON";

    [PythonTheory]
    [InlineData(TargetSoftware.Wilcom, FixturePng)]
    [InlineData(TargetSoftware.PeDesign, FixturePng)]
    [InlineData(TargetSoftware.Wilcom, FixtureSvg)]
    [InlineData(TargetSoftware.PeDesign, FixtureSvg)]
    public async Task PreviewServiceAnalyzesRealArtwork(TargetSoftware software, string fixture)
    {
        string image = Path.Combine(AppContext.BaseDirectory, "fixtures", fixture);
        using CancellationTokenSource timeout = new(TimeSpan.FromSeconds(30));
        PreviewService service = CreateService();
        EmbroideryPlan automatic = await service.AnalyzeAsync(image, software, 80, null, null, timeout.Token);
        Assert.Equal(80, automatic.WidthMm);
        Assert.True(automatic.HeightMm > 0);
        Assert.Equal(3, automatic.Regions.Count);
        Assert.NotEmpty(automatic.Shapes);
        Assert.False(automatic.Simplified);

        EmbroideryPlan overridden = await service.AnalyzeAsync(image, software, 80, StitchKind.Tatami, 35,
                                                               timeout.Token);
        Assert.Equal(automatic.Regions.Select(region => region.Prediction),
                     overridden.Regions.Select(region => region.Prediction));
        Assert.All(overridden.Shapes, shape =>
        {
            Assert.Equal(StitchKind.Tatami, shape.Stitch);
            Assert.Equal(35, shape.AngleDegrees);
        });
        if (fixture == FixtureSvg)
        {
            EmbroideryShape[] green = overridden.Shapes.Where(shape => shape.ThreadColor == "#10744B").ToArray();
            if (software == TargetSoftware.Wilcom)
                Assert.Single(Assert.Single(green).Holes);
            else
            {
                Assert.Equal(2, green.Length);
                Assert.All(green, shape => Assert.Empty(shape.Holes));
            }
        }
    }

    [PythonTheory]
    [InlineData(TargetSoftware.Wilcom)]
    [InlineData(TargetSoftware.PeDesign)]
    public async Task DetailedPngReturnsSimplifiedPreview(TargetSoftware software)
    {
        string image = Path.Combine(AppContext.BaseDirectory, "fixtures", "nhieu-chi-tiet.png");
        using CancellationTokenSource timeout = new(TimeSpan.FromSeconds(30));
        EmbroideryPlan plan = await CreateService().AnalyzeAsync(image, software, 80, null, null, timeout.Token);

        Assert.True(plan.Simplified);
        Assert.Equal(80, plan.WidthMm);
        Assert.InRange(plan.Regions.Count, 2, 150);
        Assert.NotEmpty(plan.Shapes);
    }

    [PythonTheory]
    [InlineData(TargetSoftware.Wilcom, 6)]
    [InlineData(TargetSoftware.PeDesign, 9)]
    public async Task TextureFlattensToTheSameRegionsAsFlatArtwork(TargetSoftware software, int objectCount)
    {
        using CancellationTokenSource timeout = new(TimeSpan.FromSeconds(30));
        PreviewService service = CreateService();
        EmbroideryPlan flat = await AnalyzeFixture(service, software, "mau-phang.png", timeout.Token);
        EmbroideryPlan textured = await AnalyzeFixture(service, software, "mau-co-texture.png", timeout.Token);

        Assert.False(flat.Simplified);
        Assert.True(textured.Simplified);
        Assert.Equal(4, flat.ColorCount);
        Assert.Equal(flat.ColorCount, textured.ColorCount);
        Assert.Equal(6, flat.Regions.Count);
        Assert.Equal(flat.Regions.Count, textured.Regions.Count);
        Assert.Equal(objectCount, textured.Shapes.Count);
        Assert.Equal(flat.Shapes.Count, textured.Shapes.Count);

        // Probe the rendered geometry at the centers of the fixture details, in design millimeters.
        Assert.DoesNotContain(textured.Shapes, shape => Covers(shape, new(-0.7f, 18.5f)));
        Assert.Single(textured.Shapes, shape => Covers(shape, new(0, 7)));
        EmbroideryShape leftEye = Assert.Single(textured.Shapes, shape => Covers(shape, new(-14, -7.3f)));
        EmbroideryShape rightEye = Assert.Single(textured.Shapes, shape => Covers(shape, new(10.7f, -7.3f)));
        Assert.Equal("#2D303D", leftEye.ThreadColor);
        Assert.Equal(leftEye.ThreadColor, rightEye.ThreadColor);
        Assert.NotEqual(leftEye.Region, rightEye.Region);
        Assert.Equal("#F09A9D", Assert.Single(textured.Shapes, shape => Covers(shape, new(-20.5f, 0.8f))).ThreadColor);
        Assert.Equal("#F09A9D", Assert.Single(textured.Shapes, shape => Covers(shape, new(17.4f, 0.8f))).ThreadColor);
        Assert.Equal("#F2C75D", Assert.Single(textured.Shapes, shape => Covers(shape, new(35.5f, 23.8f))).ThreadColor);
    }

    [PythonTheory]
    [InlineData(TargetSoftware.Wilcom)]
    [InlineData(TargetSoftware.PeDesign)]
    public async Task NearColorsShareThreadWithoutJoiningSeparatedRegions(TargetSoftware software)
    {
        using CancellationTokenSource timeout = new(TimeSpan.FromSeconds(30));
        EmbroideryPlan plan = await AnalyzeFixture(CreateService(), software, "mau-gan-mau.png", timeout.Token);

        Assert.Equal(2, plan.ColorCount);
        Assert.Equal(3, plan.Regions.Count);
        Assert.Equal(3, plan.Shapes.Count);
        EmbroideryShape left = Assert.Single(plan.Shapes, shape => Covers(shape, new(-29, 0)));
        EmbroideryShape right = Assert.Single(plan.Shapes, shape => Covers(shape, new(4.4f, 0)));
        Assert.Equal(left.ThreadColor, right.ThreadColor);
        Assert.NotEqual(left.Region, right.Region);
        Assert.DoesNotContain(plan.Shapes, shape => Covers(shape, new(-12, 0)));
    }

    [PythonTheory]
    [InlineData(TargetSoftware.Wilcom)]
    [InlineData(TargetSoftware.PeDesign)]
    public async Task DistinctColorsAndSmallContrastAccentAreKept(TargetSoftware software)
    {
        using CancellationTokenSource timeout = new(TimeSpan.FromSeconds(30));
        EmbroideryPlan plan = await AnalyzeFixture(CreateService(), software, "mau-nhieu-mau.png", timeout.Token);

        Assert.Equal(8, plan.ColorCount);
        Assert.Equal(8, plan.Regions.Count);
        EmbroideryShape accent = Assert.Single(plan.Shapes, shape => Covers(shape, new(-0.15f, -0.37f)));
        Assert.Equal("#20171B", accent.ThreadColor);
    }

    private static Task<EmbroideryPlan> AnalyzeFixture(PreviewService service, TargetSoftware software,
                                                       string name, CancellationToken token)
        => service.AnalyzeAsync(Path.Combine(AppContext.BaseDirectory, "fixtures", name), software, 80, null, null, token);

    private static bool Covers(EmbroideryShape shape, DesignPoint point)
        => shape.Stitch != StitchKind.Run && IsInside(shape.Outline, point)
            && !shape.Holes.Any(hole => IsInside(hole, point));

    private static bool IsInside(IReadOnlyList<DesignPoint> polygon, DesignPoint point)
    {
        bool inside = false;
        DesignPoint previous = polygon[^1];
        foreach (DesignPoint vertex in polygon)
        {
            if ((vertex.Y > point.Y) != (previous.Y > point.Y))
            {
                float intersection = vertex.X + (point.Y - vertex.Y) * (previous.X - vertex.X) / (previous.Y - vertex.Y);
                if (point.X < intersection)
                    inside = !inside;
            }
            previous = vertex;
        }
        return inside;
    }

    [PythonFact]
    public async Task CorruptImageReturnsRunnerError()
    {
        string temp = Directory.CreateTempSubdirectory("mau-theu-phase1-").FullName;
        try
        {
            string image = Path.Combine(temp, "Ảnh hỏng.png");
            await File.WriteAllTextAsync(image, "Not a PNG.");
            using CancellationTokenSource timeout = new(TimeSpan.FromSeconds(30));
            PreviewFailure error = await Assert.ThrowsAsync<PreviewFailure>(() =>
                CreateService().AnalyzeAsync(image, TargetSoftware.PeDesign, 80, null, null, timeout.Token));
            Assert.Equal(PreviewError.ImageUnreadable, error.Code);
            Assert.Equal("Ảnh hỏng.png", error.FileName);
            Assert.Contains("Ảnh hỏng.png", error.Message);
            PreviewFailure sourceError = await Assert.ThrowsAsync<PreviewFailure>(() =>
                CreateEngine().LoadArtworkAsync(image, timeout.Token));
            Assert.Equal(error.Code, sourceError.Code);
        }
        finally
        {
            Directory.Delete(temp, recursive: true);
        }
    }

    [PythonFact]
    public async Task CancellingWhilePythonIsRunningReturnsControl()
    {
        string temp = Directory.CreateTempSubdirectory("mau-theu-phase1-cancel-").FullName;
        string marker = Path.Combine(temp, "started");
        using CancellationTokenSource cancellation = new(TimeSpan.FromSeconds(15));
        Task<EmbroideryPlan>? analysis = null;
        try
        {
            await File.WriteAllTextAsync(Path.Combine(temp, "ve_theu.py"),
                "from pathlib import Path\nimport time\nPath('started').touch()\ntime.sleep(30)\n");
            string image = Path.Combine(AppContext.BaseDirectory, "fixtures", FixturePng);
            string runner = Path.GetFullPath(Environment.GetEnvironmentVariable(RunnerVariable)!);
            PreviewService service = new(new PythonPreviewEngine(temp, ResolvePython(runner)));
            analysis = service.AnalyzeAsync(image, TargetSoftware.PeDesign, 80, null, null, cancellation.Token);
            while (!File.Exists(marker) && !analysis.IsCompleted)
                await Task.Delay(25, cancellation.Token);

            Assert.True(File.Exists(marker), "Python did not start.");
            await cancellation.CancelAsync();
            await Assert.ThrowsAnyAsync<OperationCanceledException>(async () =>
                await analysis.WaitAsync(TimeSpan.FromSeconds(5)));
        }
        finally
        {
            await cancellation.CancelAsync();
            if (analysis is not null)
            {
                try { await analysis; }
                catch (OperationCanceledException) { }
            }
            Directory.Delete(temp, recursive: true);
        }
    }

    [PythonTheory]
    [InlineData(FixturePng)]
    [InlineData(FixtureSvg)]
    [InlineData("mau-phang.png")]
    public async Task SourcePreviewRetainsPngAndRegistersToThePlan(string fixture)
    {
        string image = Path.Combine(AppContext.BaseDirectory, "fixtures", fixture);
        using CancellationTokenSource timeout = new(TimeSpan.FromSeconds(30));
        PythonPreviewEngine engine = CreateEngine();
        ArtworkPreview original = await engine.LoadArtworkAsync(image, timeout.Token);
        Assert.Equal(new byte[] { 137, 80, 78, 71, 13, 10, 26, 10 }, original.Png[..8]);
        int width = System.Buffers.Binary.BinaryPrimitives.ReadInt32BigEndian(original.Png.AsSpan(16, 4));
        int height = System.Buffers.Binary.BinaryPrimitives.ReadInt32BigEndian(original.Png.AsSpan(20, 4));
        EmbroideryPlan plan = await new PreviewService(engine).AnalyzeAsync(image, TargetSoftware.Wilcom,
            80, StitchKind.Tatami, null, timeout.Token);

        float frameAspect = original.Frame.Height * height / (original.Frame.Width * width);
        Assert.InRange(Math.Abs(plan.HeightMm / plan.WidthMm - frameAspect), 0, 0.0001f);
        if (fixture != FixturePng)
            Assert.Contains(plan.Shapes, shape => shape.Holes.Count > 0);
    }

    [PythonFact]
    public async Task ArtworkHeightLimitHasAParameterForLocalizedWidthError()
    {
        string temp = Directory.CreateTempSubdirectory("mau-theu-height-").FullName;
        try
        {
            string tall = Path.Combine(temp, "Ảnh dọc.svg");
            await File.WriteAllTextAsync(tall, """
                <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 200">
                  <rect x="10" y="10" width="80" height="180" fill="red" />
                </svg>
                """);
            using CancellationTokenSource timeout = new(TimeSpan.FromSeconds(30));
            PreviewFailure error = await Assert.ThrowsAsync<PreviewFailure>(() =>
                CreateService().AnalyzeAsync(tall, TargetSoftware.Wilcom, 400, null, null, timeout.Token));
            Assert.Equal(PreviewError.HeightLimit, error.Code);
            Assert.Equal(400, error.Limit);
        }
        finally { Directory.Delete(temp, recursive: true); }
    }

    private static PreviewService CreateService() => new(CreateEngine());

    private static PythonPreviewEngine CreateEngine()
    {
        string runner = Path.GetFullPath(Environment.GetEnvironmentVariable(RunnerVariable)!);
        return new PythonPreviewEngine(runner, ResolvePython(runner));
    }

    private static string ResolvePython(string runner)
    {
        string? python = Environment.GetEnvironmentVariable(PythonVariable);
        return string.IsNullOrWhiteSpace(python) ? Path.Combine(runner, "runtime", "python.exe") : Path.GetFullPath(python);
    }

    private sealed class PythonTheoryAttribute : TheoryAttribute
    {
        public PythonTheoryAttribute()
        {
            if (string.IsNullOrWhiteSpace(Environment.GetEnvironmentVariable(RunnerVariable)))
                Skip = $"Set {RunnerVariable} to run the offline Python integration tests.";
        }
    }

    private sealed class PythonFactAttribute : FactAttribute
    {
        public PythonFactAttribute()
        {
            if (string.IsNullOrWhiteSpace(Environment.GetEnvironmentVariable(RunnerVariable)))
                Skip = $"Set {RunnerVariable} to run the offline Python integration tests.";
        }
    }
}
