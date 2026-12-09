using MauTheu.Application;
using MauTheu.Desktop.Composition;
using MauTheu.Desktop.ViewModels;
using MauTheu.Domain;
using Xunit;

namespace MauTheu.Desktop.Tests;

public sealed class DesktopShellViewModelTests
{
    [Fact]
    public void FormatCapabilitiesBindAllThreeModesAndReadOnlyHusWithoutFakeEmb()
    {
        var (vm, _, _, _, _, _) = DesktopTestFixtures.CreateTestRig("en");
        using var _ = vm;

        // Object Mode
        vm.LoadDocumentForTesting(DesktopTestFixtures.CreateObjectDocument());
        Assert.True(vm.Capabilities.IsObjectMode);
        Assert.True(vm.Capabilities.CanEditRegionParams);
        Assert.False(vm.Capabilities.CanEditStitchBlocks);
        Assert.Equal("OBJECT MODE", vm.Capabilities.ModeBadgeText);

        // Colored Stitch Mode (HUS import-only)
        vm.LoadDocumentForTesting(DesktopTestFixtures.CreateColoredStitchDocument(SourceFormat.Hus));
        Assert.True(vm.Capabilities.IsColoredStitchMode);
        Assert.False(vm.Capabilities.CanEditRegionParams);
        Assert.True(vm.Capabilities.CanEditStitchBlocks);
        Assert.True(vm.Capabilities.IsReadOnlySourceFormat);
        Assert.Contains(".HUS", vm.Capabilities.ReadOnlySourceNotice);

        // Colored Stitch Mode (JEF prefers Janome thread chart)
        vm.LoadDocumentForTesting(DesktopTestFixtures.CreateColoredStitchDocument(SourceFormat.Jef));
        Assert.Equal("janome", vm.SelectedThreadBrand);
        Assert.False(vm.Capabilities.IsReadOnlySourceFormat);

        // Industrial Stitch Mode (DST unassigned companion notice -> clears on assign)
        vm.LoadDocumentForTesting(DesktopTestFixtures.CreateIndustrialStitchDocument(SourceFormat.Dst, unassignedColors: true));
        Assert.True(vm.Capabilities.IsIndustrialStitchMode);
        Assert.True(vm.Capabilities.ShowsCompanionMissingNotice);
        Assert.True(vm.AssignBlockColor(0, "#112233"));
        Assert.True(vm.AssignBlockColor(1, "#445566"));
        Assert.False(vm.Capabilities.ShowsCompanionMissingNotice);

        // Writable export list never contains HUS (import-only) or EMB (unsupported proprietary)
        Assert.DoesNotContain(vm.WritableExportFormats, f => f.Format == SourceFormat.Hus);
        Assert.DoesNotContain(vm.WritableExportFormats, f => f.Format == SourceFormat.Emb);
    }

    [Fact]
    public async Task OpeningEmbShowsWilcomGuidanceWithoutCrashing()
    {
        var (vm, _, _, _, dialogs, _) = DesktopTestFixtures.CreateTestRig("en");
        using var _ = vm;

        await vm.OpenPathAsync("/tmp/sample-wilcom.emb");

        Assert.False(vm.HasDocument);
        Assert.Single(dialogs.ShownMessages);
        Assert.Contains(".EMB", dialogs.ShownMessages[0].Message);
    }

    [Fact]
    public void TargetCapabilitiesUpdateSidecarPesVersionPaletteAndMaxStitchWarnings()
    {
        var (vm, _, _, _, _, _) = DesktopTestFixtures.CreateTestRig("en");
        using var _ = vm;
        vm.LoadDocumentForTesting(DesktopTestFixtures.CreateIndustrialStitchDocument(SourceFormat.Dst, unassignedColors: false, includeLongStitch: true));

        // Select DST target -> companion colors enabled, max stitch 12.1mm violated by 15mm stitch
        vm.SelectedExportFormat = vm.WritableExportFormats.First(f => f.Format == SourceFormat.Dst);
        Assert.True(vm.Capabilities.TargetSupportsCompanionColors);
        Assert.False(vm.Capabilities.TargetSupportsPesVersion);
        Assert.Equal(12.1m, vm.Capabilities.TargetMaxStitchLengthMm);
        Assert.True(vm.HasMaxStitchWarning);

        // Select PES target -> PES v6 has no palette warning, PES v1 triggers palette quantization warning
        vm.SelectedExportFormat = vm.WritableExportFormats.First(f => f.Format == SourceFormat.Pes);
        Assert.True(vm.Capabilities.TargetSupportsPesVersion);
        Assert.False(vm.Capabilities.TargetSupportsCompanionColors);
        Assert.False(vm.Capabilities.TargetShowsPaletteWarning);
        vm.SelectedPesVersionIndex = 1;
        Assert.True(vm.Capabilities.TargetShowsPaletteWarning);

        // Stitch scale ±20% guideline
        vm.StitchScalePercent = 120m;
        Assert.False(vm.IsStitchScaleRisky);
        vm.StitchScalePercent = 125m;
        Assert.True(vm.IsStitchScaleRisky);
    }

