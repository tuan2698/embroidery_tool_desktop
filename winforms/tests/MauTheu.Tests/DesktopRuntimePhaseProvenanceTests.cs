using System.Diagnostics;
using System.Text;
using MauTheu.Application;
using MauTheu.Domain;
using MauTheu.Infrastructure;
using Xunit;

namespace MauTheu.Tests;

public sealed class DesktopRuntimePhaseProvenanceTests
{
    private const string RunnerVariable = "MAUTHEU_PHASE1_RUNNER";
    private const string PythonVariable = "MAUTHEU_PHASE1_PYTHON";

    [Fact]
    public void AlignerVerifiesExactBlockAndCoordinateMatchWhileTaggingControlsUnknown()
    {
        var document = new EmbroideryDocument(DocumentMode.ColoredStitch, SourceFormat.Pes)
        {
            Threads =
            [
                new EmbroideryThread("#112233", ThreadColorOrigin.NativeRgb),
                new EmbroideryThread("#AA2211", ThreadColorOrigin.NativeRgb)
            ],
            Blocks =
            [
                new StitchBlock(0,
                [
                    new StitchPoint(-10.0m, -5.0m, StitchCommand.Jump),
                    new StitchPoint(-10.0m, -5.0m, StitchCommand.Stitch),
                    new StitchPoint(-5.0m, -5.0m, StitchCommand.Stitch),
                    new StitchPoint(-5.0m, -5.0m, StitchCommand.Trim),
                    new StitchPoint(0.0m, 0.0m, StitchCommand.Jump),
                    new StitchPoint(0.0m, 0.0m, StitchCommand.Stitch),
                    new StitchPoint(5.0m, 0.0m, StitchCommand.Stitch),
                ]),
                new StitchBlock(1,
                [
                    new StitchPoint(5.0m, 0.0m, StitchCommand.ColorChange),
                    new StitchPoint(10.0m, 2.5m, StitchCommand.Jump),
                    new StitchPoint(10.0m, 2.5m, StitchCommand.Stitch),
                    new StitchPoint(12.0m, 2.5m, StitchCommand.Stitch),
                    new StitchPoint(12.0m, 2.5m, StitchCommand.End),
                ])
            ]
        };

        var trace = new StitchPhaseTrace(1, 10,
        [
            new EmittedStitchPhaseEntry(0, -100, -50, StitchPhaseTag.Underlay),
            new EmittedStitchPhaseEntry(0, -50, -50, StitchPhaseTag.Underlay),
            new EmittedStitchPhaseEntry(0, 0, 0, StitchPhaseTag.Cover),
            new EmittedStitchPhaseEntry(0, 50, 0, StitchPhaseTag.Cover),
            new EmittedStitchPhaseEntry(1, 100, 25, StitchPhaseTag.Unknown),
            new EmittedStitchPhaseEntry(1, 120, 25, StitchPhaseTag.Cover),
        ]);

        var (phases, summary) = StitchPhaseAligner.Align(document, trace);

        Assert.True(summary.Verified);
        Assert.Null(summary.FallbackReason);
        Assert.NotNull(phases);
        Assert.Equal(12, phases!.Count);
        Assert.Equal(12, summary.TotalCommands);
        Assert.Equal(6, summary.TotalStitches);
        Assert.Equal(2, summary.UnderlayStitches);
        Assert.Equal(3, summary.CoverStitches);
        Assert.Equal(1, summary.UnknownStitches);

        Assert.Equal(
            new[]
            {
                StitchPhaseTag.Unknown,  // JUMP
                StitchPhaseTag.Underlay, // STITCH
                StitchPhaseTag.Underlay, // STITCH
                StitchPhaseTag.Unknown,  // TRIM
                StitchPhaseTag.Unknown,  // JUMP
                StitchPhaseTag.Cover,    // STITCH
                StitchPhaseTag.Cover,    // STITCH
                StitchPhaseTag.Unknown,  // COLOR_CHANGE
                StitchPhaseTag.Unknown,  // JUMP
                StitchPhaseTag.Unknown,  // STITCH (explicitly unknown)
                StitchPhaseTag.Cover,    // STITCH
                StitchPhaseTag.Unknown,  // END
            },
            phases);
    }

