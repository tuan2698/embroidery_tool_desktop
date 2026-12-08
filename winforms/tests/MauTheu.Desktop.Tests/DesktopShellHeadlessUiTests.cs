using Avalonia.Controls;
using Avalonia.Controls.Primitives;
using Avalonia.Headless.XUnit;
using Avalonia.Styling;
using MauTheu.Desktop.Theme;
using MauTheu.Desktop.Views;
using MauTheu.Desktop.ViewModels;
using MauTheu.Domain;
using Xunit;

namespace MauTheu.Desktop.Tests;

public sealed class DesktopShellHeadlessUiTests
{
    [AvaloniaFact]
    public void MainWindowAdaptsControlsAcrossObjectColoredAndIndustrialModes()
    {
        var (vm, _, _, _, _, _) = DesktopTestFixtures.CreateTestRig("en");
        using var _ = vm;
        var window = new MainWindow(vm);
        window.Show();

        var badgeObject = window.FindControl<Border>("ModeBadgeObject")!;
        var badgeColored = window.FindControl<Border>("ModeBadgeColored")!;
        var badgeIndustrial = window.FindControl<Border>("ModeBadgeIndustrial")!;
        var objectSetup = window.FindControl<StackPanel>("ObjectModeSetupPanel")!;
        var stitchTools = window.FindControl<StackPanel>("StitchModeToolsPanel")!;
        var readOnlyBanner = window.FindControl<Border>("ReadOnlyFormatBanner")!;
        var companionBanner = window.FindControl<Border>("CompanionMissingBanner")!;

        // 1. Object Mode
        vm.LoadDocumentForTesting(DesktopTestFixtures.CreateObjectDocument());
        Assert.True(badgeObject.IsVisible);
        Assert.False(badgeColored.IsVisible);
        Assert.False(badgeIndustrial.IsVisible);
        Assert.True(objectSetup.IsVisible);
        Assert.False(stitchTools.IsVisible);

        // 2. Colored Stitch Mode (HUS import-only)
        vm.LoadDocumentForTesting(DesktopTestFixtures.CreateColoredStitchDocument(SourceFormat.Hus));
        Assert.False(badgeObject.IsVisible);
        Assert.True(badgeColored.IsVisible);
        Assert.False(badgeIndustrial.IsVisible);
        Assert.False(objectSetup.IsVisible);
        Assert.True(stitchTools.IsVisible);
        Assert.True(readOnlyBanner.IsVisible);

        // 3. Industrial Stitch Mode (DST unassigned companion)
        vm.LoadDocumentForTesting(DesktopTestFixtures.CreateIndustrialStitchDocument(SourceFormat.Dst, unassignedColors: true));
        Assert.False(badgeObject.IsVisible);
        Assert.False(badgeColored.IsVisible);
        Assert.True(badgeIndustrial.IsVisible);
        Assert.True(companionBanner.IsVisible);

        window.Close();
    }

    [AvaloniaFact]
    public void LiveWindowThemeAndLanguageTogglesPreserveSessionStateAndUpdateRequestedThemeVariant()
    {
        var preview = new FakePreviewEngine();
        var pes = new FakePesExportEngine();
        var codec = new FakeEmbroideryCodec();
        var store = new MauTheu.Infrastructure.ZipEmbroideryProjectStore();
        var services = new Composition.DesktopServices(
            new MauTheu.Application.PreviewService(preview), preview, pes,
            new MauTheu.Application.EmbroideryDocumentService(codec, store), codec);
        var loc = new Localization.LocalizationService(null, "en");
        var dialogs = new FakeDialogService();
        var theme = new AvaloniaThemeService();
        theme.SetDarkTheme(false);
        using var vm = new MainWindowViewModel(services, loc, dialogs, theme);

        var window = new MainWindow(vm);
        window.Show();

        vm.LoadDocumentForTesting(DesktopTestFixtures.CreateObjectDocument());
        Guid docId = vm.DocumentId;
        vm.SelectRegion(2);
        vm.Canvas.Zoom = 1.75;
        Assert.True(vm.HideRegion(1));

        // Toggle theme & language through commands bound to Top Command Bar buttons
        vm.ToggleThemeCommand.Execute(null);
        Assert.Equal(ThemeVariant.Dark, Avalonia.Application.Current?.RequestedThemeVariant);

        vm.ToggleLanguageCommand.Execute(null);
        Assert.Equal("VI", vm.Loc.LanguageCode);
        Assert.Contains("Phần mềm Thêu", window.Title);
        Assert.Equal("Không xuất kèm", vm.CompanionChoices[0]);

        // Session state intact
        Assert.Equal(docId, vm.DocumentId);
        Assert.Equal(2, vm.SelectedRegionId);
        Assert.Equal(1.75, vm.Canvas.Zoom);
        Assert.Contains(1, vm.HiddenRegionIds);

        // Toggle back VI -> EN and verify ComboBox choice labels refresh cleanly
        vm.ToggleLanguageCommand.Execute(null);
        Assert.Equal("EN", vm.Loc.LanguageCode);
        Assert.Equal("None", vm.CompanionChoices[0]);

        // Restore Light theme for subsequent tests
        vm.ToggleThemeCommand.Execute(null);
        Assert.Equal(ThemeVariant.Light, Avalonia.Application.Current?.RequestedThemeVariant);

        window.Close();
    }

