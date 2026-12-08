using MauTheu.Domain;

namespace MauTheu.Desktop.Playback;

/// <summary>Advances playback on the caller's clock. The tape remains immutable.</summary>
public sealed class StitchPlayer
{
    private double commandCredit;
    private double stitchesPerMinute = 750;

    public StitchPlayer(StitchTimeline timeline)
    {
        ArgumentNullException.ThrowIfNull(timeline);
        Timeline = timeline;
        Position = timeline.AtCommand(0);
    }

    public StitchTimeline Timeline { get; }
    public PlaybackPosition Position { get; private set; }
    public bool IsPlaying { get; private set; }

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
        if (Position.CommandCount < Timeline.CommandCount)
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
        for (int index = start; index < target; index++)
        {
            if (Timeline.Commands[index].Command != StitchCommand.Stop) continue;
            Position = Timeline.AtCommand(index + 1);
            Pause();
            return true;
        }
        commandCredit -= target - start;
        Position = Timeline.AtCommand(target);
        if (target == Timeline.CommandCount) Pause();
        return target != start;
    }
}
