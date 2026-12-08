using System.Diagnostics;
using System.Globalization;
using MauTheu.Application;
using MauTheu.Domain;
using MauTheu.Infrastructure;

namespace MauTheu.WinForms;

internal sealed partial class MainForm : Form
{
    private readonly PreviewService previewService;
    private readonly PythonDrawingEngine drawingEngine;
    private readonly IArtworkPreviewEngine artworkEngine;
    private readonly LanguagePreference languagePreference;
    private readonly SetupPanel setup = new();
    private readonly PreviewPanel preview = new();
    private readonly RegionList regions = new();
    private readonly Panel workspace = new() { Dock = DockStyle.Fill, Margin = Padding.Empty, TabIndex = 1 };
    private readonly WorkspaceSplitter splitter = new();
    private readonly RegionSplitContainer split;
    private readonly TableLayoutPanel stacked = Ui.Table();
    private readonly TabControl tabs = new() { Dock = DockStyle.Fill, Margin = Padding.Empty, TabIndex = 1 };
    private readonly TabPage regionsTab = new();
    private readonly MenuStrip menu = new() { RenderMode = ToolStripRenderMode.System, TabIndex = 0 };
    private readonly ToolStripMenuItem settings = new();
    private readonly ToolStripMenuItem language = new();
    private readonly ToolStripMenuItem english = new();
    private readonly ToolStripMenuItem vietnamese = new();
    private CancellationTokenSource? sourceLoad;
    private CancellationTokenSource? analysis;
    private CancellationTokenSource? pesOperation;
    private ReviewedDrawing? reviewedDrawing;
    private ReviewedDrawing? originalDrawing;
    private readonly Dictionary<int, StitchSettings> regionSettings = [];
    private readonly UiThreadPromptDispatcher promptDispatcher;
    private bool cancelling;
    private volatile bool closing;
    private volatile bool closeAfterPesOperation;
    private bool exporting;
    private bool? wide;
    private string? artworkPath;
    private string statusKey = "Welcome";
    private string? inputErrorKey;
    private PreviewFailure? artworkFailure;
    private PreviewFailure? analysisFailure;
    private DrawIssue transferIssue;
    private DrawUpdate? exportResult;
    private bool exportPartialConfirmed;
    private string? exportedFileName;
    private string? selectedArtworkMessage;

