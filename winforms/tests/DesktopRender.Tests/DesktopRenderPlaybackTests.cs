using MauTheu.Application;
using MauTheu.Desktop.Playback;
using MauTheu.Domain;
using Xunit;

namespace DesktopRender.Tests;

public sealed class DesktopRenderPlaybackTests
{
    [Fact]
    public void StepsByExactlyOneStitchAcrossControlsAndRestoresTheNeedleOnSeek()
    {
        var player = new StitchPlayer(new(CreateTape()));
        Assert.Equal(3, player.Timeline.StitchCount);

        player.StepForward();
        AssertPosition(player, 2, 1, new(4, 2), StitchCommand.Stitch);
        player.StepForward();
        AssertPosition(player, 5, 2, new(13, 2), StitchCommand.Stitch);
        player.StepForward();
        AssertPosition(player, 8, 3, new(23, 3), StitchCommand.Stitch);
        Assert.Equal(15, player.Position.SelectedNeedle);
        Assert.Equal(1, player.Position.ThreadIndex);
        player.StepForward();
        AssertPosition(player, 8, 3, new(23, 3), StitchCommand.Stitch);

        player.StepBackward();
        AssertPosition(player, 5, 2, new(13, 2), StitchCommand.Stitch);
        Assert.Null(player.Position.SelectedNeedle);
        player.SeekCommandCount(4);
        AssertPosition(player, 4, 1, new(10, 2), StitchCommand.Jump);
        player.StepBackward();
        AssertPosition(player, 0, 0, default, null);
        player.SeekStitch(2);
        AssertPosition(player, 5, 2, new(13, 2), StitchCommand.Stitch);
    }

    [Fact]
    public void TheTimelineUsesAbsolutePositionsAndAnExplicitBlockEntry()
    {
        var timeline = new StitchTimeline(CreateTape());
        Assert.Equal(new StitchPosition(10, 2), timeline.Commands[4].From);
        Assert.Equal(new StitchPosition(20, 3), timeline.Commands[7].From);
        Assert.Equal(new StitchPosition(23, 3), timeline.Commands[7].To);
        Assert.Equal(StitchCommand.Trim, timeline.Commands[2].Command);
        Assert.Equal(timeline.Commands[2].From, timeline.Commands[2].To);

        EmbroideryDocument document = CreateTape();
        document = document with { Blocks = [document.Blocks[0], document.Blocks[1] with { Entry = null }] };
        var legacy = new StitchTimeline(document);
        Assert.Equal(legacy.Commands[7].To, legacy.Commands[7].From);
    }

    [Fact]
    public void PlayUsesFractionalPaceAndPausesAtARecordedStop()
    {
        var player = new StitchPlayer(new(CreateTape())) { StitchesPerMinute = 120 };
        player.Play();
        Assert.False(player.Advance(TimeSpan.FromMilliseconds(250)));
        Assert.True(player.Advance(TimeSpan.FromMilliseconds(250)));
        AssertPosition(player, 1, 0, new(1, 2), StitchCommand.Jump);
        player.Pause();
        Assert.False(player.Advance(TimeSpan.FromSeconds(20)));

        player.Play();
        Assert.True(player.Advance(TimeSpan.FromSeconds(4)));
        Assert.False(player.IsPlaying);
        AssertPosition(player, 6, 2, new(13, 2), StitchCommand.Stop);
        player.StepColor(1);
        AssertPosition(player, 7, 2, new(13, 2), StitchCommand.NeedleSet);
        player.Play();
        Assert.True(player.Advance(TimeSpan.FromSeconds(1)));
        AssertPosition(player, 9, 3, new(23, 3), StitchCommand.End);
        Assert.False(player.IsPlaying);
        player.StepColor(-1);
        AssertPosition(player, 1, 0, new(1, 2), StitchCommand.Jump);
    }

    [Fact]
    public void ImportedTapeUsesUnknownPhaseAndExplicitTagsAreCopied()
    {
        EmbroideryDocument document = CreateTape();
        var unlabelled = new StitchTimeline(document);
        Assert.All(unlabelled.Commands, command => Assert.Equal(StitchPhase.Unknown, command.Phase));
        var phases = new StitchPhase[unlabelled.CommandCount];
        phases[1] = StitchPhase.Underlay;
        phases[4] = StitchPhase.Cover;
        var tagged = new StitchTimeline(document, phases);
        phases[1] = StitchPhase.Cover;
        Assert.Equal(StitchPhase.Underlay, tagged.AtStitch(1).Phase);
        Assert.Equal(StitchPhase.Cover, tagged.AtStitch(2).Phase);
        Assert.Equal(StitchPhase.Unknown, tagged.AtCommand(3).Phase);
        Assert.Throws<ArgumentException>(() => new StitchTimeline(document, [StitchPhase.Cover]));

        var player = new StitchPlayer(tagged);
        player.SeekStitch(1);
        Assert.Equal(StitchPhase.Underlay, player.Frame.Position.Phase);
        player.SeekCommandCount(3);
        Assert.Equal(StitchPhase.Unknown, player.Frame.Position.Phase);
        player.SeekStitch(2);
        Assert.Equal(StitchPhase.Cover, player.Frame.Position.Phase);
    }