    [Fact]
    public void AlignerNeverGuessesOnCoordinateBlockCountOrVersionMismatch()
    {
        var document = new EmbroideryDocument(DocumentMode.ColoredStitch, SourceFormat.Pes)
        {
            Threads = [new EmbroideryThread("#112233", ThreadColorOrigin.NativeRgb)],
            Blocks =
            [
                new StitchBlock(0,
                [
                    new StitchPoint(0.0m, 0.0m, StitchCommand.Jump),
                    new StitchPoint(0.0m, 0.0m, StitchCommand.Stitch),
                    new StitchPoint(1.0m, 0.0m, StitchCommand.Stitch),
                    new StitchPoint(1.0m, 0.0m, StitchCommand.End)
                ])
            ]
        };

        // 1. Missing trace (e.g., imported raw machine file) -> null phases, Unverified.
        var (nullPhases, nullSummary) = StitchPhaseAligner.Align(document, null);
        Assert.Null(nullPhases);
        Assert.False(nullSummary.Verified);
        Assert.Equal(2, nullSummary.UnknownStitches);

        // 2. Coordinate mismatch by 0.1 mm -> fail safe, never infer by index.
        var wrongCoord = new StitchPhaseTrace(1, 10,
        [
            new EmittedStitchPhaseEntry(0, 0, 0, StitchPhaseTag.Underlay),
            new EmittedStitchPhaseEntry(0, 11, 0, StitchPhaseTag.Cover)
        ]);
        var (badCoordPhases, badCoordSummary) = StitchPhaseAligner.Align(document, wrongCoord);
        Assert.Null(badCoordPhases);
        Assert.False(badCoordSummary.Verified);

        // 3. Block index mismatch -> fail safe.
        var wrongBlock = new StitchPhaseTrace(1, 10,
        [
            new EmittedStitchPhaseEntry(0, 0, 0, StitchPhaseTag.Underlay),
            new EmittedStitchPhaseEntry(1, 10, 0, StitchPhaseTag.Cover)
        ]);
        var (badBlockPhases, badBlockSummary) = StitchPhaseAligner.Align(document, wrongBlock);
        Assert.Null(badBlockPhases);
        Assert.False(badBlockSummary.Verified);

        // 4. Extra unconsumed trace entry -> fail safe.
        var extraEntry = new StitchPhaseTrace(1, 10,
        [
            new EmittedStitchPhaseEntry(0, 0, 0, StitchPhaseTag.Underlay),
            new EmittedStitchPhaseEntry(0, 10, 0, StitchPhaseTag.Cover),
            new EmittedStitchPhaseEntry(0, 20, 0, StitchPhaseTag.Cover)
        ]);
        var (extraPhases, extraSummary) = StitchPhaseAligner.Align(document, extraEntry);
        Assert.Null(extraPhases);
        Assert.False(extraSummary.Verified);

        // 5. Unsupported trace version -> fail safe.
        var badVersion = new StitchPhaseTrace(2, 10,
        [
            new EmittedStitchPhaseEntry(0, 0, 0, StitchPhaseTag.Underlay),
            new EmittedStitchPhaseEntry(0, 10, 0, StitchPhaseTag.Cover)
        ]);
        var (verPhases, verSummary) = StitchPhaseAligner.Align(document, badVersion);
        Assert.Null(verPhases);
        Assert.False(verSummary.Verified);
    }

    [Fact]
    public void LegacyOneShotPayloadNeverIncludesTraceFlagWhenOff()
    {
        string temp = Directory.CreateTempSubdirectory("mautheu-payload-off-").FullName;
        try
        {
            string art = Path.Combine(temp, "sample.png");
            File.WriteAllBytes(art, [0x89, 0x50, 0x4E, 0x47]);
            var review = SyntheticReviewedDrawing(art);

            string legacyPayload = PythonDrawingEngine.Encode(review, options: null, allowPartialExport: false);
            Assert.DoesNotContain("include_phase_trace", legacyPayload, StringComparison.Ordinal);

            string tracedPayload = StitchPhaseTraceContract.WithIncludePhaseTrace(legacyPayload);
            Assert.Contains("\"include_phase_trace\":true", tracedPayload, StringComparison.Ordinal);
        }
        finally
        {
            DeleteDirectoryBestEffort(temp);
        }
    }

