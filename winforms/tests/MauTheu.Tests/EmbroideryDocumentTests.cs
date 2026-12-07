using System.Globalization;
using System.IO.Compression;
using System.Text.Json;
using MauTheu.Application;
using MauTheu.Domain;
using MauTheu.Infrastructure;
using Xunit;

namespace MauTheu.Tests;

public sealed class EmbroideryDocumentTests : IDisposable
{
    private readonly DirectoryInfo workspace = Directory.CreateTempSubdirectory("mtheu-test-");
    private readonly ZipEmbroideryProjectStore store = new();

    [Fact]
    public async Task ProjectReopensWithOrderedStitchesHoopThreadsAndOriginalArtwork()
    {
        string path = FilePath("Đường chỉ.mtheu");
        byte[] bytes = [12, 240, 0, 97, 132, 88];
        var document = Machine() with
        {
            Name = "Mẫu vải thử", Artwork = new("Vải gốc.svg", bytes), Hoop = new(130.125m, 180.5m, "Khung thử"),
            Warnings = ["Cảnh báo thử"]
        };
        document = DocumentEdits.AssignColor(document, 1, "#1b87d6", "Brother", "003", "Xanh");
        document = DocumentEdits.MoveBlock(document, 1, 0);
        document = DocumentEdits.RemoveJump(document, 0, 1);
        await store.SaveAsync(document, path, overwrite: false, TestContextToken);
        EmbroideryDocument reopened = await store.LoadAsync(path, TestContextToken);

        Assert.Equal(document.Name, reopened.Name);
        Assert.Equal(document.Hoop, reopened.Hoop);
        Assert.Equal(document.Threads.ToArray(), reopened.Threads.ToArray());
        Assert.Equal(document.Blocks.Select(block => block.ThreadIndex), reopened.Blocks.Select(block => block.ThreadIndex));
        Assert.Equal(document.Blocks.SelectMany(block => block.Stitches), reopened.Blocks.SelectMany(block => block.Stitches));
        Assert.Equal(document.Blocks.Select(block => block.Entry), reopened.Blocks.Select(block => block.Entry));
        Assert.Equal(document.Statistics, reopened.Statistics);
        Assert.Equal(document.Warnings, reopened.Warnings);
        Assert.Equal("Vải gốc.svg", reopened.Artwork!.FileName);
        Assert.Equal(bytes, reopened.Artwork.Bytes.ToArray());
        Assert.Equal(1, reopened.Blocks[0].Stitches.Count(point => point.Command == StitchCommand.Jump));
        Assert.Equal(StitchCommand.End, reopened.Blocks[^1].Stitches[^1].Command);
    }

    [Fact]
    public async Task ObjectEditCanBeAppliedClearedAndRedoneAfterReopen()
    {
        string path = FilePath("vùng.mtheu");
        EmbroideryPlan plan = Plan();
        var edit = new StitchSettings(0.42m, 0.25m, true, 47.5m, StitchKind.Satin);
        var project = new EmbroideryDocument(DocumentMode.ParametricObject, SourceFormat.Svg)
        {
            ObjectPlan = plan, Settings = new(32.75m, TargetSoftware.Wilcom, new("cotton", 0.35m)),
            Artwork = new("Viền.svg", "<svg/>"u8.ToArray()), Layers = [new(1, false)],
            RegionSettings = new Dictionary<int, StitchSettings> { [1] = edit }
        };
        await store.SaveAsync(project, path, false, TestContextToken);
        EmbroideryDocument reopened = await store.LoadAsync(path, TestContextToken);
        EmbroideryPlan effective = reopened.ObjectPlan!.ApplyRegionSettings(reopened.RegionSettings);
        Assert.Equal(StitchKind.Satin, effective.Shapes[0].Stitch);
        Assert.Equal(edit, effective.Regions[0].Settings);
        Assert.Equal(project.Settings, reopened.Settings);
        Assert.Equal(project.Layers, reopened.Layers);
        Assert.Equal(plan.Shapes[0].Holes[0], reopened.ObjectPlan.Shapes[0].Holes[0]);

        var cleared = reopened with { RegionSettings = new Dictionary<int, StitchSettings>() };
        await store.SaveAsync(cleared, path, true, TestContextToken);
        EmbroideryDocument clearReopen = await store.LoadAsync(path, TestContextToken);
        Assert.Equal(StitchKind.Tatami, clearReopen.ObjectPlan!.ApplyRegionSettings(clearReopen.RegionSettings).Shapes[0].Stitch);
        Assert.Equal(StitchKind.Satin, clearReopen.ObjectPlan.ApplyRegionSettings(reopened.RegionSettings).Shapes[0].Stitch);
        Assert.Equal("<svg/>"u8.ToArray(), clearReopen.Artwork!.Bytes.ToArray());
    }

