using System.Diagnostics;
using System.Text;
using MauTheu.Application;
using MauTheu.Domain;
using MauTheu.Infrastructure;
using Xunit;

namespace MauTheu.Tests;

public sealed class DesktopRuntimeWorkerLifecycleTests
{
    private const string RunnerVariable = "MAUTHEU_PHASE1_RUNNER";
    private const string PythonVariable = "MAUTHEU_PHASE1_PYTHON";

    [Fact]
    public async Task WarmWorkerReusesProcessIsolatesErrorsAndSeparatesStderr()
    {
        string python = FindAnyPython();
        string temp = Directory.CreateTempSubdirectory("mautheu-mock-worker-").FullName;
        try
        {
            WriteMockWorker(temp, """
                import json, os, struct, sys

                proto_out_fd = os.dup(1)
                os.dup2(2, 1)
                sys.stdout = sys.stderr
                proto_out = os.fdopen(proto_out_fd, "wb", buffering=0)
                proto_in = sys.stdin.buffer
                hdr = struct.Struct(">4sI")

                def read_msg():
                    raw_hdr = proto_in.read(8)
                    if not raw_hdr:
                        return None
                    magic, length = hdr.unpack(raw_hdr)
                    assert magic == b"MTW1"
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
                    elif op == "echo":
                        print("NOISE_ON_STDOUT_REDIRECTED_TO_STDERR", flush=True)
                        send_msg({"protocol_version": 1, "id": req_id, "ok": True, "result": {"pid": os.getpid(), "val": req["payload"]["v"]}})
                    elif op == "fail_soft":
                        send_msg({"protocol_version": 1, "id": req_id, "ok": False, "error": {"code": "image_empty", "message": "soft failure", "parameters": {}, "warnings": []}})
                """);

            await using PersistentPythonWorker worker = new(new PythonWorkerOptions(temp, python)
            {
                EnableOneShotFallback = false
            });

            await worker.WarmUpAsync();
            int pid1 = Assert.NotNull(worker.ActiveProcessId);

            WorkerCallOutcome echo = await worker.ExecuteAsync("echo", new { v = "xin chào" },
                WorkerOperationMode.ReadOnly, CancellationToken.None);
            Assert.True(echo.Response.Ok);
            Assert.Equal("xin chào", echo.Response.Result.GetProperty("val").GetString());
            Assert.Equal(pid1, echo.Response.Result.GetProperty("pid").GetInt32());

            WorkerCallOutcome softErr = await worker.ExecuteAsync("fail_soft", new { },
                WorkerOperationMode.ReadOnly, CancellationToken.None);
            Assert.False(softErr.Response.Ok);
            Assert.Equal("image_empty", softErr.Response.Error!.Code);

            // Process stayed alive after soft application error.
            Assert.Equal(pid1, worker.ActiveProcessId);

            await worker.DisposeAsync();
            Assert.Null(worker.ActiveProcessId);
            AssertProcessExited(pid1);
        }
        finally
        {
            DeleteDirectoryBestEffort(temp);
        }
    }

