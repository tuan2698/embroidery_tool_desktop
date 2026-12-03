using System.ComponentModel;
using System.Globalization;
using System.Text.Json;
using MauTheu.Application;
using MauTheu.Domain;

namespace MauTheu.WinForms;

internal sealed class MainForm : Form
{
    private sealed record Choice<T>(string Label, T Value);

    private readonly PreviewService previewService;
    private readonly TextBox imagePath = new() { ReadOnly = true, Dock = DockStyle.Fill, AccessibleName = "Ảnh PNG hoặc SVG" };
    private readonly Button browse = new() { Text = "Chọn ảnh…", AutoSize = true };
    private readonly ComboBox app = Choices<Choice<TargetSoftware>>([new("Wilcom e2", TargetSoftware.Wilcom), new("PE-DESIGN 11", TargetSoftware.PeDesign)]);
    private readonly ComboBox fabric = Choices(FabricCatalog.TrialPresets.Select(preset => new Choice<FabricPreset>(preset.Name, preset)));
    private readonly ComboBox stitch = Choices<Choice<StitchKind?>>([
        new("Tự động theo từng vùng", null), new("Tatami / Fill", StitchKind.Tatami),
        new("Satin", StitchKind.Satin), new("Mũi chạy", StitchKind.Run)]);
    private readonly NumericUpDown width = new() { Minimum = 1, Maximum = 400, Value = 80, DecimalPlaces = 1, Dock = DockStyle.Fill };
    private readonly CheckBox customAngle = new() { Text = "Đặt hướng phủ cố định", AutoSize = true };
    private readonly NumericUpDown angle = new() { Minimum = 0, Maximum = 179, Value = 45, Dock = DockStyle.Fill };
    private readonly Label fabricNote = new() { Dock = DockStyle.Fill, AutoSize = true, ForeColor = Color.FromArgb(75, 89, 97) };
    private readonly Label status = new() { Dock = DockStyle.Fill, AutoSize = true, Text = "Chưa có ảnh để phân tích." };
    private readonly Button analyze = new() { Text = "Phân tích ảnh", AutoSize = true, Enabled = false };
    private readonly PlanCanvas preview = new();
    private readonly DataGridView regions = new()
    {
        Dock = DockStyle.Fill, ReadOnly = true, AllowUserToAddRows = false, AllowUserToDeleteRows = false,
        RowHeadersVisible = false, BackgroundColor = Color.White, BorderStyle = BorderStyle.None,
        AutoSizeColumnsMode = DataGridViewAutoSizeColumnsMode.Fill, SelectionMode = DataGridViewSelectionMode.FullRowSelect,
        AccessibleName = "Loại mũi cho từng vùng"
    };
    private CancellationTokenSource? currentAnalysis;