    [Fact]
    public void ThemeAndLocaleSwitchPreserveDocumentIdentitySelectionZoomAndEdits()
    {
        var (vm, _, _, _, _, theme) = DesktopTestFixtures.CreateTestRig("en");
        using var _ = vm;

        vm.LoadDocumentForTesting(DesktopTestFixtures.CreateObjectDocument());
        Guid originalId = vm.DocumentId;
        vm.SelectRegion(2);
        vm.Canvas.Zoom = 2.5;
        vm.Canvas.PanX = 42.0;
        vm.Canvas.PanY = -18.5;
        vm.RegionInspector.UseCustomSpacing = true;
        vm.RegionInspector.SpacingMm = 0.42m;
        vm.ApplyRegionInspectorSettingsCommand.Execute(null);
        Assert.True(vm.HideRegion(1));

        // Switch theme Light -> Dark and Language EN -> VI
        vm.ToggleThemeCommand.Execute(null);
        vm.ToggleLanguageCommand.Execute(null);

        Assert.True(vm.IsDarkTheme);
        Assert.True(theme.IsDarkTheme);
        Assert.True(vm.Loc.IsVietnamese);
        Assert.Equal("CHẾ ĐỘ ĐỐI TƯỢNG", vm.Capabilities.ModeBadgeText);

        // Verify all in-memory state preserved
        Assert.Equal(originalId, vm.DocumentId);
        Assert.Equal(2, vm.SelectedRegionId);
        Assert.Equal(2.5, vm.Canvas.Zoom);
        Assert.Equal(42.0, vm.Canvas.PanX);
        Assert.Equal(-18.5, vm.Canvas.PanY);
        Assert.Contains(1, vm.HiddenRegionIds);
        Assert.Equal(0.42m, vm.RegionSettings[2].SpacingMm);
        Assert.True(vm.CanUndo);

        // Switch back Dark -> Light and VI -> EN
        vm.ToggleThemeCommand.Execute(null);
        vm.ToggleLanguageCommand.Execute(null);
        Assert.False(vm.IsDarkTheme);
        Assert.True(vm.Loc.IsEnglish);
        Assert.Equal(originalId, vm.DocumentId);
        Assert.Equal(2, vm.SelectedRegionId);
        Assert.Contains(1, vm.HiddenRegionIds);
    }

    [Fact]
    public void HideRegionToolCanvasClickInvokesUndoableVmAction()
    {
        var (vm, _, _, _, _, _) = DesktopTestFixtures.CreateTestRig("en");
        using var _ = vm;

        vm.LoadDocumentForTesting(DesktopTestFixtures.CreateObjectDocument());
        Assert.Equal(2, vm.EffectivePlan!.Regions.Count);

        // Normal click selects region without hiding
        vm.HandleCanvasRegionPicked(1);
        Assert.Equal(1, vm.SelectedRegionId);
        Assert.Empty(vm.HiddenRegionIds);

        // Hide tool click hides region 1 and pushes undo state
        vm.ToggleHideRegionToolCommand.Execute(null);
        int sceneBefore = vm.Canvas.SceneVersion;
        vm.HandleCanvasRegionPicked(1);
        Assert.Contains(1, vm.HiddenRegionIds);
        Assert.Single(vm.EffectivePlan!.Regions);
        Assert.Equal(2, vm.EffectivePlan.Regions[0].Region);
        Assert.True(vm.Canvas.SceneVersion > sceneBefore);
        Assert.True(vm.CanUndo);

        // Undo restores region 1
        vm.UndoCommand.Execute(null);
        Assert.Empty(vm.HiddenRegionIds);
        Assert.Equal(2, vm.EffectivePlan!.Regions.Count);
        Assert.True(vm.CanRedo);

        // Redo hides region 1 again
        vm.RedoCommand.Execute(null);
        Assert.Contains(1, vm.HiddenRegionIds);
        Assert.Single(vm.EffectivePlan!.Regions);
    }

