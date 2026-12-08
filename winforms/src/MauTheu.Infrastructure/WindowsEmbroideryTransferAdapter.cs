using System.ComponentModel;
using System.Diagnostics;
using System.Globalization;
using System.Runtime.InteropServices;
using System.Runtime.Versioning;
using System.Text;
using MauTheu.Application;
using MauTheu.Domain;

namespace MauTheu.Infrastructure;

internal sealed record ClipboardSnapshotData(IReadOnlyList<(uint Format, byte[] Bytes)> Entries);

internal interface IWindowsTransferHost
{
    IReadOnlyList<nint> TopLevelWindows(bool visibleOnly = true);
    bool IsWindow(nint window);
    bool IsWindowEnabled(nint window);
    bool IsWindowVisible(nint window);
    bool IsIconic(nint window);
    bool ShowWindowAsync(nint window, int command);
    bool SetForegroundWindow(nint window);
    nint GetForegroundWindow();
    nint GetAncestor(nint window, uint flags);
    nint GetDlgItem(nint window, int id);
    bool PostMessage(nint window, uint message, nint wParam, nint lParam);
    uint GetClipboardSequenceNumber();
    nint GetClipboardOwner();
    int ProcessId(nint window);
    string? GetProcessExecutable(int processId);
    string Title(nint window);
    string ControlText(nint window);
    bool SetControlText(nint window, string text);
    bool MakeTransparent(nint window);
    int? StitchCount(nint window);
    int? SewingOrderCount(nint window);
    nint FindFilenameEdit(nint dialog);
    int? ImportCommand(nint window);
    Task<bool> ShortcutAsync(nint window, ushort key);
    ClipboardSnapshotData? CaptureClipboard();
    void RestoreClipboard(ClipboardSnapshotData? snapshot);
    int? StartStagingProcess(string executable, string pesPath);
}

public sealed class WindowsEmbroideryTransferAdapter : IExternalEmbroideryTransfer
{
    private const uint WmClose = 0x0010;
    private const uint WmCommand = 0x0111;
    private const int SwShowNoActivate = 8;
    private const int SwRestore = 9;

    private readonly Func<bool> isWindows;
    private readonly Func<IWindowsTransferHost> hostFactory;
    private readonly TimeSpan pollInterval;
    private readonly TimeSpan postSelectDelay;
    private readonly TimeSpan stagingOpenTimeout;
    private readonly TimeSpan shortWaitTimeout;
    private readonly TimeSpan pasteConfirmTimeout;
    private readonly TimeSpan wilcomConfirmTimeout;

    public WindowsEmbroideryTransferAdapter()
        : this(
            isWindows: OperatingSystem.IsWindows,
            hostFactory: CreatePlatformHost,
            pollInterval: TimeSpan.FromMilliseconds(60),
            postSelectDelay: TimeSpan.FromMilliseconds(150),
            stagingOpenTimeout: TimeSpan.FromSeconds(15),
            shortWaitTimeout: TimeSpan.FromSeconds(3),
            pasteConfirmTimeout: TimeSpan.FromSeconds(5),
            wilcomConfirmTimeout: TimeSpan.FromSeconds(10))
    {
    }

    internal WindowsEmbroideryTransferAdapter(
        IWindowsTransferHost host,
        Func<bool>? isWindows = null,
        TimeSpan? pollInterval = null,
        TimeSpan? postSelectDelay = null,
        TimeSpan? stagingOpenTimeout = null,
        TimeSpan? shortWaitTimeout = null,
        TimeSpan? pasteConfirmTimeout = null,
        TimeSpan? wilcomConfirmTimeout = null)
        : this(
            isWindows: isWindows ?? (() => true),
            hostFactory: () => host ?? throw new ArgumentNullException(nameof(host)),
            pollInterval: pollInterval ?? TimeSpan.FromMilliseconds(5),
            postSelectDelay: postSelectDelay ?? TimeSpan.Zero,
            stagingOpenTimeout: stagingOpenTimeout ?? TimeSpan.FromMilliseconds(200),
            shortWaitTimeout: shortWaitTimeout ?? TimeSpan.FromMilliseconds(100),
            pasteConfirmTimeout: pasteConfirmTimeout ?? TimeSpan.FromMilliseconds(200),
            wilcomConfirmTimeout: wilcomConfirmTimeout ?? TimeSpan.FromMilliseconds(200))
    {
    }

