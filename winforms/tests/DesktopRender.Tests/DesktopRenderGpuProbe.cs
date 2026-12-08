using System.Collections.Concurrent;
using System.Diagnostics;
using System.Globalization;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Controls.ApplicationLifetimes;
using MauTheu.Application;
using MauTheu.Desktop.Controls;
using MauTheu.Desktop.Playback;
using MauTheu.Desktop.Rendering;
using MauTheu.Domain;
using SkiaSharp;

namespace DesktopRender.Tests;

// Run with dotnet run -c Release --project winforms/tests/DesktopRender.Tests -- --gpu-probe.
// This is an opt-in, visible native-window probe. dotnet test runs the independent functional tests.
internal sealed class DesktopRenderGpuProbe : Application
{
    private const int Rows = 180;
    private const int StitchesPerRow = 204;
    private const int PlaybackStartStitch = 32_000;
    private const double PanStart = 5;
    private const double PanEnd = 13;
    private const double PlaybackStart = 16;
    private const double PlaybackEnd = 24;
    private static readonly CultureInfo MetricCulture = CultureInfo.InvariantCulture;
    private readonly ConcurrentQueue<CanvasFrameTiming> frames = new();
    private int sampleVerified;

    [STAThread]
    public static int Main(string[] args)
    {
        if (!args.SequenceEqual(["--gpu-probe"]) || !OperatingSystem.IsMacOS())
        {
            Console.Error.WriteLine("Use --gpu-probe on a macOS desktop with an attached display.");
            return 2;
        }

        Console.WriteLine($"Runtime={Environment.Version} OS={Environment.OSVersion} StopwatchHz={Stopwatch.Frequency}");
        return AppBuilder.Configure<DesktopRenderGpuProbe>().UsePlatformDetect()
            .With(new SkiaOptions { MaxGpuResourceSizeBytes = 256L * 1024 * 1024 })
            .With(new AvaloniaNativePlatformOptions
            {
                RenderingMode = [AvaloniaNativeRenderingMode.Metal, AvaloniaNativeRenderingMode.OpenGl]
            })
            .StartWithClassicDesktopLifetime([]);
    }

    public override void OnFrameworkInitializationCompleted()
    {
        if (ApplicationLifetime is IClassicDesktopStyleApplicationLifetime desktop)
        {
            var timeline = new StitchTimeline(CreateSample());
            var player = new StitchPlayer(timeline) { StitchesPerMinute = 6000 };
            var canvas = new EmbroideryCanvas
            {
                Scene = CanvasScene.Create(timeline: timeline),
                ViewMode = CanvasViewMode.TrueView,
                FrameRendered = frames.Enqueue
            };
            var window = new Window
            {
                Width = 1000, Height = 650, CanResize = false,
                WindowStartupLocation = WindowStartupLocation.CenterScreen,
                Title = "Mẫu Thêu · GPU probe · Pan and zoom", Content = canvas
            };
            desktop.MainWindow = window;
            window.Opened += (_, _) => Run(window, canvas, player, desktop);
        }
        base.OnFrameworkInitializationCompleted();
    }

