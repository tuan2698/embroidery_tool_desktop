using System.ComponentModel;
using System.Diagnostics;
using System.Windows.Forms.Automation;
using MauTheu.Application;
using MauTheu.Domain;

namespace MauTheu.WinForms;

internal sealed class DrawDialog : Form
{
    private readonly DrawingService drawing;
    private readonly ReviewedDrawing review;
    private readonly PreviewRequest current;
    private readonly NumericUpDown width = FrameDimension();
    private readonly NumericUpDown height = FrameDimension();
    private readonly CheckBox angleOnly = new() { AutoSize = true, Dock = DockStyle.Fill };
    private readonly CheckBox blank = new() { AutoSize = true, Dock = DockStyle.Fill };
    private readonly Button start = new() { AutoSize = true };
    private readonly Button stop = new() { AutoSize = true, Enabled = false };
    private readonly Button close = new() { AutoSize = true };
    private readonly Label status = Ui.Label();
    private readonly Label recovery = Ui.Label();
    private readonly ProgressBar progress = new() { Dock = DockStyle.Fill, Height = 16 };
    private CancellationTokenSource? operation;
    private bool finished;

    public DrawDialog(DrawingService drawing, ReviewedDrawing review, PreviewRequest current)
    {
        this.drawing = drawing;
        this.review = review;
        this.current = current;
        Text = Ui.Text("DrawTitle");
        AutoScaleMode = AutoScaleMode.Dpi;
        AutoScaleDimensions = new SizeF(96, 96);
        StartPosition = FormStartPosition.CenterParent;
        ClientSize = new Size(560, 540);
        MinimumSize = new Size(430, 400);
        MinimizeBox = false;
        MaximizeBox = false;
        ShowInTaskbar = false;
        Font = Style.Body;
        BackColor = Style.Surface;
        ForeColor = Style.Text;

        TableLayoutPanel layout = Ui.Table();
        layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        Panel scroll = new() { Dock = DockStyle.Fill, AutoScroll = true, TabStop = false };
        TableLayoutPanel fields = Ui.Table();
        fields.Dock = DockStyle.Top;
        fields.AutoSize = true;
        fields.AutoSizeMode = AutoSizeMode.GrowAndShrink;
        fields.Padding = new Padding(Style.Lg);

        Label summary = Note(scroll, Ui.Format("DrawSummary", review.Plan.Shapes.Count, Ui.Target(current.Software),
            review.Plan.WidthMm, review.Plan.HeightMm));
        summary.Font = Style.Heading;
        Add(fields, summary);
        Add(fields, Note(scroll, Ui.Text("DrawPrepare")));
        Add(fields, Note(scroll, Ui.Text("DrawKeys")));
        Add(fields, Note(scroll, Ui.Text("DrawFrameHint")));
        width.Value = SuggestedFrame(review.Plan.WidthMm);
        height.Value = SuggestedFrame(review.Plan.HeightMm);
        AddFrameRow(fields);
        angleOnly.Text = Ui.Text("DrawAngleOnly");
        angleOnly.AccessibleName = Ui.Caption("DrawAngleOnly");
        if (current.Software == TargetSoftware.Wilcom)
            Add(fields, angleOnly);
        else
        {
            angleOnly.Dispose();
            Add(fields, Note(scroll, Ui.Text("DrawPeDirection")));
        }
        blank.Text = Ui.Text("DrawBlankCheck");
        blank.AccessibleName = Ui.Caption("DrawBlankCheck");
        Add(fields, blank);
        LinkLabel guide = new() { AutoSize = true, Text = Ui.Text("DrawCalibrationGuide") };
        guide.LinkClicked += (_, _) => { if (operation is null) OpenGuide(); };
        Add(fields, guide);
        scroll.Controls.Add(fields);
        layout.Controls.Add(scroll, 0, 0);

        TableLayoutPanel footer = Ui.Table();
        footer.AutoSize = true;
        footer.Padding = new Padding(Style.Lg, 0, Style.Lg, Style.Sm);
        status.LiveSetting = AutomationLiveSetting.Polite;
        recovery.LiveSetting = AutomationLiveSetting.Polite;
        Ui.LimitWidth(status, layout, 32);
        Ui.LimitWidth(recovery, layout, 32);
        Add(footer, status);
        Add(footer, recovery);
        progress.Maximum = review.Plan.Shapes.Count;
        progress.AccessibleName = Ui.Text("DrawProgressAccessible");
        Add(footer, progress);

        FlowLayoutPanel actions = new()
        {
            Dock = DockStyle.Fill, AutoSize = true, FlowDirection = FlowDirection.RightToLeft,
            Margin = Padding.Empty
        };
        close.Text = Ui.Text("DrawClose");
        stop.Text = Ui.Text("DrawStop");
        start.Text = Ui.Text("DrawStart");
        actions.Controls.AddRange([close, stop, start]);
        Add(footer, actions);
        layout.Controls.Add(footer, 0, 1);
        Controls.Add(layout);
        AcceptButton = start;
        CancelButton = close;
        start.Enabled = false;
        blank.CheckedChanged += (_, _) => start.Enabled = !finished && operation is null && blank.Checked;
        start.Click += async (_, _) => await ExecuteAsync();
        stop.Click += (_, _) => RequestStop();
        close.Click += (_, _) => Close();
    }