    private WindowsEmbroideryTransferAdapter(
        Func<bool> isWindows,
        Func<IWindowsTransferHost> hostFactory,
        TimeSpan pollInterval,
        TimeSpan postSelectDelay,
        TimeSpan stagingOpenTimeout,
        TimeSpan shortWaitTimeout,
        TimeSpan pasteConfirmTimeout,
        TimeSpan wilcomConfirmTimeout)
    {
        this.isWindows = isWindows;
        this.hostFactory = hostFactory;
        this.pollInterval = pollInterval;
        this.postSelectDelay = postSelectDelay;
        this.stagingOpenTimeout = stagingOpenTimeout;
        this.shortWaitTimeout = shortWaitTimeout;
        this.pasteConfirmTimeout = pasteConfirmTimeout;
        this.wilcomConfirmTimeout = wilcomConfirmTimeout;
    }

    public bool IsSupported => isWindows();

    public IReadOnlyList<ExternalEmbroideryWindow> FindWindows(TargetSoftware target)
    {
        if (!IsSupported)
            return [];

        IWindowsTransferHost host = hostFactory();
        List<ExternalEmbroideryWindow> matches = [];
        foreach (nint window in host.TopLevelWindows(visibleOnly: true))
        {
            string title = host.Title(window);
            if (!IsDesignTitle(title, target))
                continue;
            int pid = host.ProcessId(window);
            if (pid == 0)
                continue;
            string? exe = host.GetProcessExecutable(pid);
            if (exe is not null && IsTargetExecutable(exe, target))
                matches.Add(new ExternalEmbroideryWindow(window, pid, title, exe, target));
        }
        return matches;
    }

    public Task<DrawIssue> ImportAsync(
        ExternalEmbroideryWindow destination,
        TargetSoftware target,
        string pesPath,
        CancellationToken cancellationToken)
    {
        ArgumentNullException.ThrowIfNull(destination);
        ArgumentException.ThrowIfNullOrWhiteSpace(pesPath);
        cancellationToken.ThrowIfCancellationRequested();

        if (!IsSupported)
            return Task.FromResult(DrawIssue.WindowsRequired);

        IWindowsTransferHost host = hostFactory();
        if (!IsCurrent(host, destination))
            return Task.FromResult(DrawIssue.TargetWindow);

        return target == TargetSoftware.PeDesign
            ? ImportIntoPeDesignAsync(host, destination, pesPath, cancellationToken)
            : ImportIntoWilcomAsync(host, destination, pesPath, cancellationToken);
    }

    internal static bool IsDesignTitle(string title, TargetSoftware target) => target == TargetSoftware.PeDesign
        ? title.EndsWith(" - Layout & Editing", StringComparison.OrdinalIgnoreCase)
        : title.Contains("EmbroideryStudio", StringComparison.OrdinalIgnoreCase)
          || title.Contains("Wilcom", StringComparison.OrdinalIgnoreCase);

    internal static bool IsTargetExecutable(string executable, TargetSoftware target) => target == TargetSoftware.PeDesign
        ? string.Equals(ExtractFileName(executable), "Embedit.exe", StringComparison.OrdinalIgnoreCase)
        : executable.Contains("Wilcom", StringComparison.OrdinalIgnoreCase)
          && Path.GetFileNameWithoutExtension(ExtractFileName(executable)).StartsWith("ES", StringComparison.OrdinalIgnoreCase);

    private static string ExtractFileName(string path)
    {
        int separator = path.LastIndexOfAny(['\\', '/']);
        return separator >= 0 ? path[(separator + 1)..] : path;
    }

    private static bool SameDocument(IWindowsTransferHost host, ExternalEmbroideryWindow window) =>
        string.Equals(
            host.Title(window.Handle).Replace("*", ""),
            window.Title.Replace("*", ""),
            StringComparison.Ordinal);

