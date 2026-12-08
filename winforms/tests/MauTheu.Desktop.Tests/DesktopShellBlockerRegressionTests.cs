using MauTheu.Application;
using MauTheu.Desktop.Composition;
using MauTheu.Desktop.Localization;
using MauTheu.Desktop.Rendering;
using MauTheu.Desktop.ViewModels;
using MauTheu.Domain;
using MauTheu.Infrastructure;
using Xunit;

namespace MauTheu.Desktop.Tests;

public sealed class DesktopShellBlockerRegressionTests
{
    [Fact]
    public async Task ObjectHideEditReorderInvalidateStaleStitchTapeAndNeverPersistStaleMtheu()
    {
        var (vm, _, _, _, _, _) = DesktopTestFixtures.CreateTestRig("en");
        using var _ = vm;

        vm.LoadDocumentForTesting(DesktopTestFixtures.CreateObjectDocument());
        await vm.GenerateStitchesForSimulationAsync();

        Assert.NotNull(vm.ActiveStitchDocument);
        Assert.NotNull(vm.Canvas.Timeline);
        Assert.True(vm.Canvas.TotalPlaybackStitches > 0);
        Assert.Equal(CanvasViewMode.TrueView, vm.Canvas.ViewMode);
        Assert.Contains("Stitches:", vm.StatusBarMetrics);

        // Set custom viewport to assert undo/redo/hide never alters Zoom/Pan
        vm.Canvas.Zoom = 2.25;
        vm.Canvas.PanX = 32;
        vm.Canvas.PanY = -14;

        // 1. HideRegion(1) clears stale stitch tape, timeline, TrueView -> Vector, metrics, and .mtheu blocks
        Assert.True(vm.HideRegion(1));
        Assert.Null(vm.ActiveStitchDocument);
        Assert.Null(vm.Canvas.Timeline);
        Assert.Null(vm.Canvas.Scene.Timeline);
        Assert.Equal(0, vm.Canvas.TotalPlaybackStitches);
        Assert.Equal(-1, vm.Canvas.PlaybackCommandCount);
        Assert.Equal(CanvasViewMode.Vector, vm.Canvas.ViewMode);
        Assert.Contains("Regions: 1", vm.StatusBarMetrics);
        Assert.DoesNotContain("Stitches:", vm.StatusBarMetrics);
        Assert.Equal(2.25, vm.Canvas.Zoom, precision: 3);
        Assert.Equal(32, vm.Canvas.PanX, precision: 3);
        Assert.Equal(-14, vm.Canvas.PanY, precision: 3);

        string tempDir = Directory.CreateTempSubdirectory("mautheu-stale-mtheu-").FullName;
        try
        {
            string mtheuPath = Path.Combine(tempDir, "after-hide.mtheu");
            await vm.SaveProjectToPathAsync(mtheuPath, overwrite: true);
            EmbroideryDocument saved = await new ZipEmbroideryProjectStore().LoadAsync(mtheuPath, CancellationToken.None);
            Assert.Empty(saved.Blocks);
            Assert.Empty(saved.Threads);
        }
        finally
        {
            Directory.Delete(tempDir, recursive: true);
        }

        // 2. Undo restores correlated 2-region plan AND its correlated stitch tape without touching viewport
        vm.UndoCommand.Execute(null);
        Assert.Equal(2, vm.EffectivePlan!.Regions.Count);
        Assert.NotNull(vm.ActiveStitchDocument);
        Assert.NotNull(vm.Canvas.Timeline);
        Assert.True(vm.Canvas.TotalPlaybackStitches > 0);
        Assert.Equal(2.25, vm.Canvas.Zoom, precision: 3);
        Assert.Equal(32, vm.Canvas.PanX, precision: 3);

        // 3. Redo back to hidden state clears tape AND calls ConfigureTimeline(null) without touching viewport
        vm.Canvas.ViewMode = CanvasViewMode.Split;
        vm.RedoCommand.Execute(null);
        Assert.Single(vm.EffectivePlan!.Regions);
        Assert.Null(vm.ActiveStitchDocument);
        Assert.Null(vm.Canvas.Timeline);
        Assert.Equal(0, vm.Canvas.TotalPlaybackStitches);
        Assert.Equal(CanvasViewMode.Vector, vm.Canvas.ViewMode);
        Assert.Equal(2.25, vm.Canvas.Zoom, precision: 3);

        // 4. Undo back to simulated state, then Edit Region Settings -> clears tape
        vm.UndoCommand.Execute(null);
        Assert.NotNull(vm.ActiveStitchDocument);
        vm.SelectRegion(2);
        vm.RegionInspector.UseCustomSpacing = true;
        vm.RegionInspector.SpacingMm = 0.48m;
        vm.ApplyRegionInspectorSettingsCommand.Execute(null);
        Assert.Null(vm.ActiveStitchDocument);
        Assert.Null(vm.Canvas.Timeline);

        // 5. Undo back to simulated state, then Reorder Region -> clears tape
        vm.UndoCommand.Execute(null);
        Assert.NotNull(vm.ActiveStitchDocument);
        vm.SelectRegion(2);
        vm.MoveSelectedRegionUpCommand.Execute(null);
        Assert.Null(vm.ActiveStitchDocument);
        Assert.Null(vm.Canvas.Timeline);
    }