    [Fact]
    public async Task PartialPesExportRequiresExplicitOneShotConsentAndNeverWritesOnDecline()
    {
        var (vm, _, pes, _, dialogs, _) = DesktopTestFixtures.CreateTestRig("en");
        using var _ = vm;

        vm.LoadDocumentForTesting(DesktopTestFixtures.CreateObjectDocument());
        pes.OnExport = async (review, outputFile, allowPartial, token) =>
        {
            if (!allowPartial)
            {
                return new DrawUpdate(DrawStage.Failed, Issue: DrawIssue.PesPartialExportBlocked)
                {
                    ExportDiagnostics =
                    [
                        new ExportDiagnostic(ExportDiagnostic.RegionOmittedCode, 2, "#DC2626", "SATIN", null, "no_fill_rows", "increase_size")
                    ]
                };
            }
            await File.WriteAllBytesAsync(outputFile, [0x23, 0x50, 0x45, 0x53], token);
            return new DrawUpdate(DrawStage.Completed, Completed: review.Plan.Shapes.Count,
                TatamiRowSpacingMm: review.TatamiRowSpacingMm)
            {
                ExportDiagnostics =
                [
                    new ExportDiagnostic(ExportDiagnostic.RegionOmittedCode, 2, "#DC2626", "SATIN", null, "no_fill_rows", "increase_size")
                ]
            };
        };

        string tempDir = Directory.CreateTempSubdirectory("mautheu-shell-consent-").FullName;
        try
        {
            string outDeclined = Path.Combine(tempDir, "declined.pes");
            dialogs.OnConfirm = (_, _, _) => Task.FromResult(false);
            await vm.ExportToPathAsync(outDeclined, overwrite: true);
            Assert.False(File.Exists(outDeclined));
            Assert.Equal([false], pes.AllowPartialCalls);
            Assert.Single(dialogs.ConfirmPrompts);

            // Second export must prompt freshly (one-shot consent) and succeed when approved
            string outApproved = Path.Combine(tempDir, "approved.pes");
            dialogs.OnConfirm = (_, _, _) => Task.FromResult(true);
            await vm.ExportToPathAsync(outApproved, overwrite: true);
            Assert.True(File.Exists(outApproved));
            Assert.Equal([false, false, true], pes.AllowPartialCalls);
            Assert.Equal(2, dialogs.ConfirmPrompts.Count);
        }
        finally
        {
            Directory.Delete(tempDir, recursive: true);
        }
    }

    [Fact]
    public async Task LossyMachineConversionRequiresExplicitPerExportConsent()
    {
        var (vm, _, _, codec, dialogs, _) = DesktopTestFixtures.CreateTestRig("en");
        using var _ = vm;

        vm.LoadDocumentForTesting(DesktopTestFixtures.CreateColoredStitchDocument(SourceFormat.Pes));
        codec.OnExport = (doc, path, options, token) =>
        {
            if (!options.AllowLossy)
                throw new EmbroideryCodecException("VP3 gap changes jump commands.", "lossy_conversion", ["Jump representation changes."]);
            File.WriteAllBytes(path, [1, 2, 3, 4]);
            return Task.FromResult(new CodecOutput([path], []));
        };

        string tempDir = Directory.CreateTempSubdirectory("mautheu-shell-lossy-").FullName;
        try
        {
            string outDeclined = Path.Combine(tempDir, "out-decline.vp3");
            dialogs.OnConfirm = (_, _, _) => Task.FromResult(false);
            await vm.ExportToPathAsync(outDeclined, overwrite: true);
            Assert.False(File.Exists(outDeclined));
            Assert.Single(codec.ExportCalls);
            Assert.False(codec.ExportCalls[0].AllowLossy);

            string outApproved = Path.Combine(tempDir, "out-approve.vp3");
            dialogs.OnConfirm = (_, _, _) => Task.FromResult(true);
            await vm.ExportToPathAsync(outApproved, overwrite: true);
            Assert.True(File.Exists(outApproved));
            Assert.Equal(3, codec.ExportCalls.Count);
            Assert.False(codec.ExportCalls[1].AllowLossy);
            Assert.True(codec.ExportCalls[2].AllowLossy);
        }
        finally
        {
            Directory.Delete(tempDir, recursive: true);
        }
    }

