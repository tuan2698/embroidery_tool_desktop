using System.Drawing;
using System.Globalization;
using System.Resources;
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Xml.Linq;
using MauTheu.Application;
using MauTheu.Infrastructure;
using MauTheu.WinForms;
using Xunit;

namespace MauTheu.Tests;

public sealed class PhaseTwoTests
{
    [Fact]
    public void LanguageDefaultsToEnglishAndVietnamesePersists()
    {
        DirectoryInfo temporary = Directory.CreateTempSubdirectory("mau-theu-language-");
        try
        {
            string file = Path.Combine(temporary.FullName, "settings", "language.txt");
            LanguagePreference preference = new(file);
            Assert.Equal("en", preference.Load().Name);
            preference.Save(LanguagePreference.Resolve("vi-VN"));
            Assert.Equal("vi", new LanguagePreference(file).Load().Name);
            preference.Save(LanguagePreference.Resolve("en"));
            Assert.Equal("en", new LanguagePreference(file).Load().Name);
            File.WriteAllText(file, "fr-FR");
            Assert.Equal("en", preference.Load().Name);
            File.WriteAllText(file, "invalid culture!");
            Assert.Equal("en", preference.Load().Name);
        }
        finally { temporary.Delete(recursive: true); }
    }

    [Fact]
    public void LocalizedResourcesHaveTheSameKeysAndFormatArguments()
    {
        Dictionary<string, string> english = ReadResources("Strings.resx");
        Dictionary<string, string> vietnamese = ReadResources("Strings.vi.resx");
        Assert.Equal(english.Keys.Order(), vietnamese.Keys.Order());
        foreach ((string key, string value) in english)
        {
            Assert.False(string.IsNullOrWhiteSpace(vietnamese[key]));
            Assert.Equal(FormatArguments(value), FormatArguments(vietnamese[key]));
        }

        ResourceManager manager = new("MauTheu.WinForms.Strings", typeof(PhaseTwoTests).Assembly);
        Assert.Equal("Mẫu thêu", manager.GetString("Title", CultureInfo.GetCultureInfo("vi-VN")));
        Assert.Equal(english["Title"], manager.GetString("Title", CultureInfo.GetCultureInfo("fr-FR")));
    }

    [Theory]
    [InlineData(660, 450, 1f)]
    [InlineData(450, 265, 1.25f)]
    [InlineData(560, 375, 1.5f)]
    public void ArtworkFrameAlignsAtFitAndZoomKeepsThePointUnderTheCursor(int width, int height, float dpi)
    {
        Size client = new(width, height);
        ArtworkFrame frame = new(0.20f, 0.10f, 0.50f, 0.60f);
        RectangleF source = PreviewTransform.SourceBounds(frame, new Size(1600, 800));
        RectangleF plan = new(-0.5f, -0.30f, 1, 0.60f);
        AssertClose(plan.Left, source.Left + source.Width * frame.X);
        AssertClose(plan.Top, source.Top + source.Height * frame.Y);
        AssertClose(plan.Right, source.Left + source.Width * (frame.X + frame.Width));
        AssertClose(plan.Bottom, source.Top + source.Height * (frame.Y + frame.Height));

        PointF anchor = new(width * 0.75f, height * 0.21f);
        PointF offset = new(24, -16);
        const float ratio = 1.25f;
        PreviewTransform fit = PreviewTransform.Fit(source, plan, client, 24 * dpi, 1,
            new PointF(offset.X * dpi, offset.Y * dpi));
        PointF next = PreviewTransform.ZoomOffset(offset, anchor, client, dpi, ratio);
        PreviewTransform zoomed = PreviewTransform.Fit(source, plan, client, 24 * dpi, ratio,
            new PointF(next.X * dpi, next.Y * dpi));
        PointF before = fit.ToWorld(anchor);
        PointF after = zoomed.ToWorld(anchor);
        AssertClose(before.X, after.X);
        AssertClose(before.Y, after.Y);
    }

    [Fact]
    public void ContractPreservesEveryObjectInALargeSplitRegion()
    {
        const int count = 5_184;
        var shape = new
        {
            region = 7, stitch = "TATAMI", color = "#0D675A", angle = 35,
            outline = new[] { new[] { -12, 0 }, new[] { 1, 3 }, new[] { 9, 6 } },
            holes = Array.Empty<int[][]>()
        };
        string json = JsonSerializer.Serialize(new
        {
            schema_version = 1, width_mm = 80, height_mm = 65,
            regions = new[] { new { region = 7, prediction = "SATIN", applied = "TATAMI", shape.color, shapes = count } },
            shapes = Enumerable.Repeat(shape, count)
        });
        var plan = PythonPlanContract.Decode(json);
        Assert.Equal(count, Assert.Single(plan.Regions).ShapeCount);
        Assert.Equal(count, plan.Shapes.Count);
        Assert.All(plan.Shapes, part => Assert.Equal(7, part.Region));
    }

