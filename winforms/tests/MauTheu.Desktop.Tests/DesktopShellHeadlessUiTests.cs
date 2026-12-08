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

        // Session state intact
        Assert.Equal(docId, vm.DocumentId);
        Assert.Equal(2, vm.SelectedRegionId);
        Assert.Equal(1.75, vm.Canvas.Zoom);
        Assert.Contains(1, vm.HiddenRegionIds);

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

        hideTool.IsChecked = true;
        Assert.True(vm.Canvas.IsHideRegionToolActive);

        vm.HandleCanvasRegionPicked(1);
        Assert.True(showAllBtn.IsVisible);
        Assert.True(undoBtn.IsEnabled);
        Assert.Single(vm.EffectivePlan!.Regions);

        vm.UndoCommand.Execute(null);
        Assert.False(showAllBtn.IsVisible);
        Assert.Equal(2, vm.EffectivePlan!.Regions.Count);

        window.Close();
    }
}
