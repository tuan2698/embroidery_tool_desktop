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
    public void MouseDragCommitsPreferredWidthWhenMouseUpFiresBeforeSplitterMoved(int dpi)
    {
        int splitterWidth = (int)Math.Round(8 * dpi / 96.0);
        int wideSplit = (int)Math.Round(960 * dpi / 96.0);
        int tightSplit = (int)Math.Round(750 * dpi / 96.0);
        SimulatedSplitContainer split = new(wideSplit, splitterWidth, dpi);

        // 1. Initial docking OnLayout -> ResizeSplitContainer -> SplitterMoved must not overwrite 400 DIP default.
        split.DockAndLayout(initialPanel2Width: 96);
        Assert.Equal(WorkspaceSplitter.DefaultRegionWidth, split.State.RegionWidthDip);
        Assert.Equal(wideSplit - splitterWidth - (int)Math.Round(400 * dpi / 96.0), split.SplitterDistance);

        // 2. Real mouse drag: MouseUp and MouseCaptureChanged fire BEFORE SplitEnd(true) -> SplitterMoved.
        int draggedPanel2 = (int)Math.Round(460 * dpi / 96.0);
        int draggedDistance = wideSplit - splitterWidth - draggedPanel2;
        List<string> trace = [];
        split.MouseDragCommit(draggedDistance, trace);
        Assert.Equal(["SplitterMoving", "MouseUp", "MouseCaptureChanged", "SplitterMoved"], trace);
        Assert.Equal(460, split.State.RegionWidthDip);
        Assert.Equal(draggedDistance, split.SplitterDistance);

        // 3. Narrowing window triggers OnLayout -> ResizeSplitContainer -> SplitterMoved and clamps Panel2
        // without overwriting the user's preferred 460 DIP width.
        int minPreviewPx = (int)Math.Round(WorkspaceSplitter.MinimumPreview * dpi / 96.0);
        split.ResizeWindow(tightSplit);
        Assert.Equal(minPreviewPx, split.SplitterDistance);
        Assert.Equal(460, split.State.RegionWidthDip);

        // 4. Widening window back or returning from narrow mode restores the user's preferred 460 DIP width.
        split.ResizeWindow(wideSplit);
        Assert.Equal(draggedDistance, split.SplitterDistance);
        Assert.Equal(460, split.State.RegionWidthDip);

        split.SwitchNarrowThenWide(wideSplit);
        Assert.Equal(draggedDistance, split.SplitterDistance);
        Assert.Equal(460, split.State.RegionWidthDip);

        // 5. An OnLayout occurring mid-drag must ignore its layout SplitterMoved without cancelling the live drag.
        int secondPanel2 = (int)Math.Round(380 * dpi / 96.0);
        int secondDistance = wideSplit - splitterWidth - secondPanel2;
        split.MouseDragWithMidDragLayout(secondDistance);
        Assert.Equal(380, split.State.RegionWidthDip);
        Assert.Equal(secondDistance, split.SplitterDistance);
    }

    [Fact]
    public void KeyboardSingleTapAndRepeatedArrowMovesPreserveOrderingAndClamping()
    {
        SimulatedSplitContainer split = new(width: 960, splitterWidth: 8, deviceDpi: 96);
        split.DockAndLayout(initialPanel2Width: 96);
        Assert.Equal(552, split.SplitterDistance); // 960 - 8 - 400

        // Single arrow tap: SplitContainer.OnKeyDown does NOT raise SplitterMoving; OnKeyUp raises KeyUp BEFORE SplitterMoved.
        List<string> singleTapTrace = [];
        split.KeyboardArrowMove(steps: [551], singleTapTrace);
        Assert.Equal(["KeyDown", "KeyUp", "SplitterMoved"], singleTapTrace);
        Assert.Equal(401, split.State.RegionWidthDip);
        Assert.Equal(551, split.SplitterDistance);

        // Repeated arrow key presses: 2nd+ KeyDown raises SplitterMoving; OnKeyUp raises KeyUp BEFORE SplitterMoved.
        List<string> repeatTrace = [];
        split.KeyboardArrowMove(steps: [550, 500], repeatTrace);
        Assert.Equal(["KeyDown", "KeyDown", "SplitterMoving", "KeyUp", "SplitterMoved"], repeatTrace);
        Assert.Equal(452, split.State.RegionWidthDip);
        Assert.Equal(500, split.SplitterDistance);

        // Repeated arrow key crossing minimum: SplitterMoving sets e.Cancel = true -> SplitEnd(false) reverts,
        // and even if OnKeyUp still calls ApplySplitterDistance (_splitBegin remained true), preferred width stays intact.
        List<string> cancelledRepeatTrace = [];
        split.KeyboardArrowMove(steps: [499, 250], cancelledRepeatTrace);
        Assert.Contains("SplitterMoving:Cancel", cancelledRepeatTrace);
        Assert.Equal(452, split.State.RegionWidthDip);
        Assert.Equal(500, split.SplitterDistance);

        // Single arrow tap at MinimumPreview boundary (320 -> 319) skips SplitterMoving in WinForms;
        // RecordMoved clamps RegionWidthDip and KeepSplitterUsable snaps SplitterDistance back to 320.
        split.MouseDragCommit(320, []);
        Assert.Equal(632, split.State.RegionWidthDip);
        split.KeyboardArrowMove(steps: [319], []);
        Assert.Equal(632, split.State.RegionWidthDip);
        Assert.Equal(320, split.SplitterDistance);
    }

    [Fact]
    public void CancelledMouseAndKeyboardMovesNeverLeakIntoSubsequentResize()
    {
        SimulatedSplitContainer split = new(width: 960, splitterWidth: 8, deviceDpi: 96);
        split.DockAndLayout(initialPanel2Width: 96);
        split.MouseDragCommit(492, []); // Panel2 = 460 DIP
        Assert.Equal(460, split.State.RegionWidthDip);

        // 1. Click without drag -> MouseUp -> SplitEnd(false) -> resize must not overwrite.
        split.MouseClickWithoutDrag();
        split.ResizeWindow(800);
        Assert.Equal(460, split.State.RegionWidthDip);
        split.ResizeWindow(960);
        Assert.Equal(460, split.State.RegionWidthDip);

        // 2. Mouse drag out of bounds -> SplitterMoving cancels -> SplitEnd(false) -> MouseUp -> resize must not overwrite.
        split.MouseDragCancelledByBounds(validX: 520, outOfBoundsX: 200);
        Assert.Equal(460, split.State.RegionWidthDip);
        split.ResizeWindow(760);
        Assert.Equal(460, split.State.RegionWidthDip);

        // 3. Mouse drag cancelled by Escape (SplitContainerMessageFilter swallows WM_KEYDOWN without KeyDown) -> MouseUp.
        split.ResizeWindow(960);
        split.MouseDragCancelledByEscapeMessageFilter(validX: 520);
        Assert.Equal(460, split.State.RegionWidthDip);
        split.ResizeWindow(760);
        Assert.Equal(460, split.State.RegionWidthDip);

        // 4. Keyboard move cancelled by Escape -> OnKeyUp(Escape) -> resize must not overwrite.
        split.ResizeWindow(960);
        split.KeyboardMoveCancelledByEscape(stepX: 510);
        Assert.Equal(460, split.State.RegionWidthDip);
        split.ResizeWindow(760);
        Assert.Equal(460, split.State.RegionWidthDip);

        // 5. Focus lost mid-move -> synthetic SplitterMoved outside commit window must not overwrite.
        split.ResizeWindow(960);
        split.State.BeginKeyboardMove();
        split.State.CancelMove(); // OnLostFocus
        Assert.False(split.State.RecordMoved(isWide: true, split.Width, split.SplitterWidth, panel2Width: 320, split.DeviceDpi));
        Assert.Equal(460, split.State.RegionWidthDip);
    }

    /// <summary>
    /// Replays dotnet/winforms SplitContainer event ordering (OnLayout, OnMouseUp, OnKeyDown/OnKeyUp, SplitEnd)
    /// against WorkspaceSplitter using the same delegation pattern as MainForm.RegionSplitContainer.
    /// </summary>
    private sealed class SimulatedSplitContainer
    {
        private bool isWide;
        public WorkspaceSplitter State { get; } = new();
        public int Width { get; private set; }
        public int SplitterWidth { get; }
        public int DeviceDpi { get; }
        public int SplitterDistance { get; private set; }
        public int Panel2Width => Width - SplitterDistance - SplitterWidth;

        public SimulatedSplitContainer(int width, int splitterWidth, int deviceDpi)
        {
            Width = width;
            SplitterWidth = splitterWidth;
            DeviceDpi = deviceDpi;
        }

        public void DockAndLayout(int initialPanel2Width)
        {
            State.CancelMove();
            State.RunLayout(() =>
            {
                isWide = true;
                // WinForms ResizeSplitContainer inside OnLayout fires SplitterMoved with pre-restore Panel2 width.
                State.RunLayout(() =>
                {
                    SplitterDistance = Width - SplitterWidth - initialPanel2Width;
                    RaiseSplitterMoved();
                });
                KeepSplitterUsable();
            });
        }

        public void ResizeWindow(int nextWidth)
        {
            Width = nextWidth;
            // WinForms OnLayout -> ResizeSplitContainer fires SplitterMoved before MainForm.ApplyLayout clamps.
            State.RunLayout(() =>
            {
                SplitterDistance = Math.Max(0, Width - SplitterWidth - Panel2Width);
                RaiseSplitterMoved();
            });
            KeepSplitterUsable();
        }

        public void SwitchNarrowThenWide(int wideWidth)
        {
            State.CancelMove();
            State.RunLayout(() => isWide = false);
            Width = wideWidth;
            DockAndLayout(initialPanel2Width: 100);
        }

        public void MouseDragCommit(int targetDistance, List<string> trace)
        {
            trace.Add("SplitterMoving");
            bool allowed = State.AllowMove(targetDistance, Width, SplitterWidth, DeviceDpi);
            Assert.True(allowed);

            // Mirrors SplitContainer.OnMouseUp: base.OnMouseUp (MouseUp) -> Capture=false -> SplitEnd(true) -> SplitterMoved.
            State.CommitMouseMove(() =>
            {
                trace.Add("MouseUp");
                trace.Add("MouseCaptureChanged");
                SplitterDistance = targetDistance;
                trace.Add("SplitterMoved");
                RaiseSplitterMoved();
            });
        }

        public void MouseDragWithMidDragLayout(int targetDistance)
        {
            Assert.True(State.AllowMove(targetDistance, Width, SplitterWidth, DeviceDpi));
            // Simulate an intervening OnLayout firing SplitterMoved mid-drag.
            State.RunLayout(() => RaiseSplitterMoved());
            State.CommitMouseMove(() =>
            {
                SplitterDistance = targetDistance;
                RaiseSplitterMoved();
            });
        }

        public void MouseClickWithoutDrag()
        {
            State.CommitMouseMove(() => { /* MouseUp -> Capture=false -> SplitEnd(false): no SplitterMoved */ });
        }

        public void MouseDragCancelledByBounds(int validX, int outOfBoundsX)
        {
            Assert.True(State.AllowMove(validX, Width, SplitterWidth, DeviceDpi));
            Assert.False(State.AllowMove(outOfBoundsX, Width, SplitterWidth, DeviceDpi));
            // SplitEnd(false) runs inside OnMouseMove and clears _splitterClick; subsequent OnMouseUp does not commit.
            State.CommitMouseMove(() => { });
        }

        public void MouseDragCancelledByEscapeMessageFilter(int validX)
        {
            Assert.True(State.AllowMove(validX, Width, SplitterWidth, DeviceDpi));
            // SplitContainerMessageFilter intercepts WM_KEYDOWN(Escape) without raising KeyDown and clears _splitterClick.
            State.CommitMouseMove(() => { /* OnMouseUp after Escape sees _splitterClick == false */ });
        }

        public void KeyboardArrowMove(int[] steps, List<string> trace)
        {
            int initialDistance = SplitterDistance;
            int pendingDistance = initialDistance;
            bool splitBegin = false;
            bool splitMove = false;
            foreach (int step in steps)
            {
                trace.Add("KeyDown");
                State.BeginKeyboardMove();
                if (splitBegin)
                    splitMove = true;
                else
                    splitBegin = true;

                pendingDistance = step;
                if (splitMove)
                {
                    bool allowed = State.AllowMove(step, Width, SplitterWidth, DeviceDpi);
                    trace.Add(allowed ? "SplitterMoving" : "SplitterMoving:Cancel");
                    if (!allowed)
                        pendingDistance = initialDistance; // SplitEnd(false) reverts distance but leaves _splitBegin = true.
                }
            }

            // Mirrors SplitContainer.OnKeyUp: base.OnKeyUp (KeyUp) -> ApplySplitterDistance -> SplitterMoved.
            State.CommitKeyboardMove(() =>
            {
                trace.Add("KeyUp");
                if (splitBegin)
                {
                    SplitterDistance = pendingDistance;
                    trace.Add("SplitterMoved");
                    RaiseSplitterMoved();
                }
            });
        }

        public void KeyboardMoveCancelledByEscape(int stepX)
        {
            State.BeginKeyboardMove();
            // OnKeyDown(Escape) -> CancelMove; OnKeyUp(Escape) -> CancelMove, SplitEnd(false) (not CommitKeyboardMove).
            State.CancelMove();
            _ = stepX;
        }

        private void RaiseSplitterMoved()
        {
            if (State.RecordMoved(isWide, Width, SplitterWidth, Panel2Width, DeviceDpi)
                && State.IsOutOfBounds(SplitterDistance, Width, SplitterWidth, DeviceDpi))
                KeepSplitterUsable();
        }

        private void KeepSplitterUsable()
        {
            int? distance = State.ComputeDistance(Width, SplitterWidth, DeviceDpi);
            if (distance is not int clamped || clamped == SplitterDistance) return;
            State.RunLayout(() =>
            {
                SplitterDistance = clamped;
                RaiseSplitterMoved();
            });
        }
    }

    private static Dictionary<string, string> ReadResources(string path) =>
        XDocument.Load(Path.Combine(AppContext.BaseDirectory, "fixtures", path))
            .Descendants("data").ToDictionary(entry => entry.Attribute("name")!.Value, entry => entry.Element("value")!.Value);

    private static IEnumerable<string> FormatArguments(string value) =>
        Regex.Matches(value, @"\{\d+[^{}]*\}").Select(match => match.Value).Order();

    private static void AssertClose(float expected, float actual) =>
        Assert.InRange(Math.Abs(expected - actual), 0, 0.00001f);
}