    public MainForm(PreviewService previewService)
    {
        this.previewService = previewService;
        Text = "Mẫu thêu";
        StartPosition = FormStartPosition.CenterScreen;
        AutoScaleMode = AutoScaleMode.Dpi;
        Font = new Font("Segoe UI", 10f);
        ClientSize = new Size(1050, 690);
        MinimumSize = new Size(830, 580);
        BackColor = Color.FromArgb(245, 247, 246);

        TableLayoutPanel layout = new() { Dock = DockStyle.Fill, Padding = new Padding(18), ColumnCount = 2, RowCount = 2 };
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 324));
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.Controls.Add(BuildSidebar(), 0, 0);
        layout.Controls.Add(BuildPreview(), 1, 0);
        status.Padding = new Padding(0, 9, 0, 0);
        layout.Controls.Add(status, 0, 1);
        layout.SetColumnSpan(status, 2);
        Controls.Add(layout);

        app.SelectedIndexChanged += (_, _) => ClearPreview();
        width.ValueChanged += (_, _) => ClearPreview();
        stitch.SelectedIndexChanged += (_, _) => { UpdateControls(); ClearPreview(); };
        customAngle.CheckedChanged += (_, _) => { UpdateControls(); ClearPreview(); };
        angle.ValueChanged += (_, _) => ClearPreview();
        fabric.SelectedIndexChanged += (_, _) => UpdateFabric();
        analyze.Click += Analyze;
        FormClosing += (_, _) => currentAnalysis?.Cancel();
        AcceptButton = analyze;
        UpdateControls();
        UpdateFabric();
    }

    private Control BuildSidebar()
    {
        Panel scroll = new() { Dock = DockStyle.Fill, AutoScroll = true, Margin = new Padding(0, 0, 16, 0) };
        TableLayoutPanel panel = new() { Dock = DockStyle.Top, Padding = new Padding(0, 0, 8, 0),
                                                     ColumnCount = 1, AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink };
        panel.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        void Add(Control item)
        {
            panel.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            panel.Controls.Add(item, 0, panel.RowCount++);
        }
        void Field(string name, Control control)
        {
            Add(new Label { Text = name, AutoSize = true, Margin = new Padding(0, 12, 0, 2) });
            Add(control);
        }

        Add(new Label { Text = "Chuẩn bị mẫu thêu", AutoSize = true, Font = new Font(Font.FontFamily, 16f, FontStyle.Bold) });
        TableLayoutPanel artwork = new() { Dock = DockStyle.Fill, AutoSize = true, ColumnCount = 2 };
        artwork.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        artwork.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        browse.Click += (_, _) => ChooseFile();
        artwork.Controls.Add(imagePath, 0, 0);
        artwork.Controls.Add(browse, 1, 0);
        Field("Ảnh gốc", artwork);
        Field("Phần mềm thêu", app);
        Field("Chiều rộng thêu (mm)", width);
        Field("Loại vải", fabric);
        panel.SizeChanged += (_, _) => fabricNote.MaximumSize = new Size(Math.Max(160, panel.ClientSize.Width - 10), 0);
        Add(fabricNote);
        Field("Loại mũi", stitch);
        Add(customAngle);
        Field("Hướng phủ (°)", angle);
        analyze.Margin = new Padding(0, 16, 0, 8);
        Add(analyze);
        scroll.Controls.Add(panel);
        return scroll;
    }

    private Control BuildPreview()
    {
        TableLayoutPanel panel = new() { Dock = DockStyle.Fill, ColumnCount = 1, RowCount = 3, BackColor = Color.White };
        panel.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        panel.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        panel.RowStyles.Add(new RowStyle(SizeType.Absolute, 145));
        panel.Controls.Add(new Label
        {
            Text = "Biên vùng và hướng mũi dự kiến", Dock = DockStyle.Fill, AutoSize = true,
            Margin = new Padding(12), Font = new Font(Font, FontStyle.Bold)
        }, 0, 0);
        panel.Controls.Add(preview, 0, 1);
        regions.Columns.Add("region", "Vùng");
        regions.Columns.Add("model", "AI gợi ý");
        regions.Columns.Add("current", "Mũi xem trước");
        regions.Columns.Add("color", "Màu");
        panel.Controls.Add(regions, 0, 2);
        return panel;
    }

    private static ComboBox Choices<T>(IEnumerable<T> options)
    {
        ComboBox field = new() { Dock = DockStyle.Fill, DropDownStyle = ComboBoxStyle.DropDownList, DisplayMember = "Label" };
        field.Items.AddRange(options.Cast<object>().ToArray());
        field.SelectedIndex = 0;
        return field;
    }

    private void ChooseFile()
    {
        using OpenFileDialog dialog = new()
        {
            Title = "Chọn artwork gốc",
            Filter = "Artwork PNG hoặc SVG (*.png;*.svg)|*.png;*.svg",
            CheckFileExists = true
        };
        if (dialog.ShowDialog(this) == DialogResult.OK)
        {
            imagePath.Text = dialog.FileName;
            ClearPreview();
            UpdateControls();
        }
    }

    private void ClearPreview()
    {
        preview.SetPlan(null);
        regions.Rows.Clear();
        if (currentAnalysis is null)
            status.Text = imagePath.Text.Length > 0 ? "Sẵn sàng phân tích bằng model local." : "Chưa có ảnh để phân tích.";
    }

    private void UpdateControls()
    {
        bool busy = currentAnalysis is not null;
        app.Enabled = fabric.Enabled = stitch.Enabled = width.Enabled = browse.Enabled = !busy;
        customAngle.Enabled = !busy && ((Choice<StitchKind?>)stitch.SelectedItem!).Value != StitchKind.Run;
        angle.Enabled = customAngle.Enabled && customAngle.Checked;
        analyze.Text = busy ? "Dừng phân tích" : "Phân tích ảnh";
        analyze.Enabled = busy || imagePath.Text.Length > 0;
    }

    private void UpdateFabric()
    {
        FabricPreset value = ((Choice<FabricPreset>)fabric.SelectedItem!).Value;
        string spacing = value.TrialTatamiSpacingMm.ToString("0.00", CultureInfo.GetCultureInfo("vi-VN"));
        fabricNote.Text = $"Tatami thử {spacing} mm · Satin ưu tiên tự động. {value.TrialNote}";
    }

    private async void Analyze(object? sender, EventArgs e)
    {
        if (currentAnalysis is { } running)
        {
            running.Cancel();
            return;
        }

        string selectedImage = imagePath.Text;
        StitchKind? selectedStitch = ((Choice<StitchKind?>)stitch.SelectedItem!).Value;
        TargetSoftware selectedApp = ((Choice<TargetSoftware>)app.SelectedItem!).Value;
        decimal? fixedAngle = customAngle.Enabled && customAngle.Checked ? angle.Value : null;
        ClearPreview();
        using CancellationTokenSource operation = new(TimeSpan.FromMinutes(1));
        currentAnalysis = operation;
        UpdateControls();
        status.Text = "Đang phân tích trên máy…";
        try
        {
            EmbroideryPlan plan = await previewService.AnalyzeAsync(selectedImage, selectedApp, width.Value,
                                                              selectedStitch, fixedAngle, operation.Token);
            if (IsDisposed || imagePath.Text != selectedImage)
                return;
            preview.SetPlan(plan);
            foreach (RegionAdvice region in plan.Regions.OrderBy(region => region.Region))
                regions.Rows.Add(region.Region, StitchName(region.Prediction), StitchName(region.Applied), region.ThreadColor);
            status.Text = $"{plan.WidthMm:0.#} × {plan.HeightMm:0.#} mm · {plan.ColorCount} màu · {plan.Regions.Count} vùng nguồn · "
                        + $"{plan.Shapes.Count} đối tượng dự kiến. "
                        + (plan.Simplified ? "Đã giản lược màu hoặc chi tiết nhỏ trong ảnh." : "Thông số theo vải dùng để thêu thử.");
        }
        catch (OperationCanceledException)
        {
            if (!IsDisposed)
                status.Text = "Đã dừng hoặc quá thời gian phân tích.";
        }
        catch (Exception error) when (error is IOException or InvalidDataException or Win32Exception
                                         or InvalidOperationException or ArgumentException or JsonException)
        {
            if (!IsDisposed)
                status.Text = error.Message;
        }
        finally
        {
            currentAnalysis = null;
            if (!IsDisposed)
                UpdateControls();
        }
    }

    private static string StitchName(StitchKind? name) => name switch
    {
        StitchKind.Tatami => "Tatami / Fill",
        StitchKind.Satin => "Satin",
        StitchKind.Run => "Mũi chạy",
        _ => "Bỏ qua"
    };
}
