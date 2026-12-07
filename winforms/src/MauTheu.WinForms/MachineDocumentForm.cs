using MauTheu.Application;
using MauTheu.Domain;

namespace MauTheu.WinForms;

internal sealed class MachineDocumentForm : Form
{
    private readonly EmbroideryDocumentService documents;
    private EmbroideryDocument document;
    private readonly ListBox blocks = new() { Dock = DockStyle.Fill, IntegralHeight = false };
    private readonly ListBox jumps = new() { Dock = DockStyle.Fill, IntegralHeight = false };
    private readonly Label summary = new() { Dock = DockStyle.Top, AutoSize = true };
    private readonly TextBox details = new() { Dock = DockStyle.Bottom, Multiline = true, Height = 64, ReadOnly = true, ScrollBars = ScrollBars.Vertical };
    private readonly Button assign = ActionButton("AssignThread");
    private readonly Button up = ActionButton("MoveBlockUp");
    private readonly Button down = ActionButton("MoveBlockDown");
    private readonly Button remove = ActionButton("RemoveJump");
    private readonly Button estimate = ActionButton("RedigitizeBlock");
    private readonly Button save = ActionButton("SaveProjectDocument");
    private readonly Button export = ActionButton("ExportMachineDocument");
    private readonly Button sheet = ActionButton("ProductionSheetDocument");
    private readonly Button stop = ActionButton("Stop");
    private CancellationTokenSource? operation;

