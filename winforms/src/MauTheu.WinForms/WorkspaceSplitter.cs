namespace MauTheu.WinForms;

internal sealed class WorkspaceSplitter
{
    public const int WideWorkspace = 740;
    public const int MinimumPreview = 320;
    public const int MinimumRegions = 300;
    public const int DefaultRegionWidth = 400;

    private int layoutDepth;
    private int commitDepth;
    private bool userMoving;

    public int RegionWidthDip { get; private set; } = DefaultRegionWidth;

    public bool IsWide(int workspaceWidth, int deviceDpi) =>
        workspaceWidth >= Scale(WideWorkspace, deviceDpi);

    public bool AllowMove(int splitX, int splitWidth, int splitterWidth, int deviceDpi)
    {
        if (layoutDepth > 0)
            return false;
        int minimum = Scale(MinimumPreview, deviceDpi);
        int maximum = splitWidth - splitterWidth - Scale(MinimumRegions, deviceDpi);
        bool allowed = maximum >= minimum && splitX >= minimum && splitX <= maximum;
        // SplitContainer calls SplitEnd(false) immediately when SplitterMoving sets e.Cancel = true.
        userMoving = allowed;
        return allowed;
    }

    public void BeginKeyboardMove()
    {
        if (layoutDepth == 0)
            userMoving = true;
    }

    public void CancelMove() => userMoving = false;

    public void CommitMouseMove(Action completeMouseUp) => CommitUserMove(completeMouseUp);

    public void CommitKeyboardMove(Action completeKeyUp) => CommitUserMove(completeKeyUp);

    public bool RecordMoved(bool isWide, int splitWidth, int splitterWidth, int panel2Width, int deviceDpi)
    {
        if (layoutDepth > 0)
            return false;
        bool fromUser = userMoving && commitDepth > 0;
        userMoving = false;
        if (!isWide || !fromUser || deviceDpi <= 0)
            return false;
        int minPanel2 = Scale(MinimumRegions, deviceDpi);
        int maxPanel2 = splitWidth - splitterWidth - Scale(MinimumPreview, deviceDpi);
        int clampedPanel2 = maxPanel2 >= minPanel2 ? Math.Clamp(panel2Width, minPanel2, maxPanel2) : Math.Max(minPanel2, panel2Width);
        int widthDip = (int)Math.Round(clampedPanel2 * 96.0 / deviceDpi);
        RegionWidthDip = Math.Max(MinimumRegions, widthDip);
        return true;
    }

    public bool IsOutOfBounds(int distance, int splitWidth, int splitterWidth, int deviceDpi)
    {
        int minimum = Scale(MinimumPreview, deviceDpi);
        int maximum = splitWidth - splitterWidth - Scale(MinimumRegions, deviceDpi);
        return maximum >= minimum && (distance < minimum || distance > maximum);
    }

    public int? ComputeDistance(int splitWidth, int splitterWidth, int deviceDpi)
    {
        int minimum = Scale(MinimumPreview, deviceDpi);
        int maximum = splitWidth - splitterWidth - Scale(MinimumRegions, deviceDpi);
        if (maximum < minimum)
            return null;
        int desired = splitWidth - splitterWidth - Scale(RegionWidthDip, deviceDpi);
        return Math.Clamp(desired, minimum, maximum);
    }

    public void RunLayout(Action apply)
    {
        layoutDepth++;
        try { apply(); }
        finally { layoutDepth--; }
    }

    private void CommitUserMove(Action complete)
    {
        commitDepth++;
        try { complete(); }
        finally
        {
            commitDepth--;
            if (commitDepth == 0)
                userMoving = false;
        }
    }

    private static int Scale(int dip, int deviceDpi) =>
        (int)Math.Round(dip * deviceDpi / 96.0);
}
