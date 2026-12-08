using System.Buffers.Binary;
using System.Diagnostics;
using System.Text;
using System.Text.Json;

namespace MauTheu.Infrastructure;

internal sealed record WorkerErrorPayload(
    string Code,
    string Message,
    JsonElement Parameters,
    IReadOnlyList<string> Warnings);

internal sealed record WorkerResponseEnvelope(
    int ProtocolVersion,
    string Id,
    bool Ok,
    JsonElement Result,
    WorkerErrorPayload? Error);

internal static class PythonWorkerFrameProtocol
{
    public const int ProtocolVersion = 1;
    public const int HeaderSize = 8;
    public const int DefaultMaxStaleFrames = 8;
    private static readonly byte[] Magic = "MTW1"u8.ToArray();
    private static readonly UTF8Encoding StrictUtf8 = new(encoderShouldEmitUTF8Identifier: false, throwOnInvalidBytes: true);

    public static async Task WriteFrameAsync(
        Stream stream,
        ReadOnlyMemory<byte> payload,
        int maxFrameBytes,
        CancellationToken cancellationToken)
    {
        if (payload.Length == 0 || payload.Length > maxFrameBytes)
            throw new InvalidDataException($"Outbound frame size {payload.Length} exceeds bounds 1..{maxFrameBytes}.");

        byte[] header = new byte[HeaderSize];
        Magic.CopyTo(header, 0);
        BinaryPrimitives.WriteUInt32BigEndian(header.AsSpan(4, 4), (uint)payload.Length);

        await stream.WriteAsync(header, cancellationToken).ConfigureAwait(false);
        await stream.WriteAsync(payload, cancellationToken).ConfigureAwait(false);
        await stream.FlushAsync(cancellationToken).ConfigureAwait(false);
    }

    public static async Task<byte[]?> ReadFrameAsync(
        Stream stream,
        int maxFrameBytes,
        CancellationToken cancellationToken)
    {
        byte[] header = new byte[HeaderSize];
        int first = await stream.ReadAsync(header.AsMemory(0, 1), cancellationToken).ConfigureAwait(false);
        if (first == 0)
            return null;

        await ReadExactAsync(stream, header.AsMemory(1, HeaderSize - 1), cancellationToken).ConfigureAwait(false);
        if (!header.AsSpan(0, 4).SequenceEqual(Magic))
            throw new InvalidDataException("Invalid persistent worker protocol magic.");

        uint length = BinaryPrimitives.ReadUInt32BigEndian(header.AsSpan(4, 4));
        if (length == 0 || length > (uint)maxFrameBytes)
            throw new InvalidDataException($"Inbound frame size {length} is outside bounds 1..{maxFrameBytes}.");

        byte[] payload = new byte[(int)length];
        await ReadExactAsync(stream, payload, cancellationToken).ConfigureAwait(false);
        // Validate strict UTF-8 encoding before JSON parsing.
        _ = StrictUtf8.GetCharCount(payload);
        return payload;
    }

    public static async Task<WorkerResponseEnvelope> ReadResponseForIdAsync(
        Stream stream,
        string expectedId,
        int maxFrameBytes,
        CancellationToken cancellationToken,
        int maxStaleFrames = DefaultMaxStaleFrames)
    {
        int dropped = 0;
        while (true)
        {
            byte[]? payload = await ReadFrameAsync(stream, maxFrameBytes, cancellationToken).ConfigureAwait(false);
            if (payload is null)
                throw new EndOfStreamException("The persistent Python worker closed stdout before replying.");

            WorkerResponseEnvelope envelope = ParseResponse(payload);
            if (envelope.ProtocolVersion != ProtocolVersion)
                throw new InvalidDataException($"Unsupported persistent worker protocol version {envelope.ProtocolVersion}.");

            if (string.Equals(envelope.Id, expectedId, StringComparison.Ordinal))
                return envelope;

            dropped++;
            Trace.TraceWarning("Dropping stale worker response id={0} while awaiting id={1}.", envelope.Id, expectedId);
            if (dropped > maxStaleFrames)
                throw new InvalidDataException("Too many stale responses from the persistent Python worker.");
        }
    }

    public static WorkerResponseEnvelope ParseResponse(ReadOnlyMemory<byte> payload)
    {
        using JsonDocument document = JsonDocument.Parse(payload, new JsonDocumentOptions
        {
            AllowTrailingCommas = false,
            CommentHandling = JsonCommentHandling.Disallow,
            MaxDepth = 64
        });
        JsonElement root = document.RootElement;
        if (root.ValueKind != JsonValueKind.Object)
            throw new InvalidDataException("Worker response envelope must be a JSON object.");

        if (!root.TryGetProperty("protocol_version", out JsonElement versionEl) || !versionEl.TryGetInt32(out int version))
            throw new InvalidDataException("Worker response is missing protocol_version.");
        if (!root.TryGetProperty("id", out JsonElement idEl) || idEl.ValueKind != JsonValueKind.String
            || string.IsNullOrWhiteSpace(idEl.GetString()))
            throw new InvalidDataException("Worker response is missing a valid id.");
        if (!root.TryGetProperty("ok", out JsonElement okEl) || okEl.ValueKind is not (JsonValueKind.True or JsonValueKind.False))
            throw new InvalidDataException("Worker response is missing boolean ok.");

        bool ok = okEl.GetBoolean();
        string id = idEl.GetString()!;
        if (ok)
        {
            JsonElement result = root.TryGetProperty("result", out JsonElement resEl)
                ? resEl.Clone()
                : EmptyObject();
            return new WorkerResponseEnvelope(version, id, true, result, null);
        }

        if (!root.TryGetProperty("error", out JsonElement errEl) || errEl.ValueKind != JsonValueKind.Object)
            throw new InvalidDataException("Failed worker response is missing error object.");

        string code = errEl.TryGetProperty("code", out JsonElement codeEl) && codeEl.ValueKind == JsonValueKind.String
            ? codeEl.GetString() ?? "worker_error"
            : "worker_error";
        string message = errEl.TryGetProperty("message", out JsonElement msgEl) && msgEl.ValueKind == JsonValueKind.String
            ? msgEl.GetString() ?? ""
            : "";
        JsonElement parameters = errEl.TryGetProperty("parameters", out JsonElement paramEl)
            && paramEl.ValueKind == JsonValueKind.Object
            ? paramEl.Clone()
            : EmptyObject();
        List<string> warnings = [];
        if (errEl.TryGetProperty("warnings", out JsonElement warnEl) && warnEl.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement item in warnEl.EnumerateArray())
            {
                if (item.ValueKind == JsonValueKind.String && item.GetString() is { } text)
                    warnings.Add(text);
            }
        }
        return new WorkerResponseEnvelope(version, id, false, EmptyObject(),
            new WorkerErrorPayload(code, message, parameters, warnings));
    }

    private static async Task ReadExactAsync(Stream stream, Memory<byte> buffer, CancellationToken cancellationToken)
    {
        int offset = 0;
        while (offset < buffer.Length)
        {
            int read = await stream.ReadAsync(buffer[offset..], cancellationToken).ConfigureAwait(false);
            if (read == 0)
                throw new EndOfStreamException("Unexpected EOF while reading framed message.");
            offset += read;
        }
    }

    private static JsonElement EmptyObject()
    {
        using JsonDocument doc = JsonDocument.Parse("{}");
        return doc.RootElement.Clone();
    }
}
