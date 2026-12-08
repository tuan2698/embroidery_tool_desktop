namespace MauTheu.Desktop.Playback;

/// <summary>The cursor, active color stop, and document time at the selected simulation pace.</summary>
public readonly record struct PlaybackFrame(PlaybackPosition Position, PlaybackStop? ActiveStop,
    TimeSpan CurrentDuration, TimeSpan TotalDuration);

/// <summary>Advances playback on the caller's clock. The tape remains immutable.</summary>
public sealed class StitchPlayer
{
    private double commandCredit;
    private double stitchesPerMinute = 750;
    private int? nextPauseCommand;

    public StitchPlayer(StitchTimeline timeline)
    {
        ArgumentNullException.ThrowIfNull(timeline);
        Timeline = timeline;
        Position = timeline.AtCommand(0);
    }

    public StitchTimeline Timeline { get; }
    public PlaybackPosition Position { get; private set; }
    public bool IsPlaying { get; private set; }
    public PlaybackFrame Frame => new(Position,
        Timeline.Stops.IsEmpty ? null : Timeline.Stops[Position.BlockIndex ?? 0],
        DurationAt(Position.CommandCount), DurationAt(Timeline.CommandCount));

    /// <summary>Nominal machine pace. Each recorded action is shown for one beat.</summary>
    public double StitchesPerMinute
    {
        get => stitchesPerMinute;
        set
        {
            if (!double.IsFinite(value) || value <= 0)
                throw new ArgumentOutOfRangeException(nameof(value));
            stitchesPerMinute = value;
        }
    }

    public void Play()
    {
        if (IsPlaying || Position.CommandCount >= Timeline.CommandCount) return;
        nextPauseCommand = Timeline.NextPauseAfter(Position.CommandCount);
        IsPlaying = true;
    }

    public void Pause()
    {
        IsPlaying = false;
        commandCredit = 0;
    }

    public void SeekCommandCount(int count)
    {
        Pause();
        Position = Timeline.AtCommand(count);
    }

    public void SeekStitch(int count)
    {
        Pause();
        Position = Timeline.AtStitch(count);
    }

    public void StepForward()
    {
        Pause();
        if (Position.StitchCount < Timeline.StitchCount)
            Position = Timeline.AtStitch(Position.StitchCount + 1);
    }

    public void StepBackward()
    {
        Pause();
        if (Position.StitchCount > 0)
            Position = Timeline.AtStitch(Position.StitchCount - 1);
    }

    public void StepColor(int direction)
    {
        Pause();
        if (direction == 0 || Timeline.ColorCount == 0) return;
        int target = (Position.BlockIndex ?? -1) + Math.Sign(direction);
        if (target < 0) Position = Timeline.AtCommand(0);
        else if (target < Timeline.ColorCount) Position = Timeline.AtCommand(Timeline.ColorStart(target));
    }

    /// <returns>Whether the visible command cursor advanced.</returns>
    public bool Advance(TimeSpan elapsed)
    {
        if (!IsPlaying || elapsed <= TimeSpan.Zero) return false;
        commandCredit += elapsed.TotalMinutes * stitchesPerMinute;
        int start = Position.CommandCount;
        int target = start + (int)Math.Min(Timeline.CommandCount - start, Math.Floor(commandCredit));
        if (nextPauseCommand is { } pause && pause <= target)
        {
            Position = Timeline.AtCommand(pause);
            Pause();
            return true;
        }
        commandCredit -= target - start;
        Position = Timeline.AtCommand(target);
        if (target == Timeline.CommandCount) Pause();
        return target != start;
    }

    private TimeSpan DurationAt(int commandCount)
    {
        if (commandCount == 0) return TimeSpan.Zero;
        double ticks = commandCount * (TimeSpan.TicksPerMinute / stitchesPerMinute);
        return ticks >= long.MaxValue ? TimeSpan.MaxValue : TimeSpan.FromTicks((long)Math.Round(ticks));
    }
}
