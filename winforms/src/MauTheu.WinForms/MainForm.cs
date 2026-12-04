using System.Diagnostics;
using System.Globalization;
using MauTheu.Application;
using MauTheu.Domain;
using MauTheu.Infrastructure;

namespace MauTheu.WinForms;

internal sealed class MainForm : Form
{
    private readonly PreviewService previewService;
    private readonly DrawingService drawingService;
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
    private ReviewedDrawing? reviewedDrawing;
    private bool cancelling;
    private bool closing;
    private bool? wide;
    private string? artworkPath;
    private string statusKey = "Welcome";
    private string? inputErrorKey;
    private PreviewFailure? artworkFailure;
    private PreviewFailure? analysisFailure;
    private string? selectedArtworkMessage;

    public MainForm(PreviewService previewService, IArtworkPreviewEngine artworkEngine,
        LanguagePreference languagePreference, DrawingService drawingService)
    {
        this.previewService = previewService;
        this.drawingService = drawingService;
        this.artworkEngine = artworkEngine;
        this.languagePreference = languagePreference;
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
        preview.RegionPicked += id => SelectRegion(id, fromList: false);
        regions.RegionPicked += id => SelectRegion(id, fromList: true);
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
        sourceLoad?.Cancel();
        artworkPath = path;
        reviewedDrawing = null;
        artworkFailure = analysisFailure = null;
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
        if (analysis is { } running)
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
            preview.SetPlan(result);
            regions.SetPlan(result, setup.Target);
            preview.SelectRegion(null);
            reviewedDrawing = new ReviewedDrawing(request, result);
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
        setup.SetBusy(analysis is not null, cancelling);
        setup.SetDrawAvailable(reviewedDrawing is not null);
        AcceptButton = analysis is null ? setup.AnalyzeButton : null;
    }

    private PreviewRequest CurrentRequest() => new(artworkPath!, setup.Target, setup.DesignWidth,
        setup.StitchOverride, setup.FixedAngle);

    private void Draw(object? sender, EventArgs e)
    {
        if (closing || analysis is not null || artworkPath is null || reviewedDrawing is not { } review) return;
        PreviewRequest current = CurrentRequest();
        DrawIssue issue = DrawingService.CheckPlan(review, current);
        if (issue != DrawIssue.None)
        {
            MessageBox.Show(this, DrawDialog.IssueText(issue), Ui.Text("DrawTitle"),
                MessageBoxButtons.OK, MessageBoxIcon.Information);
            return;
        }
        using DrawDialog dialog = new(drawingService, review, current);
        dialog.ShowDialog(this);
    }

    private void UpdateFeedback()
    {
        PreviewFailure? failure = analysisFailure ?? artworkFailure;
        bool imageFailure = failure?.Code is PreviewError.ImageFormat or PreviewError.ImageMissing
            or PreviewError.ImageUnreadable or PreviewError.ImageEmpty or PreviewError.ImageTooSmall;
        bool widthFailure = failure?.Code == PreviewError.HeightLimit;
        string? fieldMessage = inputErrorKey is not null ? Ui.Text(inputErrorKey) : imageFailure ? Ui.Failure(failure!) : null;
        setup.SetArtworkError(fieldMessage);
        setup.SetWidthError(widthFailure ? Ui.Failure(failure!) : null);
        bool operationFailure = failure is not null && !imageFailure && !widthFailure && analysis is null;
        string status = operationFailure ? Ui.Failure(failure!)
            : analysis is null && (imageFailure || widthFailure) ? "" : Ui.Text(statusKey);
        setup.SetStatus(status, operationFailure || statusKey == "AnalysisTimeout");
        preview.SetSourceMessage(selectedArtworkMessage ?? "EmptyCanvas");
    }

    protected override void OnFormClosing(FormClosingEventArgs e)
    {
        base.OnFormClosing(e);
        if (!e.Cancel)
        {
            closing = true;
            analysis?.Cancel();
            sourceLoad?.Cancel();
        }
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing)
        {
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
