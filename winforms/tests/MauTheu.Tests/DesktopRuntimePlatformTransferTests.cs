using MauTheu.Application;
using MauTheu.Domain;
using MauTheu.Infrastructure;
using Xunit;

namespace MauTheu.Tests;

public sealed class DesktopRuntimePlatformTransferTests
{
    [Fact]
    public async Task NonWindowsGuardNeverCallsWin32HostAndReturnsWindowsRequired()
    {
        var forbiddenHost = new ThrowingTransferHost();
        var adapter = new WindowsEmbroideryTransferAdapter(forbiddenHost, isWindows: () => false);

        Assert.False(adapter.IsSupported);
        Assert.Empty(adapter.FindWindows(TargetSoftware.PeDesign));
        Assert.Empty(adapter.FindWindows(TargetSoftware.Wilcom));

        var dummy = new ExternalEmbroideryWindow(100, 200, "Design1 - Layout & Editing", @"C:\PE\Embedit.exe", TargetSoftware.PeDesign);
        DrawIssue issue = await adapter.ImportAsync(dummy, TargetSoftware.PeDesign, "/tmp/demo.pes", CancellationToken.None);
        Assert.Equal(DrawIssue.WindowsRequired, issue);
        Assert.Equal(0, forbiddenHost.CallCount);
    }

    [Fact]
    public async Task DefaultAdapterOnNonWindowsRuntimeMakesZeroWin32Calls()
    {
        if (OperatingSystem.IsWindows())
            return;

        var adapter = new WindowsEmbroideryTransferAdapter();
        Assert.False(adapter.IsSupported);
        Assert.Empty(adapter.FindWindows(TargetSoftware.PeDesign));
        var dummy = new ExternalEmbroideryWindow(1, 2, "Design1 - Layout & Editing", @"C:\PE\Embedit.exe", TargetSoftware.PeDesign);
        Assert.Equal(DrawIssue.WindowsRequired, await adapter.ImportAsync(dummy, TargetSoftware.PeDesign, "/tmp/demo.pes", CancellationToken.None));
    }

    [Fact]
    public void FindWindowsFiltersPeDesignAndWilcomTitlesAndExecutables()
    {
        var host = new FakeWindowsTransferHost();
        host.AddWindow(10, 1001, "Design1 - Layout & Editing", @"C:\Program Files (x86)\Brother\PE-DESIGN 11\Embedit.exe", visible: true);
        host.AddWindow(11, 1002, "Startup Wizard", @"C:\Program Files (x86)\Brother\PE-DESIGN 11\Embedit.exe", visible: true);
        host.AddWindow(12, 1003, "Design2 - Layout & Editing", @"C:\Windows\notepad.exe", visible: true);
        host.AddWindow(20, 2001, "Wilcom EmbroideryStudio e4 - Logo.EMB", @"C:\Program Files\Wilcom\EmbroideryStudio\BIN\ES.exe", visible: true);

        var adapter = new WindowsEmbroideryTransferAdapter(host, isWindows: () => true);
        Assert.True(adapter.IsSupported);

        IReadOnlyList<ExternalEmbroideryWindow> pe = adapter.FindWindows(TargetSoftware.PeDesign);
        ExternalEmbroideryWindow peWindow = Assert.Single(pe);
        Assert.Equal((nint)10, peWindow.Handle);
        Assert.Equal(1001, peWindow.ProcessId);

        IReadOnlyList<ExternalEmbroideryWindow> wilcom = adapter.FindWindows(TargetSoftware.Wilcom);
        ExternalEmbroideryWindow wilcomWindow = Assert.Single(wilcom);
        Assert.Equal((nint)20, wilcomWindow.Handle);
    }

