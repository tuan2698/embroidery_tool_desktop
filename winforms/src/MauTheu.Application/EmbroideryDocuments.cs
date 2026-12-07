using MauTheu.Domain;

namespace MauTheu.Application;

public enum CompanionColors { None, Edr, Inf }

public sealed record MachineExportOptions(bool AllowLossy = false, int PesVersion = 6,
    CompanionColors Sidecar = CompanionColors.None, EmbroideryHoop? Hoop = null, bool Overwrite = false);
public sealed record CodecOutput(IReadOnlyList<string> Paths, IReadOnlyList<string> Warnings);
public sealed class EmbroideryCodecException(string message, string? code, IReadOnlyList<string> warnings) : IOException(message)
{
    public string? Code { get; } = code;
    public IReadOnlyList<string> Warnings { get; } = warnings;
}
public sealed record EstimatedStitchSettings(decimal? AngleDegrees, decimal? StitchLengthMm, decimal? RowSpacingMm,
    bool? Underlay, decimal? PullCompensationMm);
public sealed record EstimatedRegion(StitchKind Stitch, IReadOnlyList<IReadOnlyList<StitchPosition>> Paths,
    IReadOnlyList<IReadOnlyList<StitchPosition>> Rings, EstimatedStitchSettings Settings);
public sealed record RedigitizeEstimate(IReadOnlyList<EstimatedRegion> Regions, IReadOnlyList<string> Warnings);
public sealed record ThreadMatch(string Rgb, string Brand, string Number, string Name, decimal? DeltaE);

public interface IEmbroideryFileCodec
{
    Task<EmbroideryDocument> ImportAsync(string path, CancellationToken cancellationToken);
    Task<CodecOutput> ExportAsync(EmbroideryDocument document, string path, MachineExportOptions options,
        CancellationToken cancellationToken);
    Task<RedigitizeEstimate> RedigitizeAsync(EmbroideryDocument document, int blockIndex, CancellationToken cancellationToken);
    Task<IReadOnlyList<ThreadMatch>> MatchAsync(string rgb, string brand, string? catalogPath, CancellationToken cancellationToken);
    Task<CodecOutput> ProductionSheetAsync(EmbroideryDocument document, string path, CancellationToken cancellationToken);
}

public interface IEmbroideryProjectStore
{
    Task<EmbroideryDocument> LoadAsync(string path, CancellationToken cancellationToken);
    Task SaveAsync(EmbroideryDocument document, string path, bool overwrite, CancellationToken cancellationToken);
}

public sealed class EmbroideryDocumentService(IEmbroideryFileCodec codec, IEmbroideryProjectStore projects)
{
    public async Task<EmbroideryDocument> OpenAsync(string path, CancellationToken cancellationToken)
    {
        SourceFormat format = FormatCapabilities.FromPath(path);
        EmbroideryDocument document = format switch
        {
            SourceFormat.Mtheu => await projects.LoadAsync(path, cancellationToken).ConfigureAwait(false),
            _ when FormatCapabilities.For(format).CanEditStitchBlocks =>
                await codec.ImportAsync(path, cancellationToken).ConfigureAwait(false),
            _ => throw new NotSupportedException($"Use the appropriate artwork importer for {format}.")
        };
        DocumentEdits.Validate(document);
        return document;
    }

    public Task SaveProjectAsync(EmbroideryDocument document, string path, bool overwrite, CancellationToken cancellationToken)
    {
        DocumentEdits.Validate(document);
        return projects.SaveAsync(document, path, overwrite, cancellationToken);
    }

    public Task<CodecOutput> ExportAsync(EmbroideryDocument document, string path, MachineExportOptions options,
        CancellationToken cancellationToken)
    {
        DocumentEdits.Validate(document);
        FormatCapabilities target = FormatCapabilities.For(FormatCapabilities.FromPath(path));
        if (!target.CanWrite || !target.CanEditStitchBlocks || document.Blocks.Count == 0)
            throw new NotSupportedException("Machine export requires a supported target and ordered stitch data.");
        if (!Enum.IsDefined(options.Sidecar) || options.Sidecar != CompanionColors.None && !target.SupportsCompanionColors)
            throw new ArgumentException("The selected format cannot write this companion color file.", nameof(options));
        if (options.PesVersion is not (1 or 6))
            throw new ArgumentException("Select PES version 1 or 6.", nameof(options));

        EmbroideryHoop? hoop = options.Hoop ?? document.Hoop;
        ValidateTargetPath(path, options.Overwrite);
        DocumentEdits.ValidateHoop(hoop);
        if (hoop is not null && document.Statistics.BoundsMm is { } bounds
            && (bounds.WidthMm > hoop.WidthMm || bounds.HeightMm > hoop.HeightMm))
            throw new InvalidDataException("The stitches exceed the selected hoop dimensions.");
        return codec.ExportAsync(document, path, options, cancellationToken);
    }

