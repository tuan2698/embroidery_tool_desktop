using MauTheu.Application;
using MauTheu.Domain;
using System.Windows.Forms.Automation;

namespace MauTheu.WinForms;

internal sealed class SetupPanel : UserControl
{
    private readonly Label heading = Ui.Label();
    private readonly Label artworkLabel = Ui.Label();
    private readonly Label file = Ui.Label();
    private readonly Label dropHint = Ui.Label();
    private readonly Label artworkError = Ui.Label();
    private readonly Button browse = new() { AutoSize = true, Dock = DockStyle.Fill };
    private readonly Label targetLabel = Ui.Label();
    private readonly ComboBox target = Choice();
    private readonly Label widthLabel = Ui.Label();
    private readonly NumericUpDown width = new()
    {
        Minimum = 1, Maximum = 400, Value = 80, DecimalPlaces = 1, Increment = 0.5m, Dock = DockStyle.Fill
    };
    private readonly Label widthError = Ui.Label();
    private readonly Label fabricLabel = Ui.Label();
    private readonly ComboBox fabric = Choice();
    private readonly Label fabricNote = Ui.Label();
    private readonly CheckBox advancedToggle = new()
    {
        Appearance = Appearance.Button, AutoSize = true, Dock = DockStyle.Fill, TextAlign = ContentAlignment.MiddleLeft
    };
    private readonly Label autoNote = Ui.Label();
    private readonly TableLayoutPanel advanced = Ui.Table();
    private readonly Label stitchLabel = Ui.Label();
    private readonly ComboBox stitch = Choice();
    private readonly Label stitchNote = Ui.Label();
    private readonly CheckBox customAngle = new() { AutoSize = true, Dock = DockStyle.Fill };
    private readonly Label angleLabel = Ui.Label();
    private readonly NumericUpDown angle = new() { Minimum = 0, Maximum = 179, Value = 45, Dock = DockStyle.Fill };
    private readonly Label angleNote = Ui.Label();
    private readonly Button analyze = new() { Dock = DockStyle.Fill, AutoSize = true, Font = Style.Emphasis };
    private readonly Button draw = new() { Dock = DockStyle.Fill, AutoSize = true, Enabled = false };
    private readonly Button export = new() { Dock = DockStyle.Fill, AutoSize = true, Enabled = false };
    private readonly Label status = Ui.Label();
    private readonly ToolTip tips = new();
    private readonly Panel scroller = new() { Dock = DockStyle.Fill, AutoScroll = true, TabStop = false };
    private bool translating;
    private bool busy;
    private bool stopping;
    private string? pesStopKey;
    private string? artwork;
    private FabricPreset? restoredFabric;

    internal event Action<string>? ArtworkPicked;
    internal event Action<string>? ArtworkRejected;
    internal event Action? InputChanged;
    internal event EventHandler? AnalyzeRequested;
    internal event EventHandler? DrawRequested;
    internal event EventHandler? ExportRequested;
    internal Button DrawButton => draw;
    internal TargetSoftware Target => (TargetSoftware)target.SelectedIndex;
    internal bool TargetChosen { get; private set; }
    internal void ChooseTarget(TargetSoftware software) => target.SelectedIndex = (int)software;
    internal decimal DesignWidth => width.Value;
    internal FabricPreset? Fabric => restoredFabric ?? (fabric.SelectedIndex >= 0 ? FabricCatalog.TrialPresets[fabric.SelectedIndex] : null);
    internal StitchKind? StitchOverride => stitch.SelectedIndex switch
    {
        1 => StitchKind.Tatami, 2 => StitchKind.Satin, 3 => StitchKind.Run, _ => null
    };
    internal decimal? FixedAngle => StitchOverride != StitchKind.Run && customAngle.Checked ? angle.Value : null;