    [Fact]
    public async Task PeDesignTransferCopiesViaTransparentStagingRestoresClipboardAndClosesStaging()
    {
        var host = new FakeWindowsTransferHost();
        host.AddWindow(100, 500, "Design1 - Layout & Editing", @"C:\PE\Embedit.exe", visible: true, stitches: 1200, sewingOrder: 2);
        host.InitialClipboard = new ClipboardSnapshotData([(13u, "saved-text"u8.ToArray())]);
        host.StagingStitches = 450;
        host.OnPaste = dest => dest.SewingOrderCount = 3;

        var adapter = new WindowsEmbroideryTransferAdapter(host, isWindows: () => true);
        ExternalEmbroideryWindow destination = Assert.Single(adapter.FindWindows(TargetSoftware.PeDesign));

        DrawIssue issue = await adapter.ImportAsync(destination, TargetSoftware.PeDesign, @"C:\temp\stage.pes", CancellationToken.None);

        Assert.Equal(DrawIssue.None, issue);
        Assert.True(host.MadeStagingTransparent);
        Assert.Equal(new ushort[] { 0x41, 0x43, 0x56 }, host.ShortcutsSent);
        Assert.True(host.ClipboardRestored);
        Assert.Same(host.InitialClipboard, host.RestoredClipboard);
        Assert.True(host.StagingClosed);
        Assert.Equal(destination.Handle, host.ForegroundWindow);
    }

    [Fact]
    public async Task PeDesignTransferAbortsBeforePasteWhenDestinationChangesAndStillCleansUp()
    {
        var host = new FakeWindowsTransferHost();
        host.AddWindow(100, 500, "Design1 - Layout & Editing", @"C:\PE\Embedit.exe", visible: true, stitches: 1200, sewingOrder: 2);
        host.StagingStitches = 450;
        host.MutateDestinationCountOnCopy = true;

        var adapter = new WindowsEmbroideryTransferAdapter(host, isWindows: () => true);
        ExternalEmbroideryWindow destination = Assert.Single(adapter.FindWindows(TargetSoftware.PeDesign));

        DrawIssue issue = await adapter.ImportAsync(destination, TargetSoftware.PeDesign, @"C:\temp\stage.pes", CancellationToken.None);

        Assert.Equal(DrawIssue.FocusLost, issue);
        Assert.DoesNotContain((ushort)0x56, host.ShortcutsSent);
        Assert.True(host.ClipboardRestored);
        Assert.True(host.StagingClosed);
    }

    [Fact]
    public async Task WilcomTransferImportsThroughMenuAndDialog()
    {
        var host = new FakeWindowsTransferHost();
        host.AddWindow(200, 600, "Wilcom EmbroideryStudio - Logo.EMB", @"C:\Program Files\Wilcom\ES.exe", visible: true);
        host.WilcomImportCommandId = 32771;

        var adapter = new WindowsEmbroideryTransferAdapter(host, isWindows: () => true);
        ExternalEmbroideryWindow destination = Assert.Single(adapter.FindWindows(TargetSoftware.Wilcom));

        DrawIssue issue = await adapter.ImportAsync(destination, TargetSoftware.Wilcom, @"C:\temp\stage.pes", CancellationToken.None);

        Assert.Equal(DrawIssue.None, issue);
        Assert.Equal(@"C:\temp\stage.pes", host.DialogFilenameText);
    }

    private sealed class ThrowingTransferHost : IWindowsTransferHost
    {
        public int CallCount { get; private set; }
        private T Fail<T>() { CallCount++; throw new InvalidOperationException("Win32 host must never be called on non-Windows."); }