    [Fact]
    public async Task CancelActiveAnalysisKeepsInputsAndClearsBusyState()
    {
        var (vm, preview, _, _, _, _) = DesktopTestFixtures.CreateTestRig("en");
        using var _ = vm;

        string tempFile = Path.Combine(Path.GetTempPath(), $"mautheu-cancel-{Guid.NewGuid():N}.png");
        await File.WriteAllBytesAsync(tempFile, [0x89, 0x50, 0x4E, 0x47]);
        try
        {
            await vm.OpenPathAsync(tempFile);
            vm.DesignWidthMm = 123m;

            TaskCompletionSource<bool> started = new(TaskCreationOptions.RunContinuationsAsynchronously);
            preview.OnAnalyze = async (req, token) =>
            {
                started.TrySetResult(true);
                await Task.Delay(TimeSpan.FromSeconds(15), token);
                return DesktopTestFixtures.CreateSamplePlan();
            };

            Task analyzeTask = vm.AnalyzeOrStopAsync();
            await started.Task;
            Assert.True(vm.IsBusy);

            vm.CancelActiveOperation();
            await analyzeTask;

            Assert.False(vm.IsBusy);
            Assert.Equal(123m, vm.DesignWidthMm);
            Assert.Contains("cancelled", vm.StatusMessage, StringComparison.OrdinalIgnoreCase);
        }
        finally
        {
            if (File.Exists(tempFile)) File.Delete(tempFile);
        }
    }

    [Fact]
    public async Task ProjectSaveAndReopenRoundTripsHiddenLayersAndRegionSettings()
    {
        var (vm1, _, _, _, _, _) = DesktopTestFixtures.CreateTestRig("en");
        var (vm2, _, _, _, _, _) = DesktopTestFixtures.CreateTestRig("en");
        using var _1 = vm1;
        using var _2 = vm2;

        vm1.LoadDocumentForTesting(DesktopTestFixtures.CreateObjectDocument(95f));
        vm1.SelectRegion(2);
        vm1.RegionInspector.UseCustomSpacing = true;
        vm1.RegionInspector.SpacingMm = 0.44m;
        vm1.ApplyRegionInspectorSettingsCommand.Execute(null);
        Assert.True(vm1.HideRegion(1));

        string tempDir = Directory.CreateTempSubdirectory("mautheu-shell-mtheu-").FullName;
        try
        {
            string projectPath = Path.Combine(tempDir, "roundtrip.mtheu");
            await vm1.SaveProjectToPathAsync(projectPath, overwrite: true);
            Assert.True(File.Exists(projectPath));

            await vm2.OpenPathAsync(projectPath);
            Assert.True(vm2.Capabilities.IsObjectMode);
            Assert.Equal(95m, vm2.DesignWidthMm);
            Assert.Contains(1, vm2.HiddenRegionIds);
            Assert.Equal(0.44m, vm2.RegionSettings[2].SpacingMm);
            Assert.Single(vm2.EffectivePlan!.Regions);
        }
        finally
        {
            Directory.Delete(tempDir, recursive: true);
        }
    }

    [Fact]
    public async Task PromptDispatcherFailsClosedOnWindowInvalidation()
    {
        bool alive = true;
        var dispatcher = new DesktopPromptDispatcher(() => alive);
        TaskCompletionSource<bool> dialogOpened = new(TaskCreationOptions.RunContinuationsAsynchronously);
        TaskCompletionSource<bool> userClickedYes = new(TaskCreationOptions.RunContinuationsAsynchronously);

        Task<bool> pending = dispatcher.ConfirmAsync(async ct =>
        {
            dialogOpened.TrySetResult(true);
            return await userClickedYes.Task;
        }, CancellationToken.None);

        await dialogOpened.Task;
        alive = false;
        dispatcher.Invalidate();
        userClickedYes.TrySetResult(true);

        Assert.False(await pending);
    }

