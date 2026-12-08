using System.Buffers.Binary;
using System.Globalization;
using System.Text;
using System.Text.Json;
using MauTheu.Application;
using MauTheu.Domain;
using MauTheu.Infrastructure;
using Xunit;

namespace MauTheu.Tests;

public sealed class DesktopRuntimeProtocolTests
{
    [Fact]
    public async Task FrameProtocolRoundTripsUtf8JsonWithUnicodePaths()
    {
        using MemoryStream stream = new();
        byte[] payload = JsonSerializer.SerializeToUtf8Bytes(new
        {
            protocol_version = 1,
            id = "42",
            ok = true,
            result = new { path = "thư mục mẫu/ảnh thêu.png", width_mm = 80.25 }
        });

        await PythonWorkerFrameProtocol.WriteFrameAsync(stream, payload, 1024 * 1024, CancellationToken.None);
        stream.Position = 0;

        WorkerResponseEnvelope envelope = await PythonWorkerFrameProtocol.ReadResponseForIdAsync(
            stream, "42", 1024 * 1024, CancellationToken.None);

        Assert.Equal(1, envelope.ProtocolVersion);
        Assert.Equal("42", envelope.Id);
        Assert.True(envelope.Ok);
        Assert.Equal("thư mục mẫu/ảnh thêu.png", envelope.Result.GetProperty("path").GetString());
        Assert.Equal(80.25, envelope.Result.GetProperty("width_mm").GetDouble(), 3);
    }

    [Fact]
    public async Task FrameProtocolDropsStaleResponsesUntilMatchingIdArrives()
    {
        using MemoryStream stream = new();
        await WriteResponseAsync(stream, "1", ok: true, new { seq = 1 });
        await WriteResponseAsync(stream, "2", ok: false, errorCode: "stale_error");
        await WriteResponseAsync(stream, "3", ok: true, new { seq = 3 });
        stream.Position = 0;

        WorkerResponseEnvelope reply = await PythonWorkerFrameProtocol.ReadResponseForIdAsync(
            stream, "3", 1024 * 1024, CancellationToken.None);

        Assert.Equal("3", reply.Id);
        Assert.True(reply.Ok);
        Assert.Equal(3, reply.Result.GetProperty("seq").GetInt32());
    }

    [Fact]
    public async Task FrameProtocolRejectsExcessiveStaleResponses()
    {
        using MemoryStream stream = new();
        for (int i = 1; i <= 4; i++)
            await WriteResponseAsync(stream, i.ToString(CultureInfo.InvariantCulture), ok: true, new { seq = i });
        stream.Position = 0;

        await Assert.ThrowsAsync<InvalidDataException>(() =>
            PythonWorkerFrameProtocol.ReadResponseForIdAsync(
                stream, "99", 1024 * 1024, CancellationToken.None, maxStaleFrames: 2));
    }

    [Fact]
    public async Task FrameProtocolRejectsInvalidMagicZeroLengthOversizedTruncatedAndBadUtf8()
    {
        // Bad magic
        using (MemoryStream badMagic = new("NOPE\0\0\0\x02{}"u8.ToArray()))
            await Assert.ThrowsAsync<InvalidDataException>(() =>
                PythonWorkerFrameProtocol.ReadFrameAsync(badMagic, 1024, CancellationToken.None));

        // Zero length
        byte[] zeroLen = new byte[8];
        "MTW1"u8.CopyTo(zeroLen);
        using (MemoryStream zeroStream = new(zeroLen))
            await Assert.ThrowsAsync<InvalidDataException>(() =>
                PythonWorkerFrameProtocol.ReadFrameAsync(zeroStream, 1024, CancellationToken.None));

        // Oversized
        byte[] oversized = new byte[12];
        "MTW1"u8.CopyTo(oversized);
        BinaryPrimitives.WriteUInt32BigEndian(oversized.AsSpan(4, 4), 2048);
        using (MemoryStream overStream = new(oversized))
            await Assert.ThrowsAsync<InvalidDataException>(() =>
                PythonWorkerFrameProtocol.ReadFrameAsync(overStream, 1024, CancellationToken.None));

        // Truncated payload
        byte[] truncated = new byte[10];
        "MTW1"u8.CopyTo(truncated);
        BinaryPrimitives.WriteUInt32BigEndian(truncated.AsSpan(4, 4), 20);
        using (MemoryStream truncStream = new(truncated))
            await Assert.ThrowsAsync<EndOfStreamException>(() =>
                PythonWorkerFrameProtocol.ReadFrameAsync(truncStream, 1024, CancellationToken.None));

        // Invalid UTF-8 bytes
        byte[] invalidUtf8 = new byte[11];
        "MTW1"u8.CopyTo(invalidUtf8);
        BinaryPrimitives.WriteUInt32BigEndian(invalidUtf8.AsSpan(4, 4), 3);
        invalidUtf8[8] = 0xFF;
        invalidUtf8[9] = 0xFE;
        invalidUtf8[10] = 0xFD;
        using (MemoryStream utf8Stream = new(invalidUtf8))
            await Assert.ThrowsAsync<DecoderFallbackException>(() =>
                PythonWorkerFrameProtocol.ReadFrameAsync(utf8Stream, 1024, CancellationToken.None));

        // Clean EOF returns null
        using (MemoryStream eofStream = new())
            Assert.Null(await PythonWorkerFrameProtocol.ReadFrameAsync(eofStream, 1024, CancellationToken.None));
    }

