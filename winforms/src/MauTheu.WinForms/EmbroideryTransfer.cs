using System.ComponentModel;
using System.Diagnostics;
using System.Globalization;
using System.Runtime.InteropServices;
using System.Text;
using MauTheu.Application;
using MauTheu.Domain;

namespace MauTheu.WinForms;

internal sealed record EmbroideryWindow(nint Handle, int ProcessId, string Title, string Executable)
{
    public bool IsCurrent => NativeWindow.IsWindow(Handle) && NativeWindow.IsWindowEnabled(Handle)
        && NativeWindow.ProcessId(Handle) == ProcessId && SameDocument;

    public bool SameDocument => string.Equals(NativeWindow.Title(Handle).Replace("*", ""), Title.Replace("*", ""),
        StringComparison.Ordinal);
}

internal static class EmbroideryTransfer
{
    public static IReadOnlyList<EmbroideryWindow> FindWindows(TargetSoftware target)
    {
        List<EmbroideryWindow> matches = [];
        foreach (nint window in NativeWindow.TopLevelWindows())
        {
            // Title filtering also excludes secondary windows such as settings and the startup wizard.
            string title = NativeWindow.Title(window);
            if (!IsDesignTitle(title, target)) continue;
            int pid = NativeWindow.ProcessId(window);
            if (pid == 0) continue;
            try
            {
                using Process process = Process.GetProcessById(pid);
                string? exe = process.MainModule?.FileName;
                if (exe is not null && IsTargetExecutable(exe, target))
                    matches.Add(new EmbroideryWindow(window, pid, title, exe));
            }
            catch (Exception error) when (error is ArgumentException or InvalidOperationException or Win32Exception)
            {
                // A window may have closed, or it may belong to an inaccessible process.
            }
        }
        return matches;
    }

    private static bool IsDesignTitle(string title, TargetSoftware target) => target == TargetSoftware.PeDesign
        ? title.EndsWith(" - Layout & Editing", StringComparison.OrdinalIgnoreCase)
        : title.Contains("EmbroideryStudio", StringComparison.OrdinalIgnoreCase)
          || title.Contains("Wilcom", StringComparison.OrdinalIgnoreCase);

    private static bool IsTargetExecutable(string executable, TargetSoftware target) => target == TargetSoftware.PeDesign
        ? string.Equals(Path.GetFileName(executable), "Embedit.exe", StringComparison.OrdinalIgnoreCase)
        : executable.Contains("Wilcom", StringComparison.OrdinalIgnoreCase)
          && Path.GetFileNameWithoutExtension(executable).StartsWith("ES", StringComparison.OrdinalIgnoreCase);

    public static Task<DrawIssue> ImportAsync(EmbroideryWindow destination, TargetSoftware target, string pes,
        CancellationToken cancellationToken)
    {
        if (!destination.IsCurrent)
            return Task.FromResult(DrawIssue.TargetWindow);
        return target == TargetSoftware.PeDesign
            ? ImportIntoPeDesignAsync(destination, pes, cancellationToken)
            : ImportIntoWilcomAsync(destination, pes, cancellationToken);
    }

