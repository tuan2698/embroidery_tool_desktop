using System.Text.Json;
using System.Text.Json.Serialization;
using MauTheu.Application;
using MauTheu.Domain;

namespace MauTheu.Infrastructure;

public sealed class PersistentPythonEmbroideryCodec : IEmbroideryFileCodec
{
    private const int Version = 1;
    private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web)
    {
        DefaultIgnoreCondition = JsonIgnoreCondition.WhenWritingNull,
        AllowDuplicateProperties = false
    };

    private sealed record Request(int Version, string Command, string? Path, WireDocument? Document, object? Options);
    private sealed record Response(int Version, bool Ok, string? ErrorCode, string? Error, string[]? Warnings,
        WireDocument? Document, string[]? OutputPaths, WireEstimate? Estimate, ThreadMatch[]? Matches);
    private sealed record WireDocument(string SourceFormat, WireThread[] Threads, WireBlock[] Blocks,
        EmbroideryHoop? Hoop, decimal[]? BoundsMm);
    private sealed record WireThread(string? Rgb, string? Brand, string? Number, string? Name, string? Provenance, int? PaletteIndex);
    private sealed record WireBlock(int Thread, WireCommand[] Commands, decimal[]? Entry);
    private sealed record WireCommand(string Cmd, decimal X, decimal Y, int? Needle);
    private sealed record WireEstimate(WireRegion[] Regions);
    private sealed record WireRegion(string StitchKind, WireGeometry Geometry, EstimatedStitchSettings Settings);
    private sealed record WireGeometry(decimal[][][] Paths, decimal[][][] Rings);

    private readonly PersistentPythonWorker worker;
    private readonly PythonEmbroideryCodec? fallback;

    public PersistentPythonEmbroideryCodec(PersistentPythonWorker worker, PythonEmbroideryCodec? fallback = null)
    {
        this.worker = worker ?? throw new ArgumentNullException(nameof(worker));
        this.fallback = fallback ?? (worker.Options.EnableOneShotFallback
            ? new PythonEmbroideryCodec(worker.Options.RunnerDirectory, worker.Options.PythonExecutable)
            : null);
    }

    public async Task<EmbroideryDocument> ImportAsync(string path, CancellationToken cancellationToken)
    {
        string fullPath = Path.GetFullPath(path);
        Response reply;
        try
        {
            reply = await ExecuteWorkerCodecAsync(
                new(Version, "import", fullPath, null, null),
                WorkerOperationMode.ReadOnly,
                cancellationToken).ConfigureAwait(false);
        }
        catch (WorkerTransportException) when (fallback is not null)
        {
            return await fallback.ImportAsync(path, cancellationToken).ConfigureAwait(false);
        }

        WireDocument source = reply.Document ?? throw new InvalidDataException("The codec returned no document.");
        SourceFormat format = FormatCapabilities.FromPath(fullPath);
        if (!string.Equals(source.SourceFormat, format.ToString(), StringComparison.OrdinalIgnoreCase)
            || source.Threads is null || source.Blocks is null)
            throw new InvalidDataException("The codec document is incomplete or has the wrong source format.");
        FormatCapabilities capabilities = FormatCapabilities.For(format);
        EmbroideryDocument document = new(capabilities.Mode, format)
        {
            Name = Path.GetFileNameWithoutExtension(path),
            Hoop = source.Hoop,
            Warnings = reply.Warnings ?? [],
            Threads = source.Threads.Select(thread => DecodeThread(thread, capabilities)).ToArray(),
            Blocks = source.Blocks.Select(DecodeBlock).ToArray()
        };
        DocumentEdits.Validate(document);
        return document;
    }

    public async Task<CodecOutput> ExportAsync(EmbroideryDocument document, string path, MachineExportOptions options,
        CancellationToken cancellationToken)
    {
        Request request = new(Version, "export", Path.GetFullPath(path), Encode(document), new
        {
            options.AllowLossy,
            options.PesVersion,
            Sidecar = options.Sidecar.ToString().ToLowerInvariant(),
            options.Hoop,
            options.Overwrite
        });
        try
        {
            Response reply = await ExecuteWorkerCodecAsync(request, WorkerOperationMode.SideEffectful, cancellationToken)
                .ConfigureAwait(false);
            return Output(reply);
        }
        catch (WorkerTransportException error) when (!error.Dispatched && fallback is not null)
        {
            return await fallback.ExportAsync(document, path, options, cancellationToken).ConfigureAwait(false);
        }
    }

    public async Task<RedigitizeEstimate> RedigitizeAsync(EmbroideryDocument document, int blockIndex,
        CancellationToken cancellationToken)
    {
        Request request = new(Version, "redigitize", null, Encode(document), new { BlockIndex = blockIndex });
        try
        {
            Response reply = await ExecuteWorkerCodecAsync(request, WorkerOperationMode.ReadOnly, cancellationToken)
                .ConfigureAwait(false);
            WireEstimate estimate = reply.Estimate ?? throw new InvalidDataException("The codec returned no geometry estimate.");
            return new(estimate.Regions.Select(region => new EstimatedRegion(region.StitchKind switch
            {
                "RUN" => StitchKind.Run,
                "SATIN" => StitchKind.Satin,
                "TATAMI" => StitchKind.Tatami,
                _ => throw new InvalidDataException("The codec estimated an unknown stitch type.")
            }, DecodeGeometry(region.Geometry.Paths), DecodeGeometry(region.Geometry.Rings), region.Settings)).ToArray(),
                reply.Warnings ?? []);
        }
        catch (WorkerTransportException) when (fallback is not null)
        {
            return await fallback.RedigitizeAsync(document, blockIndex, cancellationToken).ConfigureAwait(false);
        }
    }

    public async Task<IReadOnlyList<ThreadMatch>> MatchAsync(string rgb, string brand, string? catalogPath,
        CancellationToken cancellationToken)
    {
        if (!EmbroideryDocument.IsRgb(rgb)) throw new ArgumentException("Use #RRGGBB.", nameof(rgb));
        ArgumentException.ThrowIfNullOrWhiteSpace(brand);
        Request request = new(Version, "match", null, null, new
        {
            Rgb = rgb,
            Brand = brand,
            CatalogPath = catalogPath is null ? null : Path.GetFullPath(catalogPath)
        });
        try
        {
            Response reply = await ExecuteWorkerCodecAsync(request, WorkerOperationMode.ReadOnly, cancellationToken)
                .ConfigureAwait(false);
            return reply.Matches ?? throw new InvalidDataException("The codec returned no match list.");
        }
        catch (WorkerTransportException) when (fallback is not null)
        {
            return await fallback.MatchAsync(rgb, brand, catalogPath, cancellationToken).ConfigureAwait(false);
        }
    }

    public async Task<CodecOutput> ProductionSheetAsync(EmbroideryDocument document, string path,
        CancellationToken cancellationToken)
    {
        Request request = new(Version, "production-sheet", Path.GetFullPath(path), Encode(document), new { Overwrite = false });
        try
        {
            Response reply = await ExecuteWorkerCodecAsync(request, WorkerOperationMode.SideEffectful, cancellationToken)
                .ConfigureAwait(false);
            return Output(reply);
        }
        catch (WorkerTransportException error) when (!error.Dispatched && fallback is not null)
        {
            return await fallback.ProductionSheetAsync(document, path, cancellationToken).ConfigureAwait(false);
        }
    }

    private async Task<Response> ExecuteWorkerCodecAsync(
        Request request,
        WorkerOperationMode mode,
        CancellationToken cancellationToken)
    {
        // Serialize with web camelCase options so Python embroidery_codec.dispatch receives identical field names.
        using JsonDocument payloadDoc = JsonDocument.Parse(JsonSerializer.SerializeToUtf8Bytes(request, Json));
        WorkerCallOutcome outcome;
        try
        {
            outcome = await worker.ExecuteAsync("codec", payloadDoc.RootElement.Clone(), mode, cancellationToken)
                .ConfigureAwait(false);
        }
        catch (TimeoutException error)
        {
            throw new IOException(error.Message, error);
        }

        if (!outcome.Response.Ok)
        {
            WorkerErrorPayload err = outcome.Response.Error!;
            string message = !string.IsNullOrWhiteSpace(err.Message) ? err.Message : outcome.StderrDiagnostics;
            throw new EmbroideryCodecException(message, err.Code, err.Warnings);
        }

        Response response;
        try
        {
            response = JsonSerializer.Deserialize<Response>(outcome.Response.Result.GetRawText(), Json)
                ?? throw new JsonException("Empty codec response.");
        }
        catch (JsonException error)
        {
            throw new InvalidDataException(
                outcome.StderrDiagnostics.Length > 0 ? outcome.StderrDiagnostics : "Invalid response from the embroidery codec.",
                error);
        }

        if (response.Version != Version)
            throw new InvalidDataException("Unsupported embroidery codec version.");
        if (!response.Ok)
            throw new EmbroideryCodecException(response.Error ?? outcome.StderrDiagnostics, response.ErrorCode, response.Warnings ?? []);
        return response;
    }

    private static CodecOutput Output(Response reply) => new(reply.OutputPaths is { Length: > 0 } paths
        ? paths : throw new InvalidDataException("The codec returned no output paths."), reply.Warnings ?? []);

    private static EmbroideryThread DecodeThread(WireThread thread, FormatCapabilities capabilities)
    {
        if (thread is null) throw new InvalidDataException("The codec returned an empty thread.");
        ThreadColorOrigin origin = thread.Rgb is null ? ThreadColorOrigin.Unknown : thread.Provenance switch
        {
            "native_rgb" => ThreadColorOrigin.NativeRgb,
            "native_palette" => ThreadColorOrigin.NativePalette,
            "companion" => ThreadColorOrigin.Companion,
            "assigned" => ThreadColorOrigin.Assigned,
            _ => capabilities.NativeColors switch
            {
                NativeThreadColor.None => ThreadColorOrigin.Companion,
                NativeThreadColor.Palette => ThreadColorOrigin.NativePalette,
                _ => ThreadColorOrigin.Unknown
            }
        };
        return new(thread.Rgb, origin, thread.Brand, thread.Number, thread.Name, PaletteIndex: thread.PaletteIndex);
    }

    private static StitchBlock DecodeBlock(WireBlock block)
    {
        if (block?.Commands is null) throw new InvalidDataException("The codec returned an incomplete stitch block.");
        return new(block.Thread, block.Commands.Select(command => command is null
            ? throw new InvalidDataException("The codec returned an empty stitch command.")
            : new StitchPoint(command.X, command.Y, DecodeCommand(command.Cmd), command.Needle)).ToArray(),
            block.Entry is null ? null : DecodePosition(block.Entry));
    }

    private static StitchPosition DecodePosition(decimal[] position) => position is [var x, var y]
        ? new(x, y) : throw new InvalidDataException("The codec returned an invalid position.");

    private static IReadOnlyList<IReadOnlyList<StitchPosition>> DecodeGeometry(decimal[][][] lines) =>
        lines.Select(line => line.Select(DecodePosition).ToArray()).ToArray();

    private static WireDocument Encode(EmbroideryDocument document)
    {
        DocumentEdits.Validate(document);
        return new(document.SourceFormat.ToString().ToLowerInvariant(),
            document.Threads.Select(thread => new WireThread(thread.Rgb, thread.Brand, thread.Code, thread.Name,
                JsonNamingPolicy.SnakeCaseLower.ConvertName(thread.ColorOrigin.ToString()), thread.PaletteIndex)).ToArray(),
            document.Blocks.Select(block => new WireBlock(block.ThreadIndex, block.Stitches.Select(point =>
                new WireCommand(JsonNamingPolicy.SnakeCaseUpper.ConvertName(point.Command.ToString()),
                    point.XMm, point.YMm, point.Needle)).ToArray(),
                block.Entry is { } entry ? [entry.XMm, entry.YMm] : null)).ToArray(), document.Hoop,
            document.Statistics.BoundsMm is { } bounds ? [bounds.MinXMm, bounds.MinYMm, bounds.MaxXMm, bounds.MaxYMm] : null);
    }

    private static StitchCommand DecodeCommand(string command) => command switch
    {
        "STITCH" => StitchCommand.Stitch,
        "JUMP" => StitchCommand.Jump,
        "TRIM" => StitchCommand.Trim,
        "STOP" => StitchCommand.Stop,
        "COLOR_CHANGE" => StitchCommand.ColorChange,
        "NEEDLE_SET" => StitchCommand.NeedleSet,
        "END" => StitchCommand.End,
        _ => throw new InvalidDataException($"Unsupported machine command: {command}")
    };
}