    private void Run(Window window, EmbroideryCanvas canvas, StitchPlayer player, IClassicDesktopStyleApplicationLifetime desktop)
    {
        var screen = window.Screens.ScreenFromWindow(window);
        Console.WriteLine($"Display={screen?.DisplayName} DisplayBounds={screen?.Bounds} RenderScaling={window.RenderScaling} CanvasDIP={canvas.Bounds.Size}");
        StitchTimeline timeline = player.Timeline;
        int sewn = timeline.Commands.Count(command => command.Command == StitchCommand.Stitch && command.From != command.To);
        Console.WriteLine($"Synthetic grid: {Rows} rows × {StitchesPerRow} sewn segments, actual={sewn} commands={timeline.CommandCount}");
        long start = Stopwatch.GetTimestamp();
        TimeSpan previous = TimeSpan.Zero;
        SKRect canvasBounds = SKRect.Create((float)canvas.Bounds.Width, (float)canvas.Bounds.Height);
        SKRect world = canvas.Scene!.Bounds;
        canvas.InspectFrame = (surface, matrix, viewport) => VerifyThreadPixels(surface, matrix, viewport, world, canvasBounds, start);

        void Tick(TimeSpan _)
        {
            TimeSpan now = Stopwatch.GetElapsedTime(start);
            double seconds = now.TotalSeconds;
            if (seconds < PanEnd)
            {
                if (seconds >= 3) canvas.InspectFrame = null;
                canvas.Viewport = new(1.10 + 0.32 * Math.Sin(seconds * 1.9),
                    new(54 * Math.Sin(seconds * 1.3), 32 * Math.Cos(seconds * 1.8)));
            }
            else if (seconds < PlaybackEnd)
            {
                if (canvas.PlaybackCommandCount < 0)
                {
                    window.Title = "Mẫu Thêu · GPU probe · Playback";
                    canvas.Fit();
                    player.SeekStitch(PlaybackStartStitch);
                    player.Play();
                }
                player.Advance(now - previous);
                PlaybackFrame frame = player.Frame;
                canvas.PlaybackCommandCount = frame.Position.CommandCount;
            }
            else if (seconds >= PlaybackEnd + 0.3)
            {
                CanvasFrameTiming[] samples = frames.ToArray();
                bool pan = Summarize("pan+zoom", samples, start, PanStart, PanEnd, playback: false, timeline);
                bool playback = Summarize("playback", samples, start, PlaybackStart, PlaybackEnd, playback: true, timeline);
                bool visible = Volatile.Read(ref sampleVerified) != 0;
                if (!visible) Console.Error.WriteLine("The expected fallback and known thread pixels could not be read from the GPU surface.");
                desktop.Shutdown(pan && playback && visible && sewn >= 30_000 ? 0 : 2);
                return;
            }
            previous = now;
            window.RequestAnimationFrame(Tick);
        }
        window.RequestAnimationFrame(Tick);
    }

    private void VerifyThreadPixels(SKSurface surface, SKMatrix matrix, CanvasViewport viewport, SKRect world, SKRect client, long start)
    {
        if (Volatile.Read(ref sampleVerified) != 0 || Stopwatch.GetElapsedTime(start).TotalSeconds is < 1 or >= 2.8) return;
        CanvasTransform transform = CanvasTransform.Create(world, client, viewport);
        using var pixels = new SKBitmap(5, 5);
        SKColor? blue = ReadThread(26, pixel => pixel.Blue > pixel.Red + 55 && pixel.Blue > pixel.Green + 50);
        SKColor? red = ReadThread(46, pixel => pixel.Red > pixel.Green + 65 && pixel.Red > pixel.Blue + 65);
        SKColor? yellow = ReadThread(74, pixel => pixel.Red > pixel.Blue + 35 && pixel.Green > pixel.Blue + 15);
        if (blue is null || red is null || yellow is null) return;
        Volatile.Write(ref sampleVerified, 1);
        Console.WriteLine($"GPU warmup samples: fallback blue {blue}, fallback red {red}, assigned yellow {yellow}");

        SKColor? ReadThread(int row, Func<SKColor, bool> matches)
        {
            float y = (row - (Rows - 1) / 2f) * 0.62f;
            SKPoint point = matrix.MapPoint(transform.Origin.X, transform.Origin.Y + transform.Scale * y);
            if (!surface.ReadPixels(pixels.Info, pixels.GetPixels(), pixels.RowBytes, (int)point.X - 2, (int)point.Y - 2))
                return null;
            foreach (SKColor pixel in pixels.Pixels)
                if (matches(pixel)) return pixel;
            return null;
        }
    }