    private static async Task<DrawIssue> ImportIntoPeDesignAsync(EmbroideryWindow destination, string pes,
        CancellationToken cancellationToken)
    {
        if (NativeWindow.StitchCount(destination.Handle) is not { } originalCount)
        {
            Trace.TraceWarning("Could not read the destination PE-DESIGN stitch count.");
            return DrawIssue.TargetWindow;
        }
        int? originalOrderCount = NativeWindow.SewingOrderCount(destination.Handle);

        // Layout & Editing opens a PES in its own process. Copy its stitch blocks with
        // the application's native clipboard format and paste them into the original page.
        IDataObject? previousClipboard = Clipboard.GetDataObject();
        uint clipboardVersion = NativeWindow.GetClipboardSequenceNumber();
        ProcessStartInfo start = new(destination.Executable)
        {
            UseShellExecute = false, WindowStyle = ProcessWindowStyle.Hidden
        };
        start.ArgumentList.Add(pes);
        using Process? source = Process.Start(start);
        if (source is null || source.Id == destination.ProcessId) return DrawIssue.AutomationFailed;
        EmbroideryWindow? staging = null;
        bool pasteConfirmed = false;
        try
        {
            string filename = Path.GetFileName(pes);
            bool opened = await WaitAsync(() =>
            {
                staging = FindStagingWindow(source.Id, filename, destination);
                return staging is { IsCurrent: true };
            }, TimeSpan.FromSeconds(15), cancellationToken);
            if (!opened || staging is null)
            {
                Trace.TraceWarning("PE-DESIGN did not load the staging PES. Found matching window: {0}.", staging is not null);
                return DrawIssue.TargetWindow;
            }
            // The temporary PE-DESIGN instance needs keyboard focus briefly to copy.
            // Keep its canvas invisible even while Windows processes its shortcuts.
            if (!NativeWindow.MakeTransparent(staging.Handle))
            {
                Trace.TraceWarning("Could not hide the temporary PE-DESIGN window.");
                return DrawIssue.AutomationFailed;
            }
            if (!NativeWindow.IsWindowVisible(staging.Handle))
            {
                NativeWindow.ShowWindowAsync(staging.Handle, NativeWindow.ShowWithoutActivation);
                if (!await WaitAsync(() => NativeWindow.IsWindowVisible(staging.Handle),
                        TimeSpan.FromSeconds(2), cancellationToken))
                    return DrawIssue.FocusLost;
            }
            if (!await ActivateAsync(staging, cancellationToken)) return DrawIssue.FocusLost;
            int? sourceStitches = null;
            if (!await WaitAsync(() =>
                {
                    sourceStitches = NativeWindow.StitchCount(staging.Handle);
                    return sourceStitches > 0;
                }, TimeSpan.FromSeconds(3), cancellationToken))
            {
                Trace.TraceWarning("PE-DESIGN opened the temporary window without an available stitch count.");
                return DrawIssue.TargetWindow;
            }
            if (!await NativeWindow.ShortcutAsync(staging.Handle, 0x41)) return DrawIssue.InputBlocked;
            await Task.Delay(150, cancellationToken);
            if (!staging.IsCurrent ||
                NativeWindow.GetClipboardSequenceNumber() != clipboardVersion ||
                !await NativeWindow.ShortcutAsync(staging.Handle, 0x43))
                return DrawIssue.FocusLost;

            // Some PE-DESIGN clipboard formats are rendered on Paste. Ownership identifies
            // this transfer even if Windows has not incremented the sequence number yet.
            bool copied = await WaitAsync(() => NativeWindow.ProcessId(NativeWindow.GetClipboardOwner()) == source.Id,
                TimeSpan.FromSeconds(3), cancellationToken);
            if (!copied)
            {
                Trace.TraceWarning("PE-DESIGN did not take clipboard ownership. Sequence changed: {0}.",
                    NativeWindow.GetClipboardSequenceNumber() != clipboardVersion);
                return DrawIssue.AutomationFailed;
            }

            if (!await ActivateAsync(destination, cancellationToken)
                || NativeWindow.ProcessId(NativeWindow.GetClipboardOwner()) != source.Id
                || NativeWindow.StitchCount(destination.Handle) != originalCount
                || NativeWindow.SewingOrderCount(destination.Handle) != originalOrderCount)
                return DrawIssue.FocusLost;
            cancellationToken.ThrowIfCancellationRequested();
            if (!await NativeWindow.ShortcutAsync(destination.Handle, 0x56)) return DrawIssue.InputBlocked;

            // The simulator shows only the pasted selection. Sewing Order counts the whole
            // design, including when the new selection is smaller than the previous one.
            pasteConfirmed = await WaitAsync(() => destination.IsCurrent &&
                (NativeWindow.SewingOrderCount(destination.Handle) > originalOrderCount
                 || (sourceStitches != originalCount && NativeWindow.StitchCount(destination.Handle) == sourceStitches)),
                TimeSpan.FromSeconds(5), CancellationToken.None);
        }
        finally
        {
            if (NativeWindow.ProcessId(NativeWindow.GetClipboardOwner()) == source.Id)
            {
                try
                {
                    if (previousClipboard is null) Clipboard.Clear();
                    else Clipboard.SetDataObject(previousClipboard, copy: true, retryTimes: 3, retryDelay: 50);
                }
                catch (ExternalException error)
                {
                    Trace.TraceWarning("Restoring the clipboard failed: {0}", error.GetType().Name);
                }
            }
            if (staging is { IsCurrent: true } && staging.Handle != destination.Handle && staging.ProcessId == source.Id)
            {
                bool destinationWasActive = NativeWindow.GetForegroundWindow() == destination.Handle;
                NativeWindow.PostMessage(staging.Handle, NativeWindow.Close, 0, 0);
                await WaitAsync(() => NativeWindow.ProcessId(staging.Handle) != source.Id,
                    TimeSpan.FromSeconds(2), CancellationToken.None);
                if (pasteConfirmed && destinationWasActive && destination.IsCurrent
                    && NativeWindow.GetForegroundWindow() != destination.Handle)
                    await ActivateAsync(destination, CancellationToken.None);
            }
        }
        return pasteConfirmed && destination.IsCurrent ? DrawIssue.None : DrawIssue.TransferNotConfirmed;
    }

