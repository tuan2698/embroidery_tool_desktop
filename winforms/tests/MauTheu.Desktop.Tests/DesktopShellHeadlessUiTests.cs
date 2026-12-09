using Avalonia;
using Avalonia.Controls;
using Avalonia.Controls.Primitives;
using Avalonia.Headless.XUnit;
using Avalonia.Input;
using Avalonia.Styling;
using Avalonia.Threading;
using MauTheu.Desktop.Rendering;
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

    [AvaloniaFact]
    public void CanvasClickFromDefaultSequenceOpensInspectorSyncsListAndPreservesViewport()
    {
        var (vm, _, _, _, _, _) = DesktopTestFixtures.CreateTestRig("en");
        using var _ = vm;
        var window = new MainWindow(vm) { Width = 1280, Height = 720 };
        window.Show();

        vm.LoadDocumentForTesting(DesktopTestFixtures.CreateObjectDocument());
        Dispatcher.UIThread.RunJobs();

        var tabs = window.FindControl<TabControl>("RightPanelTabs")!;
        var regionsList = window.FindControl<ListBox>("RegionsListBox")!;
        var selectTool = window.FindControl<ToggleButton>("SelectRegionToolButton")!;
        var hideTool = window.FindControl<ToggleButton>("HideRegionToolButton")!;
        var inspectorBody = window.FindControl<StackPanel>("ObjectInspectorEditorBody")!;
        var regionNameText = window.FindControl<TextBlock>("InspectorRegionNameText")!;
        var applyBtn = window.FindControl<Button>("RegionApplyButton")!;
        var backBtn = window.FindControl<Button>("BackToSequenceButton")!;
        var stitchCombo = window.FindControl<ComboBox>("RegionStitchTypeCombo")!;

        // Starts on default Sequence tab with Select mode active
        Assert.Equal(0, vm.RightPanelTabIndex);
        Assert.Equal(0, tabs.SelectedIndex);
        Assert.True(selectTool.IsChecked);
        Assert.False(hideTool.IsChecked);

        // Set custom viewport to assert zero zoom/pan jump on click
        vm.Canvas.Zoom = 1.85;
        vm.Canvas.PanX = 24;
        vm.Canvas.PanY = -10;
        Assert.Equal(CanvasViewMode.Vector, vm.Canvas.ViewMode);

        // Verify real EmbroideryCanvas hit-test hits visible Region #2 (x in [-10, 10], y in [-8, 8])
        CanvasTransform transform = CanvasTransform.Create(
            window.Canvas.Scene!.Bounds,
            new SkiaSharp.SKRect(0, 0, (float)window.Canvas.Bounds.Width, (float)window.Canvas.Bounds.Height),
            window.Canvas.Viewport);
        Point region2Screen = new(transform.Origin.X + 5f * transform.Scale, transform.Origin.Y);
        int? hit = window.Canvas.HitTestRegion(region2Screen);
        Assert.Equal(2, hit);

        // Single normal canvas click immediately opens Inspector for Region #2 without applying edits
        vm.HandleCanvasRegionPicked(hit);
        Dispatcher.UIThread.RunJobs();

        Assert.Equal(1, vm.RightPanelTabIndex);
        Assert.Equal(1, tabs.SelectedIndex);
        Assert.True(inspectorBody.IsVisible);
        Assert.Equal(2, vm.SelectedRegionId);
        Assert.Equal(2, window.Canvas.SelectedRegionId);
        Assert.Equal(2, (regionsList.SelectedItem as RegionRowViewModel)?.RegionId);
        Assert.Equal("Region #2", regionNameText.Text);
        Assert.Equal("#DC2626", vm.RegionInspector.ThreadColor);
        Assert.True(stitchCombo.IsFocused || backBtn.IsFocused);

        // Viewport, view mode, edits, and Undo history remain untouched
        Assert.Equal(CanvasViewMode.Vector, vm.Canvas.ViewMode);
        Assert.Equal(1.85, vm.Canvas.Zoom, precision: 3);
        Assert.Equal(24, vm.Canvas.PanX, precision: 3);
        Assert.Equal(-10, vm.Canvas.PanY, precision: 3);
        Assert.False(vm.RegionInspector.HasPendingChanges);
        Assert.False(applyBtn.IsEnabled);
        Assert.False(vm.CanUndo);
        Assert.Empty(vm.RegionSettings);

        // Easy 1-click return to Sequence preserving selection
        vm.ShowSequenceTabCommand.Execute(null);
        Assert.Equal(0, vm.RightPanelTabIndex);
        Assert.Equal(2, vm.SelectedRegionId);
        Assert.Equal(2, (regionsList.SelectedItem as RegionRowViewModel)?.RegionId);

        window.Close();
    }

    [AvaloniaFact]
    public void ListSelectionBrowsingStaysInSequenceWhileExplicitListOpenShowsInspector()
    {
        var (vm, _, _, _, _, _) = DesktopTestFixtures.CreateTestRig("en");
        using var _ = vm;
        var window = new MainWindow(vm) { Width = 1280, Height = 720 };
        window.Show();

        vm.LoadDocumentForTesting(DesktopTestFixtures.CreateObjectDocument());
        var regionsList = window.FindControl<ListBox>("RegionsListBox")!;
        var editBtn = window.FindControl<Button>("EditSelectedRegionButton")!;

        Assert.Equal(0, vm.RightPanelTabIndex);
        Assert.False(editBtn.IsEnabled);

        // Browsing rows in Sequence updates canvas highlight without stealing focus or leaving Sequence
        regionsList.Focus();
        vm.SelectedRegionRow = vm.Regions[0];
        Dispatcher.UIThread.RunJobs();
        Assert.Equal(1, vm.SelectedRegionId);
        Assert.Equal(1, window.Canvas.SelectedRegionId);
        Assert.Equal(0, vm.RightPanelTabIndex);
        Assert.True(editBtn.IsEnabled);

        vm.SelectedRegionRow = vm.Regions[1];
        Dispatcher.UIThread.RunJobs();
        Assert.Equal(2, vm.SelectedRegionId);
        Assert.Equal(0, vm.RightPanelTabIndex);

        // Explicit list open (per-row Edit / toolbar Edit / Enter) opens Inspector immediately
        vm.OpenRegionInspectorCommand.Execute(2);
        Dispatcher.UIThread.RunJobs();
        Assert.Equal(1, vm.RightPanelTabIndex);
        Assert.Equal(2, vm.RegionInspector.RegionId);

        window.Close();
    }

    [AvaloniaFact]
    public void MissedHitHiddenRegionAndHideToolNeverEditWrongRegion()
    {
        var (vm, _, _, _, _, _) = DesktopTestFixtures.CreateTestRig("en");
        using var _ = vm;
        var window = new MainWindow(vm) { Width = 1280, Height = 720 };
        window.Show();

        vm.LoadDocumentForTesting(DesktopTestFixtures.CreateObjectDocument());

        // Missed click on empty canvas space from default Sequence stays on Sequence and clears selection
        vm.HandleCanvasRegionPicked(null);
        Assert.Equal(0, vm.RightPanelTabIndex);
        Assert.Null(vm.SelectedRegionId);
        Assert.False(vm.RegionInspector.HasRegion);

        // Hide tool hides Region #1 without opening Inspector, and pushes Undo
        vm.Canvas.IsHideRegionToolActive = true;
        vm.HandleCanvasRegionPicked(1);
        Assert.Equal(0, vm.RightPanelTabIndex);
        Assert.Contains(1, vm.HiddenRegionIds);
        Assert.True(vm.CanUndo);

        // Switch back to Select mode; stale/hidden Region #1 click cannot open hidden region from canvas
        vm.ActivateSelectRegionToolCommand.Execute(null);
        Assert.False(vm.Canvas.IsHideRegionToolActive);
        vm.HandleCanvasRegionPicked(1);
        Assert.Equal(0, vm.RightPanelTabIndex);
        Assert.Null(vm.SelectedRegionId);

        // Clicking visible Region #2 opens Inspector for Region #2 cleanly
        vm.HandleCanvasRegionPicked(2);
        Assert.Equal(1, vm.RightPanelTabIndex);
        Assert.Equal(2, vm.SelectedRegionId);

        // Missed click after opening clears selection safely (no accidental edits)
        vm.HandleCanvasRegionPicked(null);
        Assert.Null(vm.SelectedRegionId);
        Assert.False(vm.RegionInspector.HasRegion);

        window.Close();
    }

    [AvaloniaFact]
    public void UnsavedDraftGuardSupportsStayDiscardApplyUndoViEnAndCompactLayouts()
    {
        var (vm, _, _, _, _, _) = DesktopTestFixtures.CreateTestRig("en");
        using var _ = vm;
        var window = new MainWindow(vm) { Width = 1280, Height = 720 };
        window.Show();

        vm.LoadDocumentForTesting(DesktopTestFixtures.CreateObjectDocument());
        var draftBanner = window.FindControl<Border>("RegionDraftGuardBanner")!;
        var draftText = window.FindControl<TextBlock>("RegionDraftGuardText")!;
        var angleInput = window.FindControl<NumericUpDown>("RegionAngleInput")!;
        var applyBtn = window.FindControl<Button>("RegionApplyButton")!;
        var resetBtn = window.FindControl<Button>("RegionResetButton")!;

        // Open Region #1 and create an unsaved draft
        vm.HandleCanvasRegionPicked(1);
        Assert.Equal(1, vm.RightPanelTabIndex);
        Assert.False(draftBanner.IsVisible);
        Assert.False(applyBtn.IsEnabled);

        // Verify angle input disables when Progression != Automatic
        vm.RegionInspector.UseCustomAngle = true;
        Assert.True(angleInput.IsEnabled);
        vm.RegionInspector.Progression = FillProgression.LeftToRight;
        Assert.False(angleInput.IsEnabled);
        vm.RegionInspector.Progression = FillProgression.Automatic;
        vm.RegionInspector.UseCustomAngle = false;

        vm.RegionInspector.UseCustomSpacing = true;
        vm.RegionInspector.SpacingMm = 0.46m;
        Assert.True(vm.RegionInspector.HasPendingChanges);
        Assert.True(applyBtn.IsEnabled);
        Assert.True(resetBtn.IsEnabled);
        Assert.False(vm.CanUndo);

        // Attempt to pick Region #2 on canvas -> draft preserved, inline banner shown
        vm.HandleCanvasRegionPicked(2);
        Assert.True(draftBanner.IsVisible);
        Assert.Equal(1, vm.SelectedRegionId);
        Assert.Equal(1, vm.RegionInspector.RegionId);
        Assert.Equal(0.46m, vm.RegionInspector.SpacingMm);
        Assert.Contains("Region #1", draftText.Text);
        Assert.Contains("Region #2", draftText.Text);

        // Switch EN -> VI mid-draft preserves draft and localizes prompt & buttons cleanly
        vm.ToggleLanguageCommand.Execute(null);
        Assert.True(draftBanner.IsVisible);
        Assert.Contains("Vùng #1", draftText.Text);
        Assert.Contains("Vùng #2", draftText.Text);
        Assert.Equal("Áp dụng", vm.Loc["DraftApplyAction"]);
        Assert.Equal("Bỏ nháp", vm.Loc["DraftDiscardAction"]);
        Assert.Equal("Giữ lại", vm.Loc["DraftStayAction"]);

        // Verify compact 980x640 layout pass in VI succeeds cleanly
        window.Width = 980;
        window.Height = 640;
        Dispatcher.UIThread.RunJobs();
        Assert.True(draftBanner.IsVisible);

        // 1. Stay keeps Region #1 draft intact
        vm.StayOnDraftCommand.Execute(null);
        Assert.False(draftBanner.IsVisible);
        Assert.Equal(1, vm.SelectedRegionId);
        Assert.Equal(0.46m, vm.RegionInspector.SpacingMm);
        Assert.False(vm.CanUndo);

        // 2. Discard reverts Region #1 without Undo entry and switches to Region #2
        vm.HandleCanvasRegionPicked(2);
        Assert.True(draftBanner.IsVisible);
        vm.DiscardPendingDraftAndSwitchCommand.Execute(null);
        Assert.False(draftBanner.IsVisible);
        Assert.Equal(2, vm.SelectedRegionId);
        Assert.Equal(2, vm.RegionInspector.RegionId);
        Assert.False(vm.CanUndo);
        Assert.Empty(vm.RegionSettings);

        // 3. Apply commits Region #2 draft (with Undo) and switches to Region #1
        vm.RegionInspector.PullCompensationMm = 0.55m;
        Assert.True(vm.RegionInspector.HasPendingChanges);
        vm.HandleCanvasRegionPicked(1);
        Assert.True(draftBanner.IsVisible);
        vm.ApplyPendingDraftAndSwitchCommand.Execute(null);
        Assert.False(draftBanner.IsVisible);
        Assert.Equal(1, vm.SelectedRegionId);
        Assert.Equal(1, vm.RegionInspector.RegionId);
        Assert.Equal(0.55m, vm.RegionSettings[2].PullCompensationMm);
        Assert.True(vm.CanUndo);

        // Undo reverts Region #2 committed edit
        vm.UndoCommand.Execute(null);
        Assert.False(vm.RegionSettings.ContainsKey(2));

        window.Close();
    }

    [AvaloniaFact]
    public async Task ObjectSplitAndTrueViewHitRegionGeometryWhileImportedStitchStaysHonest()
    {
        var (vm, _, _, _, _, _) = DesktopTestFixtures.CreateTestRig("en");
        using var _ = vm;
        var window = new MainWindow(vm) { Width = 1280, Height = 720 };
        window.Show();

        // Object Mode after Simulate Stitches -> TrueView & Split right pane hit exact region geometry
        vm.LoadDocumentForTesting(DesktopTestFixtures.CreateObjectDocument());
        await vm.GenerateStitchesForSimulationAsync();
        Dispatcher.UIThread.RunJobs();

        Assert.Equal(CanvasViewMode.TrueView, vm.Canvas.ViewMode);
        Assert.True(window.Canvas.Scene!.HasRegions);

        CanvasTransform transform = CanvasTransform.Create(
            window.Canvas.Scene.Bounds,
            new SkiaSharp.SKRect(0, 0, (float)window.Canvas.Bounds.Width, (float)window.Canvas.Bounds.Height),
            window.Canvas.Viewport);
        Point region2Screen = new(transform.Origin.X + 5f * transform.Scale, transform.Origin.Y);

        Assert.Equal(2, window.Canvas.HitTestRegion(region2Screen));
        vm.HandleCanvasRegionPicked(2);
        Assert.Equal(1, vm.RightPanelTabIndex);
        Assert.Equal(2, vm.SelectedRegionId);
        Assert.Equal(CanvasViewMode.TrueView, vm.Canvas.ViewMode); // Never forces mode switch

        // Split mode: right side hits Region #2, left (Source) side returns null
        vm.Canvas.ViewMode = CanvasViewMode.Split;
        vm.Canvas.SplitPosition = 0.5;
        Assert.Equal(2, window.Canvas.HitTestRegion(region2Screen));
        Point leftSide = new(window.Canvas.Bounds.Width * 0.1, transform.Origin.Y);
        Assert.Null(window.Canvas.HitTestRegion(leftSide));

        // Source mode never picks regions
        vm.Canvas.ViewMode = CanvasViewMode.Source;
        Assert.Null(window.Canvas.HitTestRegion(region2Screen));

        // Imported PES (Colored Stitch) & DST (Industrial Stitch): Scene.HasRegions is false, zero invented mapping
        vm.LoadDocumentForTesting(DesktopTestFixtures.CreateColoredStitchDocument(SourceFormat.Pes));
        Dispatcher.UIThread.RunJobs();
        Assert.False(window.Canvas.Scene!.HasRegions);
        Assert.Equal(0, vm.RightPanelTabIndex);
        Assert.Null(window.Canvas.HitTestRegion(region2Screen));
        vm.HandleCanvasRegionPicked(1);
        Assert.Equal(0, vm.RightPanelTabIndex);
        Assert.Null(vm.SelectedRegionId);

        vm.LoadDocumentForTesting(DesktopTestFixtures.CreateIndustrialStitchDocument(SourceFormat.Dst));
        Dispatcher.UIThread.RunJobs();
        Assert.False(window.Canvas.Scene!.HasRegions);
        Assert.Equal(0, vm.RightPanelTabIndex);
        Assert.Null(window.Canvas.HitTestRegion(region2Screen));

        window.Close();
    }
}