    [Fact]
    public async Task ReadOnlyOperationRecoversFromWorkerCrashWhileSideEffectfulNeverRetriesAfterDispatch()
    {
        string python = FindAnyPython();
        string temp = Directory.CreateTempSubdirectory("mautheu-crash-worker-").FullName;
        string markerFile = Path.Combine(temp, "side_effect_count.txt");
        string readCounterFile = Path.Combine(temp, "readonly_count.txt");
        try
        {
            WriteMockWorker(temp, $$$"""
                import json, os, pathlib, struct, sys

                proto_out_fd = os.dup(1)
                os.dup2(2, 1)
                sys.stdout = sys.stderr
                proto_out = os.fdopen(proto_out_fd, "wb", buffering=0)
                proto_in = sys.stdin.buffer
                hdr = struct.Struct(">4sI")
                marker = pathlib.Path(r"{{{markerFile.Replace("\\", "\\\\")}}}")
                rcount = pathlib.Path(r"{{{readCounterFile.Replace("\\", "\\\\")}}}")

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
                    elif op == "crash_once_readonly":
                        n = int(rcount.read_text()) if rcount.exists() else 0
                        rcount.write_text(str(n + 1))
                        if n == 0:
                            os._exit(99)
                        send_msg({"protocol_version": 1, "id": req_id, "ok": True, "result": {"pid": os.getpid(), "attempt": n + 1}})
                    elif op == "export_pes":
                        n = int(marker.read_text()) if marker.exists() else 0
                        marker.write_text(str(n + 1))
                        # Simulate crash after side-effectful write started, leaving an uncertain result.
                        os._exit(99)
                """);

            await using PersistentPythonWorker worker = new(new PythonWorkerOptions(temp, python)
            {
                EnableOneShotFallback = true
            });

            await worker.WarmUpAsync();
            int initialPid = Assert.NotNull(worker.ActiveProcessId);

            // ReadOnly crash recovers automatically on a fresh PID.
            WorkerCallOutcome recovered = await worker.ExecuteAsync(
                "crash_once_readonly", new { }, WorkerOperationMode.ReadOnly, CancellationToken.None);
            Assert.True(recovered.Response.Ok);
            Assert.Equal(2, recovered.Response.Result.GetProperty("attempt").GetInt32());
            int recoveredPid = Assert.NotNull(worker.ActiveProcessId);
            Assert.NotEqual(initialPid, recoveredPid);
            AssertProcessExited(initialPid);

            // SideEffectful crash after dispatch MUST NOT retry and MUST NOT fall back!
            var drawing = new PersistentPythonDrawingEngine(worker);
            var review = SampleReviewedDrawing(Path.Combine(temp, "sample.png"));
            DrawUpdate update = await drawing.ExportAsync(review, Path.Combine(temp, "out.pes"), CancellationToken.None);

            Assert.Equal(DrawStage.Failed, update.Stage);
            Assert.Equal(DrawIssue.AutomationFailed, update.Issue);
            Assert.Equal("1", await File.ReadAllTextAsync(markerFile));
            Assert.Null(worker.ActiveProcessId);
            AssertProcessExited(recoveredPid);
        }
        finally
        {
            DeleteDirectoryBestEffort(temp);
        }
    }

    [Fact]
    public async Task CancellationAndTimeoutKillStuckWorkerAndRespawnCleanly()
    {
        string python = FindAnyPython();
        string temp = Directory.CreateTempSubdirectory("mautheu-cancel-worker-").FullName;
        try
        {
            WriteMockWorker(temp, """
                import json, os, struct, sys, time

                proto_out_fd = os.dup(1)
                os.dup2(2, 1)
                sys.stdout = sys.stderr
                proto_out = os.fdopen(proto_out_fd, "wb", buffering=0)
                proto_in = sys.stdin.buffer
                hdr = struct.Struct(">4sI")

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
                    elif op == "hang":
                        time.sleep(30)
                        send_msg({"protocol_version": 1, "id": req_id, "ok": True, "result": {}})
                """);

            await using PersistentPythonWorker worker = new(new PythonWorkerOptions(temp, python)
            {
                DefaultRequestTimeout = TimeSpan.FromMilliseconds(250),
                EnableOneShotFallback = false
            });

            await worker.WarmUpAsync();
            int pidBeforeCancel = Assert.NotNull(worker.ActiveProcessId);

            // 1. Caller cancellation kills stuck subprocess promptly.
            using CancellationTokenSource cancel = new(TimeSpan.FromMilliseconds(150));
            await Assert.ThrowsAnyAsync<OperationCanceledException>(() =>
                worker.ExecuteAsync("hang", new { }, WorkerOperationMode.ReadOnly, cancel.Token, TimeSpan.FromSeconds(10)));
            Assert.Null(worker.ActiveProcessId);
            AssertProcessExited(pidBeforeCancel);

            // 2. Subsequent call spawns a healthy new worker.
            await worker.WarmUpAsync();
            int pidBeforeTimeout = Assert.NotNull(worker.ActiveProcessId);
            Assert.NotEqual(pidBeforeCancel, pidBeforeTimeout);

            // 3. Per-request timeout kills stuck subprocess promptly.
            await Assert.ThrowsAsync<TimeoutException>(() =>
                worker.ExecuteAsync("hang", new { }, WorkerOperationMode.ReadOnly, CancellationToken.None));
            Assert.Null(worker.ActiveProcessId);
            AssertProcessExited(pidBeforeTimeout);

            // 4. Worker recovers cleanly again.
            await worker.WarmUpAsync();
            Assert.NotNull(worker.ActiveProcessId);
        }
        finally
        {
            DeleteDirectoryBestEffort(temp);
        }
    }