    public Task<CodecOutput> ProductionSheetAsync(EmbroideryDocument document, string path, CancellationToken cancellationToken)
    {
        DocumentEdits.Validate(document);
        if (document.Blocks.Count == 0 || !string.Equals(Path.GetExtension(path), ".pdf", StringComparison.OrdinalIgnoreCase))
            throw new NotSupportedException("A production sheet requires stitch blocks and a .pdf destination.");
        ValidateTargetPath(path, overwrite: false);
        return codec.ProductionSheetAsync(document, path, cancellationToken);
    }

    public Task<RedigitizeEstimate> RedigitizeAsync(EmbroideryDocument document, int blockIndex, CancellationToken cancellationToken)
    {
        DocumentEdits.Validate(document);
        if (!document.Capabilities.CanEditStitchBlocks || blockIndex < 0 || blockIndex >= document.Blocks.Count)
            throw new ArgumentOutOfRangeException(nameof(blockIndex));
        return codec.RedigitizeAsync(document, blockIndex, cancellationToken);
    }

    private static void ValidateTargetPath(string path, bool overwrite)
    {
        if (!overwrite && File.Exists(path))
            throw new IOException("The destination already exists.");
    }
}

public static class DocumentEdits
{
    public static EmbroideryDocument AssignColor(EmbroideryDocument document, int blockIndex, string? rgb,
        string? brand = null, string? number = null, string? name = null)
    {
        RequireBlock(document, blockIndex);
        if (rgb is not null && !EmbroideryDocument.IsRgb(rgb))
            throw new ArgumentException("Thread colors must use #RRGGBB.", nameof(rgb));
        StitchBlock block = document.Blocks[blockIndex];
        EmbroideryThread thread = document.Threads[block.ThreadIndex];
        var replacement = new EmbroideryThread(rgb?.ToUpperInvariant(),
            rgb is null ? ThreadColorOrigin.Unknown : ThreadColorOrigin.Assigned, brand, number, name,
            rgb is null ? thread.DisplayRgb : null);
        StitchBlock[] blocks = document.Blocks.ToArray();
        if (blocks.Count(item => item.ThreadIndex == block.ThreadIndex) == 1)
        {
            EmbroideryThread[] threads = document.Threads.ToArray();
            threads[block.ThreadIndex] = replacement;
            return document with { Threads = threads };
        }
        blocks[blockIndex] = block with { ThreadIndex = document.Threads.Count };
        return document with { Threads = document.Threads.Append(replacement).ToArray(), Blocks = blocks };
    }

    public static EmbroideryDocument MoveBlock(EmbroideryDocument document, int from, int to)
    {
        RequireBlock(document, from);
        RequireBlock(document, to);
        if (from == to) return document;

        // Preserve the original approach for a block that starts by sewing. A moved block
        // must never sew directly from the previous block's unrelated endpoint.
        StitchPoint? position = null;
        bool hasEnd = document.Blocks[^1].Stitches[^1].Command == StitchCommand.End;
        List<StitchBlock> blocks = [];
        foreach (StitchBlock block in document.Blocks)
        {
            List<StitchPoint> commands = [];
            bool hasMovement = false;
            foreach (StitchPoint point in block.Stitches)
            {
                if (point.Command == StitchCommand.End) continue;
                if (point.Command is StitchCommand.Stitch or StitchCommand.Jump)
                {
                    if (!hasMovement && point.Command == StitchCommand.Stitch)
                    {
                        StitchPosition anchor = block.Entry ?? new(position?.XMm ?? 0, position?.YMm ?? 0);
                        commands.Add(new(anchor.XMm, anchor.YMm, StitchCommand.Jump));
                    }
                    position = point;
                    hasMovement = true;
                }
                commands.Add(point);
            }
            if (commands.Count == 0)
                throw new InvalidOperationException("A block without commands cannot be reordered.");
            blocks.Add(block with { Stitches = commands });
        }
        StitchBlock moving = blocks[from];
        blocks.RemoveAt(from);
        blocks.Insert(to, moving);
        if (hasEnd)
        {
            StitchPoint end = blocks.SelectMany(block => block.Stitches)
                .LastOrDefault(point => point.Command is StitchCommand.Stitch or StitchCommand.Jump);
            blocks[^1] = blocks[^1] with
            {
                Stitches = blocks[^1].Stitches.Append(new(end.XMm, end.YMm, StitchCommand.End)).ToArray()
            };
        }
        return document with { Blocks = blocks };
    }

