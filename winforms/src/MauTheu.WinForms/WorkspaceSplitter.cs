namespace MauTheu.WinForms;

internal sealed class WorkspaceSplitter
{
    public const int WideWorkspace = 740;
    public const int MinimumPreview = 320;
    public const int MinimumRegions = 300;
    public const int DefaultRegionWidth = 400;

    private int layoutDepth;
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
        if (allowed)
            userMoving = true;
        return allowed;
    }

    public void CancelMove() => userMoving = false;

    public void RecordMoved(bool isWide, int panel2Width, int deviceDpi)
    {
        bool fromUser = userMoving;
        userMoving = false;
        if (!isWide || layoutDepth > 0 || !fromUser || deviceDpi <= 0)
            return;
        int widthDip = (int)Math.Round(panel2Width * 96.0 / deviceDpi);
        RegionWidthDip = Math.Max(MinimumRegions, widthDip);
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
        userMoving = false;
        try { apply(); }
        finally { layoutDepth--; }
    }

    private static int Scale(int dip, int deviceDpi) =>
        (int)Math.Round(dip * deviceDpi / 96.0);
}