    [Fact]
    public async Task MidRequestObjectMutationCancelsAndDiscardsStaleSimulationCompletion()
    {
        var (vm, _, pes, _, _, _) = DesktopTestFixtures.CreateTestRig("en");
        using var _ = vm;

        vm.LoadDocumentForTesting(DesktopTestFixtures.CreateObjectDocument());
        TaskCompletionSource<bool> started = new(TaskCreationOptions.RunContinuationsAsynchronously);
        TaskCompletionSource<bool> releaseLateCompletion = new(TaskCreationOptions.RunContinuationsAsynchronously);

        pes.OnExport = async (review, outputFile, allowPartial, token) =>
        {
            started.TrySetResult(true);
            // Simulate a slow worker that completes slightly after cancellation without throwing immediately
            await releaseLateCompletion.Task;
            await File.WriteAllBytesAsync(outputFile, [0x23, 0x50, 0x45, 0x53]);
            return new DrawUpdate(DrawStage.Completed, Completed: review.Plan.Shapes.Count,
                TatamiRowSpacingMm: review.TatamiRowSpacingMm);
        };

        Task simTask = vm.GenerateStitchesForSimulationAsync();
        await started.Task;

        // Mutate Object plan mid-request
        Assert.True(vm.HideRegion(1));
        Assert.Single(vm.EffectivePlan!.Regions);
        Assert.Null(vm.ActiveStitchDocument);

        // Let the stale worker finish -> result MUST be discarded
        releaseLateCompletion.TrySetResult(true);
        await simTask;

        Assert.Null(vm.ActiveStitchDocument);
        Assert.Null(vm.Canvas.Timeline);
        Assert.Equal(0, vm.Canvas.TotalPlaybackStitches);
        Assert.Equal(CanvasViewMode.Vector, vm.Canvas.ViewMode);
    }