    [Fact]
    public async Task SideEffectfulTracedExportNeverRetriesAfterWorkerCrash()
    {
        string python = FindAnyPython();
        string temp = Directory.CreateTempSubdirectory("mautheu-traced-crash-").FullName;
        string markerFile = Path.Combine(temp, "traced_writes.txt");
        try
        {
            string art = Path.Combine(temp, "sample.png");
            await File.WriteAllBytesAsync(art, [0x89, 0x50, 0x4E, 0x47]);
            await File.WriteAllTextAsync(Path.Combine(temp, "python_worker.py"), $$$"""
                import json, os, pathlib, struct, sys

                proto_out_fd = os.dup(1)
                os.dup2(2, 1)
                sys.stdout = sys.stderr
                proto_out = os.fdopen(proto_out_fd, "wb", buffering=0)
                proto_in = sys.stdin.buffer
                hdr = struct.Struct(">4sI")
                marker = pathlib.Path(r"{{{markerFile.Replace("\\", "\\\\")}}}")

                def read_msg():
                    raw_hdr = proto_in.read(8)
                    if not raw_hdr:
                        return None
                    _, length = hdr.unpack(raw_hdr)
                    return json.loads(proto_in.read(length).decode("utf-8"))

                def send_msg(obj):
                    data = json.dumps(obj).encode("utf-8")
                    proto_out.write(hdr.pack(b"MTW1", len(data)) + data)
                    proto_out.flush()

                while True:
                    req = read_msg()
                    if req is None:
                        break
                    op = req["op"]
                    req_id = req["id"]
                    if op == "ping":
                        send_msg({"protocol_version": 1, "id": req_id, "ok": True, "result": {"pid": os.getpid(), "protocol_version": 1, "capabilities": ["ping", "shutdown", "source_preview", "plan", "export_pes", "codec"]}})
                    elif op == "shutdown":
                        send_msg({"protocol_version": 1, "id": req_id, "ok": True, "result": {"shutting_down": True}})
                        break
                    elif op == "export_pes":
                        n = int(marker.read_text()) if marker.exists() else 0
                        marker.write_text(str(n + 1))
                        os._exit(99)
                """, new UTF8Encoding(false));

            await using PersistentPythonWorker worker = new(new PythonWorkerOptions(temp, python)
            {
                EnableOneShotFallback = true
            });
            var drawing = new PersistentPythonDrawingEngine(worker);
            ReviewedDrawing review = SyntheticReviewedDrawing(art);

            PesExportWithTraceResult result = await drawing.ExportWithPhaseTraceAsync(
                review, Path.Combine(temp, "out.pes"), CancellationToken.None);

            Assert.Equal(DrawStage.Failed, result.Update.Stage);
            Assert.Equal(DrawIssue.AutomationFailed, result.Update.Issue);
            Assert.Null(result.PhaseTrace);
            Assert.Equal("1", await File.ReadAllTextAsync(markerFile));
            Assert.Null(worker.ActiveProcessId);
        }
        finally
        {
            DeleteDirectoryBestEffort(temp);
        }
    }