    public static EmbroideryDocument RemoveJump(EmbroideryDocument document, int blockIndex, int commandIndex)
    {
        RequireBlock(document, blockIndex);
        StitchBlock block = document.Blocks[blockIndex];
        if (commandIndex < 0 || commandIndex >= block.Stitches.Count
            || block.Stitches[commandIndex].Command != StitchCommand.Jump)
            throw new ArgumentOutOfRangeException(nameof(commandIndex), "Select an existing JUMP command.");
        StitchPoint jump = block.Stitches[commandIndex];
        var before = document.Blocks.Take(blockIndex).SelectMany(item => item.Stitches).Concat(block.Stitches.Take(commandIndex));
        var after = block.Stitches.Skip(commandIndex + 1).Concat(document.Blocks.Skip(blockIndex + 1).SelectMany(item => item.Stitches));
        StitchPoint? previous = before.Where(IsMovement).Select(point => (StitchPoint?)point).LastOrDefault();
        StitchPoint? next = after.Where(IsMovement).Select(point => (StitchPoint?)point).FirstOrDefault();
        if (next?.Command == StitchCommand.Stitch && (jump.XMm != (previous?.XMm ?? 0) || jump.YMm != (previous?.YMm ?? 0)))
            throw new InvalidOperationException("This jump positions the needle for the next stitch.");
        if (block.Stitches.Count == 1)
            throw new InvalidOperationException("Removing the jump would leave an empty block.");
        StitchBlock[] blocks = document.Blocks.ToArray();
        blocks[blockIndex] = block with { Stitches = block.Stitches.Where((_, index) => index != commandIndex).ToArray() };
        return document with { Blocks = blocks };
    }

    public static void Validate(EmbroideryDocument document)
    {
        if (!Enum.IsDefined(document.Mode) || !Enum.IsDefined(document.SourceFormat)
            || document.Threads is null || document.Blocks is null || document.Layers is null || document.Warnings is null
            || document.RegionSettings is null
            || document.Warnings.Any(warning => warning is null))
            throw new InvalidDataException("The document header is invalid.");
        FormatCapabilities source = FormatCapabilities.For(document.SourceFormat);
        if (!source.CanRead || document.SourceFormat != SourceFormat.Mtheu && source.Mode != document.Mode
            || document.Mode == DocumentMode.ParametricObject && document.ObjectPlan is null
            || document.Mode != DocumentMode.ParametricObject && document.Blocks.Count == 0)
            throw new InvalidDataException("The source format and document contents do not match.");

        ValidateHoop(document.Hoop);
        if (document.Settings is { } settings && (settings.WidthMm is <= 0 or > 400 || !Enum.IsDefined(settings.Target)
            || settings.AngleOverride is < 0 or >= 180 || settings.StitchOverride == StitchKind.Run && settings.AngleOverride is not null
            || settings.StitchOverride is { } kind && !Enum.IsDefined(kind)))
            throw new InvalidDataException("The project settings are invalid.");
        if (document.Threads.Any(thread => thread is null || !Enum.IsDefined(thread.ColorOrigin)
            || (thread.Rgb is null ? thread.ColorOrigin != ThreadColorOrigin.Unknown : !EmbroideryDocument.IsRgb(thread.Rgb))
            || thread.DisplayRgb is not null && !EmbroideryDocument.IsRgb(thread.DisplayRgb) || thread.PaletteIndex is < 0 or > 4096
            || !ValidThreadText(thread.Brand) || !ValidThreadText(thread.Code) || !ValidThreadText(thread.Name)))
            throw new InvalidDataException("A thread has invalid color data.");
        bool ended = false;
        foreach (StitchBlock block in document.Blocks)
        {
            if (block is null || block.ThreadIndex < 0 || block.ThreadIndex >= document.Threads.Count
                || block.Stitches is not { Count: > 0 } || block.Entry is { } entry && !ValidPosition(entry.XMm, entry.YMm))
                throw new InvalidDataException("A stitch block has an invalid thread or no commands.");
            for (int index = 0; index < block.Stitches.Count; index++)
            {
                StitchPoint point = block.Stitches[index];
                if (ended || !Enum.IsDefined(point.Command) || !ValidPosition(point.XMm, point.YMm)
                    || index > 0 && point.Command is StitchCommand.NeedleSet or StitchCommand.ColorChange
                    || (point.Command == StitchCommand.NeedleSet ? point.Needle is null or < 1 or > 254 : point.Needle is not null))
                    throw new InvalidDataException("A stitch command, coordinate or needle is invalid.");
                ended = point.Command == StitchCommand.End;
            }
        }
        if (document.ObjectPlan is { } plan)
        {
            ValidatePlan(plan, document.Layers);
            var regions = plan.Regions.ToDictionary(region => region.Region);
            if (document.RegionSettings.Any(edit => !regions.TryGetValue(edit.Key, out RegionAdvice? region)
                || region.Applied is not { } original || edit.Value is null
                || !edit.Value.IsValidFor(edit.Value.StitchOverride ?? original)
                || original == StitchKind.Run && edit.Value.StitchOverride is StitchKind.Tatami or StitchKind.Satin
                    && region.FillGeometry.Count == 0))
                throw new InvalidDataException("An edit references an invalid region or stitch setting.");
        }
        else if (document.Layers.Count != 0 || document.RegionSettings.Count != 0)
            throw new InvalidDataException("Object layers require an object plan.");
    }