        public IReadOnlyList<nint> TopLevelWindows(bool visibleOnly = true) => Fail<IReadOnlyList<nint>>();
        public bool IsWindow(nint window) => Fail<bool>();
        public bool IsWindowEnabled(nint window) => Fail<bool>();
        public bool IsWindowVisible(nint window) => Fail<bool>();
        public bool IsIconic(nint window) => Fail<bool>();
        public bool ShowWindowAsync(nint window, int command) => Fail<bool>();
        public bool SetForegroundWindow(nint window) => Fail<bool>();
        public nint GetForegroundWindow() => Fail<nint>();
        public nint GetAncestor(nint window, uint flags) => Fail<nint>();
        public nint GetDlgItem(nint window, int id) => Fail<nint>();
        public bool PostMessage(nint window, uint message, nint wParam, nint lParam) => Fail<bool>();
        public uint GetClipboardSequenceNumber() => Fail<uint>();
        public nint GetClipboardOwner() => Fail<nint>();
        public int ProcessId(nint window) => Fail<int>();
        public string? GetProcessExecutable(int processId) => Fail<string?>();
        public string Title(nint window) => Fail<string>();
        public string ControlText(nint window) => Fail<string>();
        public bool SetControlText(nint window, string text) => Fail<bool>();
        public bool MakeTransparent(nint window) => Fail<bool>();
        public int? StitchCount(nint window) => Fail<int?>();
        public int? SewingOrderCount(nint window) => Fail<int?>();
        public nint FindFilenameEdit(nint dialog) => Fail<nint>();
        public int? ImportCommand(nint window) => Fail<int?>();
        public Task<bool> ShortcutAsync(nint window, ushort key) => Fail<Task<bool>>();
        public ClipboardSnapshotData? CaptureClipboard() => Fail<ClipboardSnapshotData?>();
        public void RestoreClipboard(ClipboardSnapshotData? snapshot) => Fail<int>();
        public int? StartStagingProcess(string executable, string pesPath) => Fail<int?>();
    }

    private sealed class FakeWindowsTransferHost : IWindowsTransferHost
    {
        public sealed class FakeWindow
        {
            public required nint Handle { get; init; }
            public required int ProcessId { get; set; }
            public required string Title { get; set; }
            public required string Executable { get; init; }
            public bool Exists { get; set; } = true;
            public bool Enabled { get; set; } = true;
            public bool Visible { get; set; } = true;
            public int? StitchCount { get; set; }
            public int? SewingOrderCount { get; set; }
            public nint Ancestor { get; set; }
        }

        private readonly Dictionary<nint, FakeWindow> windows = [];
        private readonly Dictionary<int, string> executables = [];
        private nint stagingHandle;
        private int stagingPid = 9000;
        private nint clipboardOwner;
        private uint clipboardSeq = 1;
        private nint wilcomDialogHandle;
        private nint wilcomEditHandle = 9991;

        public nint ForegroundWindow { get; private set; }
        public ClipboardSnapshotData? InitialClipboard { get; set; }
        public ClipboardSnapshotData? RestoredClipboard { get; private set; }
        public bool ClipboardRestored { get; private set; }
        public bool MadeStagingTransparent { get; private set; }
        public bool StagingClosed { get; private set; }
        public int StagingStitches { get; set; } = 300;
        public bool MutateDestinationCountOnCopy { get; set; }
        public Action<FakeWindow>? OnPaste { get; set; }
        public List<ushort> ShortcutsSent { get; } = [];
        public int? WilcomImportCommandId { get; set; }
        public string DialogFilenameText { get; private set; } = "";

        public void AddWindow(nint handle, int pid, string title, string executable, bool visible, int? stitches = null, int? sewingOrder = null)
        {
            windows[handle] = new FakeWindow
            {
                Handle = handle, ProcessId = pid, Title = title, Executable = executable,
                Visible = visible, StitchCount = stitches, SewingOrderCount = sewingOrder
            };
            executables[pid] = executable;
        }