    private static bool IsCurrent(IWindowsTransferHost host, ExternalEmbroideryWindow window) =>
        host.IsWindow(window.Handle)
        && host.IsWindowEnabled(window.Handle)
        && host.ProcessId(window.Handle) == window.ProcessId
        && SameDocument(host, window);

    private async Task<DrawIssue> ImportIntoPeDesignAsync(
        IWindowsTransferHost host,
        ExternalEmbroideryWindow destination,
        string pesPath,
        CancellationToken cancellationToken)
    {
        if (host.StitchCount(destination.Handle) is not { } originalCount)
        {
            Trace.TraceWarning("Could not read the destination PE-DESIGN stitch count.");
            return DrawIssue.TargetWindow;
        }
        int? originalOrderCount = host.SewingOrderCount(destination.Handle);

        ClipboardSnapshotData? previousClipboard = host.CaptureClipboard();
        uint clipboardVersion = host.GetClipboardSequenceNumber();
        int? sourcePid = host.StartStagingProcess(destination.Executable, pesPath);
        if (sourcePid is not { } pid || pid == destination.ProcessId)
            return DrawIssue.AutomationFailed;

        ExternalEmbroideryWindow? staging = null;
        bool pasteConfirmed = false;
        try
        {
            string filename = ExtractFileName(pesPath);
            bool opened = await WaitAsync(() =>
            {
                staging = FindStagingWindow(host, pid, filename, destination);
                return staging is not null && IsCurrent(host, staging);
            }, stagingOpenTimeout, cancellationToken).ConfigureAwait(false);
            if (!opened || staging is null)
            {
                Trace.TraceWarning("PE-DESIGN did not load the staging PES. Found matching window: {0}.", staging is not null);
                return DrawIssue.TargetWindow;
            }

            if (!host.MakeTransparent(staging.Handle))
            {
                Trace.TraceWarning("Could not hide the temporary PE-DESIGN window.");
                return DrawIssue.AutomationFailed;
            }
            if (!host.IsWindowVisible(staging.Handle))
            {
                host.ShowWindowAsync(staging.Handle, SwShowNoActivate);
                if (!await WaitAsync(() => host.IsWindowVisible(staging.Handle), shortWaitTimeout, cancellationToken).ConfigureAwait(false))
                    return DrawIssue.FocusLost;
            }
            if (!await ActivateAsync(host, staging, cancellationToken).ConfigureAwait(false))
                return DrawIssue.FocusLost;

            int? sourceStitches = null;
            if (!await WaitAsync(() =>
                {
                    sourceStitches = host.StitchCount(staging.Handle);
                    return sourceStitches > 0;
                }, shortWaitTimeout, cancellationToken).ConfigureAwait(false))
            {
                Trace.TraceWarning("PE-DESIGN opened the temporary window without an available stitch count.");
                return DrawIssue.TargetWindow;
            }

            if (!await host.ShortcutAsync(staging.Handle, 0x41).ConfigureAwait(false))
                return DrawIssue.InputBlocked;
            if (postSelectDelay > TimeSpan.Zero)
                await Task.Delay(postSelectDelay, cancellationToken).ConfigureAwait(false);
            if (!IsCurrent(host, staging)
                || host.GetClipboardSequenceNumber() != clipboardVersion
                || !await host.ShortcutAsync(staging.Handle, 0x43).ConfigureAwait(false))
                return DrawIssue.FocusLost;

            bool copied = await WaitAsync(
                () => host.ProcessId(host.GetClipboardOwner()) == pid,
                shortWaitTimeout,
                cancellationToken).ConfigureAwait(false);
            if (!copied)
            {
                Trace.TraceWarning("PE-DESIGN did not take clipboard ownership. Sequence changed: {0}.",
                    host.GetClipboardSequenceNumber() != clipboardVersion);
                return DrawIssue.AutomationFailed;
            }

            if (!await ActivateAsync(host, destination, cancellationToken).ConfigureAwait(false)
                || host.ProcessId(host.GetClipboardOwner()) != pid
                || host.StitchCount(destination.Handle) != originalCount
                || host.SewingOrderCount(destination.Handle) != originalOrderCount)
                return DrawIssue.FocusLost;
            cancellationToken.ThrowIfCancellationRequested();
            if (!await host.ShortcutAsync(destination.Handle, 0x56).ConfigureAwait(false))
                return DrawIssue.InputBlocked;

            pasteConfirmed = await WaitAsync(() => IsCurrent(host, destination) &&
                (host.SewingOrderCount(destination.Handle) > originalOrderCount
                 || (sourceStitches != originalCount && host.StitchCount(destination.Handle) == sourceStitches)),
                pasteConfirmTimeout, CancellationToken.None).ConfigureAwait(false);
        }
        finally
        {
            if (host.ProcessId(host.GetClipboardOwner()) == pid)
            {
                try { host.RestoreClipboard(previousClipboard); }
                catch (ExternalException error)
                {
                    Trace.TraceWarning("Restoring the clipboard failed: {0}", error.GetType().Name);
                }
            }
            if (staging is not null && IsCurrent(host, staging)
                && staging.Handle != destination.Handle && staging.ProcessId == pid)
            {
                bool destinationWasActive = host.GetForegroundWindow() == destination.Handle;
                host.PostMessage(staging.Handle, WmClose, 0, 0);
                await WaitAsync(() => host.ProcessId(staging.Handle) != pid,
                    shortWaitTimeout, CancellationToken.None).ConfigureAwait(false);
                if (pasteConfirmed && destinationWasActive && IsCurrent(host, destination)
                    && host.GetForegroundWindow() != destination.Handle)
                    await ActivateAsync(host, destination, CancellationToken.None).ConfigureAwait(false);
            }
        }
        return pasteConfirmed && IsCurrent(host, destination) ? DrawIssue.None : DrawIssue.TransferNotConfirmed;
    }

