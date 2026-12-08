using MauTheu.Desktop.Playback;
using MauTheu.Domain;
using SkiaSharp;

namespace MauTheu.Desktop.Rendering;

/// <summary>Reuses world-space meshes across viewport changes and rebuilds only the current tape prefix.</summary>
internal sealed class StitchMesh : IDisposable
{
    private const int CommandsPerBatch = 512;
    private const float ThreadRadius = 0.19f;
    private const int Rows = 5;
    private const int Columns = 4;
    private const int VerticesPerStitch = Rows * Columns;
    private const int IndicesPerStitch = (Rows - 1) * (Columns - 1) * 6;
    private static readonly float[] CrossSection = [-1.16f, -0.78f, 0.22f, 0.82f, 1.16f];
    private static readonly float[] Lighting = [0.61f, 0.61f, 1.43f, 0.93f, 0.93f];
    private static readonly byte[] Opacities = [0, 255, 255, 255, 0];
    private static readonly ushort[] Triangles = BuildIndices();

    private readonly StitchTimeline timeline;
    private readonly SKColor[] colors;
    private readonly Batch[] batches;
    private int partialEnd = -1;
    private Batch? partial;

    public StitchMesh(StitchTimeline timeline)
    {
        this.timeline = timeline;
        colors = timeline.Threads.Select(thread => SKColor.TryParse(thread.Rgb ?? thread.DisplayRgb, out SKColor rgb)
            ? rgb : new SKColor(132, 144, 164)).ToArray();
        batches = new Batch[(timeline.CommandCount + CommandsPerBatch - 1) / CommandsPerBatch];
        for (int index = 0; index < batches.Length; index++)
        {
            int start = index * CommandsPerBatch;
            int end = Math.Min(start + CommandsPerBatch, timeline.CommandCount);
            batches[index] = Describe(start, end);
        }
    }

    public void Draw(SKCanvas canvas, SKRect clip, int end, bool travel, float pixel,
        CanvasPalette palette, SKPaint paint)
    {
        if (partialEnd != end)
        {
            partial?.Dispose();
            partial = null;
            partialEnd = end;
        }

        paint.Style = SKPaintStyle.Fill;
        paint.Color = SKColors.White;
        foreach (Batch batch in VisiblePrefix(end))
        {
            if (!batch.SewnBounds.IntersectsWith(clip)) continue;
            if (!batch.MeshPrepared)
            {
                batch.Mesh = Tessellate(batch);
                batch.MeshPrepared = true;
            }
            if (batch.Mesh is not null)
                canvas.DrawVertices(batch.Mesh, SKBlendMode.Modulate, paint);
        }

        if (!travel) return;
        SKRect travelClip = GeometryBounds.Inflate(clip, 4 * pixel);
        using var dash = SKPathEffect.CreateDash([5 * pixel, 4 * pixel], 0);
        paint.Style = SKPaintStyle.Stroke;
        paint.StrokeWidth = 1.5f * pixel;
        paint.PathEffect = dash;
        paint.Color = palette.Travel;
        foreach (Batch batch in VisiblePrefix(end))
        {
            if (!batch.TravelBounds.IntersectsWith(travelClip)) continue;
            batch.Travel ??= BuildTravel(batch.Start, batch.End);
            canvas.DrawPath(batch.Travel.Jumps, paint);
        }

        paint.PathEffect = null;
        paint.StrokeCap = SKStrokeCap.Round;
        paint.Color = palette.Trim;
        paint.StrokeWidth = 5 * pixel;
        foreach (Batch batch in VisiblePrefix(end))
        {
            if (batch.Travel is { Trims.Length: > 0 } events && batch.TravelBounds.IntersectsWith(travelClip))
                canvas.DrawPoints(SKPointMode.Points, events.Trims, paint);
        }
        paint.StrokeCap = SKStrokeCap.Butt;
    }

    private IEnumerable<Batch> VisiblePrefix(int end)
    {
        foreach (Batch batch in batches)
        {
            if (batch.Start >= end) yield break;
            if (batch.End <= end) yield return batch;
            else yield return partial ??= Describe(batch.Start, end);
        }
    }

    private Batch Describe(int start, int end)
    {
        SKRect sewn = SKRect.Empty;
        SKRect travel = SKRect.Empty;
        int segments = 0;
        for (int index = start; index < end; index++)
        {
            TimelineCommand command = timeline.Commands[index];
            var bounds = GeometryBounds.Segment(command.From, command.To, ThreadRadius * 1.16f);
            if (command.Command == StitchCommand.Stitch && command.From != command.To)
            {
                sewn = GeometryBounds.Include(sewn, bounds);
                segments++;
            }
            else if (command.Command is StitchCommand.Jump or StitchCommand.Trim)
                travel = GeometryBounds.Include(travel, bounds);
        }
        return new(start, end, sewn, travel, segments);
    }

