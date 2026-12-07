using MauTheu.Domain;

namespace MauTheu.WinForms;

internal sealed class RegionSettingsDialog : Form
{
    private readonly CheckBox customSpacing = new() { AutoSize = true };
    private readonly NumericUpDown spacing = Number(2, 0.05m);
    private readonly NumericUpDown pull = Number(2, 0.05m);
    private readonly ComboBox underlay = new() { Dock = DockStyle.Fill, DropDownStyle = ComboBoxStyle.DropDownList };
    private readonly CheckBox customAngle = new() { AutoSize = true };
    private readonly NumericUpDown angle = Number(1, 1m);
    private readonly ComboBox stitchChoice = new() { Dock = DockStyle.Fill, DropDownStyle = ComboBoxStyle.DropDownList };
    private readonly ComboBox progression = new() { Dock = DockStyle.Fill, DropDownStyle = ComboBoxStyle.DropDownList };
    private readonly StitchKind[] choices;
    private readonly StitchKind original;
    private readonly FabricPreset? fabric;
    private StitchKind Stitch => choices[stitchChoice.SelectedIndex];
    private bool Fill => Stitch != StitchKind.Run;
    private decimal DefaultPull => StitchSettings.DefaultPullCompensation(Stitch, fabric);

    internal StitchSettings Settings => new(customSpacing.Checked ? spacing.Value : null,
        Fill && pull.Value != DefaultPull ? pull.Value : null,
        Fill ? underlay.SelectedIndex switch { 1 => true, 2 => false, _ => null } : null,
        Fill && progression.SelectedIndex == 0 && customAngle.Checked ? angle.Value : null, Stitch == original ? null : Stitch,
        Fill ? (FillProgression)progression.SelectedIndex : FillProgression.Automatic);

