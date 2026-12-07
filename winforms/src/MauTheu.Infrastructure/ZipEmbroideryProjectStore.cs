using System.Buffers.Binary;
using System.IO.Compression;
using System.Text.Json;
using System.Text.Json.Serialization;
using MauTheu.Application;
using MauTheu.Domain;

namespace MauTheu.Infrastructure;

public sealed class ZipEmbroideryProjectStore : IEmbroideryProjectStore
{
    private const int Version = 1;
    private const string ManifestEntry = "project.json";
    private const string ArtworkEntry = "assets/original";
    private const int ManifestLimit = 64 * 1024 * 1024;
    private const int ArtworkLimit = 128 * 1024 * 1024;
    private const long ArchiveLimit = ManifestLimit + ArtworkLimit + 1024L * 1024;
    private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web)
    {
        AllowDuplicateProperties = false, MaxDepth = 48,
        Converters = { new JsonStringEnumConverter(allowIntegerValues: false) }
    };

    private sealed record Manifest([property: JsonRequired] int Version, [property: JsonRequired] DocumentMode Mode,
        [property: JsonRequired] SourceFormat SourceFormat, string? Name,
        EmbroideryPlan? ObjectPlan, ObjectProjectSettings? Settings, string? ArtworkName,
        IReadOnlyList<ObjectLayer>? Layers, IReadOnlyList<EmbroideryThread>? Threads,
        IReadOnlyList<StitchBlock>? Blocks, EmbroideryHoop? Hoop, IReadOnlyList<string>? Warnings,
        IReadOnlyDictionary<int, StitchSettings>? RegionSettings);

    public async Task<EmbroideryDocument> LoadAsync(string path, CancellationToken cancellationToken)
    {
        ValidatePath(path);
        await using FileStream file = new(path, FileMode.Open, FileAccess.Read, FileShare.Read, 81920, FileOptions.Asynchronous);
        if (file.Length is < 4 or > ArchiveLimit)
            throw new InvalidDataException("The project file exceeds the size limit or is empty.");
        var signature = new byte[4];
        await file.ReadExactlyAsync(signature, cancellationToken).ConfigureAwait(false);
        file.Position = 0;
        try
        {
            EmbroideryDocument document = signature.AsSpan().SequenceEqual("PK\x03\x04"u8)
                ? await ReadArchiveAsync(file, cancellationToken).ConfigureAwait(false)
                : await ReadLegacyAsync(file, cancellationToken).ConfigureAwait(false);
            DocumentEdits.Validate(document);
            return document;
        }
        catch (JsonException error)
        {
            throw new InvalidDataException("The project JSON does not match a supported schema.", error);
        }
    }

    public async Task SaveAsync(EmbroideryDocument document, string path, bool overwrite, CancellationToken cancellationToken)
    {
        ArgumentNullException.ThrowIfNull(document);
        ValidatePath(path);
        DocumentEdits.Validate(document);
        ProjectArtwork? artwork = document.Artwork;
        if (artwork is not null) ValidateArtwork(artwork.FileName, artwork.Bytes.Length);
        var manifest = new Manifest(Version, document.Mode, document.SourceFormat, document.Name,
            document.ObjectPlan, document.Settings, artwork?.FileName, document.Layers, document.Threads,
            document.Blocks, document.Hoop, document.Warnings,
            document.RegionSettings.OrderBy(edit => edit.Key).ToDictionary());
        cancellationToken.ThrowIfCancellationRequested();
        byte[] json = JsonSerializer.SerializeToUtf8Bytes(manifest, Json);
        if (json.Length > ManifestLimit) throw new InvalidDataException("The project manifest exceeds the size limit.");

        string destination = Path.GetFullPath(path);
        DestinationStamp? previous = CheckDestination(destination, overwrite);
        string temporary = Path.Combine(Path.GetDirectoryName(destination)!, $".mtheu-{Guid.NewGuid():N}.tmp");
        bool created = false;
        try
        {
            await using (var file = new FileStream(temporary, FileMode.CreateNew, FileAccess.Write, FileShare.None,
                81920, FileOptions.Asynchronous))
            {
                created = true;
                using (var archive = new ZipArchive(file, ZipArchiveMode.Create, leaveOpen: true))
                {
                    await WriteAsync(archive, ManifestEntry, json, cancellationToken).ConfigureAwait(false);
                    if (artwork is not null)
                        await WriteAsync(archive, ArtworkEntry, artwork.Bytes, cancellationToken).ConfigureAwait(false);
                }
                await file.FlushAsync(cancellationToken).ConfigureAwait(false);
                file.Flush(flushToDisk: true);
            }
            cancellationToken.ThrowIfCancellationRequested();
            if (previous != CheckDestination(destination, overwrite))
                throw new IOException("The project destination changed during save.");
            File.Move(temporary, destination, overwrite: previous.HasValue);
            created = false;
        }
        finally
        {
            if (created) File.Delete(temporary);
        }
    }

    private static async Task<EmbroideryDocument> ReadArchiveAsync(FileStream file, CancellationToken cancellationToken)
    {
        await CheckCentralDirectoryAsync(file, cancellationToken).ConfigureAwait(false);
        using var archive = new ZipArchive(file, ZipArchiveMode.Read, leaveOpen: true);
        if (archive.Entries.Count is < 1 or > 2) throw new InvalidDataException("The project ZIP has unexpected entries.");
        var entries = new Dictionary<string, ZipArchiveEntry>(StringComparer.OrdinalIgnoreCase);
        foreach (ZipArchiveEntry entry in archive.Entries)
        {
            if (entry.FullName is not (ManifestEntry or ArtworkEntry)
                || ((entry.ExternalAttributes >> 16) & 0xf000) is not (0 or 0x8000)
                || !entries.TryAdd(entry.FullName, entry))
                throw new InvalidDataException("The project ZIP has an unsafe or duplicate entry.");
        }
        if (!entries.TryGetValue(ManifestEntry, out ZipArchiveEntry? manifestEntry))
            throw new InvalidDataException("The project ZIP is missing its manifest.");
        byte[] json = await ReadEntryAsync(manifestEntry, ManifestLimit, cancellationToken).ConfigureAwait(false);
        Manifest manifest = JsonSerializer.Deserialize<Manifest>(json, Json)
            ?? throw new InvalidDataException("The project manifest is missing.");
        bool hasAsset = entries.TryGetValue(ArtworkEntry, out ZipArchiveEntry? asset);
        if (hasAsset != (manifest.ArtworkName is not null))
            throw new InvalidDataException("The artwork entry does not match the manifest.");
        ProjectArtwork? artwork = null;
        if (asset is not null)
        {
            ValidateArtwork(manifest.ArtworkName!, asset.Length);
            artwork = new(manifest.ArtworkName!, await ReadEntryAsync(asset, ArtworkLimit, cancellationToken).ConfigureAwait(false));
        }
        return Restore(manifest, artwork);
    }

    private static async Task CheckCentralDirectoryAsync(FileStream file, CancellationToken token)
    {
        const int footerSize = 22;
        byte[] tail = new byte[(int)Math.Min(file.Length, footerSize + ushort.MaxValue)];
        file.Position = file.Length - tail.Length;
        await file.ReadExactlyAsync(tail, token).ConfigureAwait(false);
        for (int index = tail.Length - footerSize; index >= 0; index--)
        {
            ReadOnlySpan<byte> footer = tail.AsSpan(index, footerSize);
            if (!footer[..4].SequenceEqual("PK\x05\x06"u8)
                || index + footerSize + BinaryPrimitives.ReadUInt16LittleEndian(footer[20..]) != tail.Length)
                continue;
            int entries = BinaryPrimitives.ReadUInt16LittleEndian(footer[10..]);
            uint size = BinaryPrimitives.ReadUInt32LittleEndian(footer[12..]);
            uint offset = BinaryPrimitives.ReadUInt32LittleEndian(footer[16..]);
            if (entries is < 1 or > 2 || BinaryPrimitives.ReadUInt32LittleEndian(footer[4..]) != 0
                || BinaryPrimitives.ReadUInt16LittleEndian(footer[8..]) != entries
                || size > 1024 * 1024 || (long)offset + size != file.Length - tail.Length + index)
                break;
            file.Position = 0;
            return;
        }
        throw new InvalidDataException("The project ZIP directory is oversized or unsupported.");
    }

    private static async Task<EmbroideryDocument> ReadLegacyAsync(FileStream file, CancellationToken cancellationToken)
    {
        if (file.Length > ManifestLimit) throw new InvalidDataException("The legacy project exceeds the size limit.");
        byte[] prefix = new byte[3];
        await file.ReadExactlyAsync(prefix, cancellationToken).ConfigureAwait(false);
        if (!prefix.AsSpan().SequenceEqual(new byte[] { 0xef, 0xbb, 0xbf })) file.Position = 0;
        using JsonDocument legacy = await JsonDocument.ParseAsync(file, new JsonDocumentOptions
        {
            AllowDuplicateProperties = false, MaxDepth = Json.MaxDepth
        }, cancellationToken).ConfigureAwait(false);
        JsonElement root = legacy.RootElement;
        if (root.ValueKind != JsonValueKind.Object) throw new InvalidDataException("The legacy project must be an object.");
        if (root.TryGetProperty("schema_version", out _))
            return LegacyPlan(PythonPlanContract.Decode(root.GetRawText()));
        if (root.TryGetProperty("version", out _))
        {
            var manifest = root.Deserialize<Manifest>(Json) ?? throw new InvalidDataException("Missing legacy project.");
            if (manifest.ArtworkName is not null) throw new InvalidDataException("Legacy JSON cannot reference external artwork.");
            return Restore(manifest, null);
        }
        // Older callers also saved the C# plan directly with default numeric stitch enums.
        var plan = root.Deserialize<EmbroideryPlan>(new JsonSerializerOptions(JsonSerializerDefaults.Web)
        {
            AllowDuplicateProperties = false, MaxDepth = Json.MaxDepth,
            Converters = { new JsonStringEnumConverter() }
        }) ?? throw new InvalidDataException("Missing legacy embroidery plan.");
        return LegacyPlan(plan);
    }

    private static EmbroideryDocument LegacyPlan(EmbroideryPlan plan) => new(DocumentMode.ParametricObject, SourceFormat.Mtheu)
    {
        ObjectPlan = plan
    };

    private static EmbroideryDocument Restore(Manifest manifest, ProjectArtwork? artwork)
    {
        if (manifest.Version != Version || manifest.Layers is null || manifest.Threads is null
            || manifest.Blocks is null || manifest.Warnings is null)
            throw new InvalidDataException("The project manifest version or contents are unsupported.");
        return new(manifest.Mode, manifest.SourceFormat)
        {
            Name = manifest.Name, ObjectPlan = manifest.ObjectPlan, Settings = manifest.Settings, Artwork = artwork,
            Layers = manifest.Layers, Threads = manifest.Threads, Blocks = manifest.Blocks, Hoop = manifest.Hoop,
            Warnings = manifest.Warnings, RegionSettings = manifest.RegionSettings ?? new Dictionary<int, StitchSettings>()
        };
    }

    private static async Task<byte[]> ReadEntryAsync(ZipArchiveEntry entry, int limit, CancellationToken cancellationToken)
    {
        if (entry.Length <= 0 || entry.Length > limit || entry.CompressedLength > ArchiveLimit)
            throw new InvalidDataException("The expanded project entry exceeds the size limit or is empty.");
        byte[] contents = new byte[(int)entry.Length];
        await using Stream stream = entry.Open();
        await stream.ReadExactlyAsync(contents, cancellationToken).ConfigureAwait(false);
        if (stream.ReadByte() != -1) throw new InvalidDataException("The expanded project entry has an incorrect length.");
        return contents;
    }

    private static async Task WriteAsync(ZipArchive archive, string name, ReadOnlyMemory<byte> data, CancellationToken token)
    {
        ZipArchiveEntry entry = archive.CreateEntry(name, CompressionLevel.Optimal);
        entry.LastWriteTime = new DateTimeOffset(1980, 1, 1, 0, 0, 0, TimeSpan.Zero);
        await using Stream stream = entry.Open();
        await stream.WriteAsync(data, token).ConfigureAwait(false);
    }

    private static void ValidateArtwork(string name, long length)
    {
        if (length <= 0 || length > ArtworkLimit || string.IsNullOrWhiteSpace(name) || name.Length > 255
            || name is "." or ".." || name.EndsWith('.') || name.EndsWith(' ')
            || name.Any(character => char.IsControl(character) || "<>:\"/\\|?*".Contains(character))
            || !FormatCapabilities.IsArtwork(name))
            throw new InvalidDataException("The embedded artwork name or size is invalid.");
    }

    private static void ValidatePath(string path)
    {
        if (!string.Equals(Path.GetExtension(path), ".mtheu", StringComparison.OrdinalIgnoreCase))
            throw new ArgumentException("A project path must use .mtheu.", nameof(path));
    }

    private readonly record struct DestinationStamp(long Length, DateTime LastWrite, DateTime Created);

    private static DestinationStamp? CheckDestination(string path, bool overwrite)
    {
        try
        {
            FileAttributes attributes = File.GetAttributes(path);
            if (!overwrite || (attributes & (FileAttributes.Directory | FileAttributes.ReparsePoint | FileAttributes.Device)) != 0)
                throw new IOException("The project destination already exists or is unsafe to replace.");
            var file = new FileInfo(path);
            return new(file.Length, file.LastWriteTimeUtc, file.CreationTimeUtc);
        }
        catch (FileNotFoundException) { return null; }
    }
}