    public MachineDocumentForm(EmbroideryDocument document, EmbroideryDocumentService documents)
    {
        this.document = document;
        this.documents = documents;
        Text = $"{document.Name} · {Ui.Text(document.Mode == DocumentMode.IndustrialStitch ? "IndustrialMode" : "ColoredMode")}";
        StartPosition = FormStartPosition.CenterParent;
        Size = new Size(860, 520);
        MinimumSize = new Size(660, 380);
        AutoScaleMode = AutoScaleMode.Dpi;
        var buttons = new FlowLayoutPanel { Dock = DockStyle.Bottom, AutoSize = true };
        buttons.Controls.AddRange([assign, up, down, remove, estimate, save, export, sheet, stop]);
        var grid = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 2, RowCount = 2 };
        grid.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 68));
        grid.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 32));
        grid.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        grid.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        grid.Controls.Add(new Label { Text = Ui.Text("OrderedBlocks"), AutoSize = true }, 0, 0);
        grid.Controls.Add(new Label { Text = Ui.Text("JumpList"), AutoSize = true }, 1, 0);
        grid.Controls.Add(blocks, 0, 1);
        grid.Controls.Add(jumps, 1, 1);
        Controls.Add(grid);
        Controls.Add(details);
        Controls.Add(buttons);
        Controls.Add(summary);

        blocks.SelectedIndexChanged += (_, _) => RefreshJumps();
        jumps.SelectedIndexChanged += (_, _) => SetEnabledState();
        assign.Click += (_, _) => AssignColor();
        up.Click += (_, _) => Edit(() => DocumentEdits.MoveBlock(this.document, blocks.SelectedIndex, blocks.SelectedIndex - 1), blocks.SelectedIndex - 1);
        down.Click += (_, _) => Edit(() => DocumentEdits.MoveBlock(this.document, blocks.SelectedIndex, blocks.SelectedIndex + 1), blocks.SelectedIndex + 1);
        remove.Click += (_, _) =>
        {
            if (jumps.SelectedItem is JumpItem jump)
                Edit(() => DocumentEdits.RemoveJump(this.document, blocks.SelectedIndex, jump.Index), blocks.SelectedIndex);
        };
        estimate.Click += async (_, _) => await ExecuteAsync(async token =>
        {
            RedigitizeEstimate result = await documents.RedigitizeAsync(this.document, blocks.SelectedIndex, token);
            details.Lines = result.Regions.Select(region => Ui.Format("RegionEstimate", region.Stitch,
                region.Paths.Count, region.Rings.Count)).Concat(result.Warnings).ToArray();
        });
        save.Click += async (_, _) => await SaveProjectAsync();
        export.Click += async (_, _) => await ExportAsync();
        sheet.Click += async (_, _) => await ExportSheetAsync();
        stop.Click += (_, _) => operation?.Cancel();
        RefreshDocument(0);
        details.Lines = document.Warnings.ToArray();
    }

    private sealed record JumpItem(int Index, StitchPoint Point)
    {
        public override string ToString() => $"{Index + 1}: {Point.XMm:0.###}, {Point.YMm:0.###} mm";
    }

    private void RefreshDocument(int selected)
    {
        StitchStatistics statistics = document.Statistics;
        var bounds = statistics.BoundsMm;
        summary.Text = Ui.Format("MachineStatistics", statistics.StitchCount, statistics.JumpCount,
            statistics.TrimCount, statistics.StopCount, bounds?.WidthMm ?? 0, bounds?.HeightMm ?? 0,
            document.Hoop is { } hoop ? $"{hoop.WidthMm:0.##} × {hoop.HeightMm:0.##} mm" : Ui.Text("UnknownHoop"));
        blocks.BeginUpdate();
        try
        {
            blocks.Items.Clear();
            for (int index = 0; index < document.Blocks.Count; index++)
            {
                StitchBlock block = document.Blocks[index];
                EmbroideryThread thread = document.Threads[block.ThreadIndex];
                string color = thread.Rgb ?? Ui.Text("UnknownThread");
                string? code = string.Join(' ', new[] { thread.Brand, thread.Code }.Where(value => !string.IsNullOrWhiteSpace(value)));
                int? needle = block.Stitches.FirstOrDefault(point => point.Command == StitchCommand.NeedleSet).Needle;
                blocks.Items.Add($"{index + 1}. {color} {code}  {block.Stitches.Count(point => point.Command == StitchCommand.Stitch):N0}"
                    + (needle is { } value ? $"  {Ui.Format("NeedleNumber", value)}" : ""));
            }
            blocks.SelectedIndex = selected;
        }
        finally { blocks.EndUpdate(); }
        RefreshJumps();
    }

    private void RefreshJumps()
    {
        jumps.BeginUpdate();
        try
        {
            jumps.Items.Clear();
            if (blocks.SelectedIndex is >= 0 and var index && index < document.Blocks.Count)
            {
                IReadOnlyList<StitchPoint> points = document.Blocks[index].Stitches;
                for (int command = 0; command < points.Count; command++)
                    if (points[command].Command == StitchCommand.Jump) jumps.Items.Add(new JumpItem(command, points[command]));
            }
        }
        finally { jumps.EndUpdate(); }
        SetEnabledState();
    }

    private void SetEnabledState()
    {
        bool idle = operation is null;
        int index = blocks.SelectedIndex;
        bool editable = idle && document.Capabilities.CanEditStitchBlocks && index >= 0;
        blocks.Enabled = jumps.Enabled = idle;
        assign.Enabled = estimate.Enabled = editable;
        up.Enabled = editable && index > 0;
        down.Enabled = editable && index < document.Blocks.Count - 1;
        remove.Enabled = editable && jumps.SelectedIndex >= 0;
        export.Enabled = sheet.Enabled = save.Enabled = idle;
        stop.Enabled = !idle;
    }

    private void AssignColor()
    {
        int index = blocks.SelectedIndex;
        EmbroideryThread thread = document.Threads[document.Blocks[index].ThreadIndex];
        using var picker = new ColorDialog { FullOpen = true, Color = ColorTranslator.FromHtml(thread.Rgb ?? "#000000") };
        if (picker.ShowDialog(this) != DialogResult.OK) return;
        Color color = picker.Color;
        Edit(() => DocumentEdits.AssignColor(document, index, $"#{color.R:X2}{color.G:X2}{color.B:X2}"), index);
    }

    private void Edit(Func<EmbroideryDocument> edit, int selected)
    {
        try
        {
            document = edit();
            RefreshDocument(selected);
            details.Lines = document.Warnings.ToArray();
        }
        catch (Exception error) when (error is ArgumentException or InvalidOperationException or InvalidDataException)
        {
            details.Text = error.Message;
        }
    }

    private async Task SaveProjectAsync()
    {
        using SaveFileDialog dialog = ProjectDialog(document.Name);
        if (dialog.ShowDialog(this) != DialogResult.OK) return;
        bool overwrite = File.Exists(dialog.FileName);
        await ExecuteAsync(async token =>
        {
            await documents.SaveProjectAsync(document, dialog.FileName, overwrite, token);
            details.Text = dialog.FileName;
        });
    }

    internal static SaveFileDialog ProjectDialog(string? name) => new()
    {
        Filter = "Mẫu Thêu (*.mtheu)|*.mtheu", FileName = name ?? "", DefaultExt = "mtheu",
        AddExtension = true, OverwritePrompt = true
    };

    private async Task ExportAsync()
    {
        using var dialog = new SaveFileDialog
        {
            Filter = string.Join('|', MachineFormats(writable: true).Select(format => $"{format.ToString().ToUpperInvariant()} (*.{Extension(format)})|*.{Extension(format)}")),
            DefaultExt = "pes", FileName = document.Name ?? "", AddExtension = true, OverwritePrompt = false
        };
        if (dialog.ShowDialog(this) != DialogResult.OK || !FreshOutput(dialog.FileName)) return;
        await ExecuteAsync(async token =>
        {
            FormatCapabilities target = FormatCapabilities.For(FormatCapabilities.FromPath(dialog.FileName));
            CompanionColors sidecar = CompanionColors.None;
            if (target.SupportsCompanionColors)
            {
                using var picker = new Form { Text = Ui.Text("CompanionFormat"), StartPosition = FormStartPosition.CenterParent,
                    FormBorderStyle = FormBorderStyle.FixedDialog, ClientSize = new Size(285, 85), MinimizeBox = false, MaximizeBox = false };
                var choices = new ComboBox { Dock = DockStyle.Top, DropDownStyle = ComboBoxStyle.DropDownList };
                choices.Items.AddRange([".EDR", ".INF", Ui.Text("NoCompanion")]);
                choices.SelectedIndex = 0;
                var confirm = new Button { Text = Ui.Text("ExportMachineDocument"), Dock = DockStyle.Bottom, DialogResult = DialogResult.OK };
                picker.Controls.AddRange([choices, confirm]);
                picker.AcceptButton = confirm;
                if (picker.ShowDialog(this) != DialogResult.OK) return;
                sidecar = choices.SelectedIndex switch { 0 => CompanionColors.Edr, 1 => CompanionColors.Inf, _ => CompanionColors.None };
            }
            MachineExportOptions options = new(Sidecar: sidecar);
            CodecOutput result;
            try { result = await documents.ExportAsync(document, dialog.FileName, options, token); }
            catch (EmbroideryCodecException error) when (error.Code == "lossy_conversion")
            {
                string message = string.Join(Environment.NewLine, error.Warnings.Prepend(error.Message).Distinct());
                if (MessageBox.Show(this, Ui.Format("ConfirmLossy", message), Text,
                    MessageBoxButtons.YesNo, MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) != DialogResult.Yes) return;
                result = await documents.ExportAsync(document, dialog.FileName, options with { AllowLossy = true }, token);
            }
            ShowOutput(result);
        });
    }

    private async Task ExportSheetAsync()
    {
        using var dialog = new SaveFileDialog { Filter = "PDF (*.pdf)|*.pdf", DefaultExt = "pdf",
            FileName = document.Name ?? "", AddExtension = true, OverwritePrompt = false };
        if (dialog.ShowDialog(this) != DialogResult.OK || !FreshOutput(dialog.FileName)) return;
        await ExecuteAsync(async token => ShowOutput(await documents.ProductionSheetAsync(document, dialog.FileName, token)));
    }

    private void ShowOutput(CodecOutput result) => details.Lines = result.Paths.Concat(result.Warnings).ToArray();

    private bool FreshOutput(string path)
    {
        if (!File.Exists(path)) return true;
        details.Text = Ui.Text("PickNewOutput");
        return false;
    }

    private async Task ExecuteAsync(Func<CancellationToken, Task> action)
    {
        using var source = new CancellationTokenSource(TimeSpan.FromMinutes(2));
        operation = source;
        SetEnabledState();
        try { await action(source.Token); }
        catch (OperationCanceledException) when (source.IsCancellationRequested) { details.Text = Ui.Text("Cancelled"); }
        catch (Exception error) when (error is IOException or InvalidDataException or UnauthorizedAccessException
                                      or ArgumentException or NotSupportedException)
        {
            details.Lines = error is EmbroideryCodecException codec
                ? codec.Warnings.Prepend(codec.Message).Distinct().ToArray() : [error.Message];
        }
        finally
        {
            operation = null;
            SetEnabledState();
        }
    }

    protected override void OnFormClosing(FormClosingEventArgs e)
    {
        base.OnFormClosing(e);
        if (operation is { } running)
        {
            e.Cancel = true;
            running.Cancel();
        }
    }

    private static Button ActionButton(string key) => new() { Text = Ui.Text(key), AutoSize = true };
    private static string Extension(SourceFormat format) => format.ToString().ToLowerInvariant();
    private static IEnumerable<SourceFormat> MachineFormats(bool writable) => Enum.GetValues<SourceFormat>().Where(format =>
    {
        FormatCapabilities options = FormatCapabilities.For(format);
        return options.CanEditStitchBlocks && (!writable || options.CanWrite);
    });
    internal static string FormatPattern(bool writable) => string.Join(';', MachineFormats(writable).Select(format => "*." + Extension(format)));
}
