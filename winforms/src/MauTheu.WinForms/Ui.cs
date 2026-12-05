using System.Globalization;
using System.Resources;
using MauTheu.Application;
using MauTheu.Domain;

namespace MauTheu.WinForms;

internal static class Ui
{
    private static readonly ResourceManager Strings = new("MauTheu.WinForms.Strings", typeof(Ui).Assembly);

    public static CultureInfo Language => CultureInfo.DefaultThreadCurrentUICulture ?? CultureInfo.CurrentUICulture;

    public static string Text(string key) => Strings.GetString(key, Language)
        ?? throw new MissingManifestResourceException(key);

    public static string Format(string key, params object[] values) =>
        string.Format(CultureInfo.CurrentCulture, Text(key), values);

    public static string Caption(string key) => Text(key).Replace("&", "");

    public static string Target(TargetSoftware software) => Text(software == TargetSoftware.Wilcom ? "Wilcom" : "PeDesign");

    public static string FabricReference(FabricPreset preset) =>
        Format("FabricTrial", preset.TrialTatamiSpacingMm, Text("Note" + preset.Id));

    public static string Stitch(StitchKind? stitch, TargetSoftware software) => Text(stitch switch
    {
        StitchKind.Tatami when software == TargetSoftware.PeDesign => "Fill",
        StitchKind.Tatami => "Tatami",
        StitchKind.Satin when software == TargetSoftware.PeDesign => "PeSatin",
        StitchKind.Satin => "Satin",
        StitchKind.Run when software == TargetSoftware.PeDesign => "PeRun",
        StitchKind.Run => "Run",
        _ => "Skipped"
    });

    public static string Failure(PreviewFailure error) => error.Code switch
    {
        PreviewError.ImageMissing => Format("ImageMissing", error.FileName ?? Text("Artwork")),
        PreviewError.ImageUnreadable => Format("ImageUnreadable", error.FileName ?? Text("Artwork")),
        PreviewError.HeightLimit => Format("HeightLimit", error.Limit ?? 400),
        _ => Text(error.Code.ToString())
    };

    public static TableLayoutPanel Table(int columns = 1) => new()
    {
        Dock = DockStyle.Fill, ColumnCount = columns, Margin = Padding.Empty, TabStop = false
    };

    public static Label Label() => new()
    {
        AutoSize = true, Dock = DockStyle.Fill, Margin = Padding.Empty, UseMnemonic = false
    };

    public static void LimitWidth(Label label, Control container, int inset = 0)
    {
        void Update() => label.MaximumSize = new Size(Math.Max(1, container.ClientSize.Width - Style.Dip(container, inset)), 0);
        container.ClientSizeChanged += (_, _) => Update();
        Update();
    }
}

internal static class Style
{
    public const int Xs = 4, Sm = 8, Md = 12, Lg = 16, Xl = 24;
    public static readonly Font Body = new("Segoe UI", 10);
    public static readonly Font Heading = new("Segoe UI", 14, FontStyle.Bold);
    public static readonly Font Emphasis = new("Segoe UI", 10, FontStyle.Bold);
    public static Color Background => SystemInformation.HighContrast ? SystemColors.Control : Color.FromArgb(0xF4, 0xF6, 0xF7);
    public static Color Surface => SystemInformation.HighContrast ? SystemColors.Window : Color.White;
    public static Color Text => SystemInformation.HighContrast ? SystemColors.WindowText : Color.FromArgb(0x17, 0x25, 0x2C);
    public static Color Note => SystemInformation.HighContrast ? SystemColors.WindowText : Color.FromArgb(0x4B, 0x59, 0x61);
    public static Color Accent => SystemInformation.HighContrast ? SystemColors.Highlight : Color.FromArgb(0x14, 0x68, 0x5D);
    public static Color AccentText => SystemInformation.HighContrast ? SystemColors.HighlightText : Color.White;
    public static Color Warning => SystemInformation.HighContrast ? SystemColors.WindowText : Color.FromArgb(0x74, 0x4B, 0x0B);
    public static Color Error => SystemInformation.HighContrast ? SystemColors.WindowText : Color.FromArgb(0x9A, 0x27, 0x20);
    public static int Dip(Control control, int value) => (int)Math.Round(value * control.DeviceDpi / 96.0);

    public static void Primary(Button button)
    {
        button.UseVisualStyleBackColor = SystemInformation.HighContrast || !button.Enabled;
        button.FlatStyle = SystemInformation.HighContrast || !button.Enabled ? FlatStyle.Standard : FlatStyle.Flat;
        button.BackColor = button.UseVisualStyleBackColor ? SystemColors.Control : Accent;
        button.ForeColor = button.UseVisualStyleBackColor ? SystemColors.ControlText : AccentText;
    }
}