    private static ExternalEmbroideryWindow? FindStagingWindow(
        IWindowsTransferHost host,
        int processId,
        string filename,
        ExternalEmbroideryWindow destination)
    {
        foreach (nint handle in host.TopLevelWindows(visibleOnly: false))
        {
            if (handle == destination.Handle || host.ProcessId(handle) != processId)
                continue;
            string title = host.Title(handle);
            if (title.StartsWith(filename + " - ", StringComparison.OrdinalIgnoreCase)
                && IsDesignTitle(title, TargetSoftware.PeDesign))
                return new ExternalEmbroideryWindow(handle, processId, title, destination.Executable, TargetSoftware.PeDesign);
        }
        return null;
    }

    private async Task<DrawIssue> ImportIntoWilcomAsync(
        IWindowsTransferHost host,
        ExternalEmbroideryWindow destination,
        string pesPath,
        CancellationToken cancellationToken)
    {
        int? command = host.ImportCommand(destination.Handle);
        if (command is null)
            return DrawIssue.ImportUnavailable;
        if (!await ActivateAsync(host, destination, cancellationToken).ConfigureAwait(false))
            return DrawIssue.FocusLost;
        cancellationToken.ThrowIfCancellationRequested();
        if (!host.PostMessage(destination.Handle, WmCommand, command.Value, 0))
            return DrawIssue.InputBlocked;

        nint dialog = 0;
        nint filename = 0;
        bool ready = await WaitAsync(() =>
        {
            dialog = host.GetForegroundWindow();
            if (dialog == destination.Handle || host.ProcessId(dialog) != destination.ProcessId
                || host.GetAncestor(dialog, 3) != destination.Handle)
                return false;
            filename = host.FindFilenameEdit(dialog);
            return filename != 0 && host.GetDlgItem(dialog, 1) != 0;
        }, pasteConfirmTimeout, cancellationToken).ConfigureAwait(false);
        if (!ready || !SameDocument(host, destination))
            return DrawIssue.ImportUnavailable;
        cancellationToken.ThrowIfCancellationRequested();
        if (!host.SetControlText(filename, pesPath) || host.ControlText(filename) != pesPath
            || host.GetForegroundWindow() != dialog)
            return DrawIssue.InputBlocked;
        if (!host.PostMessage(dialog, WmCommand, 1, host.GetDlgItem(dialog, 1)))
            return DrawIssue.InputBlocked;

        return await WaitAsync(() => IsCurrent(host, destination) && !host.IsWindow(dialog),
            wilcomConfirmTimeout, CancellationToken.None).ConfigureAwait(false)
            ? DrawIssue.None
            : DrawIssue.TransferNotConfirmed;
    }

