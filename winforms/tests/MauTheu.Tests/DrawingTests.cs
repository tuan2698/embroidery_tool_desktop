using System.Collections.Concurrent;
using System.Globalization;
using System.Resources;
using System.Text.Json;
using System.Xml.Linq;
using MauTheu.Application;
using MauTheu.Domain;
using MauTheu.Infrastructure;
using MauTheu.WinForms;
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

        DrawUpdate partialBlocked = PythonDrawingEngine.Decode(
            """{"stage":"failed","completed":0,"partial":false,"code":"pes_partial_export_blocked","region":21,"color":"#B1E0F2","export_diagnostics":[{"code":"pes_region_omitted","region":21,"color":"#B1E0F2","stitch":"SATIN","effective_stitch":null,"reason":"no_fill_rows","action":"increase_size_or_edit_region"},{"code":"pes_stitch_fallback","region":5,"color":"#3F2117","stitch":"SATIN","effective_stitch":"RUN","reason":"no_fill_rows","action":"review_fallback"}]}""",
            new DrawUpdate(DrawStage.Checking), 2);
        Assert.Equal(DrawStage.Failed, partialBlocked.Stage);
        Assert.Equal(DrawIssue.PesPartialExportBlocked, partialBlocked.Issue);
        Assert.Equal(21, partialBlocked.Region);
        Assert.Equal("#B1E0F2", partialBlocked.Color);
        Assert.True(partialBlocked.HasOmittedRegions);
        Assert.True(partialBlocked.HasFallbackNotices);
        Assert.Single(partialBlocked.OmittedDiagnostics);
        Assert.Single(partialBlocked.FallbackDiagnostics);
    }

    [Fact]
    public void PesExportPayloadAlwaysRequestsDiagnosticsAndDefaultsPartialExportFalse()
    {
        ReviewedDrawing review = Review(TargetSoftware.PeDesign);
        using JsonDocument defaultPes = JsonDocument.Parse(PythonDrawingEngine.Encode(review, options: null));
        Assert.True(defaultPes.RootElement.GetProperty("export_diagnostics").GetBoolean());
        Assert.False(defaultPes.RootElement.GetProperty("allow_partial_export").GetBoolean());

        using JsonDocument consentedPes = JsonDocument.Parse(
            PythonDrawingEngine.Encode(review, options: null, allowPartialExport: true));
        Assert.True(consentedPes.RootElement.GetProperty("export_diagnostics").GetBoolean());
        Assert.True(consentedPes.RootElement.GetProperty("allow_partial_export").GetBoolean());

        using JsonDocument nativeDraw = JsonDocument.Parse(
            PythonDrawingEngine.Encode(review, Options, allowPartialExport: true));
        Assert.False(nativeDraw.RootElement.GetProperty("export_diagnostics").GetBoolean());
        Assert.False(nativeDraw.RootElement.GetProperty("allow_partial_export").GetBoolean());
    }

    [Fact]
    public async Task PesExportWorkflowProtectsDestinationAndEnforcesPerOperationConsent()
    {
        ReviewedDrawing review = MultiRegionReview();
        DirectoryInfo temp = Directory.CreateTempSubdirectory("mau-theu-consent-");
        try
        {
            string destination = Path.Combine(temp.FullName, "existing.pes");
            byte[] originalBytes = "EXISTING-DESIGN-BYTES"u8.ToArray();
            await File.WriteAllBytesAsync(destination, originalBytes);

            // 1. Advisory RUN fallback ONLY succeeds without blocking or prompting.
            ExportDiagnostic fallbackDiag = new("pes_stitch_fallback", 2, "#1B5A93", "SATIN", "RUN", "no_fill_rows", "review_fallback");
            FakePesEngine fallbackEngine = new((r, outFile, allowPartial) =>
            {
                File.WriteAllBytes(outFile, "FALLBACK-PES"u8.ToArray());
                return new DrawUpdate(DrawStage.Completed, r.Plan.Shapes.Count) { ExportDiagnostics = [fallbackDiag] };
            });
            bool prompted = false;
            PesExportOutcome fallbackOutcome = await PesExportWorkflow.ExportToFileAsync(
                fallbackEngine, review, destination, overwrite: true,
                _ => { prompted = true; return false; }, default);
            Assert.False(prompted);
            Assert.Equal(DrawStage.Completed, fallbackOutcome.Update.Stage);
            Assert.False(fallbackOutcome.PartialExportConfirmed);
            Assert.Equal([false], fallbackEngine.AllowPartialCalls);
            Assert.Equal("FALLBACK-PES"u8.ToArray(), await File.ReadAllBytesAsync(destination));

            // Reset existing destination bytes for blocking tests.
            await File.WriteAllBytesAsync(destination, originalBytes);

            // 2. Blocking pes_partial_export_blocked: Cancel/No keeps existing destination unchanged and never retries.
            ExportDiagnostic omitted1 = new("pes_region_omitted", 21, "#B1E0F2", "SATIN", null, "no_fill_rows", "increase_size_or_edit_region");
            ExportDiagnostic omitted2 = new("pes_region_omitted", 15, "#FCEDD6", "SATIN", null, "no_fill_rows", "increase_size_or_edit_region");
            FakePesEngine blockingEngine = new((r, outFile, allowPartial) =>
            {
                if (!allowPartial)
                {
                    return new DrawUpdate(DrawStage.Failed, 0, 21, false, DrawIssue.PesPartialExportBlocked, "#B1E0F2")
                    {
                        ExportDiagnostics = [omitted1, omitted2]
                    };
                }
                File.WriteAllBytes(outFile, "CONFIRMED-PARTIAL-PES"u8.ToArray());
                return new DrawUpdate(DrawStage.Completed, r.Plan.Shapes.Count)
                {
                    ExportDiagnostics = [omitted1, omitted2]
                };
            });

            PesPartialExportPrompt? seenPrompt = null;
            PesExportOutcome cancelled = await PesExportWorkflow.ExportToFileAsync(
                blockingEngine, review, destination, overwrite: true,
                prompt => { seenPrompt = prompt; return false; }, default);
            Assert.NotNull(seenPrompt);
            Assert.Equal(2, seenPrompt!.OmittedRegions.Count);
            Assert.Same(review, seenPrompt.Review);
            Assert.Equal(DrawStage.Failed, cancelled.Update.Stage);
            Assert.Equal(DrawIssue.PesPartialExportBlocked, cancelled.Update.Issue);
            Assert.False(cancelled.PartialExportConfirmed);
            Assert.Equal([false], blockingEngine.AllowPartialCalls);
            Assert.Equal(originalBytes, await File.ReadAllBytesAsync(destination));

            // 3. Headless (no confirmation handler) refuses safely and preserves destination.
            blockingEngine.Reset();
            PesExportOutcome headless = await PesExportWorkflow.ExportToFileAsync(
                blockingEngine, review, destination, overwrite: true, confirmPartialExport: null, default);
            Assert.Equal(DrawStage.Failed, headless.Update.Stage);
            Assert.Equal(DrawIssue.PesPartialExportBlocked, headless.Update.Issue);
            Assert.Equal([false], blockingEngine.AllowPartialCalls);
            Assert.Equal(originalBytes, await File.ReadAllBytesAsync(destination));

            // 4. Explicit per-operation Yes retries once on the same plan with allowPartialExport=true,
            //    writes destination, and DOES NOT persist opt-in to the next export call.
            blockingEngine.Reset();
            PesExportOutcome confirmed = await PesExportWorkflow.ExportToFileAsync(
                blockingEngine, review, destination, overwrite: true, _ => true, default);
            Assert.Equal(DrawStage.Completed, confirmed.Update.Stage);
            Assert.True(confirmed.PartialExportConfirmed);
            Assert.Equal([false, true], blockingEngine.AllowPartialCalls);
            Assert.Equal(2, confirmed.Update.OmittedDiagnostics.Count);
            Assert.Equal("CONFIRMED-PARTIAL-PES"u8.ToArray(), await File.ReadAllBytesAsync(destination));

            // Repeat same plan with Cancel -> must start at allowPartialExport=false again (not persisted!).
            await File.WriteAllBytesAsync(destination, originalBytes);
            blockingEngine.Reset();
            PesExportOutcome repeatCancelled = await PesExportWorkflow.ExportToFileAsync(
                blockingEngine, review, destination, overwrite: true, _ => false, default);
            Assert.Equal(DrawStage.Failed, repeatCancelled.Update.Stage);
            Assert.Equal([false], blockingEngine.AllowPartialCalls);
            Assert.Equal(originalBytes, await File.ReadAllBytesAsync(destination));

            // 5. Defense-in-depth: even if an older runner returns Completed with pes_region_omitted while allowPartial=false,
            //    the workflow blocks before writing destination until explicit confirmation.
            FakePesEngine legacySilentDropEngine = new((r, outFile, allowPartial) =>
            {
                File.WriteAllBytes(outFile, allowPartial ? "CONFIRMED-LEGACY"u8.ToArray() : "UNAPPROVED-DROP"u8.ToArray());
                return new DrawUpdate(DrawStage.Completed, r.Plan.Shapes.Count) { ExportDiagnostics = [omitted1] };
            });
            PesExportOutcome legacyRefused = await PesExportWorkflow.ExportToFileAsync(
                legacySilentDropEngine, review, destination, overwrite: true, _ => false, default);
            Assert.Equal(DrawStage.Failed, legacyRefused.Update.Stage);
            Assert.Equal(DrawIssue.PesPartialExportBlocked, legacyRefused.Update.Issue);
            Assert.Equal([false], legacySilentDropEngine.AllowPartialCalls);
            Assert.Equal(originalBytes, await File.ReadAllBytesAsync(destination));

            // 6. Strict non-confirmable failures (edited region, no valid stitches, single-active-region empty Tatami)
            //    must NEVER prompt or write destination.
            ReviewedDrawing singleActiveWithInactive = review with
            {
                Plan = review.Plan with
                {
                    Shapes = [review.Plan.Shapes[0]],
                    Regions =
                    [
                        review.Plan.Regions[0],
                        new RegionAdvice(99, StitchKind.Run, StitchKind.Run, "#999999", 0)
                    ]
                }
            };
            foreach ((DrawIssue strictIssue, ReviewedDrawing targetReview) in new[]
            {
                (DrawIssue.PesEmptyEditedRegion, review),
                (DrawIssue.PesNoValidStitches, review),
                (DrawIssue.PesEmptyTatami, singleActiveWithInactive)
            })
            {
                bool strictPrompted = false;
                FakePesEngine strictEngine = new((_, _, _) =>
                    new DrawUpdate(DrawStage.Failed, 0, 1, false, strictIssue, "#123456")
                    {
                        ExportDiagnostics = [new("pes_region_omitted", 1, "#123456", "TATAMI", null, "no_fill_rows", "increase_size_or_edit_region")]
                    });
                PesExportOutcome strictOutcome = await PesExportWorkflow.ExportToFileAsync(
                    strictEngine, targetReview, destination, overwrite: true,
                    _ => { strictPrompted = true; return true; }, default);
                Assert.False(strictPrompted, $"Strict issue {strictIssue} must not offer partial-export confirmation.");
                Assert.Equal(DrawStage.Failed, strictOutcome.Update.Stage);
                Assert.Equal(strictIssue, strictOutcome.Update.Issue);
                Assert.Equal([false], strictEngine.AllowPartialCalls);
                Assert.Equal(originalBytes, await File.ReadAllBytesAsync(destination));
            }
        }
        finally { temp.Delete(recursive: true); }
    }

    [Theory]
    [InlineData("en", "no regions dropped", "Region 21 (#B1E0F2, SATIN)", "too narrow for fill rows")]
    [InlineData("vi", "không mất vùng", "Vùng 21 (#B1E0F2, SATIN)", "quá hẹp để tạo hàng mũi")]
    public void LocalizedDiagnosticFormattingShowsIndividualRegionColorAndReason(
        string cultureName, string advisoryToken, string omittedToken, string reasonToken)
    {
        ResourceManager resources = new("MauTheu.WinForms.Strings", typeof(DrawingTests).Assembly);
        CultureInfo culture = CultureInfo.GetCultureInfo(cultureName);
        string Lookup(string key) => resources.GetString(key, culture)
            ?? throw new InvalidOperationException($"Missing resource {key}");

        ExportDiagnostic omitted = new("pes_region_omitted", 21, "#B1E0F2", "SATIN", null, "no_fill_rows", "increase_size_or_edit_region");
        ExportDiagnostic fallback = new("pes_stitch_fallback", 5, "#1B5A93", "SATIN", "RUN", "no_fill_rows", "review_fallback");

        PesPartialExportPrompt prompt = new(MultiRegionReview(), DrawIssue.PesPartialExportBlocked, [omitted], [fallback]);
        string confirmBody = PesDiagnosticFormatting.FormatConfirmationBody(prompt, Lookup, culture);
        Assert.Contains(omittedToken, confirmBody);
        Assert.Contains(reasonToken, confirmBody);
        Assert.Contains("#1B5A93", confirmBody);

        DrawUpdate fallbackOnly = new(DrawStage.Completed, 2) { ExportDiagnostics = [fallback] };
        string advisory = PesDiagnosticFormatting.FormatCompletedNotice(fallbackOnly, partialConfirmed: false, Lookup, culture);
        Assert.Contains(advisoryToken, advisory);
        Assert.Contains("#1B5A93", advisory);
        Assert.Contains("RUN", advisory);
        Assert.Contains(reasonToken, advisory);

        DrawUpdate partialSaved = new(DrawStage.Completed, 2) { ExportDiagnostics = [omitted] };
        string partialNotice = PesDiagnosticFormatting.FormatCompletedNotice(partialSaved, partialConfirmed: true, Lookup, culture);
        Assert.Contains(omittedToken, partialNotice);
        Assert.Contains(reasonToken, partialNotice);

        DrawUpdate failedUpdate = new(DrawStage.Failed, 0, 21, false, DrawIssue.PesPartialExportBlocked, "#B1E0F2")
        {
            ExportDiagnostics = [omitted]
        };
        string failureDetails = PesDiagnosticFormatting.FormatFailureDetails(failedUpdate, Lookup, culture);
        Assert.Contains(omittedToken, failureDetails);
        Assert.Contains(reasonToken, failureDetails);
    }

    [DrawingPythonFact]
    public async Task RealPythonRunnerReturnsDiagnosticsOnEmptyTatamiAndSupportsFallbackAndExplicitConsent()
    {
        string runner = Environment.GetEnvironmentVariable("MAUTHEU_PHASE1_RUNNER")!;
        string python = Path.GetFullPath(Environment.GetEnvironmentVariable("MAUTHEU_PHASE1_PYTHON")!);
        PythonDrawingEngine engine = new(runner, python);
        FabricPreset cotton = FabricCatalog.TrialPresets.Single(preset => preset.Id == "Cotton");
        DirectoryInfo temp = Directory.CreateTempSubdirectory("mau-theu-real-diag-");
        try
        {
            string destination = Path.Combine(temp.FullName, "target.pes");
            byte[] originalBytes = "UNCHANGED-DEST"u8.ToArray();
            await File.WriteAllBytesAsync(destination, originalBytes);

            // 1. CS_2 pattern: tiny 0.08 x 0.08 mm Tatami -> real runner fails with PesEmptyTatami + Color + ExportDiagnostics.
            EmbroideryPlan tinyTatami = new(1, 1,
                [new EmbroideryShape(1, StitchKind.Tatami, "#123456",
                    [new(0, 0), new(0.08f, 0), new(0.08f, 0.08f), new(0, 0.08f)], [], 0)],
                [new RegionAdvice(1, StitchKind.Tatami, StitchKind.Tatami, "#123456", 1)]);
            ReviewedDrawing tinyReview = new(new PreviewRequest("tiny.svg", TargetSoftware.PeDesign, 1m, null, null, cotton), tinyTatami);
            bool askedOnSingleTatami = false;
            using CancellationTokenSource cancel = new(TimeSpan.FromSeconds(30));
            PesExportOutcome tinyOutcome = await PesExportWorkflow.ExportToFileAsync(
                engine, tinyReview, destination, overwrite: true,
                _ => { askedOnSingleTatami = true; return true; }, cancel.Token);
            Assert.False(askedOnSingleTatami);
            Assert.Equal(DrawStage.Failed, tinyOutcome.Update.Stage);
            Assert.Equal(DrawIssue.PesEmptyTatami, tinyOutcome.Update.Issue);
            Assert.Equal(1, tinyOutcome.Update.Region);
            Assert.Equal("#123456", tinyOutcome.Update.Color);
            ExportDiagnostic tatamiDiag = Assert.Single(tinyOutcome.Update.OmittedDiagnostics);
            Assert.Equal("#123456", tatamiDiag.Color);
            Assert.Equal("no_fill_rows", tatamiDiag.Reason);
            Assert.Equal(originalBytes, await File.ReadAllBytesAsync(destination));

            // 2. Narrow 10 x 0.08 mm Satin bar -> real runner recovers via guarded RUN fallback (advisory, non-blocking).
            EmbroideryPlan narrowSatin = new(12, 4,
                [new EmbroideryShape(2, StitchKind.Satin, "#1B5A93",
                    [new(-5, -0.04f), new(5, -0.04f), new(5, 0.04f), new(-5, 0.04f)], [], 90)],
                [new RegionAdvice(2, StitchKind.Satin, StitchKind.Satin, "#1B5A93", 1)]);
            ReviewedDrawing fallbackReview = new(new PreviewRequest("narrow.svg", TargetSoftware.PeDesign, 12m, null, null, cotton), narrowSatin);
            bool askedOnFallback = false;
            string fallbackDest = Path.Combine(temp.FullName, "fallback.pes");
            PesExportOutcome fallbackOutcome = await PesExportWorkflow.ExportToFileAsync(
                engine, fallbackReview, fallbackDest, overwrite: true,
                _ => { askedOnFallback = true; return false; }, cancel.Token);
            Assert.False(askedOnFallback);
            Assert.Equal(DrawStage.Completed, fallbackOutcome.Update.Stage);
            Assert.False(fallbackOutcome.PartialExportConfirmed);
            Assert.True(File.Exists(fallbackDest));
            ExportDiagnostic fb = Assert.Single(fallbackOutcome.Update.FallbackDiagnostics);
            Assert.Equal(2, fb.Region);
            Assert.Equal("#1B5A93", fb.Color);
            Assert.Equal("RUN", fb.EffectiveStitch);
            Assert.Empty(fallbackOutcome.Update.OmittedDiagnostics);

            // 3. Mixed sewable Tatami + unedited sub-grid Satin dot -> default/cancel preserves destination; explicit Yes saves.
            EmbroideryPlan mixed = new(20, 20,
                [
                    new EmbroideryShape(1, StitchKind.Tatami, "#FCEEE2",
                        [new(-6, -6), new(6, -6), new(6, 6), new(-6, 6)], [], 0),
                    new EmbroideryShape(2, StitchKind.Satin, "#B1E0F2",
                        [new(8, 8), new(8.04f, 8), new(8.04f, 8.04f), new(8, 8.04f)], [], 90)
                ],
                [
                    new RegionAdvice(1, StitchKind.Tatami, StitchKind.Tatami, "#FCEEE2", 1),
                    new RegionAdvice(2, StitchKind.Satin, StitchKind.Satin, "#B1E0F2", 1)
                ]);
            ReviewedDrawing mixedReview = new(new PreviewRequest("mixed.svg", TargetSoftware.PeDesign, 20m, null, null, cotton), mixed);

            PesPartialExportPrompt? mixedPrompt = null;
            PesExportOutcome denied = await PesExportWorkflow.ExportToFileAsync(
                engine, mixedReview, destination, overwrite: true,
                p => { mixedPrompt = p; return false; }, cancel.Token);
            Assert.NotNull(mixedPrompt);
            Assert.Equal(DrawStage.Failed, denied.Update.Stage);
            Assert.Equal(DrawIssue.PesPartialExportBlocked, denied.Update.Issue);
            ExportDiagnostic omittedDiag = Assert.Single(mixedPrompt!.OmittedRegions);
            Assert.Equal(2, omittedDiag.Region);
            Assert.Equal("#B1E0F2", omittedDiag.Color);
            Assert.Equal("no_fill_rows", omittedDiag.Reason);
            Assert.Equal(originalBytes, await File.ReadAllBytesAsync(destination));

            PesExportOutcome accepted = await PesExportWorkflow.ExportToFileAsync(
                engine, mixedReview, destination, overwrite: true, _ => true, cancel.Token);
            Assert.Equal(DrawStage.Completed, accepted.Update.Stage);
            Assert.True(accepted.PartialExportConfirmed);
            Assert.Single(accepted.Update.OmittedDiagnostics);
            byte[] savedPes = await File.ReadAllBytesAsync(destination);
            Assert.NotEqual(originalBytes, savedPes);
            Assert.True(savedPes.Length > 100);
        }
        finally { temp.Delete(recursive: true); }
    }

    [Fact]
    public async Task UiThreadPromptDispatcherMarshalsBackgroundCallbackAndLanguageToUiThread()
    {
        ReviewedDrawing review = MultiRegionReview();
        DirectoryInfo temp = Directory.CreateTempSubdirectory("mau-theu-ui-dispatch-");
        BlockingCollection<Action> uiQueue = new();
        int uiThreadId = -1;
        ManualResetEventSlim uiReady = new(false);
        Thread uiThread = new(() =>
        {
            uiThreadId = Environment.CurrentManagedThreadId;
            CultureInfo.CurrentUICulture = CultureInfo.GetCultureInfo("vi");
            uiReady.Set();
            foreach (Action work in uiQueue.GetConsumingEnumerable())
                work();
        })
        { IsBackground = true };
        uiThread.Start();
        uiReady.Wait(TimeSpan.FromSeconds(5));

        try
        {
            string destination = Path.Combine(temp.FullName, "target.pes");
            byte[] originalBytes = "UI-DISPATCH-ORIG"u8.ToArray();
            await File.WriteAllBytesAsync(destination, originalBytes);

            ResourceManager resources = new("MauTheu.WinForms.Strings", typeof(DrawingTests).Assembly);
            bool formAlive = true;
            UiThreadPromptDispatcher dispatcher = new(
                canAcceptPrompt: () => Volatile.Read(ref formAlive),
                postToUiThread: action =>
                {
                    if (!Volatile.Read(ref formAlive))
                        return false;
                    uiQueue.Add(action);
                    return true;
                });

            ExportDiagnostic omitted = new("pes_region_omitted", 21, "#B1E0F2", "SATIN", null, "no_fill_rows", "increase_size_or_edit_region");
            List<bool> calls = [];
            BackgroundPesEngine bgEngine = new((r, outFile, allowPartial) =>
            {
                calls.Add(allowPartial);
                if (!allowPartial)
                {
                    return new DrawUpdate(DrawStage.Failed, 0, 21, false, DrawIssue.PesPartialExportBlocked, "#B1E0F2")
                    {
                        ExportDiagnostics = [omitted]
                    };
                }
                File.WriteAllBytes(outFile, "UI-CONFIRMED-PES"u8.ToArray());
                return new DrawUpdate(DrawStage.Completed, r.Plan.Shapes.Count) { ExportDiagnostics = [omitted] };
            });

            int invokerThreadId = -1;
            int dialogThreadId = -1;
            string renderedBody = "";
            bool nextDecision = false;

            Task<bool> ConfirmAsync(PesPartialExportPrompt prompt, CancellationToken token)
            {
                invokerThreadId = Environment.CurrentManagedThreadId;
                return dispatcher.ConfirmAsync(() =>
                {
                    dialogThreadId = Environment.CurrentManagedThreadId;
                    CultureInfo uiCulture = CultureInfo.CurrentUICulture;
                    string Lookup(string key) => resources.GetString(key, uiCulture)
                        ?? throw new InvalidOperationException(key);
                    renderedBody = PesDiagnosticFormatting.FormatConfirmationBody(prompt, Lookup, uiCulture);
                    return nextDecision;
                }, token);
            }

            // 1. Callback invoked off-thread (ThreadPool), dialog + Vietnamese localization marshaled to UI thread; Cancel preserves destination.
            PesExportOutcome declined = await PesExportWorkflow.ExportToFileAsync(
                bgEngine, review, destination, overwrite: true, ConfirmAsync, default);
            Assert.NotEqual(uiThreadId, invokerThreadId);
            Assert.Equal(uiThreadId, dialogThreadId);
            Assert.Contains("Vùng 21 (#B1E0F2, SATIN)", renderedBody);
            Assert.Contains("quá hẹp để tạo hàng mũi", renderedBody);
            Assert.Equal(DrawStage.Failed, declined.Update.Stage);
            Assert.Equal(DrawIssue.PesPartialExportBlocked, declined.Update.Issue);
            Assert.Equal([false], calls);
            Assert.Equal(originalBytes, await File.ReadAllBytesAsync(destination));

            // 2. Affirmative decision on UI thread writes once; subsequent call is not sticky.
            calls.Clear();
            dialogThreadId = -1;
            nextDecision = true;
            PesExportOutcome confirmed = await PesExportWorkflow.ExportToFileAsync(
                bgEngine, review, destination, overwrite: true, ConfirmAsync, default);
            Assert.Equal(uiThreadId, dialogThreadId);
            Assert.Equal(DrawStage.Completed, confirmed.Update.Stage);
            Assert.True(confirmed.PartialExportConfirmed);
            Assert.Equal([false, true], calls);
            Assert.Equal("UI-CONFIRMED-PES"u8.ToArray(), await File.ReadAllBytesAsync(destination));

            // 3. No-UI / closing form fails closed without writing or invoking dialog.
            await File.WriteAllBytesAsync(destination, originalBytes);
            calls.Clear();
            Volatile.Write(ref formAlive, false);
            int promptExecutions = 0;
            PesExportOutcome closedOutcome = await PesExportWorkflow.ExportToFileAsync(
                bgEngine, review, destination, overwrite: true,
                (_, ct) => dispatcher.ConfirmAsync(() => { Interlocked.Increment(ref promptExecutions); return true; }, ct),
                default);
            Assert.Equal(0, promptExecutions);
            Assert.Equal(DrawStage.Failed, closedOutcome.Update.Stage);
            Assert.Equal(DrawIssue.PesPartialExportBlocked, closedOutcome.Update.Issue);
            Assert.Equal([false], calls);
            Assert.Equal(originalBytes, await File.ReadAllBytesAsync(destination));
        }
        finally
        {
            uiQueue.CompleteAdding();
            uiThread.Join(TimeSpan.FromSeconds(5));
            uiQueue.Dispose();
            uiReady.Dispose();
            temp.Delete(recursive: true);
        }
    }

    [Fact]
    public async Task UiThreadPromptDispatcherFailsClosedOnCancellationTeardownAndReentrancy()
    {
        // 1. Pre-cancelled token never posts or shows dialog.
        int postCount = 0;
        int showCount = 0;
        UiThreadPromptDispatcher basic = new(
            canAcceptPrompt: () => true,
            postToUiThread: action => { Interlocked.Increment(ref postCount); action(); return true; });
        using CancellationTokenSource preCancelled = new();
        preCancelled.Cancel();
        Assert.False(await basic.ConfirmAsync(() => { Interlocked.Increment(ref showCount); return true; }, preCancelled.Token));
        Assert.Equal(0, postCount);
        Assert.Equal(0, showCount);

        // 2. Post throwing ObjectDisposedException / InvalidOperationException or returning false fails closed cleanly.
        UiThreadPromptDispatcher disposedPost = new(() => true, _ => throw new ObjectDisposedException("MainForm"));
        Assert.False(await disposedPost.ConfirmAsync(() => true, default));
        UiThreadPromptDispatcher invalidPost = new(() => true, _ => throw new InvalidOperationException("No handle"));
        Assert.False(await invalidPost.ConfirmAsync(() => true, default));
        UiThreadPromptDispatcher rejectedPost = new(() => true, _ => false);
        Assert.False(await rejectedPost.ConfirmAsync(() => true, default));

        // 3. Cancellation while queued fails closed immediately and suppresses stale queued dialog execution.
        Action? queuedAction = null;
        UiThreadPromptDispatcher deferred = new(() => true, action => { queuedAction = action; return true; });
        using CancellationTokenSource midFlight = new();
        int staleDialogCalls = 0;
        Task<bool> pending = deferred.ConfirmAsync(() => { Interlocked.Increment(ref staleDialogCalls); return true; }, midFlight.Token);
        Assert.NotNull(queuedAction);
        midFlight.Cancel();
        Assert.False(await pending);
        queuedAction!();
        Assert.Equal(0, staleDialogCalls);

        // 4. Reentrancy / overlapping duplicate prompt fails closed without posting a second dialog.
        ManualResetEventSlim dialogEntered = new(false);
        ManualResetEventSlim releaseDialog = new(false);
        int reentrantPosts = 0;
        int reentrantShows = 0;
        UiThreadPromptDispatcher singleFlight = new(
            canAcceptPrompt: () => true,
            postToUiThread: action =>
            {
                Interlocked.Increment(ref reentrantPosts);
                ThreadPool.QueueUserWorkItem(_ => action());
                return true;
            });
        Task<bool> firstPrompt = singleFlight.ConfirmAsync(() =>
        {
            Interlocked.Increment(ref reentrantShows);
            dialogEntered.Set();
            releaseDialog.Wait(TimeSpan.FromSeconds(5));
            return true;
        }, default);
        Assert.True(dialogEntered.Wait(TimeSpan.FromSeconds(5)));

        bool duplicateResult = await singleFlight.ConfirmAsync(() =>
        {
            Interlocked.Increment(ref reentrantShows);
            return true;
        }, default);
        Assert.False(duplicateResult);
        Assert.Equal(1, reentrantPosts);
        Assert.Equal(1, reentrantShows);

        releaseDialog.Set();
        Assert.True(await firstPrompt);
        dialogEntered.Dispose();
        releaseDialog.Dispose();

        // 5. Form closing while dialog is open -> affirmative dialog result still fails closed.
        bool live = true;
        UiThreadPromptDispatcher closingMidDialog = new(
            canAcceptPrompt: () => Volatile.Read(ref live),
            postToUiThread: action => { action(); return true; });
        bool midCloseResult = await closingMidDialog.ConfirmAsync(() =>
        {
            Volatile.Write(ref live, false);
            return true;
        }, default);
        Assert.False(midCloseResult);
    }

    [Fact]
    public async Task UiThreadPromptDispatcherResolvesFalsePromptlyOnHandleInvalidationAndAllowsNextHandleOperation()
    {
        ReviewedDrawing review = MultiRegionReview();
        DirectoryInfo temp = Directory.CreateTempSubdirectory("mau-theu-handle-invalidate-");
        try
        {
            string destination = Path.Combine(temp.FullName, "target.pes");
            byte[] originalBytes = "HANDLE-INVALIDATE-ORIG"u8.ToArray();
            await File.WriteAllBytesAsync(destination, originalBytes);

            ExportDiagnostic omitted = new("pes_region_omitted", 21, "#B1E0F2", "SATIN", null, "no_fill_rows", "increase_size_or_edit_region");
            List<bool> calls = [];
            BackgroundPesEngine bgEngine = new((r, outFile, allowPartial) =>
            {
                calls.Add(allowPartial);
                if (!allowPartial)
                {
                    return new DrawUpdate(DrawStage.Failed, 0, 21, false, DrawIssue.PesPartialExportBlocked, "#B1E0F2")
                    {
                        ExportDiagnostics = [omitted]
                    };
                }
                File.WriteAllBytes(outFile, "RECREATED-HANDLE-PES"u8.ToArray());
                return new DrawUpdate(DrawStage.Completed, r.Plan.Shapes.Count) { ExportDiagnostics = [omitted] };
            });

            // 1. CS5_6: BeginInvoke queued and discarded by WinForms on RecreateHandle/DestroyHandle/Dispose
            //    (callback NEVER executes, caller passes CancellationToken.None). Invalidate() must fail closed promptly.
            bool handleValid = true;
            ManualResetEventSlim postedDiscarded = new(false);
            int discardedShowCalls = 0;
            UiThreadPromptDispatcher dispatcher = new(
                canAcceptPrompt: () => Volatile.Read(ref handleValid),
                postToUiThread: _ =>
                {
                    postedDiscarded.Set();
                    return true; // Accepted into WinForms queue, then discarded without ever running.
                });

            Task<PesExportOutcome> pendingExport = PesExportWorkflow.ExportToFileAsync(
                bgEngine, review, destination, overwrite: true,
                (_, ct) => dispatcher.ConfirmAsync(() => { Interlocked.Increment(ref discardedShowCalls); return true; }, ct),
                CancellationToken.None);

            Assert.True(postedDiscarded.Wait(TimeSpan.FromSeconds(5)));
            Volatile.Write(ref handleValid, false);
            dispatcher.Invalidate(); // Simulates OnHandleDestroyed / Dispose with no FormClosing and no token.

            Task completed = await Task.WhenAny(pendingExport, Task.Delay(TimeSpan.FromSeconds(5)));
            Assert.Same(pendingExport, completed);
            PesExportOutcome invalidatedOutcome = await pendingExport;
            Assert.Equal(DrawStage.Failed, invalidatedOutcome.Update.Stage);
            Assert.Equal(DrawIssue.PesPartialExportBlocked, invalidatedOutcome.Update.Issue);
            Assert.False(invalidatedOutcome.PartialExportConfirmed);
            Assert.Equal(0, discardedShowCalls);
            Assert.Equal([false], calls);
            Assert.Equal(originalBytes, await File.ReadAllBytesAsync(destination));
            postedDiscarded.Dispose();

            // 2. Stale queued callback after invalidation + successful next-handle operation:
            //    even if a stale delegate from generation N executes after handle recreation (generation N+1),
            //    it must NOT run showPrompt, must NOT grant consent, and must NOT disturb the fresh handle's operation.
            Action? staleQueuedAction = null;
            bool runImmediately = false;
            ManualResetEventSlim stalePosted = new(false);
            UiThreadPromptDispatcher recreatedDispatcher = new(
                canAcceptPrompt: () => Volatile.Read(ref handleValid),
                postToUiThread: action =>
                {
                    if (!Volatile.Read(ref runImmediately))
                    {
                        staleQueuedAction = action;
                        stalePosted.Set();
                        return true;
                    }
                    ThreadPool.QueueUserWorkItem(_ => action());
                    return true;
                });

            Volatile.Write(ref handleValid, true);
            int staleDialogCount = 0;
            Task<bool> stalePending = recreatedDispatcher.ConfirmAsync(() =>
            {
                Interlocked.Increment(ref staleDialogCount);
                return true;
            }, CancellationToken.None);

            Assert.True(stalePosted.Wait(TimeSpan.FromSeconds(5)));
            Assert.NotNull(staleQueuedAction);
            recreatedDispatcher.Invalidate(); // Handle destroyed & recreated; generation advances.
            Assert.False(await stalePending);

            // Late execution of stale callback on recreated handle must be a total no-op.
            staleQueuedAction!();
            Assert.Equal(0, staleDialogCount);
            stalePosted.Dispose();

            // Fresh valid operation on recreated handle succeeds cleanly with one-shot consent, and is not sticky.
            calls.Clear();
            Volatile.Write(ref runImmediately, true);
            int freshDialogCount = 0;
            PesExportOutcome freshConfirmed = await PesExportWorkflow.ExportToFileAsync(
                bgEngine, review, destination, overwrite: true,
                (_, ct) => recreatedDispatcher.ConfirmAsync(() =>
                {
                    Interlocked.Increment(ref freshDialogCount);
                    return true;
                }, ct),
                CancellationToken.None);
            Assert.Equal(1, freshDialogCount);
            Assert.Equal(DrawStage.Completed, freshConfirmed.Update.Stage);
            Assert.True(freshConfirmed.PartialExportConfirmed);
            Assert.Equal([false, true], calls);
            Assert.Equal("RECREATED-HANDLE-PES"u8.ToArray(), await File.ReadAllBytesAsync(destination));

            // 3. Late dialog return after Invalidate() while dialog was already open cannot grant consent
            //    and cannot corrupt a subsequent operation on the new handle.
            await File.WriteAllBytesAsync(destination, originalBytes);
            calls.Clear();
            ManualResetEventSlim midDialogEntered = new(false);
            ManualResetEventSlim midDialogRelease = new(false);
            ManualResetEventSlim midDialogExited = new(false);
            Task<PesExportOutcome> midDialogExport = PesExportWorkflow.ExportToFileAsync(
                bgEngine, review, destination, overwrite: true,
                (_, ct) => recreatedDispatcher.ConfirmAsync(() =>
                {
                    try
                    {
                        midDialogEntered.Set();
                        midDialogRelease.Wait(TimeSpan.FromSeconds(5));
                        return true; // Late affirmative return AFTER handle invalidation.
                    }
                    finally { midDialogExited.Set(); }
                }, ct),
                CancellationToken.None);

            Assert.True(midDialogEntered.Wait(TimeSpan.FromSeconds(5)));
            recreatedDispatcher.Invalidate();
            Task midCompleted = await Task.WhenAny(midDialogExport, Task.Delay(TimeSpan.FromSeconds(5)));
            Assert.Same(midDialogExport, midCompleted);
            PesExportOutcome midOutcome = await midDialogExport;
            Assert.Equal(DrawStage.Failed, midOutcome.Update.Stage);
            Assert.Equal(DrawIssue.PesPartialExportBlocked, midOutcome.Update.Issue);
            Assert.Equal([false], calls);
            Assert.Equal(originalBytes, await File.ReadAllBytesAsync(destination));

            // Release the late dialog and verify it cannot disturb a subsequent fresh operation.
            midDialogRelease.Set();
            Assert.True(midDialogExited.Wait(TimeSpan.FromSeconds(5)));
            Assert.True(await recreatedDispatcher.ConfirmAsync(() => true, CancellationToken.None));
            midDialogEntered.Dispose();
            midDialogRelease.Dispose();
            midDialogExited.Dispose();
        }
        finally { temp.Delete(recursive: true); }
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

    private static ReviewedDrawing MultiRegionReview()
    {
        EmbroideryPlan plan = new(25, 25,
            [
                new EmbroideryShape(1, StitchKind.Tatami, "#FCEEE2",
                    [new(-8, -8), new(8, -8), new(8, 8), new(-8, 8)], [], 0),
                new EmbroideryShape(21, StitchKind.Satin, "#B1E0F2",
                    [new(9, 9), new(9.05f, 9), new(9.05f, 9.05f), new(9, 9.05f)], [], 90)
            ],
            [
                new RegionAdvice(1, StitchKind.Tatami, StitchKind.Tatami, "#FCEEE2", 1),
                new RegionAdvice(21, StitchKind.Satin, StitchKind.Satin, "#B1E0F2", 1)
            ]);
        return new ReviewedDrawing(new PreviewRequest("multi.svg", TargetSoftware.PeDesign, 25m, null, null), plan);
    }

    private sealed class BackgroundPesEngine(Func<ReviewedDrawing, string, bool, DrawUpdate> handler) : IPesExportEngine
    {
        public Task<DrawUpdate> ExportAsync(ReviewedDrawing review, string outputFile,
            CancellationToken cancellationToken, bool allowPartialExport = false) =>
            Task.Run(() => handler(review, outputFile, allowPartialExport), cancellationToken);
    }

    private sealed class FakePesEngine(Func<ReviewedDrawing, string, bool, DrawUpdate> handler) : IPesExportEngine
    {
        public List<bool> AllowPartialCalls { get; } = [];

        public void Reset() => AllowPartialCalls.Clear();

        public Task<DrawUpdate> ExportAsync(ReviewedDrawing review, string outputFile,
            CancellationToken cancellationToken, bool allowPartialExport = false)
        {
            AllowPartialCalls.Add(allowPartialExport);
            return Task.FromResult(handler(review, outputFile, allowPartialExport));
        }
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

    private sealed class DrawingPythonFactAttribute : FactAttribute
    {
        public DrawingPythonFactAttribute()
        {
            if (string.IsNullOrWhiteSpace(Environment.GetEnvironmentVariable("MAUTHEU_PHASE1_RUNNER"))
                || string.IsNullOrWhiteSpace(Environment.GetEnvironmentVariable("MAUTHEU_PHASE1_PYTHON")))
                Skip = "Set MAUTHEU_PHASE1_RUNNER and MAUTHEU_PHASE1_PYTHON to run real-runner PES diagnostic tests.";
        }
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
