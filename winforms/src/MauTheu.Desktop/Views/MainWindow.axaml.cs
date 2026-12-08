using Avalonia.Controls;
using MauTheu.Desktop.ViewModels;

namespace MauTheu.Desktop.Views;

public partial class MainWindow : Window
{
    public MainWindow()
    {
        InitializeComponent();
    }

    public MainWindow(MainWindowViewModel viewModel) : this()
    {
        DataContext = viewModel;
    }

    public MainWindowViewModel? ViewModel => DataContext as MainWindowViewModel;

    public void SetCanvasContent(Control canvasControl)
    {
        CanvasSurfacePresenter.Content = canvasControl;
    }

    protected override void OnClosing(WindowClosingEventArgs e)
    {
        if (ViewModel is { } vm && !vm.PrepareForClose())
        {
            e.Cancel = true;
            _ = CloseAfterCancelAsync(vm);
            return;
        }
        base.OnClosing(e);
    }

    private async Task CloseAfterCancelAsync(MainWindowViewModel vm)
    {
        while (vm.IsBusy)
            await Task.Delay(40);
        Close();
    }
}
