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

    [PythonFact]
    public async Task CorruptImageReturnsRunnerError()
    {
        string temp = Directory.CreateTempSubdirectory("mau-theu-phase1-").FullName;
        try
        {
            string image = Path.Combine(temp, "Ảnh hỏng.png");
            await File.WriteAllTextAsync(image, "Not a PNG.");
            using CancellationTokenSource timeout = new(TimeSpan.FromSeconds(30));
            InvalidOperationException error = await Assert.ThrowsAsync<InvalidOperationException>(() =>
                CreateService().AnalyzeAsync(image, TargetSoftware.PeDesign, 80, null, null, timeout.Token));
            Assert.Contains("Ảnh hỏng.png", error.Message);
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

    private static PreviewService CreateService()
    {
        string runner = Path.GetFullPath(Environment.GetEnvironmentVariable(RunnerVariable)!);
        return new PreviewService(new PythonPreviewEngine(runner, ResolvePython(runner)));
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