    [Fact]
    public async Task TransferPortRespectsPlatformGuardAndTransfersWhenSupported()
    {
        // Real WindowsEmbroideryTransferAdapter on macOS returns IsSupported == false with zero Win32 load
        var realAdapter = new MauTheu.Infrastructure.WindowsEmbroideryTransferAdapter();
        var (macVm, _, _, _, _, _) = DesktopTestFixtures.CreateTestRig("en", realAdapter);
        using var _mac = macVm;
        macVm.LoadDocumentForTesting(DesktopTestFixtures.CreateObjectDocument(), sourcePath: "/tmp/a.png");
        if (!OperatingSystem.IsWindows())
        {
            Assert.False(macVm.IsTransferSupported);
            Assert.False(macVm.CanTransfer);
            await macVm.TransferToSoftwareAsync();
            Assert.Contains("Windows", macVm.StatusMessage);
        }

        // Supported (Windows) transfer port
        ExternalEmbroideryWindow targetWindow = new(0x1234, 42, "Design1 - Layout & Editing", @"C:\PE\Embedit.exe", TargetSoftware.PeDesign);
        var transfer = new FakeTransferService(isSupported: true, windows: [targetWindow]);
        var (winVm, _, _, _, _, _) = DesktopTestFixtures.CreateTestRig("en", transfer);
        using var _win = winVm;
        winVm.LoadDocumentForTesting(DesktopTestFixtures.CreateObjectDocument(), sourcePath: Path.Combine(Path.GetTempPath(), "a.png"));
        Assert.True(winVm.IsTransferSupported);
        Assert.True(winVm.CanTransfer);

        await winVm.TransferToSoftwareAsync();
        Assert.Single(transfer.Imports);
        Assert.Equal(TargetSoftware.PeDesign, transfer.Imports[0].Target);
        Assert.False(File.Exists(transfer.Imports[0].PesPath));
    }

    [Fact]
    public void StitchPlayerIntegrationAdvancesStepsAndPausesAtIndustrialStop()
    {
        var (vm, _, _, _, _, _) = DesktopTestFixtures.CreateTestRig("en");
        using var _ = vm;

        vm.LoadDocumentForTesting(DesktopTestFixtures.CreateIndustrialStitchDocument(SourceFormat.Dst));
        Assert.True(vm.Canvas.HasPlaybackTimeline);
        Assert.NotNull(vm.Canvas.Timeline);
        Assert.NotNull(vm.Canvas.Player);
        Assert.Equal(-1, vm.Canvas.PlaybackCommandCount);

        // Reset to start and step forward
        vm.ResetPlaybackCommand.Execute(null);
        Assert.Equal(0, vm.Canvas.PlaybackCommandCount);
        vm.StepPlaybackForwardCommand.Execute(null);
        Assert.Equal(1, vm.Canvas.CurrentPlaybackStitch);

        // Play until STOP command -> StitchPlayer automatically pauses at STOP
        vm.TogglePlaybackCommand.Execute(null);
        Assert.True(vm.Canvas.IsPlaying);
        vm.Canvas.AdvancePlayback(TimeSpan.FromSeconds(1));
        Assert.False(vm.Canvas.IsPlaying);
        Assert.Equal(StitchCommand.Stop, vm.Canvas.Player!.Position.LastCommand);

        // Step color advances into block 1
        vm.StepPlaybackColorNextCommand.Execute(null);
        Assert.Equal(1, vm.Canvas.Player.Position.BlockIndex);
    }