    public SetupPanel()
    {
        Dock = DockStyle.Fill;
        TabStop = false;
        BackColor = Style.Surface;
        TableLayoutPanel root = Ui.Table();
        root.Padding = new Padding(Style.Md);
        root.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        root.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        root.Controls.Add(scroller, 0, 0);

        TableLayoutPanel fields = Ui.Table();
        fields.Dock = DockStyle.Top;
        fields.AutoSize = true;
        fields.AutoSizeMode = AutoSizeMode.GrowAndShrink;
        fields.Padding = new Padding(0, 0, Style.Sm, Style.Sm);
        heading.Font = Style.Heading;
        status.LiveSetting = artworkError.LiveSetting = widthError.LiveSetting = AutomationLiveSetting.Polite;
        heading.Margin = new Padding(0, 0, 0, Style.Sm);
        Add(fields, heading);
        Add(fields, artworkLabel);
        Add(fields, file);
        Add(fields, browse);
        Add(fields, dropHint);
        Add(fields, artworkError);
        AddField(fields, targetLabel, target);
        AddField(fields, widthLabel, width);
        Add(fields, widthError);
        AddField(fields, fabricLabel, fabric);
        Add(fields, fabricNote);
        advancedToggle.Margin = new Padding(0, Style.Md, 0, Style.Xs);
        Add(fields, advancedToggle);
        Add(fields, autoNote);
        advanced.AutoSize = true;
        advanced.AutoSizeMode = AutoSizeMode.GrowAndShrink;
        AddField(advanced, stitchLabel, stitch);
        Add(advanced, stitchNote);
        Add(advanced, customAngle);
        AddField(advanced, angleLabel, angle);
        Add(advanced, angleNote);
        Add(fields, advanced);
        scroller.Controls.Add(fields);

        TableLayoutPanel actions = Ui.Table();
        actions.AutoSize = true;
        actions.Padding = new Padding(0, Style.Sm, 0, 0);
        Add(actions, analyze);
        Add(actions, draw);
        Add(actions, export);
        Add(actions, status);
        root.Controls.Add(actions, 0, 1);
        Controls.Add(root);

        foreach (Label label in new[] { file, dropHint, artworkError, widthError, fabricNote, autoNote, stitchNote, angleNote })
            Ui.LimitWidth(label, scroller, 32);
        Ui.LimitWidth(status, actions);
        foreach (Control dropSurface in new Control[] { this, scroller, fields, artworkLabel, file, browse, dropHint, heading })
        {
            dropSurface.AllowDrop = true;
            dropSurface.DragEnter += (_, e) => e.Effect = !busy && e.Data?.GetDataPresent(DataFormats.FileDrop) == true
                ? DragDropEffects.Copy : DragDropEffects.None;
            dropSurface.DragDrop += (_, e) =>
            {
                if (!busy && e.Data?.GetData(DataFormats.FileDrop) is string[] paths)
                {
                    if (paths is [var path] && IsArtwork(path))
                        ArtworkPicked?.Invoke(path);
                    else
                        ArtworkRejected?.Invoke("DropError");
                }
            };
        }
        browse.Click += (_, _) => Browse();
        analyze.Click += (_, _) => AnalyzeRequested?.Invoke(this, EventArgs.Empty);
        draw.Click += (_, _) => DrawRequested?.Invoke(this, EventArgs.Empty);
        export.Click += (_, _) => ExportRequested?.Invoke(this, EventArgs.Empty);
        target.SelectionChangeCommitted += (_, _) => TargetChosen = true;
        target.SelectedIndexChanged += (_, _) =>
        {
            if (translating) return;
            translating = true;
            UpdateStitchNames();
            translating = false;
            UpdateContext();
            InputChanged?.Invoke();
        };
        fabric.SelectedIndexChanged += (_, _) =>
        {
            if (!translating) restoredFabric = null;
            Changed();
        };
        width.ValueChanged += (_, _) => Changed();
        stitch.SelectedIndexChanged += (_, _) => Changed();
        customAngle.CheckedChanged += (_, _) => Changed();
        angle.ValueChanged += (_, _) => Changed();
        advancedToggle.CheckedChanged += (_, _) => UpdateContext();
        ApplyLanguage();
    }

