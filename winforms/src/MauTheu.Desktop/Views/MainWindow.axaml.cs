using System.ComponentModel;
using System.Diagnostics;
using Avalonia.Controls;
using Avalonia.Input;
using Avalonia.Threading;
using MauTheu.Desktop.Controls;
using MauTheu.Desktop.ViewModels;

namespace MauTheu.Desktop.Views;

public partial class MainWindow : Window
{
    private const double CompactWindowWidthThreshold = 1140;
    private const double CompactSimulatorWidthThreshold = 500;

    private readonly DispatcherTimer playbackTimer;
    private long lastTickTimestamp;
    private MainWindowViewModel? subscribedViewModel;
    private bool? isCompactWorkspace;
    private bool? isCompactSimulator;

    public MainWindow()
    {
        InitializeComponent();
        playbackTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(16) };
        playbackTimer.Tick += OnPlaybackTick;
        CanvasControl.RegionPicked += OnCanvasRegionPicked;
        RegionsListBox.DoubleTapped += OnRegionsListDoubleTapped;
        RegionsListBox.KeyDown += OnRegionsListKeyDown;
        SizeChanged += OnWindowSizeChanged;
        Opened += (_, _) =>
        {
            UpdateResponsiveWorkspaceColumns(Bounds.Width);
            UpdateResponsiveSimulatorLayout(SimulatorBarBorder.Bounds.Width);
        };
        SimulatorBarBorder.SizeChanged += OnSimulatorBarSizeChanged;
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
        {
            subscribedViewModel.Canvas.PropertyChanged -= OnCanvasStateChanged;
            subscribedViewModel.RegionInspectorFocusRequested -= OnRegionInspectorFocusRequested;
            subscribedViewModel.RegionListScrollRequested -= OnRegionListScrollRequested;
        }
        subscribedViewModel = ViewModel;
        if (subscribedViewModel is not null)
        {
            subscribedViewModel.Canvas.PropertyChanged += OnCanvasStateChanged;
            subscribedViewModel.RegionInspectorFocusRequested += OnRegionInspectorFocusRequested;
            subscribedViewModel.RegionListScrollRequested += OnRegionListScrollRequested;
        }
        SyncPlaybackTimer();
    }

    private void OnCanvasRegionPicked(object? sender, RegionPickedEventArgs e)
    {
        // View delegates directly to ViewModel; zero domain/hide/undo logic in code-behind.
        ViewModel?.HandleCanvasRegionPicked(e.RegionId);
    }

    private void OnRegionsListDoubleTapped(object? sender, TappedEventArgs e)
    {
        if (e.Source is Control source && HasAncestorButton(source))
            return;
        ViewModel?.OpenSelectedRegionInspectorCommand.Execute(null);
    }

    private void OnRegionsListKeyDown(object? sender, KeyEventArgs e)
    {
        if (e.Key == Key.Enter && e.KeyModifiers == KeyModifiers.None)
        {
            ViewModel?.OpenSelectedRegionInspectorCommand.Execute(null);
            e.Handled = true;
        }
    }

    private void OnRegionListScrollRequested(object? sender, RegionRowViewModel? row)
    {
        if (row is null) return;
        Dispatcher.UIThread.Post(() => RegionsListBox.ScrollIntoView(row), DispatcherPriority.Loaded);
    }

    private void OnRegionInspectorFocusRequested(object? sender, EventArgs e)
    {
        // Focus a non-text inspector control once the Inspector tab is realized.
        Dispatcher.UIThread.Post(() =>
        {
            if (RegionStitchTypeCombo.IsEffectivelyVisible && RegionStitchTypeCombo.IsEffectivelyEnabled)
                RegionStitchTypeCombo.Focus();
            else if (BackToSequenceButton.IsEffectivelyVisible && BackToSequenceButton.IsEffectivelyEnabled)
                BackToSequenceButton.Focus();
        }, DispatcherPriority.Loaded);
    }

    private static bool HasAncestorButton(Control? control)
    {
        for (Control? current = control; current is not null; current = current.Parent as Control)
        {
            if (current is Button)
                return true;
        }
        return false;
    }

    private void OnWindowSizeChanged(object? sender, SizeChangedEventArgs e)
    {
        UpdateResponsiveWorkspaceColumns(e.NewSize.Width);
    }

    private void OnSimulatorBarSizeChanged(object? sender, SizeChangedEventArgs e)
    {
        UpdateResponsiveSimulatorLayout(e.NewSize.Width);
    }

    private void UpdateResponsiveWorkspaceColumns(double windowWidth)
    {
        if (windowWidth <= 0 || WorkspaceGrid.ColumnDefinitions.Count < 5)
            return;

        bool compact = windowWidth < CompactWindowWidthThreshold;
        if (isCompactWorkspace == compact)
            return;

        isCompactWorkspace = compact;
        WorkspaceGrid.ColumnDefinitions[0].Width = new GridLength(compact ? 252 : 310);
        WorkspaceGrid.ColumnDefinitions[4].Width = new GridLength(compact ? 288 : 340);
    }

    private void UpdateResponsiveSimulatorLayout(double barWidth)
    {
        if (barWidth <= 0)
            return;

        bool compact = barWidth < CompactSimulatorWidthThreshold;
        if (isCompactSimulator == compact)
            return;

        isCompactSimulator = compact;
        if (compact)
        {
            Grid.SetColumnSpan(SimulatorTransportPanel, 2);
            Grid.SetRow(SimulatorSlider, 1);
            Grid.SetColumn(SimulatorSlider, 0);
            Grid.SetColumnSpan(SimulatorSlider, 2);
        }
        else
        {
            Grid.SetColumnSpan(SimulatorTransportPanel, 1);
            Grid.SetRow(SimulatorSlider, 0);
            Grid.SetColumn(SimulatorSlider, 1);
            Grid.SetColumnSpan(SimulatorSlider, 1);
        }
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
        {
            subscribedViewModel.Canvas.PropertyChanged -= OnCanvasStateChanged;
            subscribedViewModel.RegionInspectorFocusRequested -= OnRegionInspectorFocusRequested;
            subscribedViewModel.RegionListScrollRequested -= OnRegionListScrollRequested;
        }
        base.OnClosed(e);
    }

    private async Task CloseAfterCancelAsync(MainWindowViewModel vm)
    {
        while (vm.IsBusy)
            await Task.Delay(40);
        Close();
    }
}
