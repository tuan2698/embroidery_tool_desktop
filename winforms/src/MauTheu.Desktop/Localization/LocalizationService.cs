using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using MauTheu.Application;
using MauTheu.Domain;
using MauTheu.Infrastructure;

namespace MauTheu.Desktop.Localization;

public sealed partial class LocalizationService : ObservableObject
{
    private readonly LanguagePreference? preference;
    private CultureInfo currentCulture;

    public LocalizationService(LanguagePreference? preference = null, string? initialLanguage = null)
    {
        this.preference = preference;
        currentCulture = initialLanguage is not null
            ? LanguagePreference.Resolve(initialLanguage)
            : preference?.Load() ?? LanguagePreference.Resolve("vi");
        ApplyProcessCulture(currentCulture);
    }

    private static void ApplyProcessCulture(CultureInfo culture)
    {
        CultureInfo.CurrentCulture = culture;
        CultureInfo.CurrentUICulture = culture;
        CultureInfo.DefaultThreadCurrentCulture = culture;
        CultureInfo.DefaultThreadCurrentUICulture = culture;
    }

    public event EventHandler? CultureChanged;

    public CultureInfo CurrentCulture => currentCulture;
    public bool IsVietnamese => currentCulture.TwoLetterISOLanguageName == "vi";
    public bool IsEnglish => !IsVietnamese;
    public string LanguageCode => IsVietnamese ? "VI" : "EN";

    public string this[string key] => GetString(key);

    public string GetString(string key) =>
        DesktopStringCatalog.Get(key, IsVietnamese);

    public string Format(string key, params object[] args) =>
        string.Format(currentCulture, GetString(key), args);

    public bool TrySetLanguage(string cultureName, out string? persistenceError)
    {
        persistenceError = null;
        CultureInfo resolved = LanguagePreference.Resolve(cultureName);
        if (string.Equals(currentCulture.TwoLetterISOLanguageName, resolved.TwoLetterISOLanguageName, StringComparison.OrdinalIgnoreCase))
            return false;

        currentCulture = resolved;
        ApplyProcessCulture(resolved);

        if (preference is not null)
        {
            try
            {
                preference.Save(resolved);
            }
            catch (Exception error) when (error is IOException or UnauthorizedAccessException)
            {
                persistenceError = GetString("LanguageSaveError");
            }
        }

        OnPropertyChanged(string.Empty);
        OnPropertyChanged("Item");
        OnPropertyChanged("Item[]");
        OnPropertyChanged(nameof(CurrentCulture));
        OnPropertyChanged(nameof(IsVietnamese));
        OnPropertyChanged(nameof(IsEnglish));
        OnPropertyChanged(nameof(LanguageCode));
        CultureChanged?.Invoke(this, EventArgs.Empty);
        return true;
    }

    public bool ToggleLanguage(out string? persistenceError) =>
        TrySetLanguage(IsVietnamese ? "en" : "vi", out persistenceError);

    public string FormatTarget(TargetSoftware software) =>
        GetString(software == TargetSoftware.Wilcom ? "Wilcom" : "PeDesign");

    public string FormatStitch(StitchKind? stitch, TargetSoftware software) => GetString(stitch switch
    {
        StitchKind.Tatami when software == TargetSoftware.PeDesign => "Fill",
        StitchKind.Tatami => "Tatami",
        StitchKind.Satin when software == TargetSoftware.PeDesign => "PeSatin",
        StitchKind.Satin => "Satin",
        StitchKind.Run when software == TargetSoftware.PeDesign => "PeRun",
        StitchKind.Run => "Run",
        _ => "Skipped"
    });

    public string FormatFabricName(FabricPreset preset) => GetString("Fabric" + preset.Id);
    public string FormatFabricNote(FabricPreset preset) => GetString("Note" + preset.Id);

    public string FormatPreviewFailure(PreviewFailure error) => error.Code switch
    {
        PreviewError.ImageMissing => Format("ImageMissing", error.FileName ?? GetString("Artwork")),
        PreviewError.ImageUnreadable => Format("ImageUnreadable", error.FileName ?? GetString("Artwork")),
        PreviewError.HeightLimit => Format("HeightLimit", error.Limit ?? 400),
        _ => GetString(error.Code.ToString())
    };
}