    [Fact]
    public async Task OpensCurrentSchemaOnePreviewJsonAndOlderDotNetPlan()
    {
        string path = FilePath("old.mtheu");
        await File.WriteAllTextAsync(path, """
            {"schema_version":1,"width_mm":32.75,"height_mm":20,"regions":[
            {"region":1,"prediction":"RUN","applied":"RUN","color":"#AABBCC","shapes":1}],
            "shapes":[{"region":1,"stitch":"RUN","color":"#AABBCC","outline":[[1.25,2.5],[3.75,4.5]],"holes":[],"angle":0}]}
            """, TestContextToken);
        EmbroideryDocument preview = await store.LoadAsync(path, TestContextToken);
        Assert.Equal(new DesignPoint(1.25f, 2.5f), preview.ObjectPlan!.Shapes[0].Outline[0]);
        Assert.Null(preview.Artwork);

        await File.WriteAllTextAsync(path, JsonSerializer.Serialize(Plan()), TestContextToken);
        EmbroideryDocument direct = await store.LoadAsync(path, TestContextToken);
        Assert.Equal(StitchKind.Tatami, direct.ObjectPlan!.Regions[0].Applied);
    }

    [Theory]
    [InlineData("../project.json")]
    [InlineData("project.json")]
    [InlineData("Project.json")]
    [InlineData("assets\\original")]
    public async Task RejectsUnsafeOrDuplicateArchiveEntries(string unexpected)
    {
        string path = FilePath("bad.mtheu");
        await using (FileStream file = File.Create(path))
        using (var zip = new ZipArchive(file, ZipArchiveMode.Create))
        {
            zip.CreateEntry("project.json");
            zip.CreateEntry(unexpected);
        }
        await Assert.ThrowsAsync<InvalidDataException>(() => store.LoadAsync(path, TestContextToken));
    }

    [Fact]
    public async Task RejectsOversizedExpandedManifest()
    {
        string path = FilePath("oversized.mtheu");
        await using (FileStream file = File.Create(path))
        using (var zip = new ZipArchive(file, ZipArchiveMode.Create))
        await using (Stream entry = zip.CreateEntry("project.json").Open())
        {
            byte[] chunk = new byte[1024 * 1024];
            for (int index = 0; index < 65; index++) await entry.WriteAsync(chunk, TestContextToken);
        }
        await Assert.ThrowsAsync<InvalidDataException>(() => store.LoadAsync(path, TestContextToken));
    }

    [Fact]
    public async Task ReplacementRequiresConsentAndLeavesSourceIntactOnCancellation()
    {
        string path = FilePath("original.mtheu");
        await store.SaveAsync(Machine(), path, false, TestContextToken);
        byte[] original = await File.ReadAllBytesAsync(path, TestContextToken);
        await Assert.ThrowsAsync<IOException>(() => store.SaveAsync(Machine(), path, false, TestContextToken));
        await Assert.ThrowsAnyAsync<OperationCanceledException>(() => store.SaveAsync(Machine(), path, true, new(true)));
        Assert.Equal(original, await File.ReadAllBytesAsync(path, TestContextToken));
        if (!OperatingSystem.IsWindows())
        {
            string link = FilePath("link.mtheu");
            File.CreateSymbolicLink(link, path);
            await Assert.ThrowsAsync<IOException>(() => store.SaveAsync(Machine(), link, true, TestContextToken));
            Assert.Equal(original, await File.ReadAllBytesAsync(path, TestContextToken));
        }
        Assert.Empty(workspace.GetFiles("*.tmp"));
    }

    [Fact]
    public void StitchEditsValidateGeometryAndColorWithoutRecoloringSharedThreads()
    {
        EmbroideryDocument original = Machine();
        Assert.Throws<InvalidOperationException>(() => DocumentEdits.RemoveJump(original, 0, 0));
        Assert.Throws<ArgumentException>(() => DocumentEdits.AssignColor(original, 0, "blue"));
        EmbroideryDocument changed = DocumentEdits.AssignColor(original, 0, "#AA0000");
        Assert.Equal("#AA0000", changed.Threads[changed.Blocks[0].ThreadIndex].Rgb);
        Assert.Equal("#123ABC", changed.Threads[changed.Blocks[1].ThreadIndex].Rgb);
        Assert.Equal(0, original.Blocks[0].ThreadIndex);
        Assert.False(FormatCapabilities.For(SourceFormat.Hus).CanWrite);
        Assert.False(FormatCapabilities.For(SourceFormat.Dst).HasNativeColors);
    }