    private SKVertices? Tessellate(Batch batch)
    {
        if (batch.Segments == 0) return null;
        var positions = new SKPoint[batch.Segments * VerticesPerStitch];
        var shades = new SKColor[positions.Length];
        int vertex = 0;
        for (int index = batch.Start; index < batch.End; index++)
        {
            TimelineCommand command = timeline.Commands[index];
            if (command.Command != StitchCommand.Stitch || command.From == command.To) continue;
            AddThread(positions, shades, vertex, command, colors[command.ThreadIndex]);
            vertex += VerticesPerStitch;
        }
        ushort[] indices = batch.Segments == CommandsPerBatch ? Triangles : Triangles[..(batch.Segments * IndicesPerStitch)];
        return SKVertices.CreateCopy(SKVertexMode.Triangles, positions, null, shades, indices);
    }

    private static void AddThread(SKPoint[] positions, SKColor[] shades, int vertex, TimelineCommand command, SKColor rgb)
    {
        var start = ToPoint(command.From);
        // Calculate the delta before converting absolute coordinates to floats.
        float dx = (float)(command.To.XMm - command.From.XMm);
        float dy = (float)(command.To.YMm - command.From.YMm);
        float length = MathF.Sqrt(dx * dx + dy * dy);
        float ux = dx / length;
        float uy = dy / length;
        float nx = -uy;
        float ny = ux;
        // The highlight remains on the same physical side when the machine reverses direction.
        float light = nx * -0.5f - ny * 0.866f;
        if (light < 0) { nx = -nx; ny = -ny; }
        float sheen = 0.82f + 0.18f * MathF.Abs(light);
        float cap = Math.Min(0.17f, length * 0.32f);
        // Only verified provenance can alter the appearance of underlay.
        float phaseLight = command.Phase == StitchPhase.Underlay ? 0.83f : 1;
        for (int column = 0; column < Columns; column++)
        {
            float along = column switch { 0 => 0, 1 => cap, 2 => length - cap, _ => length };
            bool endpoint = column == 0 || column == Columns - 1;
            float width = endpoint ? ThreadRadius * 0.52f : ThreadRadius;
            float depth = (endpoint ? 0.54f : sheen) * phaseLight;
            for (int row = 0; row < Rows; row++, vertex++)
            {
                float offset = CrossSection[row] * width;
                positions[vertex] = new(start.X + ux * along + nx * offset, start.Y + uy * along + ny * offset);
                shades[vertex] = Shade(rgb, Lighting[row] * depth, Opacities[row]);
            }
        }
    }

    private static SKColor Shade(SKColor rgb, float light, byte opacity)
    {
        byte Channel(byte value) => (byte)Math.Clamp(MathF.Round(light <= 1 ? value * light
            : value + (255 - value) * (light - 1) * 0.46f), 0, 255);
        return new(Channel(rgb.Red), Channel(rgb.Green), Channel(rgb.Blue), opacity);
    }

    private TravelGeometry BuildTravel(int start, int end)
    {
        var jumps = new SKPath();
        var trims = new List<SKPoint>();
        for (int index = start; index < end; index++)
        {
            TimelineCommand command = timeline.Commands[index];
            if (command.Command == StitchCommand.Jump && command.From != command.To)
            {
                jumps.MoveTo(ToPoint(command.From));
                jumps.LineTo(ToPoint(command.To));
            }
            else if (command.Command == StitchCommand.Trim)
                trims.Add(ToPoint(command.To));
        }
        return new(jumps, trims.ToArray());
    }

    private static SKPoint ToPoint(StitchPosition position) => new((float)position.XMm, (float)position.YMm);

    private static ushort[] BuildIndices()
    {
        var indices = new ushort[CommandsPerBatch * IndicesPerStitch];
        int index = 0;
        for (int segment = 0; segment < CommandsPerBatch; segment++)
        for (int column = 0; column + 1 < Columns; column++)
        for (int row = 0; row + 1 < Rows; row++)
        {
            int a = segment * VerticesPerStitch + column * Rows + row;
            indices[index++] = (ushort)a;
            indices[index++] = (ushort)(a + 1);
            indices[index++] = (ushort)(a + Rows);
            indices[index++] = (ushort)(a + 1);
            indices[index++] = (ushort)(a + Rows + 1);
            indices[index++] = (ushort)(a + Rows);
        }
        return indices;
    }

    public void Dispose()
    {
        partial?.Dispose();
        foreach (Batch batch in batches) batch.Dispose();
    }

    private sealed record TravelGeometry(SKPath Jumps, SKPoint[] Trims);

    private sealed record Batch(int Start, int End, SKRect SewnBounds, SKRect TravelBounds, int Segments) : IDisposable
    {
        public bool MeshPrepared { get; set; }
        public SKVertices? Mesh { get; set; }
        public TravelGeometry? Travel { get; set; }

        public void Dispose()
        {
            Mesh?.Dispose();
            Travel?.Jumps.Dispose();
        }
    }
}
