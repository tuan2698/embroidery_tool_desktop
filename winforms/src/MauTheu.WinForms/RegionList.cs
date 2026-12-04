using MauTheu.Domain;

namespace MauTheu.WinForms;

internal sealed class RegionList : UserControl
{
    private readonly Label heading = Ui.Label();
    private readonly Label empty = Ui.Label();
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

    internal event Action<int?>? RegionPicked;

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
                RegionPicked?.Invoke(selectedRegion);
            }
            else if (selectedRegion is not null)
            {
                // The native control may deselect the previous row before selecting its replacement.
                BeginInvoke(() =>
                {
                    if (updating || IsDisposed || list.SelectedItems.Count != 0 || selectedRegion is null) return;
                    selectedRegion = null;
                    RegionPicked?.Invoke(null);
                });
            }
        };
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
        Populate();
    }

    internal void ApplyPalette()
    {
        BackColor = list.BackColor = Style.Surface;
        list.ForeColor = Style.Text;
        empty.ForeColor = Style.Note;
        Populate();
    }

    internal void ShowHeading(bool visible) => heading.Visible = visible;

    internal void SetPlan(EmbroideryPlan? value, TargetSoftware software)
    {
        if (plan != value) selectedRegion = null;
        plan = value;
        target = software;
        Populate();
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
