using System.Text.Json;
using System.Text.Json.Nodes;
using MauTheu.Application;

namespace MauTheu.Infrastructure;

internal static class StitchPhaseTraceContract
{
    public static string WithIncludePhaseTrace(string encodedReviewJson)
    {
        JsonObject root = JsonNode.Parse(encodedReviewJson)?.AsObject()
            ?? throw new InvalidDataException("Encoded review payload must be a JSON object.");
        root["include_phase_trace"] = true;
        return root.ToJsonString();
    }

    public static StitchPhaseTrace? DecodeOptional(JsonElement receiptRoot)
    {
        if (!receiptRoot.TryGetProperty("stitch_phase_trace", out JsonElement traceEl)
            || traceEl.ValueKind == JsonValueKind.Null)
            return null;

        if (traceEl.ValueKind != JsonValueKind.Object)
            throw new InvalidDataException("stitch_phase_trace must be a JSON object.");

        if (!traceEl.TryGetProperty("version", out JsonElement versionEl)
            || !versionEl.TryGetInt32(out int version)
            || version != StitchPhaseAligner.SupportedTraceVersion)
            throw new InvalidDataException("Unsupported stitch_phase_trace version.");

        if (!traceEl.TryGetProperty("units_per_mm", out JsonElement unitsEl)
            || !unitsEl.TryGetInt32(out int unitsPerMm)
            || unitsPerMm != StitchPhaseAligner.ExpectedUnitsPerMm)
            throw new InvalidDataException("Unsupported stitch_phase_trace units_per_mm.");

        if (!traceEl.TryGetProperty("entries", out JsonElement entriesEl)
            || entriesEl.ValueKind != JsonValueKind.Array)
            throw new InvalidDataException("stitch_phase_trace is missing entries array.");

        List<EmittedStitchPhaseEntry> entries = new(entriesEl.GetArrayLength());
        foreach (JsonElement item in entriesEl.EnumerateArray())
        {
            if (item.ValueKind != JsonValueKind.Array || item.GetArrayLength() != 4)
                throw new InvalidDataException("Invalid stitch_phase_trace entry.");
            if (!item[0].TryGetInt32(out int blockIndex) || blockIndex < 0
                || !item[1].TryGetInt32(out int xUnits)
                || !item[2].TryGetInt32(out int yUnits)
                || item[3].ValueKind != JsonValueKind.String)
                throw new InvalidDataException("Invalid stitch_phase_trace entry field.");

            StitchPhaseTag phase = item[3].GetString() switch
            {
                "U" => StitchPhaseTag.Underlay,
                "C" => StitchPhaseTag.Cover,
                "?" => StitchPhaseTag.Unknown,
                _ => throw new InvalidDataException("Unknown stitch_phase_trace phase tag.")
            };
            entries.Add(new EmittedStitchPhaseEntry(blockIndex, xUnits, yUnits, phase));
        }

        return new StitchPhaseTrace(version, unitsPerMm, entries.AsReadOnly());
    }
}
