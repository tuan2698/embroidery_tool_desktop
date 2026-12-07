using System.Globalization;
using MauTheu.Application;
using MauTheu.Domain;
using MauTheu.Infrastructure;
using Xunit;

namespace MauTheu.Tests;

public sealed class PreviewTests
{
    private const string Plan = """
        {
          "schema_version": 1, "width_mm": 80, "height_mm": 45.2,
          "regions": [{"region": 1, "prediction": "SATIN", "applied": "TATAMI", "color": "#1133AB", "shapes": 1}],
          "shapes": [{"region": 1, "stitch": "TATAMI", "color": "#1133AB", "angle": 35,
                      "outline": [[-20, 10], [10, -10], [20, 20]], "holes": [[[0, 3], [1, 2], [2, 3]]]}]
        }
        """;

    [Theory]
    [InlineData(TargetSoftware.Wilcom, "wilcom")]
    [InlineData(TargetSoftware.PeDesign, "pe-design")]
    public void ProcessArgumentsPreserveUnicodePathAndInvariantNumbers(TargetSoftware app, string cliValue)
    {
        using CultureChange culture = new("vi-VN");
        PreviewRequest request = new("Vải thử 01.svg", app, 80.5m, StitchKind.Tatami, 35.5m);
        var arguments = PythonPreviewEngine.BuildCommand("runner", request).ArgumentList;
        Assert.Equal(new[]
        {
            "-B", "-X", "utf8", Path.Combine("runner", "ve_theu.py"), request.ArtworkPath, "--json-errors",
            "--app", cliValue, "--width-mm", "80.5", "--stitch", "TATAMI", "--plan", "--plan-for-pes", "--fill-angle", "35.5"
        }, arguments.ToArray());
    }

    [Theory]
    [InlineData("Cotton", "0.45")]
    [InlineData("Pique", "0.55")]
    [InlineData("Terry", "0.65")]
    public void ProcessArgumentsIncludeInvariantSeamOverlapWhenFabricIsSelected(string fabricId, string expectedOverlap)
    {
        using CultureChange culture = new("vi-VN");
        FabricPreset fabric = FabricCatalog.TrialPresets.Single(preset => preset.Id == fabricId);
        PreviewRequest request = new("Vải thử 01.svg", TargetSoftware.PeDesign, 80.5m, null, null, fabric);
        var arguments = PythonPreviewEngine.BuildCommand("runner", request).ArgumentList;
        Assert.Equal(new[]
        {
            "-B", "-X", "utf8", Path.Combine("runner", "ve_theu.py"), request.ArtworkPath, "--json-errors",
            "--app", "pe-design", "--width-mm", "80.5", "--stitch", "auto", "--plan", "--plan-for-pes",
            "--seam-overlap-mm", expectedOverlap
        }, arguments.ToArray());
    }

    [Fact]
    public void DecodePreservesOverrideAndHole()
    {
        EmbroideryPlan decoded = PythonPlanContract.Decode(Plan);
        RegionAdvice region = Assert.Single(decoded.Regions);
        EmbroideryShape shape = Assert.Single(decoded.Shapes);
        Assert.Equal(StitchKind.Satin, region.Prediction);
        Assert.Equal(StitchKind.Tatami, region.Applied);
        Assert.Equal(35, shape.AngleDegrees);
        Assert.Equal(new DesignPoint(0, 3), Assert.Single(shape.Holes)[0]);
    }

    [Theory]
    [InlineData("\"schema_version\": 1", "\"schema_version\": 2")]
    [InlineData("\"angle\": 35", "\"angle\": 180")]
    [InlineData("\"shapes\": 1", "\"shapes\": 2")]
    [InlineData("\"regions\": [{", "\"regions\": [null, {")]
    [InlineData("\"shapes\": [{", "\"shapes\": [null, {")]
    [InlineData("[10, -10]", "[10]")]
    [InlineData("\"applied\": \"TATAMI\"", "\"applied\": \"RUN\"")]
    public void InvalidContractFailsBeforeRendering(string before, string after)
    {
        Assert.Throws<InvalidDataException>(() => PythonPlanContract.Decode(Plan.Replace(before, after)));
    }

    [Theory]
    [InlineData(0)]
    [InlineData(401)]
    public void DomainRejectsWidthOutsideLimits(int width)
    {
        Assert.Throws<ArgumentOutOfRangeException>(() => new PreviewRequest("a.png", TargetSoftware.Wilcom, width, null, null));
    }

    [Fact]
    public void RunUsesPathInsteadOfFillAngle()
    {
        Assert.Throws<ArgumentException>(() => new PreviewRequest("a.png", TargetSoftware.PeDesign, 80, StitchKind.Run, 45));
    }

    [Fact]
    public async Task CancelledRequestsNeverStartEngine()
    {
        RecordingEngine engine = new();
        PreviewService service = new(engine);
        using CancellationTokenSource cancellation = new();
        await cancellation.CancelAsync();
        await Assert.ThrowsAnyAsync<OperationCanceledException>(async () =>
            await service.AnalyzeAsync("a.png", TargetSoftware.PeDesign, 80, null, null, cancellation.Token));
        Assert.False(engine.Called);
    }

    private sealed class RecordingEngine : IPreviewEngine
    {
        public bool Called { get; private set; }
        public Task<EmbroideryPlan> AnalyzeAsync(PreviewRequest request, CancellationToken cancellationToken)
        {
            Called = true;
            return Task.FromResult(PythonPlanContract.Decode(Plan));
        }
    }

    private sealed class CultureChange : IDisposable
    {
        private readonly CultureInfo prior = CultureInfo.CurrentCulture;
        public CultureChange(string name) => CultureInfo.CurrentCulture = CultureInfo.GetCultureInfo(name);
        public void Dispose() => CultureInfo.CurrentCulture = prior;
    }
}