    [RealPythonFact]
    public async Task RealEngineObjectTapeProducesVerifiedUnderlayCoverOrderingAndMatchesOneShot()
    {
        string runner = Path.GetFullPath(Environment.GetEnvironmentVariable(RunnerVariable)!);
        string python = ResolveRealPython(runner);
        string fixturePng = Path.Combine(AppContext.BaseDirectory, "fixtures", "vi_du.png");
        string temp = Directory.CreateTempSubdirectory("mautheu-real-phase-").FullName;
        try
        {
            using CancellationTokenSource timeout = new(TimeSpan.FromSeconds(60));
            var request = new PreviewRequest(fixturePng, TargetSoftware.PeDesign, 80, null, null, FabricCatalog.TrialPresets[0]);

            // 1. Persistent runtime object tape on vi_du.png
            await using DesktopRuntimeServices runtime = new(runner, python);
            EmbroideryPlan plan = await runtime.PreviewService.AnalyzeAsync(request, timeout.Token);
            int warmPid = Assert.NotNull(runtime.Worker.ActiveProcessId);
            ReviewedDrawing review = new(request, plan);

            ObjectStitchTapeResult persistentTape = await runtime.ObjectStitchTapeService.GenerateAsync(
                review, confirmPartialExportAsync: null, timeout.Token);

            Assert.True(persistentTape.Succeeded);
            Assert.NotNull(persistentTape.Document);
            Assert.NotNull(persistentTape.CommandPhases);
            Assert.NotNull(persistentTape.PhaseAlignment);
            Assert.True(persistentTape.PhaseAlignment!.Verified);
            Assert.True(persistentTape.PhaseAlignment.UnderlayStitches > 0);
            Assert.True(persistentTape.PhaseAlignment.CoverStitches > 0);
            Assert.Equal(
                persistentTape.Document!.Blocks.Sum(b => b.Stitches.Count),
                persistentTape.CommandPhases!.Count);
            Assert.Equal(warmPid, runtime.Worker.ActiveProcessId);

            // Verify every non-STITCH command is Unknown, and Tatami blocks sew Underlay before Cover.
            int cmdCursor = 0;
            for (int b = 0; b < persistentTape.Document.Blocks.Count; b++)
            {
                StitchBlock block = persistentTape.Document.Blocks[b];
                List<StitchPhaseTag> stitchPhases = [];
                foreach (StitchPoint pt in block.Stitches)
                {
                    StitchPhaseTag tag = persistentTape.CommandPhases[cmdCursor++];
                    if (pt.Command != StitchCommand.Stitch)
                        Assert.Equal(StitchPhaseTag.Unknown, tag);
                    else
                        stitchPhases.Add(tag);
                }

                if (stitchPhases.Contains(StitchPhaseTag.Underlay) && stitchPhases.Contains(StitchPhaseTag.Cover))
                {
                    int lastUnderlay = stitchPhases.LastIndexOf(StitchPhaseTag.Underlay);
                    int firstCover = stitchPhases.IndexOf(StitchPhaseTag.Cover);
                    Assert.True(lastUnderlay < firstCover, $"Expected Underlay before Cover in block {b}.");
                }
            }

            // 2. One-shot fallback parity
            var oneShotService = new ObjectStitchTapeService(
                new PythonDrawingEngine(runner, python),
                new PythonEmbroideryCodec(runner, python));
            ObjectStitchTapeResult oneShotTape = await oneShotService.GenerateAsync(
                review, confirmPartialExportAsync: null, timeout.Token);

            Assert.True(oneShotTape.Succeeded);
            Assert.NotNull(oneShotTape.CommandPhases);
            Assert.Equal(persistentTape.CommandPhases, oneShotTape.CommandPhases);
            Assert.Equal(persistentTape.PhaseAlignment, oneShotTape.PhaseAlignment);

            // 3. Synthetic partial-export & edited hard-block guards remain intact on traced tape generation!
            string syntheticArt = Path.Combine(temp, "synth.png");
            await File.WriteAllBytesAsync(syntheticArt, [0x89, 0x50, 0x4E, 0x47]);

            // Region 1: valid 20x20 Tatami; Region 2: tiny 0.08x0.08 Tatami (omitted -> requires consent)
            var validOutline = new DesignPoint[] { new(-20, -10), new(0, -10), new(0, 10), new(-20, 10) };
            var tinyOutline = new DesignPoint[] { new(10.00f, 0.00f), new(10.08f, 0.00f), new(10.04f, 0.06f) };
            var partialPlan = new EmbroideryPlan(40, 20,
            [
                new EmbroideryShape(1, StitchKind.Tatami, "#112233", validOutline, [], 0),
                new EmbroideryShape(2, StitchKind.Tatami, "#AA2211", tinyOutline, [], 0),
            ],
            [
                new RegionAdvice(1, StitchKind.Tatami, StitchKind.Tatami, "#112233", 1),
                new RegionAdvice(2, StitchKind.Tatami, StitchKind.Tatami, "#AA2211", 1),
            ]);
            var partialReq = new PreviewRequest(syntheticArt, TargetSoftware.PeDesign, 40, null, null, FabricCatalog.TrialPresets[0]);
            var partialReview = new ReviewedDrawing(partialReq, partialPlan);

            // 3a. Default without consent -> blocked (no tape).
            ObjectStitchTapeResult blocked = await runtime.ObjectStitchTapeService.GenerateAsync(
                partialReview, confirmPartialExportAsync: null, timeout.Token);
            Assert.False(blocked.Succeeded);
            Assert.Null(blocked.Document);
            Assert.Null(blocked.CommandPhases);
            Assert.True(blocked.ExportUpdate.Issue is DrawIssue.PesPartialExportBlocked or DrawIssue.PesEmptyTatami);

            // 3b. Explicit user consent -> succeeds with verified underlay -> cover trace!
            bool promptSeen = false;
            ObjectStitchTapeResult consented = await runtime.ObjectStitchTapeService.GenerateAsync(
                partialReview,
                (prompt, _) =>
                {
                    promptSeen = true;
                    Assert.NotEmpty(prompt.OmittedRegions);
                    return Task.FromResult(true);
                },
                timeout.Token);
            Assert.True(promptSeen);
            Assert.True(consented.Succeeded);
            Assert.True(consented.PartialExportConfirmed);
            Assert.NotNull(consented.CommandPhases);
            Assert.True(consented.PhaseAlignment!.Verified);
            Assert.True(consented.PhaseAlignment.UnderlayStitches > 0);
            Assert.True(consented.PhaseAlignment.CoverStitches > 0);

            // 3c. Edited omitted region -> hard-blocked (PesEmptyEditedRegion), consent never asked.
            var editedPlan = partialPlan.ApplyRegionSettings(new Dictionary<int, StitchSettings>
            {
                [2] = new StitchSettings(SpacingMm: 0.40m)
            });
            bool editedPromptSeen = false;
            ObjectStitchTapeResult editedBlocked = await runtime.ObjectStitchTapeService.GenerateAsync(
                new ReviewedDrawing(partialReq, editedPlan),
                (_, _) => { editedPromptSeen = true; return Task.FromResult(true); },
                timeout.Token);
            Assert.False(editedBlocked.Succeeded);
            Assert.False(editedPromptSeen);
            Assert.Equal(DrawIssue.PesEmptyEditedRegion, editedBlocked.ExportUpdate.Issue);

            // 4. Imported raw PES file directly via EmbroideryDocumentService has no phase trace -> all Unknown.
            string exportedPes = Path.Combine(temp, "raw_import.pes");
            DrawUpdate rawExport = await runtime.PesExportEngine.ExportAsync(review, exportedPes, timeout.Token);
            Assert.Equal(DrawStage.Completed, rawExport.Stage);
            EmbroideryDocument rawImported = await runtime.DocumentService.OpenAsync(exportedPes, timeout.Token);
            var (rawPhases, rawSummary) = StitchPhaseAligner.Align(rawImported, null);
            Assert.Null(rawPhases);
            Assert.False(rawSummary.Verified);
            Assert.Equal(rawSummary.TotalStitches, rawSummary.UnknownStitches);
            Assert.Equal(0, rawSummary.UnderlayStitches);
            Assert.Equal(0, rawSummary.CoverStitches);
        }
        finally
        {
            DeleteDirectoryBestEffort(temp);
        }
    }

