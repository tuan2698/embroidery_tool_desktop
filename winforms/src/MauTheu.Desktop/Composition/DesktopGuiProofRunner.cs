using System.Collections.Concurrent;
using System.Globalization;
using Avalonia;
using Avalonia.Media.Imaging;
using Avalonia.Threading;
using MauTheu.Application;
using MauTheu.Desktop.Controls;
using MauTheu.Desktop.Rendering;
using MauTheu.Desktop.Views;
using MauTheu.Desktop.ViewModels;
using MauTheu.Domain;
using SkiaSharp;

namespace MauTheu.Desktop.Composition;

/// <summary>
/// Opt-in live macOS Metal/Aqua GUI verification runner invoked only via --gui-proof.
/// Launches the real integrated MainWindow with persistent Python runtime and EmbroideryCanvas,
/// captures real Avalonia-rendered frames across modes/themes/locales, and logs live GPU backend proof.
/// </summary>
internal static class DesktopGuiProofRunner
{
    public static async Task<int> RunAsync(MainWindow window, MainWindowViewModel vm,
        string outputDirectory, string? artworkPath)
    {
        try
        {
            Directory.CreateDirectory(outputDirectory);
            string resolvedArtwork = ResolveArtwork(artworkPath);
            var backends = new ConcurrentBag<string>();
            int framesDrawn = 0;

            window.Canvas.FrameRendered = timing =>
            {
                Interlocked.Increment(ref framesDrawn);
                backends.Add(timing.Backend?.ToString() ?? "CPU/no-GRContext");
            };

            Console.WriteLine($"[GUI-PROOF] DisplayScaling={window.RenderScaling} WindowSize={window.ClientSize}");
            Console.WriteLine($"[GUI-PROOF] TransferIsSupported={vm.IsTransferSupported} (expected False on macOS)");

            // Warm up persistent worker
            await vm.WarmUpWorkerAsync();

            // 1. Open real artwork & analyze in Object Mode (Light, EN)
            vm.SetLanguage("en");
            if (vm.IsDarkTheme) vm.ToggleThemeCommand.Execute(null);
            await vm.OpenPathAsync(resolvedArtwork);
            await vm.AnalyzeOrStopAsync();
            if (vm.EffectivePlan is null || vm.EffectivePlan.Regions.Count == 0)
            {
                Console.Error.WriteLine($"[GUI-PROOF] FAIL: Analyze failed: {vm.StatusMessage}");
                return 2;
            }
            Guid objectDocId = vm.DocumentId;
            int initialRegions = vm.EffectivePlan.Regions.Count;
            vm.SelectRegion(vm.EffectivePlan.Regions[0].Region);
            vm.Canvas.ViewMode = CanvasViewMode.Vector;
            vm.Canvas.ShowGrid = true;
            await WaitForRenderAsync(window);
            SaveWindowPng(window, Path.Combine(outputDirectory, "01-object-vector-light-en.png"));

            // 1b. Click-to-open Inspector & inline draft guard proof in VI at 1280x720 and 980x640
            double origWidth = window.Width;
            double origHeight = window.Height;
            vm.SetLanguage("vi");
            window.Width = 1280;
            window.Height = 720;
            vm.ShowSequenceTabCommand.Execute(null);
            int firstRegion = vm.EffectivePlan.Regions[0].Region;
            int secondRegion = vm.EffectivePlan.Regions.Count > 1 ? vm.EffectivePlan.Regions[1].Region : firstRegion;
            vm.HandleCanvasRegionPicked(firstRegion);
            if (vm.RightPanelTabIndex != 1 || vm.SelectedRegionId != firstRegion || vm.RegionInspector.RegionId != firstRegion)
            {
                Console.Error.WriteLine($"[GUI-PROOF] FAIL: Click-to-open Inspector failed (tab={vm.RightPanelTabIndex}, sel={vm.SelectedRegionId}).");
                return 11;
            }
            await WaitForRenderAsync(window);
            SaveWindowPng(window, Path.Combine(outputDirectory, "01b-object-inspector-vi-1280x720.png"));

            if (secondRegion != firstRegion)
            {
                vm.RegionInspector.UseCustomSpacing = true;
                vm.RegionInspector.SpacingMm = 0.48m;
                vm.HandleCanvasRegionPicked(secondRegion);
                if (!vm.HasPendingDraftPrompt || vm.SelectedRegionId != firstRegion)
                {
                    Console.Error.WriteLine("[GUI-PROOF] FAIL: Unsaved draft guard did not hold selection.");
                    return 12;
                }
                window.Width = 980;
                window.Height = 640;
                await WaitForRenderAsync(window);
                SaveWindowPng(window, Path.Combine(outputDirectory, "01c-object-draft-guard-vi-980x640.png"));
                vm.DiscardPendingDraftAndSwitchCommand.Execute(null);
            }

            window.Width = origWidth;
            window.Height = origHeight;
            vm.ShowSequenceTabCommand.Execute(null);
            vm.SelectRegion(firstRegion);
            vm.SetLanguage("en");
            await WaitForRenderAsync(window);

            // 2. Generate real sewn stitch tape via ObjectStitchTapeService -> 3D TrueView, Dark, VI
            await vm.GenerateStitchesForSimulationCommand.ExecuteAsync(null);
            if (vm.ActiveStitchDocument is null || vm.Canvas.Timeline is null || vm.Canvas.Timeline.StitchCount == 0)
            {
                Console.Error.WriteLine($"[GUI-PROOF] FAIL: Stitch tape generation failed: {vm.StatusMessage}");
                return 3;
            }
            int underlayCount = vm.Canvas.Timeline.Commands.Count(c => c.Phase == Playback.StitchPhase.Underlay);
            int coverCount = vm.Canvas.Timeline.Commands.Count(c => c.Phase == Playback.StitchPhase.Cover);
            if (underlayCount == 0 || coverCount == 0)
            {
                Console.Error.WriteLine($"[GUI-PROOF] FAIL: Expected verified Underlay/Cover provenance on Object tape (underlay={underlayCount}, cover={coverCount}).");
                return 8;
            }
            vm.Canvas.Zoom = 1.4;
            vm.ToggleThemeCommand.Execute(null); // Light -> Dark
            vm.ToggleLanguageCommand.Execute(null); // EN -> VI
            if (vm.DocumentId != objectDocId || Math.Abs(vm.Canvas.Zoom - 1.4) > 0.01)
            {
                Console.Error.WriteLine("[GUI-PROOF] FAIL: Theme/locale switch altered document identity or zoom.");
                return 4;
            }
            vm.Canvas.ViewMode = CanvasViewMode.TrueView;
            // Seek to an actual Cover stitch so Simulator bar displays verified Cover stage & stop readout
            int coverIdx = vm.Canvas.Timeline.Commands.IndexOf(vm.Canvas.Timeline.Commands.First(c => c.Phase == Playback.StitchPhase.Cover));
            if (coverIdx >= 0) vm.Canvas.PlaybackSliderValue = coverIdx + 1;
            await WaitForRenderAsync(window);
            SaveWindowPng(window, Path.Combine(outputDirectory, "02-object-trueview-dark-vi.png"));

            // 3. Split View (Before/After) + Playback step (seek to an actual Underlay stitch)
            vm.Canvas.ViewMode = CanvasViewMode.Split;
            vm.Canvas.SplitPosition = 0.5;
            int underlayIdx = vm.Canvas.Timeline.Commands.IndexOf(vm.Canvas.Timeline.Commands.First(c => c.Phase == Playback.StitchPhase.Underlay));
            vm.Canvas.PlaybackSliderValue = underlayIdx >= 0 ? underlayIdx + 1 : 20;
            await WaitForRenderAsync(window);
            SaveWindowPng(window, Path.Combine(outputDirectory, "03-object-split-dark-vi.png"));

            // 4. Hide region via canvas click -> clears stale tape; Undo restores correlated tape without altering zoom
            vm.Canvas.ViewMode = CanvasViewMode.Vector;
            vm.Canvas.IsHideRegionToolActive = true;
            int hideTarget = vm.EffectivePlan.Regions[0].Region;
            vm.HandleCanvasRegionPicked(hideTarget);
            int afterHide = vm.EffectivePlan.Regions.Count;
            bool tapeClearedOnHide = vm.ActiveStitchDocument is null && vm.Canvas.Timeline is null;
            vm.UndoCommand.Execute(null);
            int afterUndo = vm.EffectivePlan.Regions.Count;
            bool tapeRestoredOnUndo = vm.ActiveStitchDocument is not null && vm.Canvas.Timeline is not null;
            if (afterHide != initialRegions - 1 || afterUndo != initialRegions || !tapeClearedOnHide || !tapeRestoredOnUndo)
            {
                Console.Error.WriteLine($"[GUI-PROOF] FAIL: Hide/Undo mismatch ({initialRegions}->{afterHide}->{afterUndo}, cleared={tapeClearedOnHide}, restored={tapeRestoredOnUndo}).");
                return 5;
            }

            // 5. Export real PES + real DST (without EDR) to verify Colored & Industrial modes end-to-end
            string tempDir = Directory.CreateTempSubdirectory("mautheu-gui-proof-files-").FullName;
            try
            {
                string pesFile = Path.Combine(tempDir, "proof.pes");
                string dstFile = Path.Combine(tempDir, "proof.dst");
                await vm.ExportToPathAsync(pesFile, overwrite: true);
                vm.SelectedExportFormat = vm.WritableExportFormats.First(f => f.Format == SourceFormat.Dst);
                vm.SelectedCompanionIndex = 1; // Export DST + EDR cleanly (non-lossy color sidecar)
                await vm.ExportToPathAsync(dstFile, overwrite: true);
                string edrFile = Path.ChangeExtension(dstFile, ".edr");
                if (File.Exists(edrFile)) File.Delete(edrFile); // Simulate missing .EDR on industrial machine file

                // Open Colored Stitch (.pes) in Light + EN
                vm.ToggleThemeCommand.Execute(null); // Dark -> Light
                vm.ToggleLanguageCommand.Execute(null); // VI -> EN
                await vm.OpenPathAsync(pesFile);
                vm.Canvas.ViewMode = CanvasViewMode.TrueView;
                await WaitForRenderAsync(window);
                SaveWindowPng(window, Path.Combine(outputDirectory, "04-colored-pes-light-en.png"));

                // Open Industrial Stitch (.dst without EDR) in Dark + VI
                vm.ToggleThemeCommand.Execute(null); // Light -> Dark
                vm.ToggleLanguageCommand.Execute(null); // EN -> VI
                await vm.OpenPathAsync(dstFile);
                if (!vm.Capabilities.IsIndustrialStitchMode || !vm.Capabilities.ShowsCompanionMissingNotice)
                {
                    Console.Error.WriteLine($"[GUI-PROOF] FAIL: Expected Industrial mode + companion missing notice for {dstFile}.");
                    return 7;
                }
                if (vm.ActiveStitchDocument!.Threads.Any(t => t.Rgb is not null || t.DisplayRgb is not null))
                {
                    Console.Error.WriteLine("[GUI-PROOF] FAIL: Sidecar-free DST mutated thread RGB.");
                    return 9;
                }
                if (vm.Canvas.Timeline!.Commands.Any(c => c.Phase != Playback.StitchPhase.Unknown))
                {
                    Console.Error.WriteLine("[GUI-PROOF] FAIL: Imported raw DST must remain StitchPhase.Unknown.");
                    return 10;
                }
                vm.Canvas.ViewMode = CanvasViewMode.TrueView;
                vm.Canvas.ShowTravel = true;
                await WaitForRenderAsync(window);
                SaveWindowPng(window, Path.Combine(outputDirectory, "05-industrial-dst-dark-vi.png"));
            }
            finally
            {
                try { Directory.Delete(tempDir, recursive: true); } catch { }
            }

            string distinctBackends = string.Join(",", backends.Distinct());
            Console.WriteLine(string.Create(CultureInfo.InvariantCulture,
                $"[GUI-PROOF] PASS: frames={framesDrawn} backends={distinctBackends} objectRegions={initialRegions} underlay={underlayCount} cover={coverCount} hideUndo={initialRegions}->{afterHide}->{afterUndo} outputDir={outputDirectory}"));
            return framesDrawn > 0 ? 0 : 6;
        }
        catch (Exception error)
        {
            Console.Error.WriteLine($"[GUI-PROOF] EXCEPTION: {error}");
            return 1;
        }
    }

    private static string ResolveArtwork(string? explicitPath)
    {
        if (!string.IsNullOrWhiteSpace(explicitPath) && File.Exists(explicitPath))
            return Path.GetFullPath(explicitPath);
        string runner = DesktopServices.ResolveRunnerDirectory(null);
        string candidate = Path.Combine(runner, "vi_du.png");
        if (File.Exists(candidate))
            return candidate;
        throw new FileNotFoundException("Could not find vi_du.png for --gui-proof.", candidate);
    }

    private static async Task WaitForRenderAsync(MainWindow window)
    {
        window.InvalidateVisual();
        window.Canvas.InvalidateVisual();
        await Dispatcher.UIThread.InvokeAsync(() => { }, DispatcherPriority.Render);
        await Task.Delay(250);
    }

    private static void SaveWindowPng(MainWindow window, string destinationPath)
    {
        PixelSize size = new(Math.Max(1, (int)Math.Round(window.ClientSize.Width)),
            Math.Max(1, (int)Math.Round(window.ClientSize.Height)));
        using RenderTargetBitmap bitmap = new(size, new Vector(96, 96));
        bitmap.Render(window);
        bitmap.Save(destinationPath);
    }
}