    [Fact]
    public void PlaybackFrameUsesTheOrderedDocumentClockAcrossEventsAndSpeedChanges()
    {
        var player = new StitchPlayer(new(CreateTape())) { StitchesPerMinute = 120 };
        Assert.Equal(1, player.Frame.ActiveStop?.Number);
        Assert.Equal(TimeSpan.Zero, player.Frame.CurrentDuration);
        Assert.Equal(TimeSpan.FromSeconds(4.5), player.Frame.TotalDuration);

        player.SeekCommandCount(3);
        Assert.Equal(StitchCommand.Trim, player.Frame.Position.LastCommand);
        Assert.Equal(TimeSpan.FromSeconds(1.5), player.Frame.CurrentDuration);
        player.SeekCommandCount(4);
        Assert.Equal(StitchCommand.Jump, player.Frame.Position.LastCommand);
        Assert.Equal(1, player.Frame.Position.StitchCount);
        Assert.Equal(TimeSpan.FromSeconds(2), player.Frame.CurrentDuration);

        player.Play();
        Assert.True(player.Advance(TimeSpan.FromHours(1)));
        Assert.Equal(StitchCommand.Stop, player.Frame.Position.LastCommand);
        Assert.Equal(1, player.Frame.ActiveStop?.Number);
        Assert.Equal(TimeSpan.FromSeconds(3), player.Frame.CurrentDuration);
        Assert.False(player.IsPlaying);
        Assert.False(player.Advance(TimeSpan.FromHours(1)));
        Assert.Equal(TimeSpan.FromSeconds(3), player.Frame.CurrentDuration);

        player.StitchesPerMinute = 240;
        Assert.Equal(TimeSpan.FromSeconds(1.5), player.Frame.CurrentDuration);
        Assert.Equal(TimeSpan.FromSeconds(2.25), player.Frame.TotalDuration);
        player.Play();
        Assert.True(player.Advance(TimeSpan.FromMilliseconds(250)));
        Assert.Equal(StitchCommand.NeedleSet, player.Frame.Position.LastCommand);
        Assert.Equal(2, player.Frame.ActiveStop?.Number);
        Assert.Equal("#3161CF", player.Frame.ActiveStop?.DisplayRgb);
        Assert.Equal(TimeSpan.FromSeconds(1.75), player.Frame.CurrentDuration);
        player.SeekCommandCount(player.Timeline.CommandCount);
        Assert.Equal(player.Frame.TotalDuration, player.Frame.CurrentDuration);
    }

    [Fact]
    public void ColorChangesUseStopOrderEvenWhenMultipleStopsReferenceOneUnassignedThread()
    {
        string[] expected = ["#2563EB", "#DC2626", "#16A34A", "#D97706", "#7C3AED", "#0891B2", "#DB2777", "#4F46E5", "#2563EB"];
        EmbroideryThread thread = new(null);
        var document = new EmbroideryDocument(DocumentMode.IndustrialStitch, SourceFormat.Dst)
        {
            Threads = [thread],
            Blocks = expected.Select((_, index) => new StitchBlock(0,
                index == 0 ? [new(0, 0, StitchCommand.Jump)] : [new(0, 0, StitchCommand.ColorChange)])).ToArray()
        };
        DocumentEdits.Validate(document);
        var player = new StitchPlayer(new(document));
        Assert.Equal(expected, player.Timeline.Stops.Select(stop => stop.DisplayRgb));
        Assert.All(player.Timeline.Stops, stop => Assert.True(stop.IsTemporary));

        player.SeekCommandCount(2);
        Assert.Equal(StitchCommand.ColorChange, player.Frame.Position.LastCommand);
        Assert.Equal(2, player.Frame.ActiveStop?.Number);
        Assert.Equal(0, player.Frame.ActiveStop?.ThreadIndex);
        Assert.Equal("#DC2626", player.Frame.ActiveStop?.DisplayRgb);
        Assert.Equal(0, player.Frame.Position.StitchCount);
        player.StepColor(1);
        Assert.Equal("#16A34A", player.Frame.ActiveStop?.DisplayRgb);
        Assert.Null(thread.Rgb);
        Assert.Null(thread.DisplayRgb);
    }

    [Fact]
    public void AnEmptyTapeStaysPausedAndSafeToSeek()
    {
        var player = new StitchPlayer(new(new(DocumentMode.ParametricObject, SourceFormat.Mtheu)));
        player.Play();
        player.SeekCommandCount(int.MaxValue);
        player.SeekStitch(-1);
        player.StepForward();
        player.StepBackward();
        player.StepColor(1);
        Assert.False(player.IsPlaying);
        AssertPosition(player, 0, 0, default, null);
        Assert.Null(player.Frame.ActiveStop);
        Assert.Equal(TimeSpan.Zero, player.Frame.TotalDuration);
    }

    private static EmbroideryDocument CreateTape()
    {
        EmbroideryDocument document = new(DocumentMode.ColoredStitch, SourceFormat.Pes)
        {
            Threads = [new("#D24932", ThreadColorOrigin.NativeRgb), new("#3161CF", ThreadColorOrigin.NativeRgb)],
            Blocks =
            [
                new(0,
                [
                    new(1, 2, StitchCommand.Jump), new(4, 2, StitchCommand.Stitch), new(4, 2, StitchCommand.Trim),
                    new(10, 2, StitchCommand.Jump), new(13, 2, StitchCommand.Stitch), new(13, 2, StitchCommand.Stop)
                ], new(0, 0)),
                new(1,
                [
                    new(13, 2, StitchCommand.NeedleSet, 15), new(23, 3, StitchCommand.Stitch), new(23, 3, StitchCommand.End)
                ], new(20, 3))
            ]
        };
        DocumentEdits.Validate(document);
        return document;
    }

    private static void AssertPosition(StitchPlayer player, int command, int stitch, StitchPosition needle, StitchCommand? last)
    {
        Assert.Equal(command, player.Position.CommandCount);
        Assert.Equal(stitch, player.Position.StitchCount);
        Assert.Equal(needle, player.Position.NeedlePosition);
        Assert.Equal(last, player.Position.LastCommand);
    }
}