    private static NumericUpDown FrameDimension() => new()
    {
        Minimum = 1, Maximum = 800, DecimalPlaces = 1, Increment = 5, Dock = DockStyle.Fill
    };

    private static decimal SuggestedFrame(float size) => Math.Max(100, (decimal)Math.Ceiling((size + 15) / 10) * 10);

    private void AddFrameRow(TableLayoutPanel fields)
    {
        TableLayoutPanel row = Ui.Table(2);
        row.AutoSize = true;
        row.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 50));
        row.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 50));
        Label widthLabel = Ui.Label();
        Label heightLabel = Ui.Label();
        widthLabel.Text = width.AccessibleName = Ui.Text("DrawFrameWidth");
        heightLabel.Text = height.AccessibleName = Ui.Text("DrawFrameHeight");
        row.Controls.Add(widthLabel, 0, 0);
        row.Controls.Add(heightLabel, 1, 0);
        row.Controls.Add(width, 0, 1);
        row.Controls.Add(height, 1, 1);
        Add(fields, row);
    }

    private static Label Note(Control container, string text)
    {
        Label label = Ui.Label();
        label.Text = text;
        Ui.LimitWidth(label, container, 48);
        return label;
    }

    private static void Add(TableLayoutPanel table, Control control)
    {
        int row = table.RowCount++;
        control.TabIndex = row;
        control.Margin = new Padding(0, 0, 0, Style.Sm);
        table.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        table.Controls.Add(control, 0, row);
    }

    private async Task ExecuteAsync()
    {
        DrawingOptions options = new(width.Value, height.Value, blank.Checked,
            current.Software == TargetSoftware.Wilcom && angleOnly.Checked);
        DrawIssue invalid = DrawingService.CheckOptions(review, options);
        if (invalid != DrawIssue.None)
        {
            status.Text = IssueText(invalid);
            status.ForeColor = Style.Error;
            return;
        }

        using CancellationTokenSource session = new();
        operation = session;
        width.Enabled = height.Enabled = blank.Enabled = start.Enabled = false;
        if (current.Software == TargetSoftware.Wilcom) angleOnly.Enabled = false;
        stop.Enabled = true;
        ShowUpdate(new DrawUpdate(DrawStage.Checking));
        IProgress<DrawUpdate> updates = new Progress<DrawUpdate>(update =>
        {
            if (operation == session && !session.IsCancellationRequested) ShowUpdate(update);
        });

        DrawUpdate result = await drawing.DrawAsync(review, current, options, updates, session.Token);
        operation = null;
        finished = true;
        stop.Enabled = false;
        ShowUpdate(result);
        close.Focus();
    }

    private void ShowUpdate(DrawUpdate update)
    {
        int count = review.Plan.Shapes.Count;
        progress.Value = Math.Clamp(update.Completed, 0, count);
        status.ForeColor = update.Stage == DrawStage.Failed ? Style.Error : Style.Text;
        status.Text = update.Stage switch
        {
            DrawStage.Checking => Ui.Text("DrawChecking"),
            DrawStage.MarkTopLeft => Ui.Format("DrawMarkTopLeft", Ui.Target(current.Software)),
            DrawStage.MarkBottomRight => Ui.Text("DrawMarkBottomRight"),
            DrawStage.ConfirmBlank => Ui.Format("DrawConfirmBlank", count),
            DrawStage.Drawing => Ui.Format("DrawProgress", update.Completed, count, update.Region),
            DrawStage.Completed => Ui.Format("DrawCompleted", count),
            DrawStage.Stopped => Ui.Format("DrawStopped", update.Completed, count),
            _ => IssueText(update.Issue, update.Color, update.IsRunColor)
        };
        recovery.Text = update.Stage switch
        {
            DrawStage.Completed => Ui.Text("DrawSaveManually"),
            DrawStage.Stopped or DrawStage.Failed when update.Completed > 0 || update.Partial =>
                Ui.Format(update.Partial ? "DrawPartial" : "DrawRecover", update.Completed, count),
            _ => ""
        };
    }

    internal static string IssueText(DrawIssue issue, string? color = null, bool run = false) =>
        issue == DrawIssue.ColorMissing
            ? Ui.Format("DrawIssueColorMissing", color ?? "", Ui.Text(run ? "DrawRunColor" : "DrawFillColor"))
            : Ui.Text("DrawIssue" + (issue == DrawIssue.None ? DrawIssue.AutomationFailed : issue));

    private void RequestStop()
    {
        if (operation is null || operation.IsCancellationRequested) return;
        status.Text = Ui.Text("DrawStopping");
        stop.Enabled = false;
        operation.Cancel();
    }

    protected override void OnFormClosing(FormClosingEventArgs e)
    {
        if (operation is not null)
        {
            e.Cancel = true;
            RequestStop();
        }
        base.OnFormClosing(e);
    }

    private void OpenGuide()
    {
        string path = Path.Combine(AppContext.BaseDirectory, "HUONG_DAN_WINDOWS.md");
        try
        {
            if (!File.Exists(path))
                throw new FileNotFoundException();
            Process.Start(new ProcessStartInfo(path) { UseShellExecute = true })?.Dispose();
        }
        catch (Exception error) when (error is Win32Exception or IOException or InvalidOperationException)
        {
            MessageBox.Show(this, Ui.Text("DrawGuideUnavailable"), Text, MessageBoxButtons.OK, MessageBoxIcon.Information);
        }
    }
}
