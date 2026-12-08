using System.Text.Json;
using System.Xml.Linq;
using MauTheu.Application;
using MauTheu.Domain;
using MauTheu.Infrastructure;
using Xunit;

namespace MauTheu.Tests;

public sealed class DrawingTests
{
    private static readonly DrawingOptions Options = new(100.5m, 120m, true, false);

    [Fact]
    public void RegionalStitchOverrideCreatesAnEditablePeFillOutlineWithItsHole()
    {
        EmbroideryShape outline = new(7, StitchKind.Tatami, "#123456",
            [new(-12, -9), new(12, -9), new(12, 9), new(-12, 9)],
            [[new(-2, -2), new(-2, 2), new(2, 2), new(2, -2)]], 0);
        EmbroideryPlan original = new(24, 18,
            [new EmbroideryShape(7, StitchKind.Run, "#123456", [new(-12, 0), new(12, 0)], [], 0)],
            [new RegionAdvice(7, StitchKind.Run, StitchKind.Run, "#123456", 1) { FillGeometry = [outline] }]);
        EmbroideryPlan edited = original.ApplyRegionSettings(new Dictionary<int, StitchSettings>
        {
            [7] = new(StitchOverride: StitchKind.Tatami, Progression: FillProgression.LeftToRight)
        });
        Assert.Equal(StitchKind.Tatami, Assert.Single(edited.Regions).Applied);
        Assert.Single(Assert.Single(edited.Shapes).Holes);
        Assert.Equal(StitchKind.Run, Assert.Single(original.Shapes).Stitch);
        string path = Path.GetTempFileName();
        try
        {
            PeOutlineExport.Write(edited, path);
            XElement part = Assert.Single(XDocument.Load(path).Root!.Elements());
            Assert.Equal("#123456", (string?)part.Attribute("fill"));
            Assert.Equal("none", (string?)part.Attribute("stroke"));
            Assert.Equal("evenodd", (string?)part.Attribute("fill-rule"));
            Assert.Equal(2, ((string)part.Attribute("d")!).Count(c => c == 'Z'));
        }
        finally { File.Delete(path); }
    }

    [Theory]
    [InlineData(TargetSoftware.Wilcom, "wilcom")]
    [InlineData(TargetSoftware.PeDesign, "pe-design")]
    public void WorkerCommandAndPayloadUseTheReviewedTargetAndGeometry(TargetSoftware target, string name)
    {
        ReviewedDrawing review = Review(target);
        var start = PythonDrawingEngine.BuildCommand("runner", target);
        Assert.Equal(new[] { "-B", "-X", "utf8", Path.Combine("runner", "approved_drawing.py"), "--app", name },
            start.ArgumentList.ToArray());
        Assert.True(start.RedirectStandardInput);
        string wire = PythonDrawingEngine.Encode(review, Options);
        Assert.DoesNotContain(review.Request.ArtworkPath, wire);
        using JsonDocument document = JsonDocument.Parse(wire);
        JsonElement payload = document.RootElement;
        Assert.Equal(name, payload.GetProperty("target").GetString());
        Assert.Equal(80.5, payload.GetProperty("width_mm").GetDouble());
        Assert.Equal(100.5, payload.GetProperty("frame_mm")[0].GetDouble());
        JsonElement shape = payload.GetProperty("shapes")[0];
        Assert.Equal(7, shape.GetProperty("region").GetInt32());
        Assert.Equal("TATAMI", shape.GetProperty("stitch").GetString());
        Assert.Equal("#123456", shape.GetProperty("color").GetString());
        Assert.Equal(35, shape.GetProperty("angle").GetInt32());
        Assert.Equal(-12.25, shape.GetProperty("outline")[0][0].GetDouble());
        Assert.Equal(target == TargetSoftware.Wilcom ? 1 : 0, shape.GetProperty("holes").GetArrayLength());
        if (target == TargetSoftware.Wilcom)
            Assert.Equal(-3.5, shape.GetProperty("holes")[0][0][0].GetDouble());
    }

