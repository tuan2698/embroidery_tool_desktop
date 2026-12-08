using Avalonia;
using Avalonia.Headless;
using MauTheu.Desktop;

[assembly: AvaloniaTestApplication(typeof(MauTheu.Desktop.Tests.DesktopTestAppBuilder))]

namespace MauTheu.Desktop.Tests;

public sealed class DesktopTestAppBuilder
{
    public static AppBuilder BuildAvaloniaApp() =>
        AppBuilder.Configure<App>()
            .UseSkia()
            .UseHeadless(new AvaloniaHeadlessPlatformOptions
            {
                UseHeadlessDrawing = false
            });
}