    [Fact]
    public async Task MissingPersistentWorkerScriptFallsBackCleanlyToOneShotWhenEnabled()
    {
        string python = FindAnyPython();
        string temp = Directory.CreateTempSubdirectory("mautheu-fallback-").FullName;
        try
        {
            string fakeArt = Path.Combine(temp, "demo.png");
            await File.WriteAllBytesAsync(fakeArt, [1, 2, 3]);
            // Minimal one-shot ve_theu.py stub, NO python_worker.py present.
            await File.WriteAllTextAsync(Path.Combine(temp, "ve_theu.py"), """
                import json, sys
                if "--source-preview" in sys.argv:
                    print(json.dumps({"png": "AQID", "frame": [0.1, 0.1, 0.8, 0.8]}))
                """);

            await using PersistentPythonWorker worker = new(new PythonWorkerOptions(temp, python)
            {
                EnableOneShotFallback = true
            });
            var preview = new PersistentPythonPreviewEngine(worker);
            ArtworkPreview result = await preview.LoadArtworkAsync(fakeArt, CancellationToken.None);

            Assert.Equal(new byte[] { 1, 2, 3 }, result.Png);
            Assert.Equal(0.8f, result.Frame.Width, 3);
            Assert.Null(worker.ActiveProcessId);
        }
        finally
        {
            DeleteDirectoryBestEffort(temp);
        }
    }

    [Fact]
    public async Task StartupHandshakeRejectsMissingCapabilitiesAndReapsWorker()
    {
        string python = FindAnyPython();
        string temp = Directory.CreateTempSubdirectory("mautheu-badcap-").FullName;
        try
        {
            WriteMockWorker(temp, """
                import json, os, struct, sys
                proto_out_fd = os.dup(1)
                os.dup2(2, 1)
                sys.stdout = sys.stderr
                proto_out = os.fdopen(proto_out_fd, "wb", buffering=0)
                proto_in = sys.stdin.buffer
                hdr = struct.Struct(">4sI")
                raw_hdr = proto_in.read(8)
                _, length = hdr.unpack(raw_hdr)
                req = json.loads(proto_in.read(length).decode("utf-8"))
                data = json.dumps({"protocol_version": 1, "id": req["id"], "ok": True, "result": {"pid": os.getpid(), "protocol_version": 1, "capabilities": ["ping"]}}).encode("utf-8")
                proto_out.write(hdr.pack(b"MTW1", len(data)) + data)
                proto_out.flush()
                """);

            await using PersistentPythonWorker worker = new(new PythonWorkerOptions(temp, python)
            {
                EnableOneShotFallback = false
            });
            WorkerTransportException error = await Assert.ThrowsAsync<WorkerTransportException>(() => worker.WarmUpAsync());
            Assert.False(error.Dispatched);
            Assert.Contains("capability", error.Message, StringComparison.OrdinalIgnoreCase);
            Assert.Null(worker.ActiveProcessId);
        }
        finally
        {
            DeleteDirectoryBestEffort(temp);
        }
    }

    [Fact]
    public async Task ObjectStitchTapeServicePreservesPartialExportConsentAndCleansStaging()
    {
        string temp = Directory.CreateTempSubdirectory("mautheu-tape-unit-").FullName;
        try
        {
            string art = Path.Combine(temp, "design.png");
            await File.WriteAllBytesAsync(art, [0x89, 0x50, 0x4E, 0x47]);
            ReviewedDrawing review = SampleReviewedDrawing(art);

            var fakePes = new FakePartialPesEngine();
            var fakeCodec = new FakeImportCodec();
            var service = new ObjectStitchTapeService(fakePes, fakeCodec);

            // Denied consent -> no tape returned, second attempt not run.
            ObjectStitchTapeResult denied = await service.GenerateAsync(
                review, (_, _) => Task.FromResult(false), CancellationToken.None);
            Assert.False(denied.Succeeded);
            Assert.Null(denied.Document);
            Assert.Equal(DrawIssue.PesPartialExportBlocked, denied.ExportUpdate.Issue);
            Assert.Equal(1, fakePes.Calls);
            Assert.Equal(0, fakeCodec.ImportCalls);

            // Confirmed consent -> retries with allowPartialExport=true and returns validated EmbroideryDocument.
            ObjectStitchTapeResult confirmed = await service.GenerateAsync(
                review, (_, _) => Task.FromResult(true), CancellationToken.None, documentName: "mẫu-thử");
            Assert.True(confirmed.Succeeded);
            Assert.True(confirmed.PartialExportConfirmed);
            Assert.NotNull(confirmed.Document);
            Assert.Equal("mẫu-thử", confirmed.Document!.Name);
            Assert.Equal(DocumentMode.ColoredStitch, confirmed.Document.Mode);
            Assert.Equal(SourceFormat.Pes, confirmed.Document.SourceFormat);
            Assert.Equal(1, fakeCodec.ImportCalls);
            Assert.False(File.Exists(fakeCodec.LastImportedPath!));
        }
        finally
        {
            DeleteDirectoryBestEffort(temp);
        }
    }