    [Fact]
    public async Task UndoableStitchScalingScalesWithoutCumulativeDistortionAndEnforcesHoopAndMachineLimits()
    {
        var (vm, _, _, codec, _, _) = DesktopTestFixtures.CreateTestRig("en");
        using var _ = vm;

        EmbroideryDocument basePes = DesktopTestFixtures.CreateColoredStitchDocument(SourceFormat.Pes);
        StitchBounds origBounds = basePes.Statistics.BoundsMm!;
        vm.LoadDocumentForTesting(basePes);
        Assert.Equal(100m, vm.StitchScalePercent);
        Assert.False(vm.CanResetStitchScale);

        // Scale to 150% -> bounds scale by 1.5x, center preserved, >20% warning active
        vm.StitchScalePercent = 150m;
        StitchBounds scaled150 = vm.ActiveStitchDocument!.Statistics.BoundsMm!;
        Assert.Equal(origBounds.WidthMm * 1.5m, scaled150.WidthMm);
        Assert.Equal(origBounds.HeightMm * 1.5m, scaled150.HeightMm);
        Assert.Equal((origBounds.MinXMm + origBounds.MaxXMm) / 2m, (scaled150.MinXMm + scaled150.MaxXMm) / 2m);
        Assert.Equal(basePes.Statistics.StitchCount, vm.ActiveStitchDocument.Statistics.StitchCount);
        Assert.Equal(basePes.Threads.Count, vm.ActiveStitchDocument.Threads.Count);
        Assert.Equal(basePes.Hoop, vm.ActiveStitchDocument.Hoop);
        Assert.True(vm.IsStitchScaleRisky);
        Assert.True(vm.CanResetStitchScale);
        Assert.True(vm.CanUndo);

        // Export uses actual scaled document
        string tempDir = Directory.CreateTempSubdirectory("mautheu-scale-exp-").FullName;
        EmbroideryDocument? exportedDoc = null;
        codec.OnExport = (doc, path, options, _) =>
        {
            exportedDoc = doc;
            File.WriteAllBytes(path, [1, 2, 3]);
            return Task.FromResult(new CodecOutput([path], []));
        };
        try
        {
            await vm.ExportToPathAsync(Path.Combine(tempDir, "scaled.pes"), overwrite: true);
            Assert.NotNull(exportedDoc);
            Assert.Equal(scaled150.WidthMm, exportedDoc!.Statistics.BoundsMm!.WidthMm);
        }
        finally
        {
            Directory.Delete(tempDir, recursive: true);
        }

        // Multiple absolute resizes (150% -> 125% -> 100%) have ZERO cumulative rounding drift
        vm.StitchScalePercent = 125m;
        vm.StitchScalePercent = 100m;
        Assert.Equal(basePes.Blocks[0].Stitches, vm.ActiveStitchDocument.Blocks[0].Stitches);
        Assert.Equal(basePes.Blocks[1].Stitches, vm.ActiveStitchDocument.Blocks[1].Stitches);

        // Undo reverts 100% -> 125% -> 150% -> 100%
        vm.UndoCommand.Execute(null);
        Assert.Equal(125m, vm.StitchScalePercent);
        Assert.Equal(origBounds.WidthMm * 1.25m, vm.ActiveStitchDocument.Statistics.BoundsMm!.WidthMm);

        // Scaling industrial DST past 12.1mm triggers machine max-stitch warning
        EmbroideryDocument dstDoc = new(DocumentMode.IndustrialStitch, SourceFormat.Dst)
        {
            Name = "dst-limit",
            Threads = [new EmbroideryThread(null, ThreadColorOrigin.Unknown)],
            Blocks =
            [
                new StitchBlock(0,
                [
                    new StitchPoint(0m, 0m, StitchCommand.Jump),
                    new StitchPoint(0m, 0m, StitchCommand.Stitch),
                    new StitchPoint(10m, 0m, StitchCommand.Stitch),
                    new StitchPoint(10m, 0m, StitchCommand.End)
                ])
            ]
        };
        vm.LoadDocumentForTesting(dstDoc);
        vm.SelectedExportFormat = vm.WritableExportFormats.First(f => f.Format == SourceFormat.Dst);
        Assert.False(vm.HasMaxStitchWarning);
        vm.StitchScalePercent = 150m; // 10mm stitch becomes 15mm > 12.1mm
        Assert.True(vm.HasMaxStitchWarning);

        // Scaling past selected hoop triggers hoop warning and blocks export
        vm.SelectedHoopOption = new HoopOption("10×10", new EmbroideryHoop(10m, 10m, "tiny"));
        Assert.True(vm.HasHoopWarning);
    }