        public IReadOnlyList<nint> TopLevelWindows(bool visibleOnly = true) =>
            windows.Values.Where(w => w.Exists && (!visibleOnly || w.Visible)).Select(w => w.Handle).ToArray();
        public bool IsWindow(nint window) => windows.TryGetValue(window, out var w) && w.Exists;
        public bool IsWindowEnabled(nint window) => windows.TryGetValue(window, out var w) && w.Exists && w.Enabled;
        public bool IsWindowVisible(nint window) => windows.TryGetValue(window, out var w) && w.Exists && w.Visible;
        public bool IsIconic(nint window) => false;
        public bool ShowWindowAsync(nint window, int command)
        {
            if (windows.TryGetValue(window, out var w)) w.Visible = true;
            return true;
        }
        public bool SetForegroundWindow(nint window)
        {
            ForegroundWindow = window;
            return true;
        }
        public nint GetForegroundWindow() => ForegroundWindow;
        public nint GetAncestor(nint window, uint flags) => windows.TryGetValue(window, out var w) ? w.Ancestor : 0;
        public nint GetDlgItem(nint window, int id) => window == wilcomDialogHandle && id == 1 ? 9992 : 0;
        public bool PostMessage(nint window, uint message, nint wParam, nint lParam)
        {
            if (message == 0x0010 && window == stagingHandle && windows.TryGetValue(window, out var st))
            {
                st.Exists = false;
                st.ProcessId = 0;
                StagingClosed = true;
                return true;
            }
            if (message == 0x0111 && WilcomImportCommandId == (int)wParam && windows.TryGetValue(window, out var dest))
            {
                wilcomDialogHandle = 777;
                windows[wilcomDialogHandle] = new FakeWindow
                {
                    Handle = wilcomDialogHandle, ProcessId = dest.ProcessId, Title = "Import Embroidery",
                    Executable = dest.Executable, Visible = true, Ancestor = dest.Handle
                };
                ForegroundWindow = wilcomDialogHandle;
                return true;
            }
            if (message == 0x0111 && window == wilcomDialogHandle && wParam == 1)
            {
                windows[wilcomDialogHandle].Exists = false;
                return true;
            }
            return true;
        }
        public uint GetClipboardSequenceNumber() => clipboardSeq;
        public nint GetClipboardOwner() => clipboardOwner;
        public int ProcessId(nint window) => windows.TryGetValue(window, out var w) ? w.ProcessId : 0;
        public string? GetProcessExecutable(int processId) => executables.GetValueOrDefault(processId);
        public string Title(nint window) => windows.TryGetValue(window, out var w) ? w.Title : "";
        public string ControlText(nint window) => window == wilcomEditHandle ? DialogFilenameText : "";
        public bool SetControlText(nint window, string text)
        {
            if (window == wilcomEditHandle)
            {
                DialogFilenameText = text;
                return true;
            }
            return false;
        }
        public bool MakeTransparent(nint window)
        {
            if (window == stagingHandle)
            {
                MadeStagingTransparent = true;
                return true;
            }
            return false;
        }
        public int? StitchCount(nint window) => windows.TryGetValue(window, out var w) ? w.StitchCount : null;
        public int? SewingOrderCount(nint window) => windows.TryGetValue(window, out var w) ? w.SewingOrderCount : null;
        public nint FindFilenameEdit(nint dialog) => dialog == wilcomDialogHandle ? wilcomEditHandle : 0;
        public int? ImportCommand(nint window) => WilcomImportCommandId;

        public Task<bool> ShortcutAsync(nint window, ushort key)
        {
            if (ForegroundWindow != window)
                return Task.FromResult(false);
            ShortcutsSent.Add(key);
            if (key == 0x43 && window == stagingHandle)
            {
                clipboardOwner = stagingHandle;
                clipboardSeq++;
                if (MutateDestinationCountOnCopy)
                {
                    foreach (FakeWindow w in windows.Values)
                    {
                        if (w.Handle != stagingHandle && w.StitchCount.HasValue)
                            w.StitchCount = w.StitchCount.Value + 1;
                    }
                }
            }
            else if (key == 0x56 && windows.TryGetValue(window, out var dest))
            {
                OnPaste?.Invoke(dest);
            }
            return Task.FromResult(true);
        }

        public ClipboardSnapshotData? CaptureClipboard() => InitialClipboard;
        public void RestoreClipboard(ClipboardSnapshotData? snapshot)
        {
            ClipboardRestored = true;
            RestoredClipboard = snapshot;
            clipboardOwner = 0;
        }

        public int? StartStagingProcess(string executable, string pesPath)
        {
            stagingPid++;
            stagingHandle = 5000 + stagingPid;
            int sep = pesPath.LastIndexOfAny(['\\', '/']);
            string name = sep >= 0 ? pesPath[(sep + 1)..] : pesPath;
            string title = $"{name} - Layout & Editing";
            AddWindow(stagingHandle, stagingPid, title, executable, visible: false, stitches: StagingStitches, sewingOrder: 1);
            return stagingPid;
        }
    }
}