    [Theory]
    [InlineData(96)]
    [InlineData(120)]
    [InlineData(144)]
    public void SplitterPreservesPreferredRegionWidthAcrossDockingResizeAndDpi(int dpi)
    {
        WorkspaceSplitter splitter = new();
        int splitterWidth = (int)Math.Round(8 * dpi / 96.0);
        int wideSplit = (int)Math.Round(960 * dpi / 96.0);
        int tightSplit = (int)Math.Round(750 * dpi / 96.0);

        // Initial docking and programmatic layout must not overwrite the 400 DIP default.
        splitter.RunLayout(() =>
        {
            splitter.RecordMoved(isWide: true, panel2Width: 96, deviceDpi: dpi);
            splitter.RunLayout(() => splitter.RecordMoved(isWide: true, panel2Width: 120, deviceDpi: dpi));
            // Still inside outer RunLayout after inner RunLayout returns.
            splitter.RecordMoved(isWide: true, panel2Width: 140, deviceDpi: dpi);
        });
        Assert.Equal(WorkspaceSplitter.DefaultRegionWidth, splitter.RegionWidthDip);
        Assert.Equal(wideSplit - splitterWidth - (int)Math.Round(400 * dpi / 96.0),
            splitter.ComputeDistance(wideSplit, splitterWidth, dpi));

        // A real user drag within bounds updates the preferred region width.
        int targetPanel2Px = (int)Math.Round(460 * dpi / 96.0);
        int userSplitX = wideSplit - splitterWidth - targetPanel2Px;
        Assert.True(splitter.AllowMove(userSplitX, wideSplit, splitterWidth, dpi));
        splitter.RecordMoved(isWide: true, panel2Width: targetPanel2Px, deviceDpi: dpi);
        Assert.Equal(460, splitter.RegionWidthDip);

        // Programmatic resize / narrowing clamps Panel2 temporarily without overwriting preferred width.
        int minPreviewPx = (int)Math.Round(WorkspaceSplitter.MinimumPreview * dpi / 96.0);
        int? clamped = splitter.ComputeDistance(tightSplit, splitterWidth, dpi);
        Assert.Equal(minPreviewPx, clamped);
        splitter.RecordMoved(isWide: true, panel2Width: tightSplit - splitterWidth - minPreviewPx, deviceDpi: dpi);
        Assert.Equal(460, splitter.RegionWidthDip);

        // Widening again or returning from narrow mode restores the user's preferred 460 DIP width.
        splitter.RunLayout(() => splitter.RecordMoved(isWide: true, panel2Width: 100, deviceDpi: dpi));
        Assert.Equal(460, splitter.RegionWidthDip);
        Assert.Equal(wideSplit - splitterWidth - targetPanel2Px,
            splitter.ComputeDistance(wideSplit, splitterWidth, dpi));
    }

    [Fact]
    public void SplitterIgnoresCancelledAndOutOfBoundsMoves()
    {
        WorkspaceSplitter splitter = new();
        const int dpi = 96;
        const int splitWidth = 960;
        const int splitterWidth = 8;

        // Out-of-bounds drag (preview too narrow or regions too narrow) is rejected and does not arm RecordMoved.
        Assert.False(splitter.AllowMove(200, splitWidth, splitterWidth, dpi));
        splitter.RecordMoved(isWide: true, panel2Width: 752, deviceDpi: dpi);
        Assert.Equal(WorkspaceSplitter.DefaultRegionWidth, splitter.RegionWidthDip);

        Assert.False(splitter.AllowMove(splitWidth - splitterWidth - 200, splitWidth, splitterWidth, dpi));
        splitter.RecordMoved(isWide: true, panel2Width: 200, deviceDpi: dpi);
        Assert.Equal(WorkspaceSplitter.DefaultRegionWidth, splitter.RegionWidthDip);

        // Cancelled drag (e.g. Escape / MouseUp without move) must not leak into a later resize SplitterMoved.
        Assert.True(splitter.AllowMove(500, splitWidth, splitterWidth, dpi));
        splitter.CancelMove();
        splitter.RecordMoved(isWide: true, panel2Width: 340, deviceDpi: dpi);
        Assert.Equal(WorkspaceSplitter.DefaultRegionWidth, splitter.RegionWidthDip);
    }

    private static Dictionary<string, string> ReadResources(string path) =>
        XDocument.Load(Path.Combine(AppContext.BaseDirectory, "fixtures", path))
            .Descendants("data").ToDictionary(entry => entry.Attribute("name")!.Value, entry => entry.Element("value")!.Value);

    private static IEnumerable<string> FormatArguments(string value) =>
        Regex.Matches(value, @"\{\d+[^{}]*\}").Select(match => match.Value).Order();

    private static void AssertClose(float expected, float actual) =>
        Assert.InRange(Math.Abs(expected - actual), 0, 0.00001f);
}