    [AvaloniaFact]
    public void HideRegionToolAndUndoButtonsReflectCanvasClickAction()
    {
        var (vm, _, _, _, _, _) = DesktopTestFixtures.CreateTestRig("en");
        using var _ = vm;
        var window = new MainWindow(vm);
        window.Show();

        vm.LoadDocumentForTesting(DesktopTestFixtures.CreateObjectDocument());
        var hideTool = window.FindControl<ToggleButton>("HideRegionToolButton")!;
        var showAllBtn = window.FindControl<Button>("ShowAllHiddenButton")!;
        var undoBtn = window.FindControl<Button>("UndoButton")!;

        Assert.False(showAllBtn.IsVisible);
        Assert.False(undoBtn.IsEnabled);
        Assert.NotNull(window.Canvas.Scene);
        Assert.Equal(2, window.Canvas.Scene!.Shapes.Length);

        hideTool.IsChecked = true;
        Assert.True(vm.Canvas.IsHideRegionToolActive);

        vm.HandleCanvasRegionPicked(1);
        Assert.True(showAllBtn.IsVisible);
        Assert.True(undoBtn.IsEnabled);
        Assert.Single(vm.EffectivePlan!.Regions);
        Assert.Single(window.Canvas.Scene!.Shapes);

        vm.UndoCommand.Execute(null);
        Assert.False(showAllBtn.IsVisible);
        Assert.Equal(2, vm.EffectivePlan!.Regions.Count);
        Assert.Equal(2, window.Canvas.Scene!.Shapes.Length);

        window.Close();
    }

    [AvaloniaFact]
    public void IntegratedEmbroideryCanvasBindsAllFourModesViewportAndPlayback()
    {
        var (vm, _, _, _, _, _) = DesktopTestFixtures.CreateTestRig("en");
        using var _ = vm;
        var window = new MainWindow(vm);
        window.Show();

        vm.LoadDocumentForTesting(DesktopTestFixtures.CreateColoredStitchDocument(SourceFormat.Pes));
        Assert.NotNull(window.Canvas.Scene);
        Assert.NotNull(window.Canvas.Scene!.Timeline);
        Assert.Equal(Rendering.CanvasViewMode.TrueView, window.Canvas.ViewMode);

        // Switch across all 4 modes preserving Viewport zoom/pan
        vm.Canvas.Zoom = 2.25;
        vm.Canvas.PanX = 18;
        vm.Canvas.PanY = -12;
        foreach (Rendering.CanvasViewMode mode in Enum.GetValues<Rendering.CanvasViewMode>())
        {
            vm.Canvas.ViewMode = mode;
            Assert.Equal(mode, window.Canvas.ViewMode);
            Assert.Equal(2.25, window.Canvas.Viewport.Zoom, precision: 3);
            Assert.Equal(18, window.Canvas.Viewport.Pan.X, precision: 3);
            Assert.Equal(-12, window.Canvas.Viewport.Pan.Y, precision: 3);
        }

        // Playback scrubber syncs directly to EmbroideryCanvas.PlaybackCommandCount & Simulator bar readouts
        var stopText = window.FindControl<TextBlock>("SimulatorStopText")!;
        var stageText = window.FindControl<TextBlock>("SimulatorStageText")!;
        var durationText = window.FindControl<TextBlock>("SimulatorDurationText")!;
        var progressText = window.FindControl<TextBlock>("SimulatorProgressText")!;

        vm.ResetPlaybackCommand.Execute(null);
        Assert.Equal(0, window.Canvas.PlaybackCommandCount);
        Assert.Contains("Stop #1", stopText.Text);
        Assert.Contains("Unknown", stageText.Text);
        Assert.Contains("/", durationText.Text);
        Assert.Contains("/", progressText.Text);

        vm.StepPlaybackForwardCommand.Execute(null);
        Assert.True(window.Canvas.PlaybackCommandCount > 0);

        // Language switch EN -> VI re-localizes simulator readout, status message, and process number culture
        vm.ToggleLanguageCommand.Execute(null);
        Assert.Contains("Khối #1", stopText.Text);
        Assert.Contains("Chưa rõ", stageText.Text);
        Assert.Equal("vi", System.Globalization.CultureInfo.CurrentCulture.TwoLetterISOLanguageName);
        Assert.Equal("Sẵn sàng.", vm.StatusMessage);

        // Scale input scales stitch document & updates Reset button + Warning banner
        var resetScaleBtn = window.FindControl<Button>("ResetStitchScaleButton")!;
        var scaleWarning = window.FindControl<Border>("ScaleWarningBanner")!;
        Assert.False(resetScaleBtn.IsEnabled);
        Assert.False(scaleWarning.IsVisible);

        vm.StitchScalePercent = 130m;
        Assert.True(resetScaleBtn.IsEnabled);
        Assert.True(scaleWarning.IsVisible);

        vm.ResetStitchScaleCommand.Execute(null);
        Assert.Equal(100m, vm.StitchScalePercent);
        Assert.False(scaleWarning.IsVisible);

        window.Close();
    }
}
