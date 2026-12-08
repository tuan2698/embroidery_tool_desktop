using System.Collections.Immutable;
using MauTheu.Domain;

namespace MauTheu.Desktop.Playback;

public enum StitchPhase { Unknown, Underlay, Cover }

public readonly record struct TimelineCommand(StitchCommand Command, StitchPosition From, StitchPosition To,
    int BlockIndex, int ThreadIndex, int? SelectedNeedle, StitchPhase Phase);

public readonly record struct PlaybackPosition(int CommandCount, int StitchCount, StitchPosition NeedlePosition,
    int? BlockIndex, int? ThreadIndex, int? SelectedNeedle, StitchCommand? LastCommand, StitchPhase Phase);

/// <summary>The active color block and its presentation swatch.</summary>
public readonly record struct PlaybackStop(int BlockIndex, int ThreadIndex, string DisplayRgb, bool IsTemporary)
{
    public int Number => BlockIndex + 1;
}

/// <summary>A snapshot of the ordered, absolute commands in a validated Phase C document.</summary>
public sealed class StitchTimeline
{
    private readonly ImmutableArray<PlaybackPosition> positions;
    private readonly ImmutableArray<int> stitches;
    private readonly ImmutableArray<int> colorStarts;
    private readonly ImmutableArray<int> pauseCommands;

    // Phase tags, when supplied, must come from this tape and have one entry per command, including controls.
    public StitchTimeline(EmbroideryDocument document, IReadOnlyList<StitchPhase>? phases = null)
    {
        ArgumentNullException.ThrowIfNull(document);
        int count = document.Blocks.Sum(block => block.Stitches.Count);
        if (phases is not null && (phases.Count != count || phases.Any(phase => !Enum.IsDefined(phase))))
            throw new ArgumentException("Phase tags must match the ordered tape.", nameof(phases));

        var commands = ImmutableArray.CreateBuilder<TimelineCommand>(count);
        var frames = ImmutableArray.CreateBuilder<PlaybackPosition>(count + 1);
        var stitchEnds = ImmutableArray.CreateBuilder<int>();
        var blockStarts = ImmutableArray.CreateBuilder<int>(document.Blocks.Count);
        var stops = ImmutableArray.CreateBuilder<PlaybackStop>(document.Blocks.Count);
        var pauses = ImmutableArray.CreateBuilder<int>();
        Threads = document.Threads.ToImmutableArray();
        StitchPosition needle = document.Blocks.FirstOrDefault()?.Entry ?? default;
        int? selectedNeedle = null;
        frames.Add(new(0, 0, needle, null, null, null, null, StitchPhase.Unknown));

        for (int blockIndex = 0; blockIndex < document.Blocks.Count; blockIndex++)
        {
            StitchBlock block = document.Blocks[blockIndex];
            EmbroideryThread thread = Threads[block.ThreadIndex];
            stops.Add(new(blockIndex, block.ThreadIndex, StitchDisplayColor.Resolve(thread, blockIndex), thread.Rgb is null));
            blockStarts.Add(commands.Count + 1);
            bool hasMoved = false;
            foreach (StitchPoint point in block.Stitches)
            {
                StitchPosition from = needle;
                StitchPosition to = needle;
                var phase = StitchPhase.Unknown;
                if (point.Command is StitchCommand.Stitch or StitchCommand.Jump)
                {
                    to = new(point.XMm, point.YMm);
                    if (point.Command == StitchCommand.Stitch)
                    {
                        // Like the Phase C writer, use the block's entry for its first stitch.
                        // For older later blocks without an entry, there is no known sewn approach.
                        if (!hasMoved)
                            from = block.Entry ?? (blockIndex == 0 && block.Stitches[0].Command
                                is not (StitchCommand.ColorChange or StitchCommand.NeedleSet) ? needle : to);
                        phase = phases?[commands.Count] ?? StitchPhase.Unknown;
                        stitchEnds.Add(commands.Count + 1);
                    }
                    hasMoved = true;
                }
                if (point.Command == StitchCommand.NeedleSet)
                    selectedNeedle = point.Needle;

                commands.Add(new(point.Command, from, to, blockIndex, block.ThreadIndex, selectedNeedle, phase));
                if (point.Command == StitchCommand.Stop)
                    pauses.Add(commands.Count);
                needle = to;
                frames.Add(new(commands.Count, stitchEnds.Count, needle, blockIndex, block.ThreadIndex,
                    selectedNeedle, point.Command, phase));
            }
        }

        Commands = commands.MoveToImmutable();
        positions = frames.MoveToImmutable();
        stitches = stitchEnds.ToImmutable();
        colorStarts = blockStarts.MoveToImmutable();
        Stops = stops.MoveToImmutable();
        pauseCommands = pauses.ToImmutable();
    }

    public ImmutableArray<TimelineCommand> Commands { get; }
    public ImmutableArray<EmbroideryThread> Threads { get; }
    public ImmutableArray<PlaybackStop> Stops { get; }
    public int CommandCount => Commands.Length;
    public int StitchCount => stitches.Length;

    public PlaybackPosition AtCommand(int count) => positions[Math.Clamp(count, 0, CommandCount)];

    public PlaybackPosition AtStitch(int count)
    {
        int target = Math.Clamp(count, 0, StitchCount);
        return positions[target == 0 ? 0 : stitches[target - 1]];
    }

    internal int ColorStart(int block) => colorStarts[block];
    internal int ColorCount => colorStarts.Length;

    internal int? NextPauseAfter(int commandCount)
    {
        int index = pauseCommands.BinarySearch(commandCount + 1);
        if (index < 0) index = ~index;
        return index < pauseCommands.Length ? pauseCommands[index] : null;
    }
}