    [CodecFact]
    public async Task PythonCodecRoundTripsUnicodePathsAcrossCultureAndPreservesCompanionColors()
    {
        string root = Environment.GetEnvironmentVariable("MAUTHEU_PHASE1_RUNNER")!;
        string? executable = Environment.GetEnvironmentVariable("MAUTHEU_PHASE1_PYTHON");
        var service = new EmbroideryDocumentService(new PythonEmbroideryCodec(root, executable), store);
        CultureInfo previous = CultureInfo.CurrentCulture;
        try
        {
            CultureInfo.CurrentCulture = CultureInfo.GetCultureInfo("vi-VN");
            string path = FilePath("Mẫu màu.dst");
            EmbroideryDocument assigned = DocumentEdits.AssignColor(Machine(), 1, "#DF8020");
            CodecOutput output = await service.ExportAsync(assigned, path, new(AllowLossy: true, Sidecar: CompanionColors.Edr), TestContextToken);
            Assert.Contains(output.Paths, file => Path.GetExtension(file) == ".edr");
            EmbroideryDocument read = await service.OpenAsync(path, TestContextToken);
            Assert.Equal(DocumentMode.IndustrialStitch, read.Mode);
            Assert.Equal(assigned.Blocks.Count, read.Blocks.Count);
            Assert.Equal(new[] { "#123ABC", "#DF8020" }, read.Blocks.Select(block => read.Threads[block.ThreadIndex].Rgb));
            Assert.Null(read.Hoop);
            Assert.Equal(assigned.Statistics.StitchCount, read.Statistics.StitchCount);
        }
        finally { CultureInfo.CurrentCulture = previous; }
    }

    [CodecFact]
    public async Task Vp3GapRequiresConsentBeforeOutputAndNeverBecomesStitchTravel()
    {
        string root = Environment.GetEnvironmentVariable("MAUTHEU_PHASE1_RUNNER")!;
        string? executable = Environment.GetEnvironmentVariable("MAUTHEU_PHASE1_PYTHON");
        var service = new EmbroideryDocumentService(new PythonEmbroideryCodec(root, executable), store);
        string path = FilePath("Khoảng trống.vp3");
        var document = Machine() with
        {
            Blocks = [new(0, [new(0, 0, StitchCommand.Stitch), new(1, 0, StitchCommand.Stitch),
                new(20, 0, StitchCommand.Jump), new(21, 0, StitchCommand.Stitch), new(22, 0, StitchCommand.Stitch),
                new(22, 0, StitchCommand.End)], new(0, 0))]
        };
        EmbroideryCodecException error = await Assert.ThrowsAsync<EmbroideryCodecException>(() =>
            service.ExportAsync(document, path, new(), TestContextToken));
        Assert.Equal("lossy_conversion", error.Code);
        Assert.NotEmpty(error.Warnings);
        Assert.False(File.Exists(path));

        CodecOutput output = await service.ExportAsync(document, path, new(AllowLossy: true), TestContextToken);
        Assert.NotEmpty(output.Warnings);
        EmbroideryDocument imported = await service.OpenAsync(path, TestContextToken);
        Assert.True(imported.Blocks.Count >= 2);
        Assert.All(imported.Blocks, block =>
        {
            decimal[] x = block.Stitches.Where(point => point.Command == StitchCommand.Stitch).Select(point => point.XMm).ToArray();
            if (x.Length != 0) Assert.InRange(x.Max() - x.Min(), 0, 3);
        });
    }

    private sealed class CodecFactAttribute : FactAttribute
    {
        public CodecFactAttribute()
        {
            if (string.IsNullOrWhiteSpace(Environment.GetEnvironmentVariable("MAUTHEU_PHASE1_RUNNER")))
                Skip = "Set MAUTHEU_PHASE1_RUNNER to run the Python codec integration test.";
        }
    }

    private static EmbroideryDocument Machine() => new(DocumentMode.ColoredStitch, SourceFormat.Pes)
    {
        Threads = [new("#123ABC", ThreadColorOrigin.NativeRgb)],
        Blocks =
        [
            new(0, [new(1.2m, 2.3m, StitchCommand.Jump), new(2.4m, 2.3m, StitchCommand.Stitch),
                new(3.6m, 2.3m, StitchCommand.Stitch)], new(0, 0)),
            new(0, [new(3.6m, 2.3m, StitchCommand.ColorChange), new(5.5m, 3.3m, StitchCommand.Jump),
                new(6.6m, 4.4m, StitchCommand.Jump), new(7.7m, 4.4m, StitchCommand.Stitch),
                new(8.8m, 4.4m, StitchCommand.Stitch), new(8.8m, 4.4m, StitchCommand.End)], new(3.6m, 2.3m))
        ]
    };

    private static EmbroideryPlan Plan() => new(32.75f, 20f,
        [new(1, StitchKind.Tatami, "#AABBCC", [new(-9, -8), new(9, -8), new(9, 8), new(-9, 8)],
            [[new(-2.25f, 1.5f), new(2.75f, 1.5f), new(1.75f, 3.25f)]], 40.5f)],
        [new(1, StitchKind.Tatami, StitchKind.Tatami, "#AABBCC", 1)]);

    private string FilePath(string name) => Path.Combine(workspace.FullName, name);
    private static CancellationToken TestContextToken => CancellationToken.None;
    public void Dispose() => workspace.Delete(recursive: true);
}