    [RealPythonFact]
    public async Task DesktopRuntimeServicesMatchesOneShotPreviewAndGeneratesRealSewnTapeOnSingleWarmWorker()
    {
        string runner = Path.GetFullPath(Environment.GetEnvironmentVariable(RunnerVariable)!);
        string python = ResolveRealPython(runner);
        string fixturePng = Path.Combine(AppContext.BaseDirectory, "fixtures", "vi_du.png");
        string temp = Directory.CreateTempSubdirectory("mautheu-warm-integration-").FullName;
        try
        {
            string unicodeDir = Path.Combine(temp, "thư mục mẫu");
            Directory.CreateDirectory(unicodeDir);
            string unicodePng = Path.Combine(unicodeDir, "mẫu thử.png");
            File.Copy(fixturePng, unicodePng);

            using CancellationTokenSource timeout = new(TimeSpan.FromSeconds(60));
            var request = new PreviewRequest(unicodePng, TargetSoftware.PeDesign, 80, null, null, FabricCatalog.TrialPresets[0]);

            // One-shot baseline
            var oneShot = new PythonPreviewEngine(runner, python);
            EmbroideryPlan baseline = await oneShot.AnalyzeAsync(request, timeout.Token);

            // Persistent runtime facade
            await using DesktopRuntimeServices runtime = new(runner, python);
            await runtime.WarmUpAsync(timeout.Token);
            int warmPid = Assert.NotNull(runtime.Worker.ActiveProcessId);

            ArtworkPreview source = await runtime.ArtworkPreviewEngine.LoadArtworkAsync(unicodePng, timeout.Token);
            Assert.NotEmpty(source.Png);
            Assert.Equal(warmPid, runtime.Worker.ActiveProcessId);

            EmbroideryPlan warmPlan = await runtime.PreviewService.AnalyzeAsync(request, timeout.Token);
            Assert.Equal(baseline.WidthMm, warmPlan.WidthMm);
            Assert.Equal(baseline.HeightMm, warmPlan.HeightMm);
            Assert.Equal(baseline.Regions.Count, warmPlan.Regions.Count);
            Assert.Equal(baseline.Shapes.Count, warmPlan.Shapes.Count);
            Assert.Equal(baseline.ColorCount, warmPlan.ColorCount);
            Assert.Equal(baseline.Simplified, warmPlan.Simplified);
            Assert.Equal(warmPid, runtime.Worker.ActiveProcessId);

            // Real sewn tape for object preview via ObjectStitchTapeService
            ReviewedDrawing reviewed = new(request, warmPlan);
            ObjectStitchTapeResult tape = await runtime.ObjectStitchTapeService.GenerateAsync(
                reviewed, confirmPartialExportAsync: null, timeout.Token);
            Assert.True(tape.Succeeded, $"Tape generation failed: {tape.ExportUpdate.Issue}");
            Assert.NotNull(tape.Document);
            Assert.Equal(DocumentMode.ColoredStitch, tape.Document!.Mode);
            Assert.Equal(SourceFormat.Pes, tape.Document.SourceFormat);
            Assert.True(tape.Document.Statistics.StitchCount > 100);
            Assert.NotNull(tape.Document.Statistics.BoundsMm);
            StitchBounds bounds = tape.Document.Statistics.BoundsMm!;
            Assert.InRange(Math.Abs((double)bounds.WidthMm - warmPlan.WidthMm), 0, 2.0);
            Assert.InRange(Math.Abs((double)bounds.HeightMm - warmPlan.HeightMm), 0, 2.0);
            // Verify centered mm registration (+X right, +Y down) aligns with EmbroideryPlan frame.
            double planMinX = warmPlan.Shapes.SelectMany(s => s.Outline).Min(p => (double)p.X);
            double planMaxX = warmPlan.Shapes.SelectMany(s => s.Outline).Max(p => (double)p.X);
            double planMinY = warmPlan.Shapes.SelectMany(s => s.Outline).Min(p => (double)p.Y);
            double planMaxY = warmPlan.Shapes.SelectMany(s => s.Outline).Max(p => (double)p.Y);
            Assert.True(bounds.MinXMm < 0 && bounds.MaxXMm > 0, "Expected X-centered mm coordinates around 0.");
            Assert.True(bounds.MinYMm < 0 && bounds.MaxYMm > 0, "Expected Y-centered mm coordinates around 0.");
            Assert.InRange(Math.Abs((double)bounds.MinXMm - planMinX), 0, 1.5);
            Assert.InRange(Math.Abs((double)bounds.MaxXMm - planMaxX), 0, 1.5);
            Assert.InRange(Math.Abs((double)bounds.MinYMm - planMinY), 0, 1.5);
            Assert.InRange(Math.Abs((double)bounds.MaxYMm - planMaxY), 0, 1.5);
            double tapeCenterX = ((double)bounds.MinXMm + (double)bounds.MaxXMm) / 2.0;
            double tapeCenterY = ((double)bounds.MinYMm + (double)bounds.MaxYMm) / 2.0;
            double planCenterX = (planMinX + planMaxX) / 2.0;
            double planCenterY = (planMinY + planMaxY) / 2.0;
            Assert.InRange(Math.Abs(tapeCenterX - planCenterX), 0, 1.0);
            Assert.InRange(Math.Abs(tapeCenterY - planCenterY), 0, 1.0);
            Assert.Equal(warmPid, runtime.Worker.ActiveProcessId);

            // Codec lossy guard over the same warm worker
            string dstPath = Path.Combine(unicodeDir, "mẫu xuất.dst");
            EmbroideryCodecException lossy = await Assert.ThrowsAsync<EmbroideryCodecException>(() =>
                runtime.DocumentService.ExportAsync(tape.Document, dstPath,
                    new MachineExportOptions(AllowLossy: false, Sidecar: CompanionColors.None), timeout.Token));
            Assert.Equal("lossy_conversion", lossy.Code);
            Assert.False(File.Exists(dstPath));
            Assert.Equal(warmPid, runtime.Worker.ActiveProcessId);

            CodecOutput exported = await runtime.DocumentService.ExportAsync(tape.Document, dstPath,
                new MachineExportOptions(AllowLossy: true, Sidecar: CompanionColors.Edr), timeout.Token);
            Assert.Equal(2, exported.Paths.Count);
            Assert.True(File.Exists(dstPath));
            Assert.Equal(warmPid, runtime.Worker.ActiveProcessId);

            await runtime.DisposeAsync();
            AssertProcessExited(warmPid);
        }
        finally
        {
            DeleteDirectoryBestEffort(temp);
        }
    }