    internal void ApplyLanguage()
    {
        translating = true;
        heading.Text = Ui.Text("Setup");
        draw.Text = Ui.Text("DrawAction");
        draw.AccessibleName = Ui.Caption("DrawAction");
        tips.SetToolTip(draw, Ui.Text("DrawTip"));
        AccessibleName = heading.Text;
        artworkLabel.Text = Ui.Text("Artwork");
        targetLabel.Text = Ui.Text("Target");
        widthLabel.Text = Ui.Text("Width");
        fabricLabel.Text = Ui.Text("Fabric");
        advancedToggle.Text = Ui.Text("Advanced");
        stitchLabel.Text = Ui.Text("StitchType");
        customAngle.Text = Ui.Text("FixedAngle");
        angleLabel.Text = Ui.Text("Angle");
        LocalizeField(target, targetLabel);
        LocalizeField(width, widthLabel);
        LocalizeField(fabric, fabricLabel);
        LocalizeField(stitch, stitchLabel);
        LocalizeField(angle, angleLabel);
        ReplaceChoices(target, Enum.GetValues<TargetSoftware>().Select(Ui.Target));
        ReplaceChoices(fabric, FabricCatalog.TrialPresets.Select(preset => Ui.Text("Fabric" + preset.Id)));
        UpdateStitchNames();
        dropHint.Text = Ui.Text("DropHint");
        SetArtwork(artwork);
        translating = false;
        UpdateContext();
    }

    internal void ApplyPalette()
    {
        BackColor = Style.Surface;
        foreach (Label label in new[] { dropHint, fabricNote, autoNote, stitchNote, angleNote })
            label.ForeColor = Style.Note;
        artworkError.ForeColor = widthError.ForeColor = Style.Error;
        Style.Primary(draw);
    }

    internal void SetArtwork(string? path)
    {
        artwork = path;
        file.Text = path is null ? Ui.Text("NoArtwork") : Path.GetFileName(path);
        file.AccessibleName = Ui.Format("FileAccessible", file.Text);
        tips.SetToolTip(file, path ?? Ui.Text("DropHint"));
        browse.Text = Ui.Text(path is null ? "Browse" : "Replace");
        browse.AccessibleName = Ui.Caption(path is null ? "Browse" : "Replace");
        UpdateContext();
    }

    internal void SetBusy(bool running, bool cancelling, string? pesStopKey = null)
    {
        busy = running;
        stopping = cancelling;
        this.pesStopKey = pesStopKey;
        UpdateContext();
    }

    internal void SetOutputAvailable(bool available)
    {
        draw.Enabled = export.Enabled = available && !busy;
        Style.Primary(draw);
    }

    internal void SetStatus(string text, bool isError)
    {
        status.Text = text;
        status.ForeColor = isError ? Style.Error : Style.Note;
    }

    internal void SetArtworkError(string? text) => SetError(artworkError, text);
    internal void SetWidthError(string? text) => SetError(widthError, text);

    private static void SetError(Label label, string? text)
    {
        label.Text = text ?? "";
        label.Visible = text is not null;
    }

    private static ComboBox Choice() => new() { DropDownStyle = ComboBoxStyle.DropDownList, Dock = DockStyle.Fill };

    private static void Add(TableLayoutPanel parent, Control child)
    {
        int index = parent.RowCount++;
        child.TabIndex = index;
        parent.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        parent.Controls.Add(child, 0, index);
    }

    private static void AddField(TableLayoutPanel parent, Label label, Control field)
    {
        label.UseMnemonic = true;
        label.Margin = new Padding(0, Style.Sm, 0, Style.Xs);
        Add(parent, label);
        Add(parent, field);
    }

    private static void LocalizeField(Control field, Label label) => field.AccessibleName = label.Text.Replace("&", "");

    private static void ReplaceChoices(ComboBox box, IEnumerable<string> values)
    {
        int selected = Math.Max(0, box.SelectedIndex);
        box.BeginUpdate();
        box.Items.Clear();
        box.Items.AddRange(values.Cast<object>().ToArray());
        box.SelectedIndex = selected;
        box.EndUpdate();
    }