    [Fact]
    public async Task RefusesStaleOrUnconfirmedDrawingBeforeCallingTheEngine()
    {
        ReviewedDrawing review = Review(TargetSoftware.Wilcom);
        RecordingEngine engine = new();
        DrawingService service = new(engine);
        PreviewRequest[] changes =
        [
            new("other.svg", TargetSoftware.Wilcom, 80.5m, null, null),
            new("approved.svg", TargetSoftware.PeDesign, 80.5m, null, null),
            new("approved.svg", TargetSoftware.Wilcom, 80, null, null),
            new("approved.svg", TargetSoftware.Wilcom, 80.5m, StitchKind.Satin, null),
            new("approved.svg", TargetSoftware.Wilcom, 80.5m, null, 45)
        ];
        Sink sink = new(_ => { });
        foreach (PreviewRequest change in changes)
            Assert.Equal(DrawIssue.Stale, (await service.DrawAsync(review, change, Options, sink, default)).Issue);
        Assert.Equal(DrawIssue.BlankRequired, (await service.DrawAsync(review, review.Request,
            Options with { BlankDesignConfirmed = false }, sink, default)).Issue);
        Assert.Equal(DrawIssue.FrameInvalid, (await service.DrawAsync(review, review.Request,
            Options with { FrameWidthMm = 80.5m }, sink, default)).Issue);
        Assert.Null(engine.Sent);

        Assert.Equal(DrawStage.Completed, (await service.DrawAsync(review, review.Request, Options, sink, default)).Stage);
        Assert.Same(review, engine.Sent);
    }

    [Fact]
    public void PreviewLimitsAndUnsupportedFixedPeAngleFailPreflight()
    {
        ReviewedDrawing review = Review(TargetSoftware.PeDesign);
        ReviewedDrawing fixedAngle = review with { Request = new("approved.svg", TargetSoftware.PeDesign, 80.5m, null, 35) };
        Assert.Equal(DrawIssue.PeAngle, DrawingService.CheckPlan(fixedAngle, fixedAngle.Request));
        EmbroideryShape shape = Assert.Single(review.Plan.Shapes);
        ReviewedDrawing large = review with { Plan = review.Plan with { Shapes = Enumerable.Repeat(shape, 351).ToArray() } };
        Assert.Equal(DrawIssue.PlanLimit, DrawingService.CheckPlan(large, large.Request));
    }