    public RegionSettingsDialog(RegionAdvice region, StitchKind stitch, FabricPreset? fabric,
        decimal? plannedAngle, bool curved, TargetSoftware target)
    {
        this.fabric = fabric;
        Text = Ui.Format("RegionSettingsTitle", Ui.Format("RegionId", region.Region), region.ThreadColor);
        StartPosition = FormStartPosition.CenterParent;
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = MinimizeBox = ShowInTaskbar = false;
        AutoScaleMode = AutoScaleMode.Dpi;
        AutoScaleDimensions = new SizeF(96, 96);
        AutoSize = true;
        AutoSizeMode = AutoSizeMode.GrowAndShrink;
        Font = Style.Body;
        BackColor = Style.Surface;
        ForeColor = Style.Text;

        TableLayoutPanel layout = Ui.Table(2);
        layout.AutoSize = true;
        layout.AutoSizeMode = AutoSizeMode.GrowAndShrink;
        layout.Padding = new Padding(Style.Lg);
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 60));
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 40));
        layout.MinimumSize = new Size(442, 0);
        Controls.Add(layout);

        original = region.OriginalStitch ?? stitch;
        choices = original == StitchKind.Run && region.FillGeometry.Count == 0
            ? [StitchKind.Run] : [StitchKind.Tatami, StitchKind.Satin, StitchKind.Run];
        stitchChoice.Items.AddRange(choices.Select(kind => Ui.Stitch(kind, target)).ToArray());
        stitchChoice.SelectedIndex = Array.IndexOf(choices, stitch);
        stitchChoice.Enabled = choices.Length > 1;
        AddRow(Label("RegionStitchType"), stitchChoice);
        StitchSettings settings = region.Settings;
        customSpacing.Checked = settings.SpacingMm.HasValue;
        spacing.Enabled = customSpacing.Checked;
        customSpacing.CheckedChanged += (_, _) => spacing.Enabled = customSpacing.Checked;
        AddRow(customSpacing, spacing);

        pull.Maximum = 1;
        pull.Value = settings.PullCompensationMm ?? StitchSettings.DefaultPullCompensation(stitch, fabric);
        Label pullCaption = Label("RegionPull");
        Label underlayCaption = Label("RegionUnderlay");
        Label progressionCaption = Label("RegionProgression");
        AddRow(pullCaption, pull);
        underlay.Items.AddRange([Ui.Text("RegionAutomatic"), Ui.Text("RegionUnderlayOn"), Ui.Text("RegionUnderlayOff")]);
        underlay.SelectedIndex = settings.Underlay switch { true => 1, false => 2, null => 0 };
        AddRow(underlayCaption, underlay);
        progression.Items.AddRange(Enum.GetValues<FillProgression>().Select(value => Ui.Text("Fill" + value)).ToArray());
        progression.SelectedIndex = (int)settings.Progression;
        AddRow(progressionCaption, progression);
        customAngle.Text = Ui.Text("RegionCustomAngle");
        customAngle.Checked = settings.AngleDegrees.HasValue;
        angle.Maximum = 179.9m;
        angle.Value = settings.AngleDegrees ?? Math.Min(179.9m, plannedAngle ?? 45);
        angle.AccessibleName = Ui.Text("RegionDirection");
        customAngle.CheckedChanged += (_, _) => UpdateAngle();
        AddRow(customAngle, angle);
        UpdateType(settings.SpacingMm, settings.PullCompensationMm);
        stitchChoice.SelectedIndexChanged += (_, _) =>
        {
            customSpacing.Checked = false;
            UpdateType();
        };
        progression.SelectedIndexChanged += (_, _) => UpdateAngle();

        Button apply = new() { Text = Ui.Text("RegionApply"), AutoSize = true, DialogResult = DialogResult.OK };
        Button cancel = new() { Text = Ui.Text("DrawClose"), AutoSize = true, DialogResult = DialogResult.Cancel };
        Button reset = new() { Text = Ui.Text("RegionReset"), AutoSize = true };
        reset.Click += (_, _) =>
        {
            customSpacing.Checked = customAngle.Checked = false;
            stitchChoice.SelectedIndex = Array.IndexOf(choices, original);
            UpdateType();
            pull.Value = DefaultPull;
            underlay.SelectedIndex = 0;
            progression.SelectedIndex = 0;
            angle.Value = Math.Min(179.9m, plannedAngle ?? 45);
        };
        FlowLayoutPanel buttons = new()
        {
            AutoSize = true, Dock = DockStyle.Fill, FlowDirection = FlowDirection.RightToLeft,
            Margin = new Padding(0, Style.Sm, 0, 0), WrapContents = false
        };
        buttons.Controls.AddRange([apply, cancel, reset]);
        AddFullRow(Label(curved ? "RegionCurvedNote" : "RegionPesNote"));
        AddFullRow(buttons);
        AcceptButton = apply;
        CancelButton = cancel;
        Style.Primary(apply);

        void UpdateType(decimal? value = null, decimal? pullValue = null)
        {
            var (minimum, maximum) = StitchSettings.SpacingRange(Stitch);
            spacing.Minimum = minimum;
            spacing.Maximum = maximum;
            spacing.Value = value ?? StitchSettings.DefaultSpacing(Stitch, fabric, curved && Stitch == stitch);
            pull.Value = pullValue ?? StitchSettings.DefaultPullCompensation(Stitch, fabric);
            customSpacing.Text = Ui.Text(Fill ? "RegionSpacing" : "RegionRunLength");
            spacing.AccessibleName = customSpacing.Text;
            foreach (Control control in new Control[] { pullCaption, pull, underlayCaption, underlay,
                         progressionCaption, progression, customAngle, angle })
                control.Visible = Fill;
            UpdateAngle();
        }

        void UpdateAngle()
        {
            // A chosen progression fixes the row axis so the needle can advance along it.
            bool manualAngle = progression.SelectedIndex == 0;
            customAngle.Enabled = manualAngle;
            angle.Enabled = manualAngle && customAngle.Checked;
        }

        void AddRow(Control caption, Control input)
        {
            int row = layout.RowCount++;
            layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            caption.Anchor = AnchorStyles.Left;
            input.AccessibleName ??= caption.Text;
            layout.Controls.Add(caption, 0, row);
            layout.Controls.Add(input, 1, row);
        }

        void AddFullRow(Control control)
        {
            int row = layout.RowCount++;
            layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            layout.Controls.Add(control, 0, row);
            layout.SetColumnSpan(control, 2);
        }
    }

    private static Label Label(string key)
    {
        Label label = Ui.Label();
        label.Text = Ui.Text(key);
        label.MaximumSize = new Size(405, 0);
        return label;
    }

    private static NumericUpDown Number(int decimals, decimal increment) =>
        new() { DecimalPlaces = decimals, Increment = increment, Dock = DockStyle.Fill, TextAlign = HorizontalAlignment.Right };
}