    private static EmbroideryWindow? FindStagingWindow(int processId, string filename, EmbroideryWindow destination)
    {
        foreach (nint handle in NativeWindow.TopLevelWindows(visibleOnly: false))
        {
            if (handle == destination.Handle || NativeWindow.ProcessId(handle) != processId) continue;
            string title = NativeWindow.Title(handle);
            if (title.StartsWith(filename + " - ", StringComparison.OrdinalIgnoreCase)
                && IsDesignTitle(title, TargetSoftware.PeDesign))
                return new EmbroideryWindow(handle, processId, title, destination.Executable);
        }
        return null;
    }

    private static async Task<DrawIssue> ImportIntoWilcomAsync(EmbroideryWindow destination, string pes,
        CancellationToken cancellationToken)
    {
        int? command = NativeWindow.ImportCommand(destination.Handle);
        if (command is null) return DrawIssue.ImportUnavailable;
        if (!await ActivateAsync(destination, cancellationToken)) return DrawIssue.FocusLost;
        cancellationToken.ThrowIfCancellationRequested();
        if (!NativeWindow.PostMessage(destination.Handle, NativeWindow.Command, command.Value, 0))
            return DrawIssue.InputBlocked;

        nint dialog = 0;
        nint filename = 0;
        bool ready = await WaitAsync(() =>
        {
            dialog = NativeWindow.GetForegroundWindow();
            if (dialog == destination.Handle || NativeWindow.ProcessId(dialog) != destination.ProcessId
                || NativeWindow.GetAncestor(dialog, 3) != destination.Handle)
                return false;
            filename = NativeWindow.FindFilenameEdit(dialog);
            return filename != 0 && NativeWindow.GetDlgItem(dialog, 1) != 0;
        }, TimeSpan.FromSeconds(5), cancellationToken);
        if (!ready || !destination.SameDocument) return DrawIssue.ImportUnavailable;
        cancellationToken.ThrowIfCancellationRequested();
        if (!NativeWindow.SetControlText(filename, pes) || NativeWindow.ControlText(filename) != pes
            || NativeWindow.GetForegroundWindow() != dialog)
            return DrawIssue.InputBlocked;
        if (!NativeWindow.PostMessage(dialog, NativeWindow.Command, 1, NativeWindow.GetDlgItem(dialog, 1)))
            return DrawIssue.InputBlocked;

        return await WaitAsync(() => destination.IsCurrent && !NativeWindow.IsWindow(dialog),
            TimeSpan.FromSeconds(10), CancellationToken.None)
            ? DrawIssue.None : DrawIssue.TransferNotConfirmed;
    }

