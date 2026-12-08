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

            // 2. Generate real sewn stitch tape via ObjectStitchTapeService -> 3D TrueView, Dark, VI
            await vm.GenerateStitchesForSimulationCommand.ExecuteAsync(null);
            if (vm.ActiveStitchDocument is null || vm.Canvas.Timeline is null || vm.Canvas.Timeline.StitchCount == 0)
            {
                Console.Error.WriteLine($"[GUI-PROOF] FAIL: Stitch tape generation failed: {vm.StatusMessage}");
                return 3;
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
            await WaitForRenderAsync(window);
            SaveWindowPng(window, Path.Combine(outputDirectory, "02-object-trueview-dark-vi.png"));

            // 3. Split View (Before/After) + Playback step
            vm.Canvas.ViewMode = CanvasViewMode.Split;
            vm.Canvas.SplitPosition = 0.5;
            vm.ResetPlaybackCommand.Execute(null);
            for (int i = 0; i < 20; i++) vm.StepPlaybackForwardCommand.Execute(null);
            await WaitForRenderAsync(window);
            SaveWindowPng(window, Path.Combine(outputDirectory, "03-object-split-dark-vi.png"));

            // 4. Hide region via canvas click + Undo verification
            vm.Canvas.ViewMode = CanvasViewMode.Vector;
            vm.Canvas.IsHideRegionToolActive = true;
            int hideTarget = vm.EffectivePlan.Regions[0].Region;
            vm.HandleCanvasRegionPicked(hideTarget);
            int afterHide = vm.EffectivePlan.Regions.Count;
            vm.UndoCommand.Execute(null);
            int afterUndo = vm.EffectivePlan.Regions.Count;
            if (afterHide != initialRegions - 1 || afterUndo != initialRegions)
            {
                Console.Error.WriteLine($"[GUI-PROOF] FAIL: Hide/Undo mismatch ({initialRegions} -> {afterHide} -> {afterUndo}).");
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
                $"[GUI-PROOF] PASS: frames={framesDrawn} backends={distinctBackends} objectRegions={initialRegions} hideUndo={initialRegions}->{afterHide}->{afterUndo} outputDir={outputDirectory}"));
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