    [Theory]
    [InlineData(TargetSoftware.Wilcom)]
    [InlineData(TargetSoftware.PeDesign)]
    public void FabricSelectionBelongsToTheReviewedPlanAndOnlyConfiguresPesTatami(TargetSoftware target)
    {
        ReviewedDrawing original = Review(target);
        FabricPreset cotton = FabricCatalog.TrialPresets.Single(preset => preset.Id == "Cotton");
        FabricPreset pique = FabricCatalog.TrialPresets.Single(preset => preset.Id == "Pique");
        FabricPreset jersey = FabricCatalog.TrialPresets.Single(preset => preset.Id == "Jersey");
        FabricPreset denim = FabricCatalog.TrialPresets.Single(preset => preset.Id == "Denim");
        FabricPreset fleece = FabricCatalog.TrialPresets.Single(preset => preset.Id == "Fleece");
        FabricPreset terry = FabricCatalog.TrialPresets.Single(preset => preset.Id == "Terry");

        Assert.Equal(new FabricPreset("Cotton", 0.35m, 0.36m, 0.25m, 0.45m, 2.00m, 90, "auto"), cotton);
        Assert.Equal(new FabricPreset("Pique", 0.36m, 0.38m, 0.35m, 0.55m, 1.80m, 90, "edge_zigzag"), pique);
        Assert.Equal(new FabricPreset("Jersey", 0.38m, 0.38m, 0.40m, 0.60m, 1.80m, 45, "edge_zigzag"), jersey);
        Assert.Equal(new FabricPreset("Denim", 0.36m, 0.38m, 0.20m, 0.45m, 2.20m, 90, "auto"), denim);
        Assert.Equal(new FabricPreset("Fleece", 0.38m, 0.38m, 0.40m, 0.60m, 1.60m, 90, "double_zigzag"), fleece);
        Assert.Equal(new FabricPreset("Terry", 0.38m, 0.38m, 0.45m, 0.65m, 1.50m, 90, "double_zigzag"), terry);

        PreviewRequest Request(FabricPreset fabric) => new("approved.svg", target, 80.5m, null, null, fabric);
        ReviewedDrawing review = original with { Request = Request(pique) };

        Assert.Equal(DrawIssue.None, DrawingService.CheckPlan(review, Request(pique with { })));
        Assert.Equal(DrawIssue.Stale, DrawingService.CheckPlan(review, Request(jersey), forTransfer: true));
        Assert.Equal(PythonDrawingEngine.Encode(original, Options), PythonDrawingEngine.Encode(review, Options));
        using JsonDocument payload = JsonDocument.Parse(PythonDrawingEngine.Encode(review, options: null));
        Assert.Equal(0.36m, payload.RootElement.GetProperty("tatami_row_spacing_mm").GetDecimal());
        Assert.Equal(JsonValueKind.Null, payload.RootElement.GetProperty("satin_row_spacing_mm").ValueKind);
        Assert.Equal(0.35m, payload.RootElement.GetProperty("pull_compensation_mm").GetDecimal());
        Assert.Equal(1.80m, payload.RootElement.GetProperty("underlay_row_spacing_mm").GetDecimal());
        Assert.Equal(90, payload.RootElement.GetProperty("underlay_angle_offset_deg").GetInt32());
        Assert.Equal("edge_zigzag", payload.RootElement.GetProperty("satin_underlay").GetString());
        Assert.Equal("Pique", payload.RootElement.GetProperty("fabric_id").GetString());

        ReviewedDrawing noFill = review with
        {
            Plan = review.Plan with { Shapes = [Assert.Single(review.Plan.Shapes) with { Stitch = StitchKind.Satin }] }
        };
        using JsonDocument satinOnly = JsonDocument.Parse(PythonDrawingEngine.Encode(noFill, options: null));
        Assert.Equal(JsonValueKind.Null, satinOnly.RootElement.GetProperty("tatami_row_spacing_mm").ValueKind);
        Assert.Equal(0.38m, satinOnly.RootElement.GetProperty("satin_row_spacing_mm").GetDecimal());
        Assert.Equal(0.35m, satinOnly.RootElement.GetProperty("pull_compensation_mm").GetDecimal());
        Assert.Equal(1.80m, satinOnly.RootElement.GetProperty("underlay_row_spacing_mm").GetDecimal());
        Assert.Equal(90, satinOnly.RootElement.GetProperty("underlay_angle_offset_deg").GetInt32());
        Assert.Equal("edge_zigzag", satinOnly.RootElement.GetProperty("satin_underlay").GetString());
        Assert.Equal("Pique", satinOnly.RootElement.GetProperty("fabric_id").GetString());

        ReviewedDrawing jerseyReview = original with { Request = Request(jersey) };
        using JsonDocument jerseyPayload = JsonDocument.Parse(PythonDrawingEngine.Encode(jerseyReview, options: null));
        Assert.Equal(0.38m, jerseyPayload.RootElement.GetProperty("tatami_row_spacing_mm").GetDecimal());
        Assert.Equal(0.40m, jerseyPayload.RootElement.GetProperty("pull_compensation_mm").GetDecimal());
        Assert.Equal(1.80m, jerseyPayload.RootElement.GetProperty("underlay_row_spacing_mm").GetDecimal());
        Assert.Equal(45, jerseyPayload.RootElement.GetProperty("underlay_angle_offset_deg").GetInt32());
        Assert.Equal("edge_zigzag", jerseyPayload.RootElement.GetProperty("satin_underlay").GetString());
        Assert.Equal("Jersey", jerseyPayload.RootElement.GetProperty("fabric_id").GetString());
    }

