using Avalonia.Headless.XUnit;
using Avalonia.Styling;
using MauTheu.Desktop.Views;
using Xunit;

namespace MauTheu.Desktop.Tests;

public sealed class DesktopShellScaffoldTests
{
    [AvaloniaFact]
    public void MainWindowInitializesWithThemeResources()
    {
        var window = new MainWindow();
        window.Show();
        Assert.NotNull(window.Background);
        Assert.Equal(ThemeVariant.Light, Avalonia.Application.Current?.RequestedThemeVariant);
        window.Close();
    }
}