    public static void ValidateHoop(EmbroideryHoop? hoop)
    {
        if (hoop is not null && (hoop.WidthMm <= 0 || hoop.HeightMm <= 0))
            throw new InvalidDataException("Hoop dimensions must be positive.");
    }

    private static void ValidatePlan(EmbroideryPlan plan, IReadOnlyList<ObjectLayer> layers)
    {
        if (!float.IsFinite(plan.WidthMm) || plan.WidthMm is <= 0 or > 400 || !float.IsFinite(plan.HeightMm) || plan.HeightMm is <= 0 or > 400
            || plan.Regions is null || plan.Shapes is null)
            throw new InvalidDataException("The object plan has invalid dimensions or missing regions.");
        var regions = new HashSet<int>();
        foreach (RegionAdvice region in plan.Regions)
        {
            if (region is null || region.Region <= 0 || !regions.Add(region.Region)
                || !Enum.IsDefined(region.Prediction) || !EmbroideryDocument.IsRgb(region.ThreadColor)
                || region.ShapeCount < 0 || region.Settings is null || region.FillGeometry is null
                || region.Applied is { } kind && !region.Settings.IsValidFor(kind))
                throw new InvalidDataException("The object plan has invalid region settings.");
        }
        var layerIds = new HashSet<int>();
        if (layers.Any(layer => layer is null || !regions.Contains(layer.Region) || !layerIds.Add(layer.Region)))
            throw new InvalidDataException("A layer references an invalid or duplicate region.");
        foreach (EmbroideryShape shape in plan.Shapes.Concat(plan.Regions.SelectMany(region => region.FillGeometry)))
        {
            if (shape is null || !regions.Contains(shape.Region) || !Enum.IsDefined(shape.Stitch)
                || !EmbroideryDocument.IsRgb(shape.ThreadColor) || !float.IsFinite(shape.AngleDegrees)
                || shape.Outline is null || shape.Holes is null || shape.NeedlePath is null
                || shape.Outline.Count < (shape.Stitch == StitchKind.Run ? 2 : 3)
                || shape.Holes.Any(hole => hole is not { Count: >= 3 })
                || shape.Outline.Concat(shape.NeedlePath).Concat(shape.Holes.SelectMany(hole => hole))
                    .Any(point => !float.IsFinite(point.X) || !float.IsFinite(point.Y)))
                throw new InvalidDataException("An object outline has invalid geometry.");
        }
    }

    private static bool IsMovement(StitchPoint point) => point.Command is StitchCommand.Stitch or StitchCommand.Jump;
    private static bool ValidPosition(decimal x, decimal y) => x is >= -1_000_000m and <= 1_000_000m
        && y is >= -1_000_000m and <= 1_000_000m;
    private static bool ValidThreadText(string? value) => value is null || value.Length <= 1000 && !value.Any(char.IsControl);

    private static void RequireBlock(EmbroideryDocument document, int index)
    {
        Validate(document);
        if (!document.Capabilities.CanEditStitchBlocks)
            throw new InvalidOperationException("Stitch block edits require a stitch document.");
        if (index < 0 || index >= document.Blocks.Count)
            throw new ArgumentOutOfRangeException(nameof(index));
    }
}
