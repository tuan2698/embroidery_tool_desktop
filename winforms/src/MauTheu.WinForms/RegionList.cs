using MauTheu.Domain;

namespace MauTheu.WinForms;

internal sealed class RegionList : UserControl
{
    private readonly Label heading = Ui.Label();
    private readonly Label empty = Ui.Label();
    private readonly Label details = Ui.Label();
    private readonly Button edit = new() { AutoSize = true, Anchor = AnchorStyles.Left, TabIndex = 1 };
    private readonly ListView list = new()
    {
        Dock = DockStyle.Fill, View = View.Details, FullRowSelect = true, MultiSelect = false,
        HideSelection = false, HeaderStyle = ColumnHeaderStyle.Nonclickable, ShowGroups = true,
        UseCompatibleStateImageBehavior = false, Margin = Padding.Empty, TabIndex = 0
    };
    private readonly Dictionary<int, ListViewItem> items = [];
    private ImageList? swatches;
    private EmbroideryPlan? plan;
    private TargetSoftware target;
    private int? selectedRegion;
    private bool updating;
    private bool canEdit;
    private FabricPreset? fabric;

    internal event Action<int?>? RegionPicked;
    internal event Action<int, StitchSettings>? SettingsChanged;

    public RegionList()
    {
        TabStop = false;
        Dock = DockStyle.Fill;
        TableLayoutPanel layout = Ui.Table();
        layout.Padding = new Padding(Style.Md);
        heading.Font = Style.Heading;
        heading.Margin = new Padding(0, 0, 0, Style.Sm);
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.Controls.Add(heading, 0, 0);
        Panel body = new() { Dock = DockStyle.Fill, Margin = Padding.Empty, TabStop = false };
        body.Controls.Add(list);
        body.Controls.Add(empty);
        empty.TextAlign = ContentAlignment.MiddleCenter;
        layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        layout.Controls.Add(body, 0, 1);
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        details.Margin = new Padding(0, Style.Xs, 0, 0);
        Ui.LimitWidth(details, this, 24);
        layout.Controls.Add(details, 0, 2);
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.Controls.Add(edit, 0, 3);
        Controls.Add(layout);

        for (int index = 0; index < 4; index++)
            list.Columns.Add(new ColumnHeader());
        list.ClientSizeChanged += (_, _) => SizeColumns();
        list.SelectedIndexChanged += (_, _) =>
        {
            if (updating) return;
            if (list.SelectedItems.Count > 0)
            {
                selectedRegion = (int)list.SelectedItems[0].Tag!;
                UpdateDetails();
                RegionPicked?.Invoke(selectedRegion);
            }
            else if (selectedRegion is not null)
            {
                // The native control may deselect the previous row before selecting its replacement.
                BeginInvoke(() =>
                {
                    if (updating || IsDisposed || list.SelectedItems.Count != 0 || selectedRegion is null) return;
                    selectedRegion = null;
                    UpdateDetails();
                    RegionPicked?.Invoke(null);
                });
            }
        };
        edit.Click += (_, _) => EditSelection();
        list.DoubleClick += (_, _) => EditSelection();
        ApplyLanguage();
    }

    internal void ApplyLanguage()
    {
        heading.Text = Ui.Text("Regions");
        AccessibleName = heading.Text;
        empty.Text = Ui.Text("EmptyRegions");
        list.AccessibleName = Ui.Text("RegionsAccessible");
        list.AccessibleDescription = Ui.Text("RegionsDescription");
        list.Columns[0].Text = Ui.Text("Thread");
        list.Columns[1].Text = Ui.Text("Region");
        list.Columns[2].Text = Ui.Text("AiSuggests");
        list.Columns[3].Text = Ui.Text("AppliedStitch");
        edit.Text = Ui.Text("RegionEdit");
        Populate();
    }

    internal void ApplyPalette()
    {
        BackColor = list.BackColor = Style.Surface;
        list.ForeColor = Style.Text;
        empty.ForeColor = details.ForeColor = Style.Note;
        Populate();
    }

    internal void ShowHeading(bool visible) => heading.Visible = visible;

    internal void SetPlan(EmbroideryPlan? value, TargetSoftware software, FabricPreset? preset = null, bool keepSelection = false)
    {
        if (!keepSelection) selectedRegion = null;
        plan = value;
        target = software;
        fabric = preset;
        Populate();
    }

    internal void AllowEdits(bool allowed)
    {
        canEdit = allowed;
        UpdateDetails();
    }

    internal void SelectRegion(int? region)
    {
        updating = true;
        try
        {
            selectedRegion = region;
            list.SelectedItems.Clear();
            if (region is { } id && items.TryGetValue(id, out ListViewItem? item))
            {
                item.Selected = true;
                item.Focused = true;
                item.EnsureVisible();
            }
        }
        finally { updating = false; }
        UpdateDetails();
    }

    private RegionAdvice? Selection => plan?.Regions.FirstOrDefault(region => region.Region == selectedRegion);

    private (bool Curved, decimal? Angle) Direction(RegionAdvice region)
    {
        EmbroideryShape[] shapes = plan!.Shapes.Where(shape => shape.Region == region.Region).ToArray();
        return (shapes.Any(shape => shape.NeedlePath.Count > 0),
            shapes.Length > 0 && shapes.All(shape => shape.AngleDegrees == shapes[0].AngleDegrees)
                ? (decimal)shapes[0].AngleDegrees : null);
    }

