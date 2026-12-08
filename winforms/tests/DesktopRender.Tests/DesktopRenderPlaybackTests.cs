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