    private async Task<bool> ActivateAsync(
        IWindowsTransferHost host,
        ExternalEmbroideryWindow window,
        CancellationToken cancellationToken)
    {
        if (!IsCurrent(host, window))
            return false;
        if (host.IsIconic(window.Handle))
            host.ShowWindowAsync(window.Handle, SwRestore);
        host.SetForegroundWindow(window.Handle);
        return await WaitAsync(
            () => IsCurrent(host, window) && host.GetForegroundWindow() == window.Handle,
            shortWaitTimeout,
            cancellationToken).ConfigureAwait(false);
    }

    private async Task<bool> WaitAsync(Func<bool> condition, TimeSpan timeout, CancellationToken cancellationToken)
    {
        Stopwatch clock = Stopwatch.StartNew();
        do
        {
            cancellationToken.ThrowIfCancellationRequested();
            if (condition())
                return true;
            if (clock.Elapsed >= timeout)
                return false;
            await Task.Delay(pollInterval, cancellationToken).ConfigureAwait(false);
        } while (true);
    }

    private static IWindowsTransferHost CreatePlatformHost()
    {
        if (!OperatingSystem.IsWindows())
            throw new PlatformNotSupportedException("External embroidery transfer is only supported on Windows.");
        return Win32EmbroideryTransferHost.Instance;
    }
}

[SupportedOSPlatform("windows")]
internal sealed class Win32EmbroideryTransferHost : IWindowsTransferHost
{
    public static Win32EmbroideryTransferHost Instance { get; } = new();

    private const uint CfText = 1;
    private const uint CfOemText = 7;
    private const uint CfDib = 8;
    private const uint CfUnicodeText = 13;
    private const uint CfHdrop = 15;
    private const uint CfDibV5 = 17;
    private const uint GmemMoveable = 0x0002;
    private const int MaxClipboardSnapshotBytes = 16 * 1024 * 1024;

    private delegate bool Enumerate(nint window, nint parameter);