    private static ReviewedDrawing SampleReviewedDrawing(string artworkPath)
    {
        var outline = new DesignPoint[] { new(-10, -10), new(10, -10), new(10, 10), new(-10, 10) };
        var shape = new EmbroideryShape(1, StitchKind.Tatami, "#112233", outline, [], 0);
        var region = new RegionAdvice(1, StitchKind.Tatami, StitchKind.Tatami, "#112233", 1);
        var plan = new EmbroideryPlan(20, 20, [shape], [region]);
        var request = new PreviewRequest(artworkPath, TargetSoftware.PeDesign, 20, null, null, FabricCatalog.TrialPresets[0]);
        return new ReviewedDrawing(request, plan);
    }

    private sealed class FakePartialPesEngine : IPesExportEngine
    {
        public int Calls { get; private set; }

        public async Task<DrawUpdate> ExportAsync(ReviewedDrawing review, string outputFile,
            CancellationToken cancellationToken, bool allowPartialExport = false)
        {
            Calls++;
            var omitted = new ExportDiagnostic(ExportDiagnostic.RegionOmittedCode, 2, "#223344", "TATAMI",
                null, "no_fill_rows", "increase_size_or_edit_region");
            if (!allowPartialExport)
            {
                return new DrawUpdate(DrawStage.Failed, Issue: DrawIssue.PesPartialExportBlocked)
                {
                    ExportDiagnostics = [omitted]
                };
            }
            await File.WriteAllBytesAsync(outputFile, "#PES0060"u8.ToArray(), cancellationToken);
            return new DrawUpdate(DrawStage.Completed, Completed: review.Plan.Shapes.Count,
                TatamiRowSpacingMm: review.TatamiRowSpacingMm)
            {
                ExportDiagnostics = [omitted]
            };
        }
    }