    private static bool Summarize(string phase, CanvasFrameTiming[] samples, long start, double from, double to,
        bool playback, StitchTimeline timeline)
    {
        CanvasFrameTiming[] matching = samples
            .Where(sample => (sample.PlaybackCommandCount >= 0) == playback)
            .Where(sample => Stopwatch.GetElapsedTime(start, sample.StartTicks).TotalSeconds >= from
                && Stopwatch.GetElapsedTime(start, sample.StartTicks).TotalSeconds < to)
            .OrderBy(sample => sample.StartTicks).ToArray();
        if (matching.Length < 2)
        {
            Console.WriteLine($"{phase}: only {matching.Length} compositor draws recorded");
            return false;
        }

        double[] intervals = matching.Zip(matching.Skip(1), (before, after) =>
            Stopwatch.GetElapsedTime(before.StartTicks, after.StartTicks).TotalMilliseconds).Order().ToArray();
        double[] submit = matching.Select(sample => Stopwatch.GetElapsedTime(sample.StartTicks, sample.EndTicks)
            .TotalMilliseconds).Order().ToArray();
        string backends = string.Join(',', matching.Select(sample => sample.Backend?.ToString() ?? "CPU/no GRContext").Distinct());
        double span = Stopwatch.GetElapsedTime(matching[0].StartTicks, matching[^1].StartTicks).TotalSeconds;
        int first = playback ? timeline.AtCommand(matching[0].PlaybackCommandCount).StitchCount : timeline.StitchCount;
        int last = playback ? timeline.AtCommand(matching[^1].PlaybackCommandCount).StitchCount : timeline.StitchCount;
        Console.WriteLine(string.Create(MetricCulture,
            $"{phase}: backend={backends} frames={matching.Length} window_s={to - from:F3} span_s={span:F3} fps={matching.Length / (to - from):F2} span_fps={intervals.Length / span:F2} interval_p50_ms={Percentile(intervals, 0.50):F2} interval_p95_ms={Percentile(intervals, 0.95):F2} interval_max_ms={intervals[^1]:F2} intervals_over_25_ms={intervals.Count(interval => interval > 25)} submission_p50_ms={Percentile(submit, 0.50):F2} submission_p95_ms={Percentile(submit, 0.95):F2} stitches={first}..{last}"));
        return matching.All(sample => sample.Backend is GRBackend.Metal or GRBackend.OpenGL)
            && (!playback || first >= 30_000 && last > first);
    }

    private static double Percentile(double[] ordered, double quantile) => ordered[(int)Math.Ceiling(ordered.Length * quantile) - 1];

    private static EmbroideryDocument CreateSample()
    {
        const int rowsPerColor = 30;
        EmbroideryThread[] threads =
        [
            new(null), new(null), new("#DDA052", ThreadColorOrigin.Assigned, DisplayRgb: "#35AA80"),
            new("#B15657", ThreadColorOrigin.Assigned), new("#7562A3", ThreadColorOrigin.Assigned),
            new("#30667B", ThreadColorOrigin.Assigned)
        ];
        var blocks = new List<StitchBlock>(threads.Length);
        StitchPosition needle = default;
        for (int stage = 0; stage < threads.Length; stage++)
        {
            StitchPosition entry = needle;
            var commands = new List<StitchPoint>(rowsPerColor * (StitchesPerRow + 1) + 1);
            if (stage > 0) commands.Add(new(needle.XMm, needle.YMm, StitchCommand.ColorChange));
            for (int row = stage * rowsPerColor; row < (stage + 1) * rowsPerColor; row++)
            {
                decimal y = (row - (Rows - 1) / 2m) * 0.62m;
                decimal direction = row % 2 == 0 ? 1 : -1;
                for (int column = 0; column <= StitchesPerRow; column++)
                {
                    decimal x = direction * (column - StitchesPerRow / 2m) * 0.59m;
                    needle = new(x, y + (decimal)Math.Sin((double)x * 0.1) * 0.9m);
                    commands.Add(new(needle.XMm, needle.YMm, column == 0 ? StitchCommand.Jump : StitchCommand.Stitch));
                }
            }
            if (stage == threads.Length - 1) commands.Add(new(needle.XMm, needle.YMm, StitchCommand.End));
            blocks.Add(new(stage, commands, entry));
        }
        EmbroideryDocument document = new(DocumentMode.IndustrialStitch, SourceFormat.Dst) { Threads = threads, Blocks = blocks };
        DocumentEdits.Validate(document);
        return document;
    }
}