    [Fact]
    public async Task SidecarFreeDstUsesSharedStopDisplayPaletteWithoutMutatingThreadRgbOrPersistingTempColors()
    {
        var (vm, _, _, _, _, _) = DesktopTestFixtures.CreateTestRig("en");
        using var _ = vm;

        EmbroideryDocument dstDoc = DesktopTestFixtures.CreateIndustrialStitchDocument(SourceFormat.Dst, unassignedColors: true);
        vm.LoadDocumentForTesting(dstDoc);

        // Sidebar swatches match shared StitchDisplayColor.Resolve per stop
        Assert.Equal(2, vm.StitchBlocks.Count);
        Assert.Equal(Playback.StitchDisplayColor.Resolve(dstDoc.Threads[0], 0), vm.StitchBlocks[0].SwatchHex);
        Assert.Equal(Playback.StitchDisplayColor.Resolve(dstDoc.Threads[1], 1), vm.StitchBlocks[1].SwatchHex);
        Assert.NotEqual(vm.StitchBlocks[0].SwatchHex, vm.StitchBlocks[1].SwatchHex);

        // Simulator active stop frame uses the same shared temporary palette & updates on step + speed change
        vm.ResetPlaybackCommand.Execute(null);
        Assert.NotNull(vm.Canvas.CurrentFrame);
        Assert.True(vm.Canvas.HasActiveStop);
        Assert.Equal(1, vm.Canvas.ActiveStopNumber);
        Assert.Equal(vm.StitchBlocks[0].SwatchHex, vm.Canvas.ActiveStopDisplayRgb);
        Assert.True(vm.Canvas.ActiveStopIsTemporary);
        TimeSpan totalAt750 = vm.Canvas.TotalDuration;
        Assert.True(totalAt750 > TimeSpan.Zero);

        vm.Canvas.StitchesPerMinute = 1500.0;
        Assert.True(vm.Canvas.TotalDuration < totalAt750);

        vm.StepPlaybackForwardCommand.Execute(null);
        vm.StepPlaybackColorNextCommand.Execute(null);
        Assert.Equal(2, vm.Canvas.ActiveStopNumber);
        Assert.Equal(vm.StitchBlocks[1].SwatchHex, vm.Canvas.ActiveStopDisplayRgb);

        // Document thread RGB remains honestly unassigned (never mutated) and .mtheu does not persist temp display RGB
        Assert.All(vm.ActiveStitchDocument!.Threads, t =>
        {
            Assert.Null(t.Rgb);
            Assert.Null(t.DisplayRgb);
            Assert.Equal(ThreadColorOrigin.Unknown, t.ColorOrigin);
        });

        string tempDir = Directory.CreateTempSubdirectory("mautheu-dst-tempcolor-").FullName;
        try
        {
            string mtheuPath = Path.Combine(tempDir, "dst-unassigned.mtheu");
            await vm.SaveProjectToPathAsync(mtheuPath, overwrite: true);
            EmbroideryDocument saved = await new ZipEmbroideryProjectStore().LoadAsync(mtheuPath, CancellationToken.None);
            Assert.All(saved.Threads, t =>
            {
                Assert.Null(t.Rgb);
                Assert.Null(t.DisplayRgb);
                Assert.Equal(ThreadColorOrigin.Unknown, t.ColorOrigin);
            });
        }
        finally
        {
            Directory.Delete(tempDir, recursive: true);
        }

        // Clearing timeline clears VM frame cleanly
        vm.Canvas.ConfigureTimeline(null);
        Assert.Null(vm.Canvas.CurrentFrame);
        Assert.False(vm.Canvas.HasActiveStop);
        Assert.Equal(TimeSpan.Zero, vm.Canvas.TotalDuration);
    }