    [Fact]
    public void StitchSettingsDefaultsAndNullablePullCompensationValidateAndSerialize()
    {
        FabricPreset jersey = FabricCatalog.TrialPresets.Single(preset => preset.Id == "Jersey");
        Assert.Null(StitchSettings.Default.PullCompensationMm);
        Assert.Equal(1.90m, StitchSettings.DefaultSpacing(StitchKind.Run, jersey, followsCurve: false));
        Assert.Equal(0.35m, StitchSettings.DefaultSpacing(StitchKind.Tatami, null, followsCurve: false));
        Assert.Equal(0.38m, StitchSettings.DefaultSpacing(StitchKind.Tatami, jersey, followsCurve: false));
        Assert.Equal(0.36m, StitchSettings.DefaultSpacing(StitchKind.Satin, null, followsCurve: false));
        Assert.Equal(0.38m, StitchSettings.DefaultSpacing(StitchKind.Satin, null, followsCurve: true));
        Assert.Equal(0.38m, StitchSettings.DefaultSpacing(StitchKind.Satin, jersey, followsCurve: false));
        Assert.Equal(0m, StitchSettings.DefaultPullCompensation(StitchKind.Run, jersey));
        Assert.Equal(0.25m, StitchSettings.DefaultPullCompensation(StitchKind.Tatami, null));
        Assert.Equal(0.40m, StitchSettings.DefaultPullCompensation(StitchKind.Tatami, jersey));

        Assert.True(new StitchSettings(PullCompensationMm: null).IsValidFor(StitchKind.Run));
        Assert.True(new StitchSettings(PullCompensationMm: 0m).IsValidFor(StitchKind.Run));
        Assert.False(new StitchSettings(PullCompensationMm: 0.25m).IsValidFor(StitchKind.Run));
        Assert.True(new StitchSettings(PullCompensationMm: null).IsValidFor(StitchKind.Tatami));
        Assert.True(new StitchSettings(PullCompensationMm: 0.45m).IsValidFor(StitchKind.Tatami));
        Assert.False(new StitchSettings(PullCompensationMm: -0.05m).IsValidFor(StitchKind.Tatami));
        Assert.False(new StitchSettings(PullCompensationMm: 1.05m).IsValidFor(StitchKind.Tatami));

        ReviewedDrawing inheritedPull = Review(TargetSoftware.Wilcom);
        inheritedPull = inheritedPull with
        {
            Plan = inheritedPull.Plan.ApplyRegionSettings(new Dictionary<int, StitchSettings>
            {
                [7] = new(SpacingMm: 0.34m)
            })
        };
        using JsonDocument inheritedJson = JsonDocument.Parse(PythonDrawingEngine.Encode(inheritedPull, options: null));
        JsonElement inheritedSettings = inheritedJson.RootElement.GetProperty("regions")[0].GetProperty("settings");
        Assert.Equal(0.34m, inheritedSettings.GetProperty("spacing_mm").GetDecimal());
        Assert.Equal(JsonValueKind.Null, inheritedSettings.GetProperty("pull_compensation_mm").ValueKind);

        ReviewedDrawing explicitPull = Review(TargetSoftware.Wilcom);
        explicitPull = explicitPull with
        {
            Plan = explicitPull.Plan.ApplyRegionSettings(new Dictionary<int, StitchSettings>
            {
                [7] = new(PullCompensationMm: 0.45m)
            })
        };
        using JsonDocument explicitJson = JsonDocument.Parse(PythonDrawingEngine.Encode(explicitPull, options: null));
        JsonElement explicitSettings = explicitJson.RootElement.GetProperty("regions")[0].GetProperty("settings");
        Assert.Equal(0.45m, explicitSettings.GetProperty("pull_compensation_mm").GetDecimal());
    }

    [Fact]
    public void ReviewedSatinNeedlePathIsSentAndIncludedInThePointLimit()
    {
        ReviewedDrawing review = Review(TargetSoftware.PeDesign);
        EmbroideryShape shape = Assert.Single(review.Plan.Shapes) with
        {
            Stitch = StitchKind.Satin,
            NeedlePath = [new(-6, -3), new(2, 9), new(8, -3)],
            Holes = [new DesignPoint[] { new(-3, 1), new(0, 0), new(1, 3) }]
        };
        review = review with { Plan = review.Plan with { Shapes = [shape] } };
        Assert.Equal(DrawIssue.None, DrawingService.CheckPlan(review, review.Request));
        using JsonDocument payload = JsonDocument.Parse(PythonDrawingEngine.Encode(review, Options));
        float[][]? path = payload.RootElement.GetProperty("shapes")[0].GetProperty("needle_path").Deserialize<float[][]>();
        Assert.NotNull(path);
        Assert.Equal(3, path.Length);
        Assert.Equal(new float[] { -6, -3 }, path[0]);
        Assert.Equal(new float[] { 8, -3 }, path[2]);

        EmbroideryShape tooLong = shape with
        {
            NeedlePath = Enumerable.Repeat(shape.NeedlePath[0], DrawingService.MaxPoints).ToArray()
        };
        ReviewedDrawing overBudget = review with { Plan = review.Plan with { Shapes = [tooLong] } };
        Assert.Equal(DrawIssue.PlanLimit, DrawingService.CheckPlan(overBudget, overBudget.Request));
        Assert.Equal(DrawIssue.None, DrawingService.CheckPlan(overBudget, overBudget.Request, forTransfer: true));
        EmbroideryShape tooLargeForPes = tooLong with
        {
            NeedlePath = Enumerable.Repeat(shape.NeedlePath[0], DrawingService.MaxPesPoints).ToArray()
        };
        ReviewedDrawing overPesBudget = review with { Plan = review.Plan with { Shapes = [tooLargeForPes] } };
        Assert.Equal(DrawIssue.PlanLimit, DrawingService.CheckPlan(overPesBudget, overPesBudget.Request, forTransfer: true));
    }

