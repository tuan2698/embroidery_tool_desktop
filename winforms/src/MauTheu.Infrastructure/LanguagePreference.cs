using System.Globalization;

namespace MauTheu.Infrastructure;

public sealed class LanguagePreference(string path)
{
    public static CultureInfo Resolve(string? language)
    {
        if (!string.IsNullOrWhiteSpace(language))
        {
            try
            {
                CultureInfo culture = CultureInfo.GetCultureInfo(language.Trim());
                if (culture.TwoLetterISOLanguageName == "vi")
                    return culture;
            }
            catch (CultureNotFoundException) { }
        }

        return CultureInfo.GetCultureInfo("en");
    }

    public CultureInfo Load()
    {
        try { return Resolve(File.ReadAllText(path)); }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException)
        {
            return Resolve(null);
        }
    }

    public void Save(CultureInfo language)
    {
        string destination = Path.GetFullPath(path);
        Directory.CreateDirectory(Path.GetDirectoryName(destination)!);
        string temporary = destination + "." + Guid.NewGuid().ToString("N") + ".tmp";
        try
        {
            File.WriteAllText(temporary, Resolve(language.Name).TwoLetterISOLanguageName);
            File.Move(temporary, destination, overwrite: true);
        }
        finally
        {
            File.Delete(temporary);
        }
    }
}