    [DllImport("user32.dll")] private static extern bool EnumWindows(Enumerate callback, nint parameter);
    [DllImport("user32.dll")] private static extern bool EnumChildWindows(nint parent, Enumerate callback, nint parameter);
    [DllImport("user32.dll", EntryPoint = "IsWindowVisible")] private static extern bool NativeIsWindowVisible(nint window);
    [DllImport("user32.dll", EntryPoint = "IsWindow")] private static extern bool NativeIsWindow(nint window);
    [DllImport("user32.dll", EntryPoint = "IsWindowEnabled")] private static extern bool NativeIsWindowEnabled(nint window);
    [DllImport("user32.dll", EntryPoint = "IsIconic")] private static extern bool NativeIsIconic(nint window);
    [DllImport("user32.dll", EntryPoint = "ShowWindowAsync")] private static extern bool NativeShowWindowAsync(nint window, int command);
    [DllImport("user32.dll", EntryPoint = "SetForegroundWindow")] private static extern bool NativeSetForegroundWindow(nint window);
    [DllImport("user32.dll", EntryPoint = "GetForegroundWindow")] private static extern nint NativeGetForegroundWindow();
    [DllImport("user32.dll", EntryPoint = "GetAncestor")] private static extern nint NativeGetAncestor(nint window, uint flags);
    [DllImport("user32.dll", EntryPoint = "GetDlgItem")] private static extern nint NativeGetDlgItem(nint window, int id);
    [DllImport("user32.dll")] private static extern nint GetParent(nint window);
    [DllImport("user32.dll")] private static extern int GetDlgCtrlID(nint window);
    [DllImport("user32.dll", EntryPoint = "PostMessageW")] private static extern bool NativePostMessage(nint window, uint message, nint wParam, nint lParam);
    [DllImport("user32.dll", EntryPoint = "GetClipboardSequenceNumber")] private static extern uint NativeGetClipboardSequenceNumber();
    [DllImport("user32.dll", EntryPoint = "GetClipboardOwner")] private static extern nint NativeGetClipboardOwner();
    [DllImport("user32.dll")] private static extern bool OpenClipboard(nint hWndNewOwner);
    [DllImport("user32.dll")] private static extern bool CloseClipboard();
    [DllImport("user32.dll")] private static extern bool EmptyClipboard();
    [DllImport("user32.dll")] private static extern uint EnumClipboardFormats(uint format);
    [DllImport("user32.dll")] private static extern nint GetClipboardData(uint uFormat);
    [DllImport("user32.dll")] private static extern nint SetClipboardData(uint uFormat, nint hMem);
    [DllImport("kernel32.dll")] private static extern nuint GlobalSize(nint hMem);
    [DllImport("kernel32.dll")] private static extern nint GlobalLock(nint hMem);
    [DllImport("kernel32.dll")] private static extern bool GlobalUnlock(nint hMem);
    [DllImport("kernel32.dll")] private static extern nint GlobalAlloc(uint uFlags, nuint dwBytes);
    [DllImport("kernel32.dll")] private static extern nint GlobalFree(nint hMem);
    [DllImport("user32.dll", EntryPoint = "GetWindowLongW")] private static extern int GetWindowLong(nint window, int index);
    [DllImport("user32.dll", EntryPoint = "SetWindowLongW")] private static extern int SetWindowLong(nint window, int index, int value);
    [DllImport("user32.dll")] private static extern bool SetLayeredWindowAttributes(nint window, uint color, byte alpha, uint flags);
    [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(nint window, out int pid);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern int GetWindowText(nint window, StringBuilder text, int capacity);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern int GetClassName(nint window, StringBuilder text, int capacity);
    [DllImport("user32.dll", CharSet = CharSet.Unicode, EntryPoint = "SendMessageTimeoutW")]
    private static extern nint MessageBuffer(nint window, uint message, nint wParam, StringBuilder text, uint flags, uint timeout, out nint result);
    [DllImport("user32.dll", CharSet = CharSet.Unicode, EntryPoint = "SendMessageTimeoutW")]
    private static extern nint MessageText(nint window, uint message, nint wParam, string text, uint flags, uint timeout, out nint result);
    [DllImport("user32.dll")] private static extern nint GetMenu(nint window);
    [DllImport("user32.dll")] private static extern int GetMenuItemCount(nint menu);
    [DllImport("user32.dll")] private static extern nint GetSubMenu(nint menu, int position);
    [DllImport("user32.dll")] private static extern uint GetMenuItemID(nint menu, int position);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int GetMenuString(nint menu, uint position, StringBuilder text, int capacity, uint flags);
    [DllImport("user32.dll")] private static extern uint SendInput(uint count, KeyboardInput[] input, int size);

    [StructLayout(LayoutKind.Sequential)]
    private struct MouseInput { public int X, Y; public uint Data, Flags, Time; public nuint Extra; }
    [StructLayout(LayoutKind.Sequential)]
    private struct KeyInput { public ushort Key, Scan; public uint Flags, Time; public nuint Extra; }
    [StructLayout(LayoutKind.Explicit)]
    private struct InputData
    {
        [FieldOffset(0)] public MouseInput Mouse;
        [FieldOffset(0)] public KeyInput Keyboard;
    }
    [StructLayout(LayoutKind.Sequential)]
    private struct KeyboardInput
    {
        public uint Type;
        public InputData Data;
        public static KeyboardInput Key(ushort key, uint flags = 0) =>
            new() { Type = 1, Data = new InputData { Keyboard = new KeyInput { Key = key, Flags = flags } } };
    }

    public bool IsWindow(nint window) => NativeIsWindow(window);
    public bool IsWindowEnabled(nint window) => NativeIsWindowEnabled(window);
    public bool IsWindowVisible(nint window) => NativeIsWindowVisible(window);
    public bool IsIconic(nint window) => NativeIsIconic(window);
    public bool ShowWindowAsync(nint window, int command) => NativeShowWindowAsync(window, command);
    public bool SetForegroundWindow(nint window) => NativeSetForegroundWindow(window);
    public nint GetForegroundWindow() => NativeGetForegroundWindow();
    public nint GetAncestor(nint window, uint flags) => NativeGetAncestor(window, flags);
    public nint GetDlgItem(nint window, int id) => NativeGetDlgItem(window, id);
    public bool PostMessage(nint window, uint message, nint wParam, nint lParam) => NativePostMessage(window, message, wParam, lParam);
    public uint GetClipboardSequenceNumber() => NativeGetClipboardSequenceNumber();
    public nint GetClipboardOwner() => NativeGetClipboardOwner();
    public int ProcessId(nint window) => GetWindowThreadProcessId(window, out int pid) == 0 ? 0 : pid;

    public string? GetProcessExecutable(int processId)
    {
        try
        {
            using Process process = Process.GetProcessById(processId);
            return process.MainModule?.FileName;
        }
        catch (Exception error) when (error is ArgumentException or InvalidOperationException or Win32Exception)
        {
            return null;
        }
    }

    public IReadOnlyList<nint> TopLevelWindows(bool visibleOnly = true)
    {
        List<nint> windows = [];
        EnumWindows((window, _) =>
        {
            if (!visibleOnly || NativeIsWindowVisible(window))
                windows.Add(window);
            return true;
        }, 0);
        return windows;
    }

    public bool MakeTransparent(nint window)
    {
        const int ExtendedStyle = -20;
        const int Layered = 0x00080000;
        const uint UseAlpha = 0x2;
        int oldStyle = GetWindowLong(window, ExtendedStyle);
        SetWindowLong(window, ExtendedStyle, oldStyle | Layered);
        return SetLayeredWindowAttributes(window, 0, 0, UseAlpha);
    }

    public string Title(nint window)
    {
        StringBuilder buffer = new(512);
        GetWindowText(window, buffer, buffer.Capacity);
        return buffer.ToString();
    }

    public string ControlText(nint window)
    {
        StringBuilder buffer = new(1024);
        return MessageBuffer(window, 0x000D, buffer.Capacity, buffer, 2, 300, out _) != 0 ? buffer.ToString() : "";
    }

    public bool SetControlText(nint window, string text) =>
        MessageText(window, 0x000C, 0, text, 2, 300, out nint result) != 0 && result != 0;

    public int? StitchCount(nint window)
    {
        nint counter = FindChild(window, child => GetDlgCtrlID(child) == 1698);
        string total = ControlText(counter).Trim().TrimStart('/');
        if (total is "…" or "..." or "---")
            return 0;
        return int.TryParse(total, NumberStyles.AllowThousands, CultureInfo.CurrentCulture, out int count)
            ? count
            : null;
    }

    public int? SewingOrderCount(nint window)
    {
        nint order = FindChild(window, child => GetDlgCtrlID(child) == 1931);
        if (order == 0)
            return null;
        int count = 0;
        EnumChildWindows(order, (child, _) =>
        {
            if (GetParent(child) == order)
                count++;
            return true;
        }, 0);
        return count;
    }

    public nint FindFilenameEdit(nint dialog)
    {
        nint combo = NativeGetDlgItem(dialog, 0x047C);
        nint edit = NativeGetDlgItem(dialog, 0x0480);
        if (edit != 0 || combo == 0)
            return edit;
        return FindChild(combo, child =>
        {
            StringBuilder name = new(32);
            GetClassName(child, name, name.Capacity);
            return name.ToString() == "Edit";
        });
    }

    public int? ImportCommand(nint window) => ImportMenuItem(GetMenu(window));

    public async Task<bool> ShortcutAsync(nint window, ushort key)
    {
        if (NativeGetForegroundWindow() != window)
            return false;
        int size = Marshal.SizeOf<KeyboardInput>();
        uint pressed = SendInput(2, [KeyboardInput.Key(0x11), KeyboardInput.Key(key)], size);
        await Task.Delay(50).ConfigureAwait(false);
        uint released = SendInput(2, [KeyboardInput.Key(key, 2), KeyboardInput.Key(0x11, 2)], size);
        return pressed == 2 && released == 2;
    }

    public ClipboardSnapshotData? CaptureClipboard()
    {
        if (!TryOpenClipboardWithRetry())
            return null;
        try
        {
            List<(uint Format, byte[] Bytes)> entries = [];
            int totalBytes = 0;
            uint format = 0;
            while ((format = EnumClipboardFormats(format)) != 0)
            {
                if (!IsSupportedMemoryClipboardFormat(format))
                    continue;
                nint handle = GetClipboardData(format);
                if (handle == 0)
                    continue;
                nuint size = GlobalSize(handle);
                if (size == 0 || size > (nuint)(MaxClipboardSnapshotBytes - totalBytes))
                    continue;
                nint ptr = GlobalLock(handle);
                if (ptr == 0)
                    continue;
                try
                {
                    byte[] copy = new byte[(int)size];
                    Marshal.Copy(ptr, copy, 0, copy.Length);
                    entries.Add((format, copy));
                    totalBytes += copy.Length;
                }
                finally
                {
                    GlobalUnlock(handle);
                }
            }
            return entries.Count == 0 ? null : new ClipboardSnapshotData(entries);
        }
        finally
        {
            CloseClipboard();
        }
    }

    public void RestoreClipboard(ClipboardSnapshotData? snapshot)
    {
        if (!TryOpenClipboardWithRetry())
            throw new ExternalException("Could not open Windows clipboard for restoration.");
        try
        {
            EmptyClipboard();
            if (snapshot is null)
                return;
            foreach ((uint format, byte[] bytes) in snapshot.Entries)
            {
                if (bytes.Length == 0)
                    continue;
                nint mem = GlobalAlloc(GmemMoveable, (nuint)bytes.Length);
                if (mem == 0)
                    continue;
                nint ptr = GlobalLock(mem);
                if (ptr == 0)
                {
                    GlobalFree(mem);
                    continue;
                }
                try
                {
                    Marshal.Copy(bytes, 0, ptr, bytes.Length);
                }
                finally
                {
                    GlobalUnlock(mem);
                }
                if (SetClipboardData(format, mem) == 0)
                    GlobalFree(mem);
            }
        }
        finally
        {
            CloseClipboard();
        }
    }

    public int? StartStagingProcess(string executable, string pesPath)
    {
        ProcessStartInfo start = new(executable)
        {
            UseShellExecute = false,
            WindowStyle = ProcessWindowStyle.Hidden
        };
        start.ArgumentList.Add(pesPath);
        using Process? process = Process.Start(start);
        return process?.Id;
    }

    private static bool TryOpenClipboardWithRetry()
    {
        for (int attempt = 0; attempt < 3; attempt++)
        {
            if (OpenClipboard(0))
                return true;
            Thread.Sleep(50);
        }
        return false;
    }

    private static bool IsSupportedMemoryClipboardFormat(uint format) =>
        format is CfText or CfOemText or CfDib or CfUnicodeText or CfHdrop or CfDibV5
        || format >= 0xC000;

    private static nint FindChild(nint window, Func<nint, bool> matches)
    {
        nint found = 0;
        EnumChildWindows(window, (child, _) =>
        {
            if (!matches(child))
                return true;
            found = child;
            return false;
        }, 0);
        return found;
    }

    private static int? ImportMenuItem(nint menu)
    {
        for (int index = 0; index < GetMenuItemCount(menu); index++)
        {
            nint child = GetSubMenu(menu, index);
            if (child != 0)
            {
                if (ImportMenuItem(child) is { } nested)
                    return nested;
                continue;
            }
            StringBuilder label = new(128);
            GetMenuString(menu, (uint)index, label, label.Capacity, 0x0400);
            string action = label.ToString().Split('\t', 2)[0].Replace("&", "").TrimEnd('.', '…', ' ');
            uint id = GetMenuItemID(menu, index);
            if (id is > 0 and <= ushort.MaxValue && action is ("Import Embroidery" or "Insert Design"))
                return (int)id;
        }
        return null;
    }
}