    [Fact]
    public void ProtocolReportsPartialProgressAndRejectsPrematureSuccess()
    {
        DrawUpdate last = new(DrawStage.Drawing, 2, 7);
        DrawUpdate stopped = PythonDrawingEngine.Decode(
            """{"stage":"stopped","completed":2,"partial":true}""", last, 3);
        Assert.Equal(new DrawUpdate(DrawStage.Stopped, 2, 7, true), stopped);
        Assert.Throws<InvalidDataException>(() => PythonDrawingEngine.Decode(
            """{"stage":"completed","completed":2,"partial":false}""", last, 3));
        DrawUpdate missingColor = PythonDrawingEngine.Decode(
            """{"stage":"failed","completed":0,"partial":false,"code":"color_missing","color":"#123456","kind":"run"}""",
            new DrawUpdate(DrawStage.Checking), 3);
        Assert.Equal(new DrawUpdate(DrawStage.Failed, Issue: DrawIssue.ColorMissing, Color: "#123456", IsRunColor: true),
            missingColor);

        DrawUpdate completedWithDiagnostics = PythonDrawingEngine.Decode(
            """{"stage":"completed","completed":3,"partial":false,"export_diagnostics":[{"code":"pes_stitch_fallback","region":2,"color":"#1B5A93","stitch":"SATIN","effective_stitch":"RUN","reason":"no_fill_rows","action":"review_fallback"}]}""",
            last, 3);
        Assert.Equal(DrawStage.Completed, completedWithDiagnostics.Stage);
        ExportDiagnostic diag = Assert.Single(completedWithDiagnostics.ExportDiagnostics);
        Assert.Equal("pes_stitch_fallback", diag.Code);
        Assert.Equal(2, diag.Region);
        Assert.Equal("#1B5A93", diag.Color);
        Assert.Equal("SATIN", diag.Stitch);
        Assert.Equal("RUN", diag.EffectiveStitch);
        Assert.Equal("no_fill_rows", diag.Reason);
        Assert.Equal("review_fallback", diag.Action);

        DrawUpdate noValidStitches = PythonDrawingEngine.Decode(
            """{"stage":"failed","completed":0,"partial":false,"code":"pes_no_valid_stitches","color":"#1B5A93","export_diagnostics":[{"code":"pes_region_omitted","region":1,"color":"#1B5A93","stitch":"RUN","effective_stitch":null,"reason":"no_grid_motion","action":"increase_size_or_edit_region"}]}""",
            new DrawUpdate(DrawStage.Checking), 1);
        Assert.Equal(DrawStage.Failed, noValidStitches.Stage);
        Assert.Equal(DrawIssue.PesNoValidStitches, noValidStitches.Issue);
        Assert.Equal("#1B5A93", noValidStitches.Color);
        Assert.Single(noValidStitches.ExportDiagnostics);
    }

    [DrawingPythonTheory]
    [InlineData("0.38", DrawIssue.None)]
    [InlineData("0.35", DrawIssue.PesPresetMismatch)]
    [InlineData(null, DrawIssue.PesPresetMismatch)]
    public async Task PesTransferRequiresConfirmationOfTheSelectedTatamiSpacing(string? receipt, DrawIssue issue)
    {
        string executable = Path.GetFullPath(Environment.GetEnvironmentVariable("MAUTHEU_PHASE1_PYTHON")!);
        DirectoryInfo temp = Directory.CreateTempSubdirectory("mau-theu-preset-");
        try
        {
            string spacing = receipt is null ? "" : ",\"tatami_row_spacing_mm\":" + receipt;
            await File.WriteAllTextAsync(Path.Combine(temp.FullName, "approved_drawing.py"), $$"""
                import json
                import sys

                assert sys.argv[1:4] == ["--app", "pe-design", "--export-pes"]
                assert json.loads(sys.stdin.readline())["tatami_row_spacing_mm"] == 0.38
                print('{"stage":"completed","completed":1,"partial":false{{spacing}}}')
                """);
            ReviewedDrawing review = Review(TargetSoftware.PeDesign) with
            {
                Request = new("approved.svg", TargetSoftware.PeDesign, 80.5m, null, null,
                    FabricCatalog.TrialPresets.Single(preset => preset.Id == "Jersey"))
            };
            using CancellationTokenSource cancel = new(TimeSpan.FromSeconds(20));
            DrawUpdate result = await new PythonDrawingEngine(temp.FullName, executable)
                .ExportAsync(review, Path.Combine(temp.FullName, "approved.pes"), cancel.Token);
            Assert.Equal(issue == DrawIssue.None ? DrawStage.Completed : DrawStage.Failed, result.Stage);
            Assert.Equal(issue, result.Issue);
        }
        finally { temp.Delete(recursive: true); }
    }