    private void UpdateDetails()
    {
        RegionAdvice? region = Selection;
        details.Visible = region is not null;
        edit.Visible = items.Count > 0;
        edit.Enabled = canEdit && region?.Applied is not null && region.ShapeCount > 0;
        if (region?.Applied is not { } stitch)
        {
            details.Text = "";
            return;
        }

        var (curved, plannedAngle) = Direction(region);
        StitchSettings settings = region.Settings;
        decimal spacing = settings.SpacingMm ?? StitchSettings.DefaultSpacing(stitch, fabric, curved);
        if (stitch == StitchKind.Run)
        {
            details.Text = Ui.Format("RegionRunSummary", spacing);
            return;
        }
        decimal pull = settings.PullCompensationMm ?? StitchSettings.DefaultPullCompensation(stitch, fabric);
        decimal? effectiveAngle = settings.AngleDegrees ?? (settings.Progression switch
        {
            FillProgression.LeftToRight => 90m, FillProgression.TopToBottom => 0m, _ => plannedAngle
        });
        string direction = curved && settings == StitchSettings.Default ? Ui.Text("RegionFollowsCurve")
            : effectiveAngle is { } angle ? Ui.Format("RegionDegrees", angle)
            : Ui.Text("RegionMultipleAngles");
        string underlay = Ui.Text(settings.Underlay switch
        {
            true => "RegionUnderlayOn", false => "RegionUnderlayOff", null => "RegionAutomatic"
        });
        details.Text = Ui.Format("RegionFillSummary", spacing, pull, underlay, direction);
        if (settings.Progression != FillProgression.Automatic)
            details.Text += Environment.NewLine + Ui.Text("Fill" + settings.Progression);
    }

    private void EditSelection()
    {
        if (!edit.Enabled || Selection is not { Applied: { } stitch } region) return;
        var (curved, angle) = Direction(region);
        using RegionSettingsDialog dialog = new(region, stitch, fabric, angle, curved, target);
        if (dialog.ShowDialog(FindForm()) == DialogResult.OK && dialog.Settings != region.Settings)
            SettingsChanged?.Invoke(region.Region, dialog.Settings);
    }

    private void Populate()
    {
        updating = true;
        list.BeginUpdate();
        try
        {
            list.Items.Clear();
            list.Groups.Clear();
            items.Clear();
            list.SmallImageList = null;
            swatches?.Dispose();
            int dimension = Style.Dip(this, 16);
            swatches = new ImageList { ImageSize = new Size(dimension, dimension), ColorDepth = ColorDepth.Depth32Bit };
            list.SmallImageList = swatches;
            if (plan is not null)
            {
                foreach (var colorGroup in plan.Regions.OrderBy(region => region.Region)
                             .GroupBy(region => region.ThreadColor, StringComparer.OrdinalIgnoreCase))
                {
                    string color = colorGroup.Key.ToUpperInvariant();
                    ListViewGroup group = new(color, Ui.Format("ThreadGroup", color));
                    list.Groups.Add(group);
                    int imageIndex = swatches.Images.Count;
                    AddSwatch(color, dimension);
                    foreach (RegionAdvice region in colorGroup)
                    {
                        ListViewItem item = new(
                            [color, Ui.Format("RegionId", region.Region), Ui.Stitch(region.Prediction, target),
                             Ui.Stitch(region.Applied, target)], imageIndex, group) { Tag = region.Region };
                        list.Items.Add(item);
                        items.Add(region.Region, item);
                    }
                }
            }
            list.Visible = items.Count > 0;
            empty.Visible = items.Count == 0;
            SizeColumns();
            if (selectedRegion is { } id && items.TryGetValue(id, out ListViewItem? selected))
            {
                selected.Selected = true;
                selected.Focused = true;
                selected.EnsureVisible();
            }
        }
        finally
        {
            list.EndUpdate();
            updating = false;
        }
        UpdateDetails();
    }

    private void SizeColumns()
    {
        if (list.Columns.Count != 4 || list.ClientSize.Width <= 0) return;
        int[] widths = new int[4];
        for (int column = 0; column < widths.Length; column++)
        {
            widths[column] = Math.Max(Style.Dip(this, 44), Measure(list.Columns[column].Text) + Style.Dip(this, 16));
            foreach (ListViewItem item in items.Values)
                widths[column] = Math.Max(widths[column], Measure(item.SubItems[column].Text)
                    + Style.Dip(this, column == 0 ? 28 : 12));
        }
        int spare = Math.Max(0, list.ClientSize.Width - SystemInformation.VerticalScrollBarWidth - widths.Sum());
        for (int column = 0; column < widths.Length; column++)
        {
            int width = widths[column] + spare / widths.Length;
            if (list.Columns[column].Width != width) list.Columns[column].Width = width;
        }
    }

    private int Measure(string text) => TextRenderer.MeasureText(text, list.Font).Width;

    private void AddSwatch(string color, int size)
    {
        // ImageList copies the pixels when the handle has been created.
        _ = swatches!.Handle;
        using Bitmap bitmap = new(size, size);
        using Graphics graphics = Graphics.FromImage(bitmap);
        using SolidBrush thread = new(ColorTranslator.FromHtml(color));
        using Pen border = new(Style.Text);
        graphics.FillRectangle(thread, 1, 1, size - 2, size - 2);
        graphics.DrawRectangle(border, 1, 1, size - 3, size - 3);
        swatches.Images.Add(bitmap);
    }

    protected override void OnDpiChangedAfterParent(EventArgs e)
    {
        base.OnDpiChangedAfterParent(e);
        Populate();
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing)
        {
            list.SmallImageList = null;
            swatches?.Dispose();
        }
        base.Dispose(disposing);
    }
}