    [Fact]
    public async Task GenerateStitchesUsesObjectStitchTapeServiceWithExplicitConsent()
    {
        var (vm, _, pes, _, dialogs, _) = DesktopTestFixtures.CreateTestRig("en");
        using var _ = vm;

        vm.LoadDocumentForTesting(DesktopTestFixtures.CreateObjectDocument());
        pes.OnExport = async (review, outputFile, allowPartial, token) =>
        {
            if (!allowPartial)
            {
                return new DrawUpdate(DrawStage.Failed, Issue: DrawIssue.PesPartialExportBlocked)
                {
                    ExportDiagnostics =
                    [
                        new ExportDiagnostic(ExportDiagnostic.RegionOmittedCode, 2, "#DC2626", "SATIN", null, "no_fill_rows", "increase_size")
                    ]
                };
            }
            await File.WriteAllBytesAsync(outputFile, [0x23, 0x50, 0x45, 0x53], token);
            return new DrawUpdate(DrawStage.Completed, Completed: review.Plan.Shapes.Count,
                TatamiRowSpacingMm: review.TatamiRowSpacingMm);
        };

        // Decline -> no stitch document generated
        dialogs.OnConfirm = (_, _, _) => Task.FromResult(false);
        await vm.GenerateStitchesForSimulationAsync();
        Assert.Null(vm.ActiveStitchDocument);
        Assert.False(vm.Canvas.HasPlaybackTimeline);

        // Approve -> ObjectStitchTapeService generates & validates tape and switches canvas to TrueView
        dialogs.OnConfirm = (_, _, _) => Task.FromResult(true);
        await vm.GenerateStitchesForSimulationAsync();
        Assert.NotNull(vm.ActiveStitchDocument);
        Assert.True(vm.Canvas.HasPlaybackTimeline);
        Assert.Equal(Rendering.CanvasViewMode.TrueView, vm.Canvas.ViewMode);
    }

    [Fact]
    public void DraftGuardProtectsListSwitchesHideToolAndFabricChanges()
    {
        var (vm, _, _, _, _, _) = DesktopTestFixtures.CreateTestRig("en");
        using var _ = vm;

        vm.LoadDocumentForTesting(DesktopTestFixtures.CreateObjectDocument());
        vm.HandleCanvasRegionPicked(2);
        Assert.Equal(1, vm.RightPanelTabIndex);
        Assert.Equal(2, vm.SelectedRegionId);
        Assert.False(vm.RegionInspector.HasPendingChanges);

        // Changing fabric while clean refreshes inherited default pull compensation
        decimal cottonPull = vm.RegionInspector.PullCompensationMm;
        vm.SelectedFabric = vm.FabricPresets.First(p => p.Id == "Terry");
        Assert.NotEqual(cottonPull, vm.RegionInspector.PullCompensationMm);
        Assert.False(vm.RegionInspector.HasPendingChanges);

        // Create an unsaved draft on Region #2
        vm.RegionInspector.UseCustomSpacing = true;
        vm.RegionInspector.SpacingMm = 0.52m;
        Assert.True(vm.RegionInspector.HasPendingChanges);

        // Selecting a different row in Sequence restores row #2 and triggers inline draft prompt
        vm.ShowSequenceTabCommand.Execute(null);
        vm.SelectedRegionRow = vm.Regions.First(r => r.RegionId == 1);
        Assert.True(vm.HasPendingDraftPrompt);
        Assert.Equal(2, vm.SelectedRegionId);
        Assert.Equal(2, vm.SelectedRegionRow?.RegionId);
        Assert.Equal(1, vm.RightPanelTabIndex);
        Assert.Equal(0.52m, vm.RegionInspector.SpacingMm);
        vm.StayOnDraftCommand.Execute(null);
        Assert.False(vm.HasPendingDraftPrompt);

        // Hiding a DIFFERENT region (#1) via Hide tool preserves Region #2's unsaved draft
        vm.Canvas.IsHideRegionToolActive = true;
        vm.HandleCanvasRegionPicked(1);
        Assert.Contains(1, vm.HiddenRegionIds);
        Assert.False(vm.HasPendingDraftPrompt);
        Assert.Equal(2, vm.RegionInspector.RegionId);
        Assert.Equal(0.52m, vm.RegionInspector.SpacingMm);
        Assert.True(vm.RegionInspector.HasPendingChanges);

        // Hiding the DRAFTED region (#2) via Hide tool triggers the draft guard instead of losing draft
        vm.HandleCanvasRegionPicked(2);
        Assert.True(vm.HasPendingDraftPrompt);
        Assert.DoesNotContain(2, vm.HiddenRegionIds);
        vm.DiscardPendingDraftAndSwitchCommand.Execute(null);
        Assert.False(vm.HasPendingDraftPrompt);
        Assert.Contains(2, vm.HiddenRegionIds);
    }
}