    private static ReviewedDrawing SyntheticReviewedDrawing(string artworkPath)
    {
        var outline = new DesignPoint[] { new(-10, -10), new(10, -10), new(10, 10), new(-10, 10) };
        var shape = new EmbroideryShape(1, StitchKind.Tatami, "#112233", outline, [], 0);
        var region = new RegionAdvice(1, StitchKind.Tatami, StitchKind.Tatami, "#112233", 1);
        var plan = new EmbroideryPlan(20, 20, [shape], [region]);
        var request = new PreviewRequest(artworkPath, TargetSoftware.PeDesign, 20, null, null, FabricCatalog.TrialPresets[0]);
        return new ReviewedDrawing(request, plan);
    }

    private static string FindAnyPython()
    {
        string? configured = Environment.GetEnvironmentVariable(PythonVariable);
        if (!string.IsNullOrWhiteSpace(configured) && File.Exists(configured))
            return Path.GetFullPath(configured);

        foreach (string candidate in new[] { "/opt/homebrew/bin/python3", "/usr/local/bin/python3", "/usr/bin/python3" })
        {
            if (File.Exists(candidate))
                return candidate;
        }
        throw new InvalidOperationException("No Python interpreter found.");
    }

    private static string ResolveRealPython(string runner)
    {
        string? python = Environment.GetEnvironmentVariable(PythonVariable);
        return string.IsNullOrWhiteSpace(python) ? Path.Combine(runner, "runtime", "python.exe") : Path.GetFullPath(python);
    }

    private static void DeleteDirectoryBestEffort(string dir)
    {
        try
        {
            if (Directory.Exists(dir))
                Directory.Delete(dir, recursive: true);
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException) { }
    }

    private sealed class RealPythonFactAttribute : FactAttribute
    {
        public RealPythonFactAttribute()
        {
            if (string.IsNullOrWhiteSpace(Environment.GetEnvironmentVariable(RunnerVariable)))
                Skip = $"Set {RunnerVariable} to run real Python phase provenance integration tests.";
        }
    }
}
