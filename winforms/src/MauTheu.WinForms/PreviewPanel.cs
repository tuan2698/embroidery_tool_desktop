using MauTheu.Application;
using MauTheu.Domain;
using System.Windows.Forms.Automation;

namespace MauTheu.WinForms;

internal sealed class PreviewPanel : UserControl
{
    private readonly Label heading = Ui.Label();
    private readonly RadioButton original = new() { Appearance = Appearance.Button, AutoSize = true, Checked = true };
    private readonly RadioButton planMode = new() { Appearance = Appearance.Button, AutoSize = true };
    private readonly Button fit = new() { AutoSize = true };
    private readonly Button zoomIn = new() { AutoSize = true };
    private readonly Button zoomOut = new() { AutoSize = true };
    private readonly CheckBox directions = new() { AutoSize = true, Checked = true, Anchor = AnchorStyles.Left };
    private readonly Label zoomLabel = Ui.Label();
    private readonly Label size = Ui.Label();
    private readonly Label regions = Ui.Label();
    private readonly Label objects = Ui.Label();
    private readonly Label warning = Ui.Label();
    private readonly PlanCanvas canvas = new() { Margin = Padding.Empty };
    private readonly ToolTip tips = new();
    private EmbroideryPlan? plan;
    private bool sourceReady;
    private bool stale;
    private float zoom = 1;
    private string sourceMessage = "EmptyCanvas";

    internal event Action<int?>? RegionPicked;

    public PreviewPanel()
    {
        Dock = DockStyle.Fill;
        TabStop = false;
        TableLayoutPanel layout = Ui.Table();
        layout.Padding = new Padding(Style.Md);
        heading.Font = Style.Heading;
        heading.Margin = new Padding(0, 0, 0, Style.Sm);
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.Controls.Add(heading, 0, 0);

        FlowLayoutPanel toolbar = new() { Dock = DockStyle.Fill, AutoSize = true, Margin = Padding.Empty, TabIndex = 0 };
        FlowLayoutPanel modes = new() { AutoSize = true, WrapContents = false, Margin = new Padding(0, 0, Style.Sm, 0) };
        modes.Controls.AddRange([original, planMode]);
        toolbar.Controls.AddRange([modes, fit, zoomOut, zoomIn, zoomLabel, directions]);
        zoomLabel.Anchor = AnchorStyles.Left;
        zoomLabel.Margin = new Padding(Style.Xs, 0, Style.Sm, 0);
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.Controls.Add(toolbar, 0, 1);

        warning.Margin = new Padding(0, Style.Xs, 0, Style.Xs);
        warning.LiveSetting = AutomationLiveSetting.Polite;
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.Controls.Add(warning, 0, 2);
        canvas.TabIndex = 1;
        layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        layout.Controls.Add(canvas, 0, 3);
        FlowLayoutPanel metrics = new() { Dock = DockStyle.Fill, AutoSize = true, Margin = new Padding(0, Style.Sm, 0, 0) };
        foreach (Label metric in new[] { size, regions, objects })
        {
            metric.Margin = new Padding(0, 0, Style.Lg, 0);
            metrics.Controls.Add(metric);
        }
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.Controls.Add(metrics, 0, 4);
        Controls.Add(layout);

        Ui.LimitWidth(warning, this, 24);
        original.CheckedChanged += (_, _) => UpdateView();
        planMode.CheckedChanged += (_, _) => UpdateView();
        directions.CheckedChanged += (_, _) => UpdateView();
        fit.Click += (_, _) => canvas.Fit();
        zoomIn.Click += (_, _) => canvas.Zoom(true);
        zoomOut.Click += (_, _) => canvas.Zoom(false);
        canvas.RegionPicked += id => RegionPicked?.Invoke(id);
        canvas.ZoomChanged += value => { zoom = value; UpdateZoom(); };
        ApplyLanguage();
    }

    internal void ApplyLanguage()
    {
        heading.Text = Ui.Text("Preview");
        AccessibleName = heading.Text;
        Localize(original, "Original", "OriginalTip");
        Localize(planMode, "Plan", "PlanTip");
        Localize(fit, "Fit", "FitTip");
        Localize(zoomIn, "ZoomIn", "ZoomInTip");
        Localize(zoomOut, "ZoomOut", "ZoomOutTip");
        Localize(directions, "Directions", "DirectionsTip");
        canvas.AccessibleName = Ui.Text("CanvasAccessible");
        canvas.AccessibleDescription = Ui.Text("CanvasTip");
        tips.SetToolTip(canvas, Ui.Text("CanvasTip"));
        UpdateZoom();
        UpdateResults();
        UpdateView();
    }

    internal void ApplyPalette()
    {
        BackColor = canvas.BackColor = Style.Surface;
        warning.ForeColor = Style.Warning;
        foreach (Label metric in new[] { size, regions, objects, zoomLabel })
            metric.ForeColor = Style.Note;
        canvas.Invalidate();
    }

    internal void ResetArtwork()
    {
        original.Checked = true;
        canvas.SetSource(null);
        sourceReady = false;
        canvas.SelectRegion(null);
        SetPlan(null);
        canvas.Fit();
        UpdateView();
    }

    internal void SetSource(ArtworkPreview artwork)
    {
        canvas.SetSource(artwork);
        sourceReady = true;
        UpdateZoom();
        UpdateView();
    }

    internal void SetSourceMessage(string key)
    {
        sourceMessage = key;
        UpdateView();
    }

    internal void SetPlan(EmbroideryPlan? value)
    {
        plan = value;
        stale = false;
        canvas.SetPlan(plan);
        if (plan is not null) planMode.Checked = true;
        UpdateZoom();
        UpdateResults();
        UpdateView();
    }

    internal void MarkStale()
    {
        stale = plan is not null;
        UpdateResults();
    }

    internal void SelectRegion(int? region, bool showPlan = false)
    {
        if (showPlan && plan is not null) planMode.Checked = true;
        canvas.SelectRegion(region);
    }

    private void Localize(Control control, string key, string tip)
    {
        control.Text = Ui.Text(key);
        control.AccessibleName = key is "ZoomIn" or "ZoomOut" ? Ui.Text(tip) : Ui.Caption(key);
        tips.SetToolTip(control, Ui.Text(tip));
    }

    private void UpdateResults()
    {
        size.Text = plan is null ? Ui.Text("NoSize") : Ui.Format("DesignSize", plan.WidthMm, plan.HeightMm);
        regions.Text = plan is null ? Ui.Text("NoRegionsMetric") : Ui.Format("RegionCount", plan.Regions.Count);
        objects.Text = plan is null ? Ui.Text("NoObjects") : Ui.Format("ObjectCount", plan.Shapes.Count);
        warning.Text = (stale, plan?.Simplified == true) switch
        {
            (true, true) => Ui.Text("StaleSimplified"),
            (true, false) => Ui.Text("Stale"),
            (false, true) => Ui.Text("Simplified"),
            _ => ""
        };
        warning.Visible = warning.Text.Length > 0;
    }

    private void UpdateView()
    {
        planMode.Enabled = plan is not null;
        bool showPlan = planMode.Checked && plan is not null;
        directions.Enabled = showPlan;
        canvas.SetMode(!showPlan, directions.Checked, Ui.Text(sourceMessage));
    }

    private void UpdateZoom()
    {
        zoomLabel.Text = Ui.Format("ZoomPercent", zoom);
        bool available = plan is not null || sourceReady;
        fit.Enabled = available;
        zoomIn.Enabled = available && zoom < 20;
        zoomOut.Enabled = available && zoom > 0.25f;
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing) tips.Dispose();
        base.Dispose(disposing);
    }
}