    private void UpdateStitchNames() => ReplaceChoices(stitch,
        [Ui.Text("Automatic"), Ui.Stitch(StitchKind.Tatami, Target), Ui.Stitch(StitchKind.Satin, Target), Ui.Stitch(StitchKind.Run, Target)]);

    private void Changed()
    {
        if (translating) return;
        UpdateContext();
        InputChanged?.Invoke();
    }

    private void UpdateContext()
    {
        string exportAction = Target == TargetSoftware.PeDesign ? "ExportPeAction" : "ExportAction";
        export.Text = Ui.Text(exportAction);
        export.AccessibleName = Ui.Caption(exportAction);
        tips.SetToolTip(export, Ui.Text(Target == TargetSoftware.PeDesign ? "ExportPeHelp" : "ExportTip"));
        if (Fabric is { } preset)
            fabricNote.Text = Ui.FabricReference(preset);
        browse.Enabled = target.Enabled = width.Enabled = fabric.Enabled = stitch.Enabled = !busy;
        customAngle.Enabled = !busy && StitchOverride != StitchKind.Run;
        angle.Enabled = customAngle.Enabled && customAngle.Checked;
        advanced.Visible = advancedToggle.Checked;
        autoNote.Visible = !advancedToggle.Checked;
        autoNote.Text = StitchOverride == StitchKind.Run ? Ui.Text("RunAngleNote")
            : Ui.Format(FixedAngle is null ? "CollapsedAutoAngle" : "CollapsedFixedAngle",
                StitchOverride is null ? Ui.Text("Automatic") : Ui.Stitch(StitchOverride, Target), angle.Value);
        stitchNote.Text = Target == TargetSoftware.PeDesign ? Ui.Text("PeStitchNote") : "";
        stitchNote.Visible = Target == TargetSoftware.PeDesign;
        angleNote.Text = Ui.Text(StitchOverride == StitchKind.Run ? "RunAngleNote"
            : customAngle.Checked ? "FixedAngleNote" : "AutoAngleNote");
        analyze.Enabled = !stopping && (busy || artwork is not null);
        analyze.Text = Ui.Text(stopping ? "Stopping" : pesStopKey ?? (busy ? "Stop" : "Analyze"));
        analyze.AccessibleName = analyze.Text.Replace("&", "");
        tips.SetToolTip(analyze, Ui.Text(pesStopKey ?? (busy ? "StopTip" : "AnalyzeTip")));
    }

    internal void RestoreSettings(ObjectProjectSettings project)
    {
        translating = true;
        TargetChosen = true;
        target.SelectedIndex = (int)project.Target;
        UpdateStitchNames();
        width.Value = Math.Clamp(project.WidthMm, width.Minimum, width.Maximum);
        fabric.SelectedIndex = Array.FindIndex(FabricCatalog.TrialPresets.ToArray(), item => item.Id == project.Fabric?.Id);
        restoredFabric = project.Fabric;
        stitch.SelectedIndex = project.StitchOverride switch { StitchKind.Tatami => 1, StitchKind.Satin => 2, StitchKind.Run => 3, _ => 0 };
        customAngle.Checked = project.AngleOverride.HasValue;
        if (project.AngleOverride is { } fixedAngle) angle.Value = Math.Min(angle.Maximum, fixedAngle);
        translating = false;
        UpdateContext();
    }

    private static bool IsArtwork(string path) => FormatCapabilities.IsArtwork(path);

    private void Browse()
    {
        using OpenFileDialog dialog = new()
        {
            Title = Ui.Text("DialogTitle"), Filter = $"{Ui.Text("DialogFilter")}|{FormatCapabilities.ArtworkPattern}",
            CheckFileExists = true, Multiselect = false
        };
        if (dialog.ShowDialog(this) == DialogResult.OK)
        {
            if (IsArtwork(dialog.FileName))
                ArtworkPicked?.Invoke(dialog.FileName);
            else
                ArtworkRejected?.Invoke("ImageFormat");
        }
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing) tips.Dispose();
        base.Dispose(disposing);
    }
}
