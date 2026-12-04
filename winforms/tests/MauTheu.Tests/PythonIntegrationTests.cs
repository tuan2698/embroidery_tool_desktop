using System.Buffers.Binary;
using System.IO.Compression;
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

    [PythonTheory]
    [InlineData(TargetSoftware.PeDesign)]
    [InlineData(TargetSoftware.Wilcom)]
    public async Task ConnectedRingAndBranchHaveOneContinuousSatinRoute(TargetSoftware software)
    {
        string temp = Directory.CreateTempSubdirectory("mau-theu-route-").FullName;
        try
        {
            string path = Path.Combine(temp, "ring.png");
            byte[] image = CreateRgbaCanvas(300, 300);
            FillRect(image, 300, 300, 15, 15, 285, 285, 240, 210, 160, 255);
            StrokeRing(image, 300, 300, 150, 150, 70, 78, 42, 30, 24);
            FillRect(image, 300, 300, 225, 146, 260, 154, 42, 30, 24, 255);
            WritePng(path, 300, 300, image);
            using CancellationTokenSource timeout = new(TimeSpan.FromSeconds(30));
            EmbroideryPlan result = await CreateService().AnalyzeAsync(path, software, 74, null, null, timeout.Token);
            EmbroideryShape border = Assert.Single(result.Shapes, shape => shape.NeedlePath.Count > 0);
            Assert.Equal(StitchKind.Satin, border.Stitch);
            Assert.Single(border.Holes);
            Assert.True(border.NeedlePath.Max(p => p.X) > 27); // branch tip
            Assert.All(border.NeedlePath, p => Assert.True(p.X * p.X + p.Y * p.Y > 300));
            Assert.All(border.NeedlePath.Zip(border.NeedlePath.Skip(1)), pair =>
                Assert.InRange(MathF.Sqrt(MathF.Pow(pair.First.X - pair.Second.X, 2)
                    + MathF.Pow(pair.First.Y - pair.Second.Y, 2)), 0, 7));
        }
        finally { Directory.Delete(temp, recursive: true); }
    }

    [PythonTheory]
    [InlineData(TargetSoftware.PeDesign)]
    [InlineData(TargetSoftware.Wilcom)]
    public async Task CurvedSatinBorderSmoothsRailsShortensInsideTurnsAndLiftsPinchesWithinBounds(TargetSoftware software)
    {
        string temp = Directory.CreateTempSubdirectory("mau-theu-smooth-").FullName;
        try
        {
            string path = Path.Combine(temp, "pinched-ring.png");
            byte[] image = CreateRgbaCanvas(300, 300);
            FillRect(image, 300, 300, 15, 15, 285, 285, 240, 210, 160, 255);
            // Thin ~3.5 px (~0.95 mm at 74 mm width) ring plus a nearby small detail circle separated by a ~3 px gap.
            StrokeRing(image, 300, 300, 150, 150, 70f, 73.5f, 42, 30, 24);
            FillRect(image, 300, 300, 222, 148, 258, 152, 42, 30, 24, 255);
            WritePng(path, 300, 300, image);

            using CancellationTokenSource timeout = new(TimeSpan.FromSeconds(30));
            EmbroideryPlan result = await CreateService().AnalyzeAsync(path, software, 74, null, null, timeout.Token);
            EmbroideryShape border = Assert.Single(result.Shapes, shape => shape.NeedlePath.Count > 0);
            Assert.Equal(StitchKind.Satin, border.Stitch);

            float halfW = result.WidthMm / 2f + 0.05f;
            float halfH = result.HeightMm / 2f + 0.05f;
            Assert.All(border.NeedlePath, p =>
            {
                Assert.InRange(p.X, -halfW, halfW);
                Assert.InRange(p.Y, -halfH, halfH);
            });

            // Collect true satin zig-zag runs (consecutive segments reversing direction).
            List<float> widths = [];
            List<float> innerSteps = [];
            IReadOnlyList<DesignPoint> pts = border.NeedlePath;
            for (int i = 1; i + 2 < pts.Count; i++)
            {
                float vx1 = pts[i].X - pts[i - 1].X, vy1 = pts[i].Y - pts[i - 1].Y;
                float vx2 = pts[i + 1].X - pts[i].X, vy2 = pts[i + 1].Y - pts[i].Y;
                float vx3 = pts[i + 2].X - pts[i + 1].X, vy3 = pts[i + 2].Y - pts[i + 1].Y;
                float l1 = MathF.Sqrt(vx1 * vx1 + vy1 * vy1);
                float l2 = MathF.Sqrt(vx2 * vx2 + vy2 * vy2);
                float l3 = MathF.Sqrt(vx3 * vx3 + vy3 * vy3);
                if (l1 < 0.4f || l2 < 0.4f || l3 < 0.4f) continue;
                float dot12 = (vx1 * vx2 + vy1 * vy2) / (l1 * l2);
                float dot23 = (vx2 * vx3 + vy2 * vy3) / (l2 * l3);
                if (dot12 >= -0.35f || dot23 >= -0.35f) continue;

                float mx = 0.5f * (pts[i - 1].X + pts[i + 1].X);
                float my = 0.5f * (pts[i - 1].Y + pts[i + 1].Y);
                widths.Add(MathF.Sqrt(MathF.Pow(pts[i].X - mx, 2) + MathF.Pow(pts[i].Y - my, 2)));

                float s0 = MathF.Sqrt(MathF.Pow(pts[i + 1].X - pts[i - 1].X, 2) + MathF.Pow(pts[i + 1].Y - pts[i - 1].Y, 2));
                float s1 = MathF.Sqrt(MathF.Pow(pts[i + 2].X - pts[i].X, 2) + MathF.Pow(pts[i + 2].Y - pts[i].Y, 2));
                innerSteps.Add(MathF.Min(s0, s1));
            }
            Assert.NotEmpty(widths);
            widths.Sort();
            float medianWidth = widths[widths.Count / 2];
            Assert.True(medianWidth >= 1.15f, $"Expected pinched satin median >= 1.15 mm, got {medianWidth:F2} mm.");
            Assert.True(innerSteps.Min() >= 0.14f, $"Expected no severe inside bunching (<0.14 mm), got {innerSteps.Min():F3} mm.");
        }
        finally { Directory.Delete(temp, recursive: true); }
    }

    [PythonTheory]
    [InlineData("pes_export", "pes_export.py")]
    [InlineData("pyembroidery", "pyembroidery==1.5.1")]
    public async Task PreviewWorksWithoutOptionalPesModules(string missingModule, string recoveryHint)
    {
        string runner = Path.GetFullPath(Environment.GetEnvironmentVariable(RunnerVariable)!);
        string image = Path.Combine(AppContext.BaseDirectory, "fixtures", FixturePng);
        string temp = Directory.CreateTempSubdirectory("mau-theu-legacy-runner-").FullName;
        using CancellationTokenSource timeout = new(TimeSpan.FromSeconds(30));
        try
        {
            var preview = await Run("--plan", "--app", "pe-design", "--width-mm", "80");
            Assert.True(preview.ExitCode == 0, preview.Error);
            using var plan = System.Text.Json.JsonDocument.Parse(preview.Output);
            Assert.Equal(3, plan.RootElement.GetProperty("regions").GetArrayLength());

            var source = await Run("--source-preview");
            Assert.True(source.ExitCode == 0, source.Error);
            using var artwork = System.Text.Json.JsonDocument.Parse(source.Output);
            Assert.False(string.IsNullOrEmpty(artwork.RootElement.GetProperty("png").GetString()));

            string output = Path.Combine(temp, "requested.pes");
            var export = await Run("--export-pes", output, "--app", "pe-design", "--width-mm", "80", "--json-errors");
            Assert.Equal(1, export.ExitCode);
            using var failure = System.Text.Json.JsonDocument.Parse(export.Output);
            Assert.Equal("pes_export_unavailable", failure.RootElement.GetProperty("code").GetString());
            Assert.Contains(recoveryHint, export.Error);
            Assert.False(File.Exists(output));
        }
        finally
        {
            Directory.Delete(temp, recursive: true);
        }

        async Task<(int ExitCode, string Output, string Error)> Run(params string[] arguments)
        {
            // Block the selected import even when the packaged Python already provides it.
            const string launch = """
                import runpy, sys
                from pathlib import Path
                sys.modules[sys.argv.pop(1)] = None
                script = sys.argv.pop(1)
                sys.path.insert(0, str(Path(script).parent))
                runpy.run_path(script, run_name="__main__")
                """;
            System.Diagnostics.ProcessStartInfo start = new(ResolvePython(runner))
            {
                WorkingDirectory = runner,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                StandardOutputEncoding = System.Text.Encoding.UTF8,
                StandardErrorEncoding = System.Text.Encoding.UTF8,
                UseShellExecute = false,
                CreateNoWindow = true
            };
            foreach (string argument in new[] { "-B", "-X", "utf8", "-c", launch, missingModule,
                                                Path.Combine(runner, "ve_theu.py"), image }.Concat(arguments))
                start.ArgumentList.Add(argument);

            using System.Diagnostics.Process process = System.Diagnostics.Process.Start(start)!;
            Task<string> output = process.StandardOutput.ReadToEndAsync(timeout.Token);
            Task<string> error = process.StandardError.ReadToEndAsync(timeout.Token);
            await process.WaitForExitAsync(timeout.Token);
            return (process.ExitCode, await output, await error);
        }
    }

    [PythonTheory]
    [InlineData(TargetSoftware.PeDesign, "pe-design")]
    [InlineData(TargetSoftware.Wilcom, "wilcom")]
    public async Task ExportPesProducesValidBrotherV6FileMatchingPlanColorsBoundsAndHoles(TargetSoftware software, string appArg)
    {
        string temp = Directory.CreateTempSubdirectory("mau-theu-pes-export-").FullName;
        try
        {
            string svg = Path.Combine(AppContext.BaseDirectory, "fixtures", FixtureSvg);
            string pesPath = Path.Combine(temp, $"out-{appArg}.pes");
            string runner = Path.GetFullPath(Environment.GetEnvironmentVariable(RunnerVariable)!);
            string python = ResolvePython(runner);

            using CancellationTokenSource timeout = new(TimeSpan.FromSeconds(30));
            EmbroideryPlan plan = await CreateService().AnalyzeAsync(svg, software, 80, null, null, timeout.Token);

            System.Diagnostics.ProcessStartInfo start = new(python)
            {
                WorkingDirectory = runner,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                UseShellExecute = false,
                CreateNoWindow = true,
            };
            start.ArgumentList.Add(Path.Combine(runner, "ve_theu.py"));
            start.ArgumentList.Add(svg);
            start.ArgumentList.Add("--width-mm");
            start.ArgumentList.Add("80");
            start.ArgumentList.Add("--app");
            start.ArgumentList.Add(appArg);
            start.ArgumentList.Add("--export-pes");
            start.ArgumentList.Add(pesPath);

            using System.Diagnostics.Process process = System.Diagnostics.Process.Start(start)!;
            string stdout = await process.StandardOutput.ReadToEndAsync(timeout.Token);
            string stderr = await process.StandardError.ReadToEndAsync(timeout.Token);
            await process.WaitForExitAsync(timeout.Token);
            Assert.True(process.ExitCode == 0, $"ve_theu.py --export-pes failed: {stderr}");
            Assert.True(File.Exists(pesPath), "Expected exported PES file to exist.");

            byte[] header = await File.ReadAllBytesAsync(pesPath, timeout.Token);
            Assert.Equal("#PES0060", System.Text.Encoding.ASCII.GetString(header, 0, 8));

            using System.Text.Json.JsonDocument doc = System.Text.Json.JsonDocument.Parse(stdout);
            System.Text.Json.JsonElement pes = doc.RootElement.GetProperty("pes");
            Assert.True(pes.GetProperty("stitches").GetInt32() > 100);
            Assert.Equal(0, pes.GetProperty("zero_len_stitches").GetInt32());
            Assert.True(pes.GetProperty("max_stitch_mm").GetDouble() <= 6.85);
            Assert.InRange(Math.Abs(pes.GetProperty("width_mm").GetDouble() - plan.WidthMm), 0, 1.5);
            Assert.InRange(Math.Abs(pes.GetProperty("height_mm").GetDouble() - plan.HeightMm), 0, 1.5);

            string[] actualBlocks = pes.GetProperty("color_blocks").EnumerateArray().Select(e => e.GetString()!).ToArray();
            Assert.Equal(plan.ColorCount, actualBlocks.Length);
            Assert.Equal(actualBlocks.Length, actualBlocks.Distinct().Count());
        }
        finally { Directory.Delete(temp, recursive: true); }
    }

    [PythonFact]
    public async Task BranchedRunLineArtChainsIntoSingleTrimFreePathAndPesExportMatchesAcrossTargets()
    {
        string temp = Directory.CreateTempSubdirectory("mau-theu-run-chain-").FullName;
        try
        {
            string runner = Path.GetFullPath(Environment.GetEnvironmentVariable(RunnerVariable)!);
            string python = ResolvePython(runner);
            using CancellationTokenSource timeout = new(TimeSpan.FromSeconds(30));

            // 1. Branched 2px thin cross+loop line art should produce 1 chained RUN path with 0 trims in PES.
            string linePath = Path.Combine(temp, "branched-run.png");
            byte[] img = CreateRgbaCanvas(300, 300);
            FillRect(img, 300, 300, 40, 149, 260, 151, 20, 20, 20, 255);
            FillRect(img, 300, 300, 149, 40, 151, 260, 20, 20, 20, 255);
            FillRect(img, 300, 300, 90, 90, 210, 92, 20, 20, 20, 255);
            FillRect(img, 300, 300, 90, 90, 92, 151, 20, 20, 20, 255);
            WritePng(linePath, 300, 300, img);

            string runPes = Path.Combine(temp, "branched-run.pes");
            System.Diagnostics.ProcessStartInfo runStart = new(python)
            {
                WorkingDirectory = runner,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                UseShellExecute = false,
                CreateNoWindow = true,
            };
            foreach (string arg in new[] { Path.Combine(runner, "ve_theu.py"), linePath, "--width-mm", "80", "--app", "wilcom", "--export-pes", runPes })
                runStart.ArgumentList.Add(arg);
            using System.Diagnostics.Process pRun = System.Diagnostics.Process.Start(runStart)!;
            string runOut = await pRun.StandardOutput.ReadToEndAsync(timeout.Token);
            string runErr = await pRun.StandardError.ReadToEndAsync(timeout.Token);
            await pRun.WaitForExitAsync(timeout.Token);
            Assert.True(pRun.ExitCode == 0, $"Branched RUN export failed: {runErr}");
            using (System.Text.Json.JsonDocument doc = System.Text.Json.JsonDocument.Parse(runOut))
            {
                System.Text.Json.JsonElement pes = doc.RootElement.GetProperty("pes");
                Assert.Equal(0, pes.GetProperty("trims").GetInt32());
                Assert.Equal(0, pes.GetProperty("zero_len_stitches").GetInt32());
                Assert.Single(pes.GetProperty("color_blocks").EnumerateArray());
            }

            // 2. PE-DESIGN --export-pes does not inherit GUI hole-splitting (matches Wilcom stitch/trim count on vi_du.svg).
            string svg = Path.Combine(AppContext.BaseDirectory, "fixtures", FixtureSvg);
            int[] trimsByTarget = new int[2];
            int[] stitchesByTarget = new int[2];
            string[] apps = ["pe-design", "wilcom"];
            for (int i = 0; i < apps.Length; i++)
            {
                string outPes = Path.Combine(temp, $"vidu-{apps[i]}.pes");
                System.Diagnostics.ProcessStartInfo start = new(python)
                {
                    WorkingDirectory = runner,
                    RedirectStandardOutput = true,
                    RedirectStandardError = true,
                    UseShellExecute = false,
                    CreateNoWindow = true,
                };
                foreach (string arg in new[] { Path.Combine(runner, "ve_theu.py"), svg, "--width-mm", "80", "--app", apps[i], "--export-pes", outPes })
                    start.ArgumentList.Add(arg);
                using System.Diagnostics.Process proc = System.Diagnostics.Process.Start(start)!;
                string stdout = await proc.StandardOutput.ReadToEndAsync(timeout.Token);
                string stderr = await proc.StandardError.ReadToEndAsync(timeout.Token);
                await proc.WaitForExitAsync(timeout.Token);
                Assert.True(proc.ExitCode == 0, $"vi_du {apps[i]} export failed: {stderr}");
                using System.Text.Json.JsonDocument doc = System.Text.Json.JsonDocument.Parse(stdout);
                System.Text.Json.JsonElement pes = doc.RootElement.GetProperty("pes");
                trimsByTarget[i] = pes.GetProperty("trims").GetInt32();
                stitchesByTarget[i] = pes.GetProperty("stitches").GetInt32();
                Assert.Equal(0, pes.GetProperty("zero_len_stitches").GetInt32());
            }
            Assert.Equal(trimsByTarget[1], trimsByTarget[0]);
            Assert.Equal(stitchesByTarget[1], stitchesByTarget[0]);
        }
        finally { Directory.Delete(temp, recursive: true); }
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

    [PythonTheory]
    [InlineData(TargetSoftware.Wilcom)]
    [InlineData(TargetSoftware.PeDesign)]
    public async Task AntialiasedTouchingEdgesAndDownsamplingDoNotCreateHaloColors(TargetSoftware software)
    {
        string temp = Directory.CreateTempSubdirectory("mau-theu-aa-").FullName;
        try
        {
            using CancellationTokenSource timeout = new(TimeSpan.FromSeconds(60));
            PreviewService service = CreateService();

            // 1. Red circle touching Yellow square with 2px antialiased orange edge + separate real Orange circle.
            string threeColor = Path.Combine(temp, "red-yellow-orange-aa.png");
            byte[] ryo = CreateRgbaCanvas(600, 400);
            FillRect(ryo, 600, 400, 20, 20, 360, 380, 0xFA, 0xE6, 0x1E, 0xFF);
            FillAntialiasedCircle(ryo, 600, 400, 190, 200, 100, 0xE6, 0x14, 0x14);
            FillAntialiasedCircle(ryo, 600, 400, 490, 200, 80, 0xF0, 0x7D, 0x19);
            WritePng(threeColor, 600, 400, ryo);

            EmbroideryPlan ryoPlan = await service.AnalyzeAsync(threeColor, software, 80, null, null, timeout.Token);
            Assert.False(ryoPlan.Simplified);
            Assert.Equal(3, ryoPlan.ColorCount);
            Assert.Equal(3, ryoPlan.Regions.Count);

            // 2. High-res (>1200px) crisp 2-color PNG downsampled by decode_artwork (INTER_AREA).
            string hiRes = Path.Combine(temp, "hires-2color.png");
            byte[] hi = CreateRgbaCanvas(1600, 1600);
            FillRect(hi, 1600, 1600, 100, 100, 1500, 1500, 0x11, 0x44, 0xAA, 0xFF);
            FillAntialiasedCircle(hi, 1600, 1600, 800, 800, 400, 0xDD, 0x22, 0x22, antiAliased: false);
            WritePng(hiRes, 1600, 1600, hi);

            EmbroideryPlan hiPlan = await service.AnalyzeAsync(hiRes, software, 80, null, null, timeout.Token);
            Assert.False(hiPlan.Simplified);
            Assert.Equal(2, hiPlan.ColorCount);
            Assert.Equal(2, hiPlan.Regions.Count);

            // 3. Antialiased SVG with Black touching White + separate Gray + transparent hole.
            string svgPath = Path.Combine(temp, "bwg-hole.svg");
            await File.WriteAllTextAsync(svgPath, """
                <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 200">
                  <path fill-rule="evenodd" fill="#FFFFFF" d="M10,10 H170 V190 H10 Z M90,75 a25,25 0 1,0 0,50 a25,25 0 1,0 0,-50 Z"/>
                  <path fill-rule="evenodd" fill="#101010" d="M90,45 a55,55 0 1,0 0,110 a55,55 0 1,0 0,-110 Z M90,75 a25,25 0 1,0 0,50 a25,25 0 1,0 0,-50 Z"/>
                  <circle cx="235" cy="100" r="45" fill="#808080"/>
                </svg>
                """);

            EmbroideryPlan svgPlan = await service.AnalyzeAsync(svgPath, software, 80, null, null, timeout.Token);
            Assert.False(svgPlan.Simplified);
            Assert.Equal(3, svgPlan.ColorCount);
            Assert.Equal(3, svgPlan.Regions.Count);
            // Center of the transparent hole at x=90 out of [10..280] -> design x = ((90 - 145) / 270) * 80 ≈ -16.3 mm.
            Assert.DoesNotContain(svgPlan.Shapes, shape => Covers(shape, new(-16.3f, 0)));
        }
        finally { Directory.Delete(temp, recursive: true); }
    }

    [PythonTheory]
    [InlineData(TargetSoftware.Wilcom)]
    [InlineData(TargetSoftware.PeDesign)]
    public async Task EdgeCleanupPreservesFineDetailsHolesSubtleColorsAndOpaqueBackgrounds(TargetSoftware software)
    {
        string temp = Directory.CreateTempSubdirectory("mau-theu-details-").FullName;
        try
        {
            using CancellationTokenSource timeout = new(TimeSpan.FromSeconds(60));
            PreviewService service = CreateService();

            // 1. Thin 2px dark outline between touching Red and Blue + transparent center hole.
            string outlined = Path.Combine(temp, "thin-outline-hole.png");
            byte[] outlineImg = CreateRgbaCanvas(400, 400);
            FillRect(outlineImg, 400, 400, 20, 20, 380, 380, 0x11, 0x44, 0xAA, 0xFF);
            FillAntialiasedCircle(outlineImg, 400, 400, 200, 200, 110, 0xDD, 0x22, 0x22);
            StrokeRing(outlineImg, 400, 400, 200, 200, 109, 111, 0x14, 0x14, 0x14);
            PunchTransparentCircle(outlineImg, 400, 400, 200, 200, 35);
            WritePng(outlined, 400, 400, outlineImg);

            EmbroideryPlan outlinePlan = await service.AnalyzeAsync(outlined, software, 80, null, null, timeout.Token);
            Assert.False(outlinePlan.Simplified);
            Assert.Equal(3, outlinePlan.ColorCount);
            Assert.Contains(outlinePlan.Regions, region => region.ThreadColor == "#141414");
            Assert.DoesNotContain(outlinePlan.Shapes, shape => Covers(shape, new(0, 0)));

            // 2. Subtle touching colors (cream #F5EED8 vs beige #DFD1B4, delta-E ~ 9) remain distinct.
            string subtle = Path.Combine(temp, "subtle-colors.png");
            byte[] subImg = CreateRgbaCanvas(400, 400);
            FillRect(subImg, 400, 400, 20, 20, 200, 380, 0xF5, 0xEE, 0xD8, 0xFF);
            FillRect(subImg, 400, 400, 200, 20, 380, 380, 0xDF, 0xD1, 0xB4, 0xFF);
            WritePng(subtle, 400, 400, subImg);

            EmbroideryPlan subtlePlan = await service.AnalyzeAsync(subtle, software, 80, null, null, timeout.Token);
            Assert.False(subtlePlan.Simplified);
            Assert.Equal(2, subtlePlan.ColorCount);
            Assert.Equal(2, subtlePlan.Regions.Count);

            // 3. Opaque white-background PNG with antialiased red circle does not leave a pink halo color.
            string opaqueBg = Path.Combine(temp, "white-bg-aa.png");
            byte[] wbgImg = CreateRgbaCanvas(400, 400);
            FillRect(wbgImg, 400, 400, 0, 0, 400, 400, 0xFF, 0xFF, 0xFF, 0xFF);
            FillAntialiasedCircle(wbgImg, 400, 400, 200, 200, 110, 0xDD, 0x22, 0x22);
            WritePng(opaqueBg, 400, 400, wbgImg);

            EmbroideryPlan wbgPlan = await service.AnalyzeAsync(opaqueBg, software, 80, null, null, timeout.Token);
            Assert.False(wbgPlan.Simplified);
            Assert.Equal(1, wbgPlan.ColorCount);
            Assert.Single(wbgPlan.Regions);
        }
        finally { Directory.Delete(temp, recursive: true); }
    }

    [PythonTheory]
    [InlineData(TargetSoftware.Wilcom)]
    [InlineData(TargetSoftware.PeDesign)]
    public async Task ContrastingFineDetailSurvivesWideGradientWhenProvisionalClustersFill(TargetSoftware software)
    {
        string temp = Directory.CreateTempSubdirectory("mau-theu-p2-grad-").FullName;
        try
        {
            using CancellationTokenSource timeout = new(TimeSpan.FromSeconds(60));
            PreviewService service = CreateService();

            // Wide smooth gradient (>250 distinct interior Lab shades, filling all 12 provisional clusters and
            // producing 13 pre-cap groups to exercise the 12-color palette cap) with a 2px red (#DD2222) line.
            string gradientPath = Path.Combine(temp, "gradient-2px-detail.png");
            byte[] grad = CreateRgbaCanvas(400, 400);
            for (int y = 20; y < 380; y++)
            for (int x = 20; x < 380; x++)
            {
                float t = (x - 20) / 359f;
                int offset = (y * 400 + x) * 4;
                if (t < 0.5f)
                {
                    float u = t * 2f;
                    grad[offset] = (byte)Math.Round(255 * (1 - u) + 64 * u);
                    grad[offset + 1] = (byte)Math.Round(249 * (1 - u) + 208 * u);
                    grad[offset + 2] = (byte)Math.Round(208 * (1 - u) + 232 * u);
                }
                else
                {
                    float u = (t - 0.5f) * 2f;
                    grad[offset] = (byte)Math.Round(64 * (1 - u) + 16 * u);
                    grad[offset + 1] = (byte)Math.Round(208 * (1 - u) + 32 * u);
                    grad[offset + 2] = (byte)Math.Round(232 * (1 - u) + 120 * u);
                }
                grad[offset + 3] = 255;
            }
            FillRect(grad, 400, 400, 70, 199, 330, 201, 0xDD, 0x22, 0x22, 0xFF);
            WritePng(gradientPath, 400, 400, grad);

            EmbroideryPlan gradPlan = await service.AnalyzeAsync(gradientPath, software, 80, null, null, timeout.Token);
            Assert.Equal(12, gradPlan.ColorCount);
            Assert.True(gradPlan.Simplified);
            RegionAdvice redDetail = Assert.Single(gradPlan.Regions, region => region.ThreadColor == "#DD2222");
            AssertHorizontalDetailSpan(gradPlan, redDetail.Region, minSpanMm: 50f);
        }
        finally { Directory.Delete(temp, recursive: true); }
    }

    [PythonTheory]
    [InlineData(TargetSoftware.Wilcom)]
    [InlineData(TargetSoftware.PeDesign)]
    public async Task ContrastingFineDetailSurvivesLightNoiseWhenProvisionalClustersFill(TargetSoftware software)
    {
        string temp = Directory.CreateTempSubdirectory("mau-theu-p2-noise-").FullName;
        try
        {
            using CancellationTokenSource timeout = new(TimeSpan.FromSeconds(60));
            PreviewService service = CreateService();

            // Deterministic light-noise cream fill (>20 distinct interior Lab shades within delta-E <= 5,
            // filling all 12 provisional clusters before near-duplicate merging) with a 2px dark (#141414) line.
            string noisePath = Path.Combine(temp, "light-noise-2px-detail.png");
            byte[] noise = CreateRgbaCanvas(400, 400);
            for (int y = 20; y < 380; y++)
            for (int x = 20; x < 380; x++)
            {
                int v = ((x / 3) * 7 + (y / 3) * 13) % 11 - 5;
                int d = ((x / 5) + (y / 5)) % 3 - 1;
                int offset = (y * 400 + x) * 4;
                noise[offset] = (byte)(240 + v);
                noise[offset + 1] = (byte)(230 + v + d);
                noise[offset + 2] = (byte)(210 + v);
                noise[offset + 3] = 255;
            }
            FillRect(noise, 400, 400, 70, 199, 330, 201, 0x14, 0x14, 0x14, 0xFF);
            WritePng(noisePath, 400, 400, noise);

            EmbroideryPlan noisePlan = await service.AnalyzeAsync(noisePath, software, 80, null, null, timeout.Token);
            Assert.False(noisePlan.Simplified);
            Assert.Equal(2, noisePlan.ColorCount);
            Assert.Equal(2, noisePlan.Regions.Count);
            RegionAdvice darkDetail = Assert.Single(noisePlan.Regions, region => region.ThreadColor == "#141414");
            AssertHorizontalDetailSpan(noisePlan, darkDetail.Region, minSpanMm: 50f);
        }
        finally { Directory.Delete(temp, recursive: true); }
    }

    private static void AssertHorizontalDetailSpan(EmbroideryPlan plan, int regionId, float minSpanMm)
    {
        DesignPoint[] points = plan.Shapes
            .Where(shape => shape.Region == regionId)
            .SelectMany(shape => shape.Outline)
            .ToArray();
        Assert.NotEmpty(points);
        float minX = points.Min(point => point.X);
        float maxX = points.Max(point => point.X);
        float minY = points.Min(point => point.Y);
        float maxY = points.Max(point => point.Y);
        Assert.True(maxX - minX >= minSpanMm, $"Expected detail span >= {minSpanMm} mm, got {maxX - minX:F2} mm.");
        Assert.InRange(minY, -2f, 2f);
        Assert.InRange(maxY, -2f, 2f);
    }

    private static byte[] CreateRgbaCanvas(int width, int height) => new byte[width * height * 4];

    private static void FillRect(byte[] rgba, int width, int height, int x0, int y0, int x1, int y1,
        byte r, byte g, byte b, byte a)
    {
        for (int y = Math.Max(0, y0); y < Math.Min(height, y1); y++)
        for (int x = Math.Max(0, x0); x < Math.Min(width, x1); x++)
        {
            int offset = (y * width + x) * 4;
            rgba[offset] = r;
            rgba[offset + 1] = g;
            rgba[offset + 2] = b;
            rgba[offset + 3] = a;
        }
    }

    private static void FillAntialiasedCircle(byte[] rgba, int width, int height, float cx, float cy, float radius,
        byte r, byte g, byte b, bool antiAliased = true)
    {
        int x0 = Math.Max(0, (int)Math.Floor(cx - radius - 2));
        int x1 = Math.Min(width, (int)Math.Ceiling(cx + radius + 2));
        int y0 = Math.Max(0, (int)Math.Floor(cy - radius - 2));
        int y1 = Math.Min(height, (int)Math.Ceiling(cy + radius + 2));
        for (int y = y0; y < y1; y++)
        for (int x = x0; x < x1; x++)
        {
            float dist = MathF.Sqrt((x - cx) * (x - cx) + (y - cy) * (y - cy));
            float coverage = antiAliased ? Math.Clamp(radius + 1f - dist, 0f, 1f) : (dist <= radius ? 1f : 0f);
            if (coverage <= 0f) continue;
            int offset = (y * width + x) * 4;
            if (rgba[offset + 3] == 0)
            {
                rgba[offset] = r;
                rgba[offset + 1] = g;
                rgba[offset + 2] = b;
                rgba[offset + 3] = (byte)Math.Round(coverage * 255);
            }
            else
            {
                rgba[offset] = (byte)Math.Round(rgba[offset] * (1 - coverage) + r * coverage);
                rgba[offset + 1] = (byte)Math.Round(rgba[offset + 1] * (1 - coverage) + g * coverage);
                rgba[offset + 2] = (byte)Math.Round(rgba[offset + 2] * (1 - coverage) + b * coverage);
                rgba[offset + 3] = 255;
            }
        }
    }

    private static void StrokeRing(byte[] rgba, int width, int height, float cx, float cy, float innerRadius,
        float outerRadius, byte r, byte g, byte b)
    {
        int x0 = Math.Max(0, (int)Math.Floor(cx - outerRadius - 2));
        int x1 = Math.Min(width, (int)Math.Ceiling(cx + outerRadius + 2));
        int y0 = Math.Max(0, (int)Math.Floor(cy - outerRadius - 2));
        int y1 = Math.Min(height, (int)Math.Ceiling(cy + outerRadius + 2));
        for (int y = y0; y < y1; y++)
        for (int x = x0; x < x1; x++)
        {
            float dist = MathF.Sqrt((x - cx) * (x - cx) + (y - cy) * (y - cy));
            if (dist < innerRadius || dist > outerRadius) continue;
            int offset = (y * width + x) * 4;
            rgba[offset] = r;
            rgba[offset + 1] = g;
            rgba[offset + 2] = b;
            rgba[offset + 3] = 255;
        }
    }

    private static void PunchTransparentCircle(byte[] rgba, int width, int height, float cx, float cy, float radius)
    {
        int x0 = Math.Max(0, (int)Math.Floor(cx - radius - 1));
        int x1 = Math.Min(width, (int)Math.Ceiling(cx + radius + 1));
        int y0 = Math.Max(0, (int)Math.Floor(cy - radius - 1));
        int y1 = Math.Min(height, (int)Math.Ceiling(cy + radius + 1));
        for (int y = y0; y < y1; y++)
        for (int x = x0; x < x1; x++)
        {
            float dist = MathF.Sqrt((x - cx) * (x - cx) + (y - cy) * (y - cy));
            if (dist > radius) continue;
            int offset = (y * width + x) * 4;
            rgba[offset] = rgba[offset + 1] = rgba[offset + 2] = rgba[offset + 3] = 0;
        }
    }

    private static void WritePng(string path, int width, int height, byte[] rgba)
    {
        using MemoryStream output = new();
        output.Write([137, 80, 78, 71, 13, 10, 26, 10]);

        byte[] ihdr = new byte[13];
        BinaryPrimitives.WriteInt32BigEndian(ihdr.AsSpan(0, 4), width);
        BinaryPrimitives.WriteInt32BigEndian(ihdr.AsSpan(4, 4), height);
        ihdr[8] = 8; // 8-bit
        ihdr[9] = 6; // RGBA
        WriteChunk(output, "IHDR"u8, ihdr);

        byte[] raw = new byte[height * (width * 4 + 1)];
        int stride = width * 4;
        for (int y = 0; y < height; y++)
            Buffer.BlockCopy(rgba, y * stride, raw, y * (stride + 1) + 1, stride);
        using MemoryStream compressed = new();
        using (ZLibStream zlib = new(compressed, CompressionLevel.Fastest, leaveOpen: true))
            zlib.Write(raw, 0, raw.Length);
        WriteChunk(output, "IDAT"u8, compressed.ToArray());
        WriteChunk(output, "IEND"u8, []);
        File.WriteAllBytes(path, output.ToArray());
    }

    private static void WriteChunk(Stream stream, ReadOnlySpan<byte> type, byte[] data)
    {
        Span<byte> header = stackalloc byte[8];
        BinaryPrimitives.WriteInt32BigEndian(header[..4], data.Length);
        type.CopyTo(header[4..]);
        stream.Write(header);
        stream.Write(data);

        uint crc = 0xFFFFFFFFu;
        foreach (byte b in type) crc = UpdateCrc(crc, b);
        foreach (byte b in data) crc = UpdateCrc(crc, b);
        Span<byte> checksum = stackalloc byte[4];
        BinaryPrimitives.WriteUInt32BigEndian(checksum, ~crc);
        stream.Write(checksum);
    }

    private static uint UpdateCrc(uint crc, byte value)
    {
        crc ^= value;
        for (int bit = 0; bit < 8; bit++)
            crc = (crc & 1) != 0 ? (crc >> 1) ^ 0xEDB88320u : crc >> 1;
        return crc;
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