    private static async Task<bool> ActivateAsync(EmbroideryWindow window, CancellationToken cancellationToken)
    {
        if (!window.IsCurrent) return false;
        if (NativeWindow.IsIconic(window.Handle)) NativeWindow.ShowWindowAsync(window.Handle, 9);
        NativeWindow.SetForegroundWindow(window.Handle);
        return await WaitAsync(() => window.IsCurrent && NativeWindow.GetForegroundWindow() == window.Handle,
            TimeSpan.FromSeconds(2), cancellationToken);
    }

    private static async Task<bool> WaitAsync(Func<bool> condition, TimeSpan timeout, CancellationToken cancellationToken)
    {
        Stopwatch clock = Stopwatch.StartNew();
        do
        {
            cancellationToken.ThrowIfCancellationRequested();
            if (condition()) return true;
            if (clock.Elapsed >= timeout) return false;
            await Task.Delay(60, cancellationToken);
        } while (true);
    }
}

internal static class NativeWindow
{
    public const uint Close = 0x0010;
    public const uint Command = 0x0111;
    public const int ShowWithoutActivation = 8;

    internal delegate bool Enumerate(nint window, nint parameter);

    [DllImport("user32.dll")] private static extern bool EnumWindows(Enumerate callback, nint parameter);
    [DllImport("user32.dll")] private static extern bool EnumChildWindows(nint parent, Enumerate callback, nint parameter);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(nint window);
    [DllImport("user32.dll")] public static extern bool IsWindow(nint window);
    [DllImport("user32.dll")] public static extern bool IsWindowEnabled(nint window);
    [DllImport("user32.dll")] public static extern bool IsIconic(nint window);
    [DllImport("user32.dll")] public static extern bool ShowWindowAsync(nint window, int command);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(nint window);
    [DllImport("user32.dll")] public static extern nint GetForegroundWindow();
    [DllImport("user32.dll")] public static extern nint GetAncestor(nint window, uint flags);
    [DllImport("user32.dll")] public static extern nint GetDlgItem(nint window, int id);
    [DllImport("user32.dll")] private static extern nint GetParent(nint window);
    [DllImport("user32.dll")] private static extern int GetDlgCtrlID(nint window);
    [DllImport("user32.dll")] public static extern bool PostMessage(nint window, uint message, nint wParam, nint lParam);
    [DllImport("user32.dll")] public static extern uint GetClipboardSequenceNumber();
    [DllImport("user32.dll")] public static extern nint GetClipboardOwner();
    [DllImport("user32.dll", EntryPoint = "GetWindowLongW")]
    private static extern int GetWindowLong(nint window, int index);
    [DllImport("user32.dll", EntryPoint = "SetWindowLongW")]
    private static extern int SetWindowLong(nint window, int index, int value);
    [DllImport("user32.dll")] private static extern bool SetLayeredWindowAttributes(nint window, uint color, byte alpha, uint flags);
    [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(nint window, out int pid);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int GetWindowText(nint window, StringBuilder text, int capacity);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int GetClassName(nint window, StringBuilder text, int capacity);
    [DllImport("user32.dll", CharSet = CharSet.Unicode, EntryPoint = "SendMessageTimeoutW")]
    private static extern nint MessageBuffer(nint window, uint message, nint wParam, StringBuilder text,
        uint flags, uint timeout, out nint result);
    [DllImport("user32.dll", CharSet = CharSet.Unicode, EntryPoint = "SendMessageTimeoutW")]
    private static extern nint MessageText(nint window, uint message, nint wParam, string text,
        uint flags, uint timeout, out nint result);
    [DllImport("user32.dll")] private static extern nint GetMenu(nint window);
    [DllImport("user32.dll")] private static extern int GetMenuItemCount(nint menu);
    [DllImport("user32.dll")] private static extern nint GetSubMenu(nint menu, int position);
    [DllImport("user32.dll")] private static extern uint GetMenuItemID(nint menu, int position);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int GetMenuString(nint menu, uint position, StringBuilder text, int capacity, uint flags);
    [DllImport("user32.dll")] private static extern uint SendInput(uint count, KeyboardInput[] input, int size);

    // The union must have the size/alignment of MOUSEINPUT as well as KEYBDINPUT.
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

    public static int ProcessId(nint window) => GetWindowThreadProcessId(window, out int pid) == 0 ? 0 : pid;

    public static IReadOnlyList<nint> TopLevelWindows(bool visibleOnly = true)
    {
        List<nint> windows = [];
        EnumWindows((window, _) =>
        {
            if (!visibleOnly || IsWindowVisible(window)) windows.Add(window);
            return true;
        }, 0);
        return windows;
    }

    public static bool MakeTransparent(nint window)
    {
        const int ExtendedStyle = -20;
        const int Layered = 0x00080000;
        const uint UseAlpha = 0x2;
        int oldStyle = GetWindowLong(window, ExtendedStyle);
        SetWindowLong(window, ExtendedStyle, oldStyle | Layered);
        return SetLayeredWindowAttributes(window, 0, 0, UseAlpha);
    }

    public static string Title(nint window)
    {
        StringBuilder buffer = new(512);
        GetWindowText(window, buffer, buffer.Capacity);
        return buffer.ToString();
    }

    public static string ControlText(nint window)
    {
        StringBuilder buffer = new(1024);
        return MessageBuffer(window, 0x000D, buffer.Capacity, buffer, 2, 300, out _) != 0 ? buffer.ToString() : "";
    }

    public static bool SetControlText(nint window, string text) =>
        MessageText(window, 0x000C, 0, text, 2, 300, out nint result) != 0 && result != 0;

    public static int? StitchCount(nint window)
    {
        // PE-DESIGN 11's Stitch Simulator total is a standard Static control.
        nint counter = FindChild(window, child => GetDlgCtrlID(child) == 1698);
        string total = ControlText(counter).Trim().TrimStart('/');
        if (total is "…" or "..." or "---") return 0;
        return int.TryParse(total, NumberStyles.AllowThousands, CultureInfo.CurrentCulture, out int count)
            ? count : null;
    }

    public static int? SewingOrderCount(nint window)
    {
        nint order = FindChild(window, child => GetDlgCtrlID(child) == 1931);
        if (order == 0) return null;
        int count = 0;
        EnumChildWindows(order, (child, _) =>
        {
            if (GetParent(child) == order) count++;
            return true;
        }, 0);
        return count;
    }

    private static nint FindChild(nint window, Func<nint, bool> matches)
    {
        nint found = 0;
        EnumChildWindows(window, (child, _) =>
        {
            if (!matches(child)) return true;
            found = child;
            return false;
        }, 0);
        return found;
    }

    public static nint FindFilenameEdit(nint dialog)
    {
        nint combo = GetDlgItem(dialog, 0x047C);
        nint edit = GetDlgItem(dialog, 0x0480);
        if (edit != 0 || combo == 0) return edit;
        return FindChild(combo, child =>
        {
            StringBuilder name = new(32);
            GetClassName(child, name, name.Capacity);
            return name.ToString() == "Edit";
        });
    }

    public static int? ImportCommand(nint window) => ImportMenuItem(GetMenu(window));

    private static int? ImportMenuItem(nint menu)
    {
        for (int index = 0; index < GetMenuItemCount(menu); index++)
        {
            nint child = GetSubMenu(menu, index);
            if (child != 0)
            {
                if (ImportMenuItem(child) is { } nested) return nested;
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

    public static async Task<bool> ShortcutAsync(nint window, ushort key)
    {
        if (GetForegroundWindow() != window) return false;
        int size = Marshal.SizeOf<KeyboardInput>();
        uint pressed = SendInput(2, [KeyboardInput.Key(0x11), KeyboardInput.Key(key)], size);
        await Task.Delay(50);
        uint released = SendInput(2, [KeyboardInput.Key(key, 2), KeyboardInput.Key(0x11, 2)], size);
        return pressed == 2 && released == 2;
    }
}
