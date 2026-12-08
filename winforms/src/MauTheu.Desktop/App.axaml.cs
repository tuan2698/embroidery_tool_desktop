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
        }
        base.OnFrameworkInitializationCompleted();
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