    [Fact]
    public async Task FrameProtocolRejectsUnsupportedProtocolVersion()
    {
        using MemoryStream stream = new();
        byte[] payload = JsonSerializer.SerializeToUtf8Bytes(new
        {
            protocol_version = 99,
            id = "1",
            ok = true,
            result = new { }
        });
        await PythonWorkerFrameProtocol.WriteFrameAsync(stream, payload, 1024 * 1024, CancellationToken.None);
        stream.Position = 0;

        await Assert.ThrowsAsync<InvalidDataException>(() =>
            PythonWorkerFrameProtocol.ReadResponseForIdAsync(stream, "1", 1024 * 1024, CancellationToken.None));
    }

    [Fact]
    public void RequestSerializationUsesInvariantDecimalsUnderVietnameseCulture()
    {
        CultureInfo previous = CultureInfo.CurrentCulture;
        try
        {
            CultureInfo.CurrentCulture = CultureInfo.GetCultureInfo("vi-VN");
            string encoded = JsonSerializer.Serialize(new
            {
                width_mm = 80.5m,
                seam_overlap_mm = 0.45m,
                fill_angle = 35.25m
            });
            Assert.Contains("80.5", encoded, StringComparison.Ordinal);
            Assert.Contains("0.45", encoded, StringComparison.Ordinal);
            Assert.Contains("35.25", encoded, StringComparison.Ordinal);
            Assert.DoesNotContain("80,5", encoded, StringComparison.Ordinal);
        }
        finally
        {
            CultureInfo.CurrentCulture = previous;
        }
    }

    [Fact]
    public void CleanArchitectureAssembliesHaveNoUiOrWinFormsReferences()
    {
        string[] forbiddenForDomainAndApp = ["System.Windows.Forms", "Avalonia", "SkiaSharp", "MauTheu.Infrastructure"];
        foreach (Type marker in new[] { typeof(EmbroideryDocument), typeof(ObjectStitchTapeService) })
        {
            string[] refs = marker.Assembly.GetReferencedAssemblies().Select(a => a.Name ?? "").ToArray();
            foreach (string banned in forbiddenForDomainAndApp)
                Assert.DoesNotContain(refs, name => name.StartsWith(banned, StringComparison.OrdinalIgnoreCase));
        }

        string[] infraRefs = typeof(PersistentPythonWorker).Assembly.GetReferencedAssemblies()
            .Select(a => a.Name ?? "").ToArray();
        Assert.DoesNotContain(infraRefs, name => name.StartsWith("System.Windows.Forms", StringComparison.OrdinalIgnoreCase));
        Assert.DoesNotContain(infraRefs, name => name.StartsWith("Avalonia", StringComparison.OrdinalIgnoreCase));
        Assert.DoesNotContain(infraRefs, name => name.StartsWith("SkiaSharp", StringComparison.OrdinalIgnoreCase));
    }

    private static Task WriteResponseAsync(Stream stream, string id, bool ok, object? result = null, string? errorCode = null)
    {
        byte[] payload = ok
            ? JsonSerializer.SerializeToUtf8Bytes(new { protocol_version = 1, id, ok = true, result = result ?? new { } })
            : JsonSerializer.SerializeToUtf8Bytes(new
            {
                protocol_version = 1,
                id,
                ok = false,
                error = new { code = errorCode ?? "err", message = "failed", parameters = new { }, warnings = Array.Empty<string>() }
            });
        return PythonWorkerFrameProtocol.WriteFrameAsync(stream, payload, 1024 * 1024, CancellationToken.None);
    }
}