    private sealed class FakeImportCodec : IEmbroideryFileCodec
    {
        public int ImportCalls { get; private set; }
        public string? LastImportedPath { get; private set; }

        public Task<EmbroideryDocument> ImportAsync(string path, CancellationToken cancellationToken)
        {
            ImportCalls++;
            LastImportedPath = path;
            Assert.True(File.Exists(path));
            var doc = new EmbroideryDocument(DocumentMode.ColoredStitch, SourceFormat.Pes)
            {
                Threads = [new EmbroideryThread("#112233", ThreadColorOrigin.NativeRgb)],
                Blocks =
                [
                    new StitchBlock(0,
                    [
                        new StitchPoint(-5m, -5m, StitchCommand.Jump),
                        new StitchPoint(-5m, -5m, StitchCommand.Stitch),
                        new StitchPoint(5m, 5m, StitchCommand.Stitch),
                        new StitchPoint(5m, 5m, StitchCommand.End)
                    ])
                ]
            };
            return Task.FromResult(doc);
        }

        public Task<CodecOutput> ExportAsync(EmbroideryDocument document, string path, MachineExportOptions options, CancellationToken cancellationToken) =>
            throw new NotImplementedException();
        public Task<RedigitizeEstimate> RedigitizeAsync(EmbroideryDocument document, int blockIndex, CancellationToken cancellationToken) =>
            throw new NotImplementedException();
        public Task<IReadOnlyList<ThreadMatch>> MatchAsync(string rgb, string brand, string? catalogPath, CancellationToken cancellationToken) =>
            throw new NotImplementedException();
        public Task<CodecOutput> ProductionSheetAsync(EmbroideryDocument document, string path, CancellationToken cancellationToken) =>
            throw new NotImplementedException();
    }

    private static void WriteMockWorker(string dir, string source) =>
        File.WriteAllText(Path.Combine(dir, "python_worker.py"), source, new UTF8Encoding(false));

    private static void AssertProcessExited(int pid)
    {
        try
        {
            using Process process = Process.GetProcessById(pid);
            Assert.True(process.WaitForExit(3000), $"Expected subprocess PID {pid} to have exited.");
        }
        catch (ArgumentException)
        {
            // Process no longer exists.
        }
    }

    private static string FindAnyPython()
    {
        string? configured = Environment.GetEnvironmentVariable(PythonVariable);
        if (!string.IsNullOrWhiteSpace(configured) && File.Exists(configured))
            return Path.GetFullPath(configured);

        string[] candidates = OperatingSystem.IsWindows()
            ? ["python.exe", "python3.exe"]
            : ["/opt/homebrew/bin/python3", "/usr/local/bin/python3", "/usr/bin/python3"];
        foreach (string candidate in candidates)
        {
            if (File.Exists(candidate))
                return candidate;
        }
        string pathEnv = Environment.GetEnvironmentVariable("PATH") ?? "";
        foreach (string dir in pathEnv.Split(Path.PathSeparator, StringSplitOptions.RemoveEmptyEntries))
        {
            foreach (string name in OperatingSystem.IsWindows() ? new[] { "python.exe" } : new[] { "python3", "python" })
            {
                string full = Path.Combine(dir, name);
                if (File.Exists(full))
                    return full;
            }
        }
        throw new InvalidOperationException("No Python interpreter found to run mock worker tests.");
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
                Skip = $"Set {RunnerVariable} to run real Python engine integration tests.";
        }
    }
}