    [Fact]
    public async Task RealRunner_SyntheticHoled4ColorSvg_AnalyzeSimulateHideEditReorderUndoMidRequest()
    {
        string? runner = Environment.GetEnvironmentVariable("MAUTHEU_PHASE1_RUNNER");
        string? python = Environment.GetEnvironmentVariable("MAUTHEU_PHASE1_PYTHON");
        if (string.IsNullOrWhiteSpace(runner) || string.IsNullOrWhiteSpace(python) || !File.Exists(python))
            return;

        string tempDir = Directory.CreateTempSubdirectory("mautheu-holed-4color-").FullName;
        try
        {
            string svgPath = Path.Combine(tempDir, "synthetic_holed_4color.svg");
            const string holedSvg = """
                <svg xmlns="http://www.w3.org/2000/svg" width="120mm" height="90mm" viewBox="0 0 120 90">
                  <path fill="#1E7748" fill-rule="evenodd" d="M 8 8 H 56 V 42 H 8 Z M 22 18 H 42 V 32 H 22 Z"/>
                  <path fill="#AA2079" fill-rule="evenodd" d="M 64 8 H 112 V 42 H 64 Z M 78 18 H 98 V 32 H 78 Z"/>
                  <path fill="#2563EB" fill-rule="evenodd" d="M 8 48 H 56 V 82 H 8 Z M 22 58 H 42 V 72 H 22 Z"/>
                  <path fill="#D97706" fill-rule="evenodd" d="M 64 48 H 112 V 82 H 64 Z M 78 58 H 98 V 72 H 78 Z"/>
                </svg>
                """;
            await File.WriteAllTextAsync(svgPath, holedSvg);

            using DesktopServices services = DesktopServices.CreateDefault(runner, python, Path.Combine(tempDir, "userdata"));
            var loc = new LocalizationService(null, "en");
            var dialogs = new FakeDialogService();
            var theme = new FakeThemeService();
            using var vm = new MainWindowViewModel(services, loc, dialogs, theme);

            await vm.OpenPathAsync(svgPath);
            await vm.AnalyzeOrStopAsync();
            Assert.NotNull(vm.EffectivePlan);
            Assert.Equal(4, vm.EffectivePlan!.Regions.Count);

            await vm.GenerateStitchesForSimulationAsync();
            Assert.NotNull(vm.ActiveStitchDocument);
            int fullStitches = vm.Canvas.TotalPlaybackStitches;
            Assert.True(fullStitches > 1000, $"Expected real holed 4-color stitches, got {fullStitches}.");
            Assert.Equal(CanvasViewMode.TrueView, vm.Canvas.ViewMode);

            // Blocker 4: Object-generated tape carries verified Underlay & Cover phases with EN/VI labels
            var commands = vm.Canvas.Timeline!.Commands;
            int underlayIdx = Enumerable.Range(0, commands.Length).FirstOrDefault(i => commands[i].Phase == Playback.StitchPhase.Underlay, -1);
            int coverIdx = Enumerable.Range(0, commands.Length).FirstOrDefault(i => commands[i].Phase == Playback.StitchPhase.Cover, -1);
            Assert.True(underlayIdx >= 0, "Expected verified Underlay stitches on Object-generated holed 4-color tape.");
            Assert.True(coverIdx >= 0, "Expected verified Cover stitches on Object-generated holed 4-color tape.");

            vm.Canvas.PlaybackSliderValue = underlayIdx + 1;
            Assert.Equal(Playback.StitchPhase.Underlay, vm.Canvas.CurrentPhase);
            Assert.Equal("Underlay", vm.Canvas.CurrentPhaseLabel);
            vm.ToggleLanguageCommand.Execute(null);
            Assert.Equal("Lớp lót", vm.Canvas.CurrentPhaseLabel);
            vm.Canvas.PlaybackSliderValue = coverIdx + 1;
            Assert.Equal(Playback.StitchPhase.Cover, vm.Canvas.CurrentPhase);
            Assert.Equal("Lớp phủ", vm.Canvas.CurrentPhaseLabel);
            vm.ToggleLanguageCommand.Execute(null);
            Assert.Equal("Cover", vm.Canvas.CurrentPhaseLabel);

            // Hide region -> clears stale tape & .mtheu never saves stale stitches
            int firstRegion = vm.EffectivePlan.Regions[0].Region;
            Assert.True(vm.HideRegion(firstRegion));
            Assert.Null(vm.ActiveStitchDocument);
            Assert.Null(vm.Canvas.Timeline);
            Assert.Equal(0, vm.Canvas.TotalPlaybackStitches);
            Assert.Equal(3, vm.EffectivePlan.Regions.Count);
            Assert.Equal(CanvasViewMode.Vector, vm.Canvas.ViewMode);

            string mtheuPath = Path.Combine(tempDir, "holed-hidden.mtheu");
            await vm.SaveProjectToPathAsync(mtheuPath, overwrite: true);
            EmbroideryDocument saved = await new ZipEmbroideryProjectStore().LoadAsync(mtheuPath, CancellationToken.None);
            Assert.Empty(saved.Blocks);

            // Undo restores correlated tape AND its verified Underlay/Cover phases
            vm.UndoCommand.Execute(null);
            Assert.Equal(4, vm.EffectivePlan.Regions.Count);
            Assert.NotNull(vm.ActiveStitchDocument);
            Assert.Equal(fullStitches, vm.Canvas.TotalPlaybackStitches);
            Assert.Contains(vm.Canvas.Timeline!.Commands, c => c.Phase == Playback.StitchPhase.Underlay);
            Assert.Contains(vm.Canvas.Timeline!.Commands, c => c.Phase == Playback.StitchPhase.Cover);

            // Reorder clears tape
            vm.SelectRegion(vm.EffectivePlan.Regions[1].Region);
            vm.MoveSelectedRegionUpCommand.Execute(null);
            Assert.Null(vm.ActiveStitchDocument);
            Assert.Null(vm.Canvas.Timeline);

            // Raw imported machine file (.pes) remains honestly StitchPhase.Unknown
            string rawPes = Path.Combine(tempDir, "raw-imported.pes");
            await vm.ExportToPathAsync(rawPes, overwrite: true);
            await vm.OpenPathAsync(rawPes);
            Assert.All(vm.Canvas.Timeline!.Commands, c => Assert.Equal(Playback.StitchPhase.Unknown, c.Phase));
            Assert.Equal("Stage: Unknown", vm.Canvas.CurrentPhaseLabel);
        }
        finally
        {
            Directory.Delete(tempDir, recursive: true);
        }
    }
}
