using System.Diagnostics;
using Avalonia;
using Avalonia.Controls.ApplicationLifetimes;
using Avalonia.Markup.Xaml;
using MauTheu.Desktop.Composition;
using MauTheu.Desktop.Localization;
using MauTheu.Desktop.Theme;
using MauTheu.Desktop.Views;
using MauTheu.Desktop.ViewModels;

namespace MauTheu.Desktop;

public partial class App : Avalonia.Application
{
    private MainWindowViewModel? mainViewModel;

    public static Func<MainWindowViewModel>? ViewModelFactory { get; set; }
    public static string? GuiProofOutputDirectory { get; set; }
    public static string? GuiProofArtworkPath { get; set; }

    public override void Initialize() => AvaloniaXamlLoader.Load(this);

    public override void OnFrameworkInitializationCompleted()
    {
        if (ApplicationLifetime is IClassicDesktopStyleApplicationLifetime desktop)
        {
            MainWindow? mainWindow = null;
            MainWindowViewModel vm = ViewModelFactory?.Invoke() ?? CreateDefaultViewModel(() => mainWindow);
            mainViewModel = vm;
            mainWindow = new MainWindow(vm);
            desktop.MainWindow = mainWindow;
            desktop.ShutdownRequested += (_, _) => mainViewModel?.Dispose();

            if (!string.IsNullOrWhiteSpace(GuiProofOutputDirectory))
            {
                mainWindow.Opened += async (_, _) =>
                {
                    int exitCode = await DesktopGuiProofRunner.RunAsync(
                        mainWindow, vm, GuiProofOutputDirectory, GuiProofArtworkPath);
                    desktop.Shutdown(exitCode);
                };
            }
            else if (ViewModelFactory is null)
            {
                mainWindow.Opened += (_, _) => _ = WarmUpQuietlyAsync(vm);
            }
        }
        base.OnFrameworkInitializationCompleted();
    }

    private static async Task WarmUpQuietlyAsync(MainWindowViewModel vm)
    {
        try
        {
            using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(15));
            await vm.WarmUpWorkerAsync(cts.Token);
        }
        catch (Exception error)
        {
            Trace.TraceWarning("Persistent Python worker warm-up skipped: {0}", error.Message);
        }
    }

    private static MainWindowViewModel CreateDefaultViewModel(Func<MainWindow?> windowProvider)
    {
        DesktopServices services = DesktopServices.CreateDefault();
        LocalizationService loc = new(services.LanguagePreference);
        AvaloniaDialogService dialogs = new(() => windowProvider(), loc);
        AvaloniaThemeService theme = new();
        return new MainWindowViewModel(services, loc, dialogs, theme);
    }
}
