using System.Globalization;
using System.Text;
using System.Xml;
using MauTheu.Domain;

namespace MauTheu.Application;

public static class PeOutlineExport
{
    private const string Svg = "http://www.w3.org/2000/svg";

    public static void Write(EmbroideryPlan plan, string destination)
    {
        using XmlWriter writer = XmlWriter.Create(destination, new XmlWriterSettings { Indent = true });
        writer.WriteStartElement("svg", Svg);
        writer.WriteAttributeString("width", Number(plan.WidthMm) + "mm");
        writer.WriteAttributeString("height", Number(plan.HeightMm) + "mm");
        writer.WriteAttributeString("viewBox", $"0 0 {Number(plan.WidthMm)} {Number(plan.HeightMm)}");
        foreach (EmbroideryShape shape in plan.Shapes)
        {
            bool run = shape.Stitch == StitchKind.Run;
            StringBuilder path = new();
            AppendLoop(path, shape.Outline, close: !run);
            foreach (var hole in shape.Holes)
                AppendLoop(path, hole, close: true);

            writer.WriteStartElement("path", Svg);
            writer.WriteAttributeString("fill", run ? "none" : shape.ThreadColor);
            writer.WriteAttributeString("stroke", run ? shape.ThreadColor : "none");
            writer.WriteAttributeString("fill-rule", "evenodd");
            writer.WriteAttributeString("d", path.ToString());
            writer.WriteEndElement();
        }
        writer.WriteEndElement();

        void AppendLoop(StringBuilder path, IReadOnlyList<DesignPoint> points, bool close)
        {
            path.Append("M ");
            foreach (DesignPoint point in points)
                path.Append(Number(point.X + plan.WidthMm / 2)).Append(' ')
                    .Append(Number(point.Y + plan.HeightMm / 2)).Append(' ');
            if (close) path.Append("Z ");
        }
    }

    private static string Number(float value) => value.ToString("0.###", CultureInfo.InvariantCulture);
}