    [DrawingPythonTheory]
    [InlineData(TargetSoftware.Wilcom, "wilcom")]
    [InlineData(TargetSoftware.PeDesign, "pe-design")]
    public async Task ProcessReceivesExactlyTheReviewedPayloadAndSupportsCooperativeStop(TargetSoftware software, string target)
    {
        string executable = Path.GetFullPath(Environment.GetEnvironmentVariable("MAUTHEU_PHASE1_PYTHON")!);
        DirectoryInfo temp = Directory.CreateTempSubdirectory("mau-theu-drawing-");
        try
        {
            await File.WriteAllTextAsync(Path.Combine(temp.FullName, "approved_drawing.py"), $$"""
                import json
                import sys

                assert sys.argv[1:] == ["--app", "{{target}}"]
                request = json.loads(sys.stdin.readline())
                assert request["target"] == "{{target}}" and request["width_mm"] == 80.5
                shape = request["shapes"][0]
                assert shape["region"] == 7 and shape["angle"] == 35 and shape["color"] == "#123456"
                assert shape["outline"][0] == [-12.25, 3]
                assert len(shape["holes"]) == {{(software == TargetSoftware.Wilcom ? 1 : 0)}}
                print(json.dumps(dict(stage="confirm_blank", completed=0, partial=False)), flush=True)
                assert sys.stdin.readline() == ""
                print(json.dumps(dict(stage="stopped", completed=0, partial=False)), flush=True)
                """);
            ReviewedDrawing review = Review(software);
            using CancellationTokenSource cancel = new(TimeSpan.FromSeconds(20));
            bool askedToConfirm = false;
            Sink sink = new(update =>
            {
                askedToConfirm = update.Stage == DrawStage.ConfirmBlank;
                cancel.Cancel();
            });
            DrawUpdate result = await new DrawingService(new PythonDrawingEngine(temp.FullName, executable))
                .DrawAsync(review, review.Request, Options, sink, cancel.Token);
            Assert.True(askedToConfirm);
            Assert.Equal(new DrawUpdate(DrawStage.Stopped), result);
        }
        finally { temp.Delete(recursive: true); }
    }

    private static ReviewedDrawing Review(TargetSoftware software)
    {
        IReadOnlyList<IReadOnlyList<DesignPoint>> holes = software == TargetSoftware.Wilcom
            ? [new DesignPoint[] { new(-3.5f, 1), new(0, 0), new(1, 3) }] : [];
        EmbroideryPlan plan = new(80.5f, 60,
            [new EmbroideryShape(7, StitchKind.Tatami, "#123456", [new(-12.25f, 3), new(8, 7), new(8, -6)],
                holes, 35)], [new RegionAdvice(7, StitchKind.Satin, StitchKind.Tatami, "#123456", 1)]);
        return new ReviewedDrawing(new PreviewRequest("approved.svg", software, 80.5m, null, null), plan);
    }

    private sealed class RecordingEngine : IDrawingEngine
    {
        public ReviewedDrawing? Sent { get; private set; }

        public Task<DrawUpdate> DrawAsync(ReviewedDrawing review, DrawingOptions options,
            IProgress<DrawUpdate> progress, CancellationToken cancellationToken)
        {
            Sent = review;
            return Task.FromResult(new DrawUpdate(DrawStage.Completed, review.Plan.Shapes.Count));
        }
    }

    private sealed class Sink(Action<DrawUpdate> report) : IProgress<DrawUpdate>
    {
        public void Report(DrawUpdate update) => report(update);
    }

    private sealed class DrawingPythonTheoryAttribute : TheoryAttribute
    {
        public DrawingPythonTheoryAttribute()
        {
            if (string.IsNullOrWhiteSpace(Environment.GetEnvironmentVariable("MAUTHEU_PHASE1_PYTHON")))
                Skip = "Set MAUTHEU_PHASE1_PYTHON to test the local drawing process protocol.";
        }
    }
}
