using System.Text.Json;
using MauTheu.Domain;

namespace MauTheu.Infrastructure;

internal static class PythonPlanContract
{
    private sealed record WirePlan(int SchemaVersion, float WidthMm, float HeightMm, WireShape?[]? Shapes,
                                   WireRegion?[]? Regions, bool Simplified);
    private sealed record WireShape(int Region, string? Stitch, string? Color, float[][]? Outline,
                                    float[][][]? Holes, float Angle, float[][]? NeedlePath);
    private sealed record WireRegion(int Region, string? Prediction, string? Applied, string? Color, int Shapes,
                                     WireOutline?[]? FillGeometry);
    private sealed record WireOutline(float[][]? Outline, float[][][]? Holes, float Angle);

    private static readonly JsonSerializerOptions JsonOptions = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower
    };

    public static EmbroideryPlan Decode(string json)
    {
        WirePlan? reply = JsonSerializer.Deserialize<WirePlan>(json, JsonOptions);
        if (reply?.SchemaVersion != 1)
            throw new InvalidDataException("Phiên bản kế hoạch thêu không tương thích. Hãy dùng bộ chạy đi kèm.");
        if (!IsDimension(reply.WidthMm) || !IsDimension(reply.HeightMm)
            || reply.Shapes is not { Length: > 0 } shapes || reply.Regions is not { Length: > 0 } regions)
            throw new InvalidDataException("Bộ chạy trả thiếu kích thước hoặc biên dạng.");

        RegionAdvice[] advice = regions.Select(region => region is null
            ? throw new InvalidDataException("Kế hoạch thêu có vùng rỗng.")
            : new RegionAdvice(region.Region, Stitch(region.Prediction),
                region.Applied is null ? null : Stitch(region.Applied), Color(region.Color), region.Shapes)
            {
                FillGeometry = region.FillGeometry?.Select(fill =>
                {
                    if (fill is null || !float.IsFinite(fill.Angle) || fill.Angle is < 0 or >= 180 || fill.Holes is null)
                        throw new InvalidDataException("Biên dạng phủ của vùng không hợp lệ.");
                    return new EmbroideryShape(region.Region, StitchKind.Tatami, Color(region.Color), Points(fill.Outline, 3),
                        fill.Holes.Select(hole => Points(hole, 3)).ToArray(), fill.Angle);
                }).ToArray() ?? []
            }).ToArray();
        if (advice.Any(region => region.Region <= 0 || region.ShapeCount < 0)
            || advice.Select(region => region.Region).Distinct().Count() != advice.Length)
            throw new InvalidDataException("Kế hoạch thêu có số vùng không hợp lệ.");
        Dictionary<int, RegionAdvice> byRegion = advice.ToDictionary(region => region.Region);

        EmbroideryShape[] geometry = shapes.Select(shape =>
        {
            if (shape is null)
                throw new InvalidDataException("Kế hoạch thêu có đối tượng rỗng.");
            StitchKind stitch = Stitch(shape.Stitch);
            if (!byRegion.TryGetValue(shape.Region, out RegionAdvice? region) || region.Applied != stitch
                || !float.IsFinite(shape.Angle) || shape.Angle is < 0 or >= 180 || shape.Holes is null)
                throw new InvalidDataException("Biên dạng thêu không khớp với loại mũi của vùng.");
            IReadOnlyList<DesignPoint> outline = Points(shape.Outline, stitch == StitchKind.Run ? 2 : 3);
            IReadOnlyList<IReadOnlyList<DesignPoint>> holes = Array.AsReadOnly(
                shape.Holes.Select(hole => Points(hole, 3)).ToArray());
            return new EmbroideryShape(shape.Region, stitch, Color(shape.Color), outline, holes, shape.Angle)
            {
                NeedlePath = shape.NeedlePath is { Length: > 0 } ? Points(shape.NeedlePath, 2) : []
            };
        }).ToArray();
        Dictionary<int, int> counts = geometry.GroupBy(shape => shape.Region)
            .ToDictionary(group => group.Key, group => group.Count());
        if (advice.Any(region => region.ShapeCount != counts.GetValueOrDefault(region.Region)))
            throw new InvalidDataException("Số đối tượng thêu trong vùng không khớp với kế hoạch.");
        return new EmbroideryPlan(reply.WidthMm, reply.HeightMm, Array.AsReadOnly(geometry), Array.AsReadOnly(advice))
        {
            Simplified = reply.Simplified
        };
    }

    private static bool IsDimension(float value) => float.IsFinite(value) && value is > 0 and <= 400;

    private static string Color(string? value)
    {
        if (value is not { Length: 7 } || value[0] != '#' || !value.Skip(1).All(Uri.IsHexDigit))
            throw new InvalidDataException("Màu chỉ trong kế hoạch không hợp lệ.");
        return value;
    }

    private static StitchKind Stitch(string? value) => value switch
    {
        "RUN" => StitchKind.Run,
        "SATIN" => StitchKind.Satin,
        "TATAMI" => StitchKind.Tatami,
        _ => throw new InvalidDataException("Bộ chạy trả về loại mũi chưa được hỗ trợ.")
    };

    private static IReadOnlyList<DesignPoint> Points(float[][]? source, int minimum)
    {
        if (source is null || source.Length < minimum
            || source.Any(point => point is not { Length: 2 } || !float.IsFinite(point[0]) || !float.IsFinite(point[1])))
            throw new InvalidDataException("Tọa độ biên dạng trong kế hoạch không hợp lệ.");
        return Array.AsReadOnly(source.Select(point => new DesignPoint(point[0], point[1])).ToArray());
    }
}