    public MainForm(PreviewService previewService, IArtworkPreviewEngine artworkEngine,
        LanguagePreference languagePreference, PythonDrawingEngine drawingEngine, EmbroideryDocumentService documents)
    {
        this.previewService = previewService;
        this.drawingEngine = drawingEngine;
        this.artworkEngine = artworkEngine;
        this.languagePreference = languagePreference;
        this.documents = documents;
        promptDispatcher = new UiThreadPromptDispatcher(CanShowUiPrompt, PostToUiThread);
        split = new RegionSplitContainer(splitter)
        {
            Dock = DockStyle.Fill, Margin = Padding.Empty, FixedPanel = FixedPanel.Panel2,
            Panel1MinSize = 0, Panel2MinSize = 0, SplitterWidth = Style.Sm
        };
        SuspendLayout();
        StartPosition = FormStartPosition.CenterScreen;
        AutoScaleMode = AutoScaleMode.Dpi;
        AutoScaleDimensions = new SizeF(96, 96);
        Font = Style.Body;
        ClientSize = new Size(1260, 760);
        MinimumSize = new Size(700, 480);

        TableLayoutPanel layout = Ui.Table(2);
        layout.Padding = new Padding(Style.Md);
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 296));
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        setup.Margin = new Padding(0, 0, Style.Md, 0);
        setup.TabIndex = 0;
        layout.Controls.Add(setup, 0, 0);
        layout.Controls.Add(workspace, 1, 0);
        Controls.Add(layout);

        stacked.RowStyles.Add(new RowStyle(SizeType.Percent, 60));
        stacked.RowStyles.Add(new RowStyle(SizeType.Percent, 40));
        tabs.TabPages.Add(regionsTab);
        stacked.Controls.Add(tabs, 0, 1);

        language.DropDownItems.AddRange([english, vietnamese]);
        settings.DropDownItems.Add(language);
        ConfigureDocumentMenu();
        menu.Items.Add(settings);
        Controls.Add(menu);
        MainMenuStrip = menu;
        english.Click += (_, _) => ChooseLanguage("en");
        vietnamese.Click += (_, _) => ChooseLanguage("vi");
        setup.ArtworkPicked += SelectArtwork;
        setup.ArtworkRejected += key => { inputErrorKey = key; UpdateFeedback(); };
        setup.InputChanged += InputsChanged;
        setup.AnalyzeRequested += Analyze;
        setup.DrawRequested += Draw;
        setup.ExportRequested += ExportPes;
        preview.RegionPicked += id => SelectRegion(id, fromList: false);
        regions.RegionPicked += id => SelectRegion(id, fromList: true);
        regions.SettingsChanged += UpdateRegionSettings;
        split.SplitterMoving += (_, e) =>
        {
            if (!splitter.AllowMove(e.SplitX, split.Width, split.SplitterWidth, split.DeviceDpi))
                e.Cancel = true;
        };
        split.SplitterMoved += (_, _) =>
        {
            if (splitter.RecordMoved(wide == true, split.Width, split.SplitterWidth, split.Panel2.Width, split.DeviceDpi)
                && splitter.IsOutOfBounds(split.SplitterDistance, split.Width, split.SplitterWidth, split.DeviceDpi))
                KeepSplitterUsable();
        };
        workspace.SizeChanged += (_, _) => ApplyLayout();
        workspace.DpiChangedAfterParent += (_, _) => ApplyLayout();

        ApplyLanguage();
        PreferOpenSoftware();
        ApplyPalette();
        UpdateControls();
        ResumeLayout(true);
        ApplyLayout();
    }

    private void ApplyLayout()
    {
        if (workspace.ClientSize.Width <= 1) return;
        bool nextWide = splitter.IsWide(workspace.ClientSize.Width, workspace.DeviceDpi);
        if (nextWide == wide)
        {
            if (nextWide) KeepSplitterUsable();
            return;
        }

        bool focusPreview = preview.ContainsFocus;
        bool focusRegions = regions.ContainsFocus;
        splitter.CancelMove();
        splitter.RunLayout(() =>
        {
            wide = nextWide;
            workspace.SuspendLayout();
            try
            {
                workspace.Controls.Clear();
                if (nextWide)
                {
                    workspace.Controls.Add(split);
                    split.Panel1.Controls.Add(preview);
                    split.Panel2.Controls.Add(regions);
                    regions.ShowHeading(true);
                }
                else
                {
                    workspace.Controls.Add(stacked);
                    stacked.Controls.Add(preview, 0, 0);
                    regionsTab.Controls.Add(regions);
                    regions.ShowHeading(false);
                }
            }
            finally { workspace.ResumeLayout(true); }
            if (nextWide) KeepSplitterUsable();
        });
        if (focusPreview) preview.SelectNextControl(null, true, true, true, false);
        if (focusRegions) regions.SelectNextControl(null, true, true, true, false);
    }

    private void KeepSplitterUsable()
    {
        int? distance = splitter.ComputeDistance(split.Width, split.SplitterWidth, split.DeviceDpi);
        if (distance is not int clamped || clamped == split.SplitterDistance) return;
        splitter.RunLayout(() => split.SplitterDistance = clamped);
    }

    protected override void OnLoad(EventArgs e)
    {
        base.OnLoad(e);
        Rectangle workArea = Screen.FromControl(this).WorkingArea;
        int margin = Style.Dip(this, Style.Lg);
        Size size = new(Math.Min(Width, workArea.Width - margin), Math.Min(Height, workArea.Height - margin));
        if (size != Size)
            Bounds = new Rectangle(workArea.X + (workArea.Width - size.Width) / 2,
                workArea.Y + (workArea.Height - size.Height) / 2, size.Width, size.Height);
    }

    private void ChooseLanguage(string cultureName)
    {
        CultureInfo culture = LanguagePreference.Resolve(cultureName);
        if (Ui.Language.Name == culture.Name) return;

        CultureInfo.CurrentUICulture = culture;
        CultureInfo.DefaultThreadCurrentUICulture = culture;
        ApplyLanguage();
        try { languagePreference.Save(culture); }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException)
        {
            Trace.TraceError(error.ToString());
            MessageBox.Show(this, Ui.Text("LanguageSaveError"), Text, MessageBoxButtons.OK, MessageBoxIcon.Warning);
        }
    }

    private void ApplyLanguage()
    {
        SuspendLayout();
        try
        {
            Text = Ui.Text("Title");
            TranslateDocumentMenu();
            settings.Text = Ui.Text("Settings");
            language.Text = Ui.Text("Language");
            english.Text = Ui.Text("English");
            vietnamese.Text = Ui.Text("Vietnamese");
            english.Checked = Ui.Language.TwoLetterISOLanguageName == "en";
            vietnamese.Checked = !english.Checked;
            regionsTab.Text = Ui.Text("Regions");
            setup.ApplyLanguage();
            preview.ApplyLanguage();
            regions.ApplyLanguage();
            UpdateFeedback();
        }
        finally { ResumeLayout(true); }
    }

    private void ApplyPalette()
    {
        BackColor = Style.Background;
        ForeColor = Style.Text;
        menu.BackColor = Style.Background;
        setup.ApplyPalette();
        preview.ApplyPalette();
        regions.ApplyPalette();
        UpdateFeedback();
    }

    protected override void OnSystemColorsChanged(EventArgs e)
    {
        base.OnSystemColorsChanged(e);
        ApplyPalette();
    }

    protected override void OnDpiChanged(DpiChangedEventArgs e)
    {
        base.OnDpiChanged(e);
        ApplyLayout();
    }

    private async void SelectArtwork(string path)
    {
        ClearObjectProject();
        await LoadSourceArtworkAsync(path);
    }

    private async Task LoadSourceArtworkAsync(string path)
    {
        sourceLoad?.Cancel();
        artworkPath = path;
        reviewedDrawing = null;
        originalDrawing = null;
        regionSettings.Clear();
        artworkFailure = analysisFailure = null;
        ClearTransferFeedback();
        inputErrorKey = null;
        setup.SetArtwork(path);
        preview.ResetArtwork();
        regions.SetPlan(null, setup.Target);
        selectedArtworkMessage = "LoadingSource";
        statusKey = "Ready";
        UpdateFeedback();
        UpdateControls();

        using CancellationTokenSource operation = new(TimeSpan.FromSeconds(30));
        sourceLoad = operation;
        try
        {
            ArtworkPreview artwork = await artworkEngine.LoadArtworkAsync(path, operation.Token);
            if (!IsCurrentSource(operation)) return;
            preview.SetSource(artwork);
            selectedArtworkMessage = null;
        }
        catch (OperationCanceledException)
        {
            if (IsCurrentSource(operation))
                selectedArtworkMessage = "SourceTimeout";
        }
        catch (Exception error) when (error is PreviewFailure or ArgumentException or IOException
                                      or System.Runtime.InteropServices.ExternalException)
        {
            if (IsCurrentSource(operation))
            {
                artworkFailure = error as PreviewFailure
                    ?? new PreviewFailure(PreviewError.ImageUnreadable, error.Message, Path.GetFileName(path), inner: error);
                Trace.TraceError(error.ToString());
                selectedArtworkMessage = "SourceUnavailable";
            }
        }
        finally
        {
            if (IsCurrentSource(operation))
            {
                sourceLoad = null;
                UpdateFeedback();
            }
        }
    }

    private bool IsCurrentSource(CancellationTokenSource operation) => !closing && !IsDisposed && sourceLoad == operation;

    private void InputsChanged()
    {
        reviewedDrawing = null;
        analysisFailure = null;
        ClearTransferFeedback();
        inputErrorKey = null;
        preview.MarkStale();
        statusKey = artworkPath is null ? "Welcome" : "Ready";
        UpdateControls();
        UpdateFeedback();
    }

    private void SelectRegion(int? id, bool fromList)
    {
        if (!fromList) regions.SelectRegion(id);
        preview.SelectRegion(id, showPlan: fromList);
    }

    private async void Analyze(object? sender, EventArgs e)
    {
        if ((analysis ?? pesOperation) is { } running)
        {
            cancelling = true;
            statusKey = "Cancelling";
            UpdateControls();
            UpdateFeedback();
            running.Cancel();
            return;
        }
        if (artworkPath is null || closing) return;

        using CancellationTokenSource operation = new(TimeSpan.FromMinutes(1));
        analysis = operation;
        reviewedDrawing = null;
        preview.MarkStale();
        analysisFailure = null;
        ClearTransferFeedback();
        inputErrorKey = null;
        statusKey = "Analyzing";
        UpdateControls();
        UpdateFeedback();
        try
        {
            PreviewRequest request = CurrentRequest();
            EmbroideryPlan result = await previewService.AnalyzeAsync(request, operation.Token);
            if (closing || IsDisposed) return;
            operation.Token.ThrowIfCancellationRequested();
            ShowPlan(request, result);
            statusKey = "AnalysisComplete";
        }
        catch (OperationCanceledException)
        {
            statusKey = cancelling ? "Cancelled" : "AnalysisTimeout";
        }
        catch (Exception error) when (error is PreviewFailure or ArgumentException or IOException)
        {
            Trace.TraceError(error.ToString());
            analysisFailure = error as PreviewFailure
                ?? new PreviewFailure(PreviewError.AnalysisFailed, error.Message, inner: error);
            statusKey = "Ready";
        }
        finally
        {
            analysis = null;
            cancelling = false;
            if (!closing && !IsDisposed)
            {
                UpdateControls();
                UpdateFeedback();
            }
        }
    }

    private void UpdateControls()
    {
        bool busy = analysis is not null || pesOperation is not null;
        string? stopKey = pesOperation is null ? null : exporting ? "ExportStop" : "DrawStop";
        setup.SetBusy(busy, cancelling, stopKey);
        setup.SetOutputAvailable(artworkPath is not null);
        openDocument.Enabled = !busy && projectOperation is null;
        saveObjectProject.Enabled = !busy && projectOperation is null && reviewedDrawing is not null;
        exportObjectOutline.Enabled = !busy && projectOperation is null && reviewedDrawing is not null;
        openGeneratedStitches.Enabled = exportObjectOutline.Enabled;
        regions.AllowEdits(!busy && projectOperation is null && reviewedDrawing is not null);
        AcceptButton = busy || projectOperation is not null ? null : setup.DrawButton;
    }

    private PreviewRequest CurrentRequest() => new(artworkPath!, setup.Target, setup.DesignWidth,
        setup.StitchOverride, setup.FixedAngle, setup.Fabric);

    private void ShowPlan(PreviewRequest request, EmbroideryPlan plan)
    {
        if (originalDrawing is { } previous && previous.Request.WidthMm == request.WidthMm
            && previous.Request.StitchOverride == request.StitchOverride && previous.Request.AngleOverride == request.AngleOverride)
        {
            var oldShapes = previous.Plan.Shapes.ToLookup(shape => shape.Region);
            var newShapes = plan.Shapes.ToLookup(shape => shape.Region);
            var oldRegions = previous.Plan.Regions.ToDictionary(region => region.Region);
            foreach (int id in regionSettings.Keys.ToArray())
            {
                RegionAdvice? current = plan.Regions.FirstOrDefault(region => region.Region == id);
                RegionAdvice old = oldRegions[id];
                if (current is null || current.Applied != old.Applied || current.ThreadColor != old.ThreadColor
                    || current.ShapeCount != old.ShapeCount
                    || !oldShapes[id].Zip(newShapes[id]).All(pair => SameShape(pair.First, pair.Second)))
                    regionSettings.Remove(id);
            }
        }
        else
            regionSettings.Clear();
        originalDrawing = new ReviewedDrawing(request, plan);
        reviewedDrawing = originalDrawing with { Plan = ApplyProjectLayers(plan.ApplyRegionSettings(regionSettings)) };
        preview.SetPlan(reviewedDrawing.Plan);
        regions.SetPlan(reviewedDrawing.Plan, request.Software, request.Fabric);
        preview.SelectRegion(null);
    }

    private static bool SameShape(EmbroideryShape old, EmbroideryShape current) =>
        old.AngleDegrees == current.AngleDegrees && old.Outline.SequenceEqual(current.Outline)
        && old.NeedlePath.SequenceEqual(current.NeedlePath)
        && old.Holes.Count == current.Holes.Count && old.Holes.Zip(current.Holes).All(pair => pair.First.SequenceEqual(pair.Second));

    private void UpdateRegionSettings(int id, StitchSettings settings)
    {
        if (reviewedDrawing is not { } review || originalDrawing is not { } original
            || analysis is not null || pesOperation is not null) return;
        if (settings == StitchSettings.Default)
            regionSettings.Remove(id);
        else
            regionSettings[id] = settings;
        EmbroideryPlan plan = ApplyProjectLayers(original.Plan.ApplyRegionSettings(regionSettings));
        reviewedDrawing = review with { Plan = plan };
        regions.SetPlan(plan, review.Request.Software, review.Request.Fabric, keepSelection: true);
        preview.SetPlan(plan);
        preview.SelectRegion(id, showPlan: true);
        ClearTransferFeedback();
        statusKey = "RegionSettingsApplied";
        UpdateFeedback();
    }

    private void PreferOpenSoftware()
    {
        if (setup.TargetChosen) return;
        bool peDesign = EmbroideryTransfer.FindWindows(TargetSoftware.PeDesign).Count != 0;
        bool wilcom = EmbroideryTransfer.FindWindows(TargetSoftware.Wilcom).Count != 0;
        if (peDesign != wilcom) setup.ChooseTarget(peDesign ? TargetSoftware.PeDesign : TargetSoftware.Wilcom);
    }

    private async void Draw(object? sender, EventArgs e)
    {
        if (closing || analysis is not null || pesOperation is not null || artworkPath is null) return;
        PreferOpenSoftware();
        PreviewRequest request = CurrentRequest();
        IReadOnlyList<EmbroideryWindow> windows = EmbroideryTransfer.FindWindows(request.Software);
        if (windows.Count == 0)
        {
            transferIssue = DrawIssue.TargetWindow;
            UpdateFeedback();
            return;
        }
        EmbroideryWindow? destination = windows.Count == 1 ? windows[0] : ChooseWindow(windows);
        if (destination is not null)
            await CreatePesAsync(request, destination);
    }

    private async void ExportPes(object? sender, EventArgs e)
    {
        if (closing || analysis is not null || pesOperation is not null || artworkPath is null) return;
        PreviewRequest request = CurrentRequest();
        bool peDesign = request.Software == TargetSoftware.PeDesign;
        using SaveFileDialog dialog = new()
        {
            Title = Ui.Caption(peDesign ? "ExportPeAction" : "ExportAction"),
            Filter = Ui.Text(peDesign ? "ExportPeFilter" : "ExportFilter"), DefaultExt = "pes",
            AddExtension = true, OverwritePrompt = true, FileName = Path.GetFileNameWithoutExtension(artworkPath)
        };
        if (dialog.ShowDialog(this) != DialogResult.OK) return;
        string extension = Path.GetExtension(dialog.FileName);
        bool outlines = peDesign && extension.Equals(".svg", StringComparison.OrdinalIgnoreCase);
        if (!outlines && !extension.Equals(".pes", StringComparison.OrdinalIgnoreCase))
        {
            ClearTransferFeedback();
            statusKey = peDesign ? "ExportPeExtension" : "ExportExtension";
            UpdateFeedback();
            return;
        }
        if (outlines)
        {
            await ExportPeOutlinesAsync(request, dialog.FileName, overwrite: File.Exists(dialog.FileName));
            return;
        }
        await CreatePesAsync(request, destination: null, outputPath: dialog.FileName, overwrite: File.Exists(dialog.FileName));
    }

    private async Task ExportPeOutlinesAsync(PreviewRequest request, string outputPath, bool overwrite)
    {
        using CancellationTokenSource operation = new(TimeSpan.FromMinutes(1));
        pesOperation = operation;
        exporting = true;
        ClearTransferFeedback();
        analysisFailure = null;
        inputErrorKey = null;
        statusKey = "Analyzing";
        UpdateControls();
        UpdateFeedback();
        string pending = Path.Combine(Path.GetDirectoryName(outputPath)!, $".mautheu-{Guid.NewGuid():N}.tmp");
        try
        {
            if (reviewedDrawing is not { } review || !review.Matches(request))
            {
                EmbroideryPlan result = await previewService.AnalyzeAsync(request, operation.Token);
                operation.Token.ThrowIfCancellationRequested();
                ShowPlan(request, result);
            }
            operation.Token.ThrowIfCancellationRequested();
            PeOutlineExport.Write(reviewedDrawing!.Plan, pending);
            File.Move(pending, outputPath, overwrite);
            exportedFileName = Path.GetFileName(outputPath);
            statusKey = "ExportPeSaved";
        }
        catch (OperationCanceledException) when (operation.IsCancellationRequested)
        {
            statusKey = cancelling ? "Cancelled" : "AnalysisTimeout";
        }
        catch (PreviewFailure error)
        {
            analysisFailure = error;
            statusKey = "Ready";
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException)
        {
            Trace.TraceError(error.ToString());
            statusKey = "ExportPeFailure";
        }
        finally
        {
            try { File.Delete(pending); }
            catch (Exception error) when (error is IOException or UnauthorizedAccessException)
            {
                Trace.TraceWarning("Cleaning the staged SVG failed: {0}", error.GetType().Name);
            }
            pesOperation = null;
            exporting = cancelling = false;
            if (closeAfterPesOperation) Close();
            else if (!closing && !IsDisposed)
            {
                UpdateControls();
                UpdateFeedback();
            }
        }
    }

    private async Task CreatePesAsync(PreviewRequest request, EmbroideryWindow? destination,
        string? outputPath = null, bool overwrite = false)
    {
        using CancellationTokenSource operation = new(TimeSpan.FromMinutes(2));
        pesOperation = operation;
        exporting = outputPath is not null;
        CancellationToken token = operation.Token;
        analysisFailure = null;
        ClearTransferFeedback();
        inputErrorKey = null;
        statusKey = exporting ? "ExportPreparing" : "DrawPreparing";
        UpdateControls();
        UpdateFeedback();
        string? staging = null;
        string? pes = null;
        try
        {
            if (reviewedDrawing is not { } previous || !previous.Matches(request))
            {
                EmbroideryPlan result = await previewService.AnalyzeAsync(request, token);
                token.ThrowIfCancellationRequested();
                if (closing) return;
                artworkFailure = null;
                ShowPlan(request, result);
            }
            ReviewedDrawing review = reviewedDrawing!;
            transferIssue = DrawingService.CheckPlan(review, request, forTransfer: true);
            if (transferIssue != DrawIssue.None) return;

            staging = Directory.CreateTempSubdirectory("MauTheu-").FullName;
            pes = Path.Combine(staging, Path.GetFileName(staging) + ".pes");
            PesExportOutcome outcome = await PesExportWorkflow.ExportReviewedAsync(
                drawingEngine, review, pes, ConfirmPartialPesExportAsync, token);
            token.ThrowIfCancellationRequested();
            exportResult = outcome.Update;
            exportPartialConfirmed = outcome.PartialExportConfirmed;
            if (outcome.Update.Stage != DrawStage.Completed || !File.Exists(pes))
            {
                transferIssue = outcome.Update.Issue == DrawIssue.None ? DrawIssue.AutomationFailed : outcome.Update.Issue;
                return;
            }
            if (outputPath is not null)
            {
                transferIssue = SavePes(pes, outputPath, overwrite);
                if (transferIssue == DrawIssue.None)
                {
                    exportedFileName = Path.GetFileName(outputPath);
                    statusKey = "ExportSaved";
                }
                return;
            }
            statusKey = "DrawTransferring";
            UpdateFeedback();
            transferIssue = await EmbroideryTransfer.ImportAsync(destination!, request.Software, pes, token);
            if (transferIssue == DrawIssue.None) statusKey = "DrawImported";
        }
        catch (OperationCanceledException) when (token.IsCancellationRequested)
        {
            statusKey = cancelling ? (exporting ? "ExportCancelled" : "DrawCancelled") : "DrawTransferTimeout";
        }
        catch (PreviewFailure error)
        {
            analysisFailure = error;
            statusKey = "Ready";
        }
        catch (Exception error) when (error is IOException or ArgumentException or UnauthorizedAccessException
                                       or InvalidOperationException or System.Runtime.InteropServices.ExternalException)
        {
            Trace.TraceError(error.ToString());
            transferIssue = DrawIssue.AutomationFailed;
        }
        finally
        {
            if (staging is not null)
            {
                try
                {
                    if (pes is not null) File.Delete(pes);
                    Directory.Delete(staging);
                }
                catch (Exception error) when (error is IOException or UnauthorizedAccessException)
                {
                    Trace.TraceWarning("Cleaning the temporary PES failed: {0}", error.GetType().Name);
                }
            }
            pesOperation = null;
            exporting = false;
            cancelling = false;
            if (closeAfterPesOperation) Close();
            else if (!closing && !IsDisposed)
            {
                UpdateControls();
                UpdateFeedback();
            }
        }
    }

    private void ClearTransferFeedback()
    {
        transferIssue = DrawIssue.None;
        exportResult = null;
        exportPartialConfirmed = false;
    }

    private bool CanShowUiPrompt() =>
        !closing && !closeAfterPesOperation && !IsDisposed && !Disposing && IsHandleCreated;

    private bool PostToUiThread(Action action)
    {
        if (!CanShowUiPrompt())
            return false;
        try
        {
            BeginInvoke(action);
            return true;
        }
        catch (Exception error) when (error is ObjectDisposedException or InvalidOperationException)
        {
            return false;
        }
    }

    private Task<bool> ConfirmPartialPesExportAsync(PesPartialExportPrompt prompt, CancellationToken cancellationToken) =>
        promptDispatcher.ConfirmAsync(() =>
        {
            CultureInfo language = Ui.Language;
            string title = Ui.Text("PesConfirmPartialTitle");
            string body = PesDiagnosticFormatting.FormatConfirmationBody(prompt, Ui.Text, language);
            return MessageBox.Show(this, body, title,
                MessageBoxButtons.YesNo, MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) == DialogResult.Yes;
        }, cancellationToken);

    private static DrawIssue SavePes(string source, string destination, bool overwrite) =>
        PesExportWorkflow.SaveStagedPes(source, destination, overwrite);

    private EmbroideryWindow? ChooseWindow(IReadOnlyList<EmbroideryWindow> windows)
    {
        using Form chooser = new()
        {
            Text = Ui.Text("DrawChooseWindow"), StartPosition = FormStartPosition.CenterParent,
            ShowInTaskbar = false, FormBorderStyle = FormBorderStyle.FixedDialog, MaximizeBox = false,
            MinimizeBox = false, ClientSize = new Size(480, 220), AutoScaleMode = AutoScaleMode.Dpi
        };
        ListBox designs = new() { Dock = DockStyle.Fill, DataSource = windows.ToArray(), DisplayMember = "Title" };
        designs.AccessibleName = chooser.Text;
        Button draw = new() { Text = Ui.Text("DrawAction"), AutoSize = true, DialogResult = DialogResult.OK };
        Button cancel = new() { Text = Ui.Text("DrawClose"), AutoSize = true, DialogResult = DialogResult.Cancel };
        FlowLayoutPanel buttons = new()
        {
            Dock = DockStyle.Bottom, AutoSize = true, FlowDirection = FlowDirection.RightToLeft
        };
        buttons.Controls.Add(cancel);
        buttons.Controls.Add(draw);
        chooser.Controls.Add(designs);
        chooser.Controls.Add(buttons);
        chooser.AcceptButton = draw;
        chooser.CancelButton = cancel;
        return chooser.ShowDialog(this) == DialogResult.OK ? designs.SelectedItem as EmbroideryWindow : null;
    }

    private void UpdateFeedback()
    {
        PreviewFailure? failure = analysisFailure ?? artworkFailure;
        bool imageFailure = failure?.Code is PreviewError.ImageFormat or PreviewError.ImageMissing
            or PreviewError.ImageUnreadable or PreviewError.ImageEmpty or PreviewError.ImageTooSmall or PreviewError.SvgVectorUnavailable;
        bool widthFailure = failure?.Code == PreviewError.HeightLimit;
        string? fieldMessage = inputErrorKey is not null ? Ui.Text(inputErrorKey) : imageFailure ? Ui.Failure(failure!) : null;
        setup.SetArtworkError(fieldMessage);
        setup.SetWidthError(widthFailure ? Ui.Failure(failure!) : null);
        bool operationFailure = failure is not null && !imageFailure && !widthFailure && analysis is null;
        string statusText = statusKey switch
        {
            "DrawImported" when reviewedDrawing is { EditedRegionCount: 0, TatamiRowSpacingMm: { } spacing } =>
                Ui.Format("DrawImportedTatami", spacing),
            "ExportSaved" or "ExportPeSaved" => Ui.Format(statusKey, exportedFileName ?? ""),
            _ => Ui.Text(statusKey)
        };
        string completedNotice = exportResult is { } completedUpdate && statusKey is "ExportSaved" or "DrawImported"
            ? PesDiagnosticFormatting.FormatCompletedNotice(completedUpdate, exportPartialConfirmed, Ui.Text, Ui.Language)
            : "";
        if (!string.IsNullOrEmpty(completedNotice))
            statusText = $"{statusText} {completedNotice}";
        string failureStatus = transferIssue != DrawIssue.None
            ? Ui.Format(transferIssue == DrawIssue.TargetWindow ? "DrawTargetUnavailable" : "DrawIssue" + transferIssue,
                Ui.Target(setup.Target))
            : "";
        if (transferIssue != DrawIssue.None && exportResult is { } failedUpdate)
        {
            string details = PesDiagnosticFormatting.FormatFailureDetails(failedUpdate, Ui.Text, Ui.Language);
            if (!string.IsNullOrEmpty(details))
                failureStatus = $"{failureStatus} {details}";
        }
        string status = transferIssue != DrawIssue.None
            ? failureStatus
            : operationFailure ? Ui.Failure(failure!)
            : analysis is null && (imageFailure || widthFailure) ? "" : statusText;
        setup.SetStatus(status, operationFailure || transferIssue != DrawIssue.None || !string.IsNullOrEmpty(completedNotice)
            || statusKey is "AnalysisTimeout" or "DrawTransferTimeout" or "ExportExtension" or "ExportPeExtension" or "ExportPeFailure");
        preview.SetSourceMessage(selectedArtworkMessage ?? "EmptyCanvas");
    }

    protected override void OnFormClosing(FormClosingEventArgs e)
    {
        base.OnFormClosing(e);
        if (!e.Cancel && pesOperation is { } running)
        {
            e.Cancel = true;
            closeAfterPesOperation = true;
            promptDispatcher.Invalidate();
            running.Cancel();
            return;
        }
        if (!e.Cancel)
        {
            closing = true;
            promptDispatcher.Invalidate();
            projectOperation?.Cancel();
            analysis?.Cancel();
            sourceLoad?.Cancel();
        }
    }

    protected override void OnHandleDestroyed(EventArgs e)
    {
        promptDispatcher.Invalidate();
        base.OnHandleDestroyed(e);
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing)
        {
            closing = true;
            promptDispatcher.Invalidate();
            ClearObjectProject();
            if (split.Parent is null) split.Dispose();
            if (stacked.Parent is null) stacked.Dispose();
        }
        base.Dispose(disposing);
    }

    private sealed class RegionSplitContainer(WorkspaceSplitter state) : SplitContainer
    {
        protected override void OnLayout(LayoutEventArgs e) =>
            state.RunLayout(() => base.OnLayout(e));

        protected override void OnMouseUp(MouseEventArgs e) =>
            state.CommitMouseMove(() => base.OnMouseUp(e));

        protected override void OnKeyDown(KeyEventArgs e)
        {
            if (e.KeyData == Keys.Escape)
                state.CancelMove();
            else if (Focused && e.KeyData is Keys.Left or Keys.Right or Keys.Up or Keys.Down)
                state.BeginKeyboardMove();
            base.OnKeyDown(e);
        }

        protected override void OnKeyUp(KeyEventArgs e)
        {
            if (e.KeyData is Keys.Left or Keys.Right or Keys.Up or Keys.Down)
                state.CommitKeyboardMove(() => base.OnKeyUp(e));
            else
            {
                if (e.KeyData == Keys.Escape)
                    state.CancelMove();
                base.OnKeyUp(e);
            }
        }

        protected override void OnLostFocus(EventArgs e)
        {
            state.CancelMove();
            base.OnLostFocus(e);
        }
    }
}
