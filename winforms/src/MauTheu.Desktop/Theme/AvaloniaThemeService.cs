using Avalonia.Styling;
using MauTheu.Desktop.Composition;

namespace MauTheu.Desktop.Theme;

public sealed class AvaloniaThemeService : IDesktopThemeService
{
    public bool IsDarkTheme =>
        Avalonia.Application.Current?.RequestedThemeVariant == ThemeVariant.Dark;

    public void SetDarkTheme(bool isDark)
    {
        if (Avalonia.Application.Current is { } app)
            app.RequestedThemeVariant = isDark ? ThemeVariant.Dark : ThemeVariant.Light;
    }
}
