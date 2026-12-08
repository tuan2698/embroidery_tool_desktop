using System.ComponentModel;
using System.Diagnostics;
using Avalonia.Controls;
using Avalonia.Threading;
using MauTheu.Desktop.Controls;
using MauTheu.Desktop.ViewModels;

namespace MauTheu.Desktop.Views;

public partial class MainWindow : Window
{
    private readonly DispatcherTimer playbackTimer;
    private long lastTickTimestamp;
    private MainWindowViewModel? subscribedViewModel;

    public MainWindow()
    {
        InitializeComponent();
        playbackTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(16) };
        playbackTimer.Tick += OnPlaybackTick;
        CanvasControl.RegionPicked += OnCanvasRegionPicked;
        DataContextChanged += OnDataContextChanged;
    }

    public MainWindow(MainWindowViewModel viewModel) : this()
    {
        DataContext = viewModel;
    }

    public MainWindowViewModel? ViewModel => DataContext as MainWindowViewModel;
    internal EmbroideryCanvas Canvas => CanvasControl;

    private void OnDataContextChanged(object? sender, EventArgs e)
    {
        if (subscribedViewModel is not null)
            subscribedViewModel.Canvas.PropertyChanged -= OnCanvasStateChanged;
        subscribedViewModel = ViewModel;
        if (subscribedViewModel is not null)
            subscribedViewModel.Canvas.PropertyChanged += OnCanvasStateChanged;
        SyncPlaybackTimer();
    }

    private void OnCanvasRegionPicked(object? sender, RegionPickedEventArgs e)
    {
        // View delegates directly to ViewModel; zero domain/hide/undo logic in code-behind.
        ViewModel?.HandleCanvasRegionPicked(e.RegionId);
    }

    private void OnCanvasStateChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName == nameof(CanvasStateViewModel.IsPlaying))
            SyncPlaybackTimer();
    }

    private void SyncPlaybackTimer()
    {
        if (subscribedViewModel?.Canvas.IsPlaying == true)
        {
            if (!playbackTimer.IsEnabled)
            {
                lastTickTimestamp = Stopwatch.GetTimestamp();
                playbackTimer.Start();
            }
        }
        else if (playbackTimer.IsEnabled)
        {
            playbackTimer.Stop();
        }
    }

    private void OnPlaybackTick(object? sender, EventArgs e)
    {
        long now = Stopwatch.GetTimestamp();
        TimeSpan elapsed = lastTickTimestamp == 0
            ? playbackTimer.Interval
            : Stopwatch.GetElapsedTime(lastTickTimestamp, now);
        lastTickTimestamp = now;
        if (subscribedViewModel is null || !subscribedViewModel.Canvas.IsPlaying)
        {
            playbackTimer.Stop();
            return;
        }
        subscribedViewModel.Canvas.AdvancePlayback(elapsed);
        if (!subscribedViewModel.Canvas.IsPlaying)
            playbackTimer.Stop();
    }

    protected override void OnClosing(WindowClosingEventArgs e)
    {
        playbackTimer.Stop();
        if (ViewModel is { } vm && !vm.PrepareForClose())
        {
            e.Cancel = true;
            _ = CloseAfterCancelAsync(vm);
            return;
        }
        base.OnClosing(e);
    }

    protected override void OnClosed(EventArgs e)
    {
        playbackTimer.Stop();
        if (subscribedViewModel is not null)
            subscribedViewModel.Canvas.PropertyChanged -= OnCanvasStateChanged;
        base.OnClosed(e);
    }

    private async Task CloseAfterCancelAsync(MainWindowViewModel vm)
    {
        while (vm.IsBusy)
            await Task.Delay(40);
        Close();
    }
}
