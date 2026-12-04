"""Drive native drawing tools in a user-opened, unsaved Windows design."""

import ctypes
from ctypes import wintypes as w
import json
import math
from pathlib import Path
import re
import time

from native_shapes import draw_positions


APPS = {
    "wilcom": r"Wilcom|Embroidery\s*Studio",
    "pe-design": r"PE[- ]DESIGN|Layout\s*[&+]\s*Editing",
}
TOOLS = {
    "wilcom": {
        "RUN": "Run",
        "NEEDLE_PATH": "Manual → Single stitch",
        "SATIN": "Complex Fill → Satin",
        "TATAMI": "Complex Fill → Tatami",
    },
    "pe-design": {
        "RUN": "Home → Shapes → Open Straight Line → Line sew type: Running Stitch",
        "SATIN": "Home → Shapes → Closed Straight Line → Not Sewn (Line) → Region: Satin Stitch",
        "TATAMI": "Home → Shapes → Closed Straight Line → Not Sewn (Line) → Region: Fill Stitch",
    },
}
PROFILE_KEY = r"Software\MauTheu\NativeDrawV2"
HOTKEYS = {8: 0x77, 9: 0x78, 10: 0x79}


class AutomationError(RuntimeError):
    def __init__(self, message, code="automation_failed"):
        super().__init__(message)
        self.code = code


class Keyboard(ctypes.Structure):
    _fields_ = [("vk", w.WORD), ("scan", w.WORD), ("flags", w.DWORD),
                ("time", w.DWORD), ("extra", w.WPARAM)]


class Mouse(ctypes.Structure):
    _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("data", w.DWORD), ("flags", w.DWORD),
                ("time", w.DWORD), ("extra", w.WPARAM)]


class InputData(ctypes.Union):
    _fields_ = [("keyboard", Keyboard), ("mouse", Mouse)]


class Input(ctypes.Structure):
    _fields_ = [("kind", w.DWORD), ("data", InputData)]


class Windows:
    def __init__(self):
        u = ctypes.WinDLL("user32", use_last_error=True)
        self.callback_type = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        prototypes = {
            "EnumWindows": (w.BOOL, self.callback_type, w.LPARAM),
            "GetWindowTextW": (ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int),
            "GetClassNameW": (ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int),
            "GetWindowThreadProcessId": (w.DWORD, w.HWND, ctypes.POINTER(w.DWORD)),
            "IsWindowVisible": (w.BOOL, w.HWND),
            "IsIconic": (w.BOOL, w.HWND),
            "ShowWindow": (w.BOOL, w.HWND, ctypes.c_int),
            "GetForegroundWindow": (w.HWND,),
            "SetForegroundWindow": (w.BOOL, w.HWND),
            "GetClientRect": (w.BOOL, w.HWND, ctypes.POINTER(w.RECT)),
            "ClientToScreen": (w.BOOL, w.HWND, ctypes.POINTER(w.POINT)),
            "ScreenToClient": (w.BOOL, w.HWND, ctypes.POINTER(w.POINT)),
            "GetCursorPos": (w.BOOL, ctypes.POINTER(w.POINT)),
            "SetCursorPos": (w.BOOL, ctypes.c_int, ctypes.c_int),
            "WindowFromPoint": (w.HWND, w.POINT),
            "IsChild": (w.BOOL, w.HWND, w.HWND),
            "GetDoubleClickTime": (w.UINT,),
            "GetSystemMetrics": (ctypes.c_int, ctypes.c_int),
            "GetDpiForWindow": (w.UINT, w.HWND),
            "SetProcessDpiAwarenessContext": (w.BOOL, ctypes.c_void_p),
            "RegisterHotKey": (w.BOOL, w.HWND, ctypes.c_int, w.UINT, w.UINT),
            "UnregisterHotKey": (w.BOOL, w.HWND, ctypes.c_int),
            "PeekMessageW": (w.BOOL, ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT, w.UINT),
            "SendInput": (w.UINT, w.UINT, ctypes.c_void_p, ctypes.c_int),
        }
        for name, (result, *arguments) in prototypes.items():
            method = getattr(u, name)
            method.restype, method.argtypes = result, arguments
        u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        self.u = u
        self.window = None
        self.window_pid = None
        self.window_size = None
        self.window_origin = None
        self.last_click = None
        self.canvas_window = None
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
        kernel.OpenProcess.restype = w.HANDLE
        kernel.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
        kernel.QueryFullProcessImageNameW.restype = w.BOOL
        kernel.CloseHandle.argtypes = [w.HANDLE]
        kernel.CloseHandle.restype = w.BOOL
        self.kernel = kernel

    def __enter__(self):
        registered = []
        for index, key in HOTKEYS.items():
            if not self.u.RegisterHotKey(None, index, 0x4000, key):
                for value in registered:
                    self.u.UnregisterHotKey(None, value)
                raise AutomationError(f"Windows không cấp được phím F{index}. Đóng bộ chạy khác hoặc ứng dụng đang giữ phím này.",
                                      "hotkeys_busy")
            registered.append(index)
        return self

    def __exit__(self, *_):
        for index in HOTKEYS:
            self.u.UnregisterHotKey(None, index)

    def title(self, hwnd):
        value = ctypes.create_unicode_buffer(1024)
        self.u.GetWindowTextW(hwnd, value, len(value))
        return value.value

    def class_name(self, hwnd):
        value = ctypes.create_unicode_buffer(256)
        self.u.GetClassNameW(hwnd, value, len(value))
        return value.value

    def process(self, hwnd):
        pid = w.DWORD()
        if hwnd:
            self.u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value

    def image_path(self, hwnd):
        handle = self.kernel.OpenProcess(0x1000, False, self.process(hwnd))
        if not handle:
            return ""
        try:
            size = w.DWORD(2048)
            value = ctypes.create_unicode_buffer(size.value)
            if self.kernel.QueryFullProcessImageNameW(handle, 0, value, ctypes.byref(size)):
                return value.value
            return ""
        finally:
            self.kernel.CloseHandle(handle)

    def executable(self, hwnd):
        return Path(self.image_path(hwnd)).name.lower()

    def installation(self):
        path = self.image_path(self.window)
        if not path:
            raise AutomationError("Không đọc được bộ cài phần mềm thêu.", "target_window")
        image = Path(path)
        metadata = image.stat()
        return [str(image).casefold(), metadata.st_size, metadata.st_mtime_ns]

    def target(self, app, title_override):
        ignored = {"chrome.exe", "msedge.exe", "firefox.exe", "explorer.exe", "cmd.exe",
                   "windowsterminal.exe", "powershell.exe", "pwsh.exe", "code.exe"}
        pattern = re.compile(title_override or APPS[app], re.IGNORECASE)
        matches = []

        @self.callback_type
        def collect(hwnd, unused):
            if self.u.IsWindowVisible(hwnd) and pattern.search(self.title(hwnd)) and self.class_name(hwnd) != "#32770":
                executable = self.executable(hwnd)
                if executable and executable not in ignored:
                    matches.append((hwnd, executable))
            return True

        self.u.EnumWindows(collect, 0)
        if len(matches) != 1:
            raise AutomationError(f"Cần đúng một cửa sổ {app} đang mở. Có thể chỉ định --window-title.")
        self.window, self.exe = matches[0]
        self.window_pid = self.process(self.window)
        if self.u.IsIconic(self.window):
            self.u.ShowWindow(self.window, 9)
        self.u.SetForegroundWindow(self.window)
        print(f"Cửa sổ {self.title(self.window)}. Nếu chưa ở trước, bấm để đưa lên.", flush=True)
        deadline = time.monotonic() + 12
        while self.u.GetForegroundWindow() != self.window:
            self.delay(0.1)
            if time.monotonic() >= deadline:
                raise AutomationError("Chưa đưa được cửa sổ phần mềm thêu lên trước.")
        self.window_size = self.size()
        self.window_origin = self.to_screen((0, 0))

    def size(self):
        rect = w.RECT()
        if not self.u.GetClientRect(self.window, ctypes.byref(rect)):
            raise AutomationError("Cửa sổ thiết kế không còn mở.")
        return rect.right, rect.bottom

    def to_screen(self, point):
        screen = w.POINT(*point)
        if not self.u.ClientToScreen(self.window, ctypes.byref(screen)):
            raise AutomationError("Không đổi được tọa độ cửa sổ.")
        return screen.x, screen.y

    def is_canvas(self, point):
        hwnd = self.u.WindowFromPoint(w.POINT(*self.to_screen(point)))
        if self.canvas_window is not None:
            return hwnd == self.canvas_window
        return hwnd == self.window or bool(self.u.IsChild(self.window, hwnd))

    def mark_canvas(self, bounds):
        left, top, right, bottom = bounds
        probes = ((left, top), (left, bottom), (right, top), (right, bottom),
                  ((left + right) // 2, (top + bottom) // 2))
        windows = {self.u.WindowFromPoint(w.POINT(*self.to_screen(point))) for point in probes}
        if len(windows) != 1 or not all(self.is_canvas(point) for point in probes):
            raise AutomationError("Khung đã chọn cắt qua thước, bảng công cụ hoặc cửa sổ khác.")
        self.canvas_window = windows.pop()

    def guard(self):
        foreground = self.u.GetForegroundWindow()
        if self.process(foreground) != self.window_pid or self.class_name(foreground) == "#32770":
            raise AutomationError("Ứng dụng mất tiêu điểm hoặc có hộp thoại. Đã dừng vẽ.")
        if self.size() != self.window_size or self.to_screen((0, 0)) != self.window_origin:
            raise AutomationError("Cửa sổ đã di chuyển hoặc đổi kích thước. Đã dừng vẽ.")

    def next_hotkey(self):
        message = w.MSG()
        while self.u.PeekMessageW(ctypes.byref(message), None, 0x0312, 0x0312, 1):
            if message.wParam == 10:
                raise AutomationError("Đã dừng theo F10. Các đối tượng hoàn tất vẫn ở trong thiết kế.", "stopped")
            return int(message.wParam)
        return None

    def delay(self, seconds):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            self.next_hotkey()
            time.sleep(min(0.03, max(0, deadline - time.monotonic())))

    def wait_key(self, accepted):
        while True:
            self.guard()
            key = self.next_hotkey()
            if key in accepted:
                return key
            time.sleep(0.03)

    def cursor(self):
        point = w.POINT()
        if not self.u.GetCursorPos(ctypes.byref(point)):
            raise AutomationError("Không đọc được vị trí chuột.")
        if not self.u.ScreenToClient(self.window, ctypes.byref(point)):
            raise AutomationError("Không đọc được tọa độ trong cửa sổ.")
        width, height = self.window_size
        if not 0 <= point.x < width or not 0 <= point.y < height:
            raise AutomationError("Đưa chuột vào bên trong cửa sổ ứng dụng.")
        return point.x, point.y

    def send(self, *events):
        self.guard()
        self.next_hotkey()
        buffer = (Input * len(events))(*events)
        if self.u.SendInput(len(events), buffer, ctypes.sizeof(Input)) != len(events):
            raise AutomationError("Windows chặn phím hoặc chuột. Hai chương trình cần chạy cùng mức quyền.", "input_blocked")

    def press(self, key):
        vk = {"enter": 13, "esc": 27}[key]
        down = Input(1, InputData(keyboard=Keyboard(vk, 0, 0, 0, 0)))
        up = Input(1, InputData(keyboard=Keyboard(vk, 0, 2, 0, 0)))
        self.send(down, up)
        self.delay(0.13)

    def click(self, point, canvas=False):
        self.guard()
        x, y = self.to_screen(point)
        if self.last_click is not None:
            px, py, previous = self.last_click
            if (abs(x - px) <= self.u.GetSystemMetrics(36)
                    and abs(y - py) <= self.u.GetSystemMetrics(37)):
                seconds = self.u.GetDoubleClickTime() / 1000 + 0.03 - (time.monotonic() - previous)
                if seconds > 0:
                    self.delay(seconds)
        target = self.u.WindowFromPoint(w.POINT(x, y))
        if self.process(target) != self.window_pid or (canvas and not self.is_canvas(point)):
            raise AutomationError("Vị trí vẽ bị cửa sổ hoặc bảng khác che.", "position_blocked")
        if not self.u.SetCursorPos(x, y):
            raise AutomationError("Windows không cho di chuyển con trỏ.")
        cursor = w.POINT()
        if not self.u.GetCursorPos(ctypes.byref(cursor)) or (cursor.x, cursor.y) != (x, y):
            raise AutomationError("Con trỏ đã rời vị trí thao tác.", "position_blocked")
        down = Input(0, InputData(mouse=Mouse(0, 0, 0, 2, 0, 0)))
        up = Input(0, InputData(mouse=Mouse(0, 0, 0, 4, 0, 0)))
        self.send(down, up)
        self.last_click = (x, y, time.monotonic())
        self.delay(0.045 if canvas else 0.24)

    def signature(self):
        return [self.exe, *self.window_size, self.u.GetDpiForWindow(self.window)]


def read_profile(app, required=True):
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, PROFILE_KEY) as key:
            value, _ = winreg.QueryValueEx(key, app)
            return json.loads(value)
    except FileNotFoundError:
        if required:
            raise AutomationError(f"Chưa có thiết lập cho {app}. Chạy --cai-dat một lần.")
        return None


def write_profile(app, profile):
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, PROFILE_KEY) as key:
        winreg.SetValueEx(key, app, 0, winreg.REG_SZ, json.dumps(profile))


def record_steps(api, label):
    print(f"Thiết lập {label}. Trỏ vào từng nút rồi nhấn F8 để ghi và bấm nút đó. "
          "Xong chuỗi nút nhấn F9, dừng bằng F10.", flush=True)
    points = []
    while api.wait_key({8, 9}) == 8:
        if len(points) >= 24:
            raise AutomationError("Chuỗi thao tác quá dài.")
        point = api.cursor()
        api.click(point)
        points.append(point)
    if not points:
        raise AutomationError("Cần ghi ít nhất một nút.")
    return points


def calibrate(app, title):
    with Windows() as api:
        api.target(app, title)
        print("Dùng thiết kế trống. Chỉ trỏ chuột vào nút chọn công cụ hoặc thông số khi ghi.", flush=True)
        profile = {"signature": api.signature(), "installation": api.installation(),
                   "window_class": api.class_name(api.window), "title_pattern": title or APPS[app],
                   "tools": {}, "colors": {"fill": {}, "run": {}}}
        existing = read_profile(app, required=False)
        if (existing and existing["signature"] == profile["signature"]
                and existing.get("installation") == profile["installation"]):
            profile["colors"] = existing["colors"]
        for stitch, label in TOOLS[app].items():
            api.press("esc")
            profile["tools"][stitch] = record_steps(api, label)
        api.press("esc")
        write_profile(app, profile)
        print("Đã ghi thiết lập công cụ. Giữ nguyên bố cục và kích thước cửa sổ để chạy.", flush=True)


def bound_profile(app, api):
    profile = read_profile(app)
    if api.signature() != profile["signature"]:
        raise AutomationError("Bố cục cửa sổ, kích thước hoặc DPI khác lúc thiết lập. Chạy lại --cai-dat.")
    return profile


def bind_color(app, title, color, kind):
    with Windows() as api:
        api.target(app, title)
        profile = bound_profile(app, api)
        api.press("esc")
        for point in profile["tools"]["RUN" if kind == "run" else "TATAMI"]:
            api.click(point)
        points = record_steps(api, f"màu chỉ {color} ({kind})")
        if app == "wilcom":
            profile["colors"]["fill"][color] = points
            profile["colors"]["run"][color] = points
        else:
            profile["colors"][kind][color] = points
        api.press("esc")
        write_profile(app, profile)
        print(f"Đã gán màu {color}.", flush=True)


def nearest_color(wanted, palette):
    def distance(candidate):
        channels = [(int(wanted[i:i + 2], 16) - int(candidate[i:i + 2], 16)) ** 2 for i in (1, 3, 5)]
        return 0.30 * channels[0] + 0.59 * channels[1] + 0.11 * channels[2]
    return min(palette, key=distance)


def wilcom_angle(bounds, shape):
    left, top, right, bottom = bounds
    cx, cy = (left + right) / 2, (top + bottom) / 2
    dx, dy = math.cos(math.radians(shape.angle)), math.sin(math.radians(shape.angle))
    return ((round(cx - 28 * dx), round(cy - 28 * dy)),
            (round(cx + 28 * dx), round(cy + 28 * dy)))


def draw_object(api, app, shape, outline, holes, field, wilcom_angle_only):
    for point in outline:
        api.click(point, canvas=True)
    api.press("enter")
    if app == "pe-design" or shape.stitch == "RUN" or shape.needle_path:
        return
    for hole in holes:
        for point in hole:
            api.click(point, canvas=True)
        api.press("enter")
    api.press("enter")
    start, end = wilcom_angle(field, shape)
    if not wilcom_angle_only:
        api.click(outline[0], canvas=True)
        api.click(outline[len(outline) // 2], canvas=True)
    api.click(start, canvas=True)
    api.click(end, canvas=True)


def run_drawing(args, shapes, plan):
    with Windows() as api:
        api.target(args.app, args.window_title)
        profile = bound_profile(args.app, api)
        if args.app == "wilcom" and any(s.needle_path for s in shapes):
            if "NEEDLE_PATH" not in profile["tools"]:
                raise AutomationError("Chạy --cai-dat để ghi công cụ Manual của Wilcom cho viền satin.")
        needed = {"run" if shape.stitch == "RUN" or shape.needle_path else "fill" for shape in shapes}
        for kind in needed:
            if not args.current_thread and not profile["colors"][kind]:
                raise AutomationError(f"Chưa gán bảng màu {kind}. Dùng --gan-mau hoặc --mau-hien-tai để thử.")

        corners = []
        for label in ("trên trái", "dưới phải"):
            print(f"Trỏ vào góc {label} của khung {args.field_mm[0]:g} × {args.field_mm[1]:g} mm "
                  "theo lưới hoặc thước rồi nhấn F8.", flush=True)
            api.wait_key({8})
            point = api.cursor()
            if not api.is_canvas(point):
                raise AutomationError("Điểm đánh dấu nằm ngoài vùng ứng dụng.")
            corners.extend(point)
        positioned = draw_positions(shapes, plan, corners, *args.field_mm)
        api.mark_canvas(corners)
        print(f"Sẽ vẽ {len(shapes)} đối tượng. Xác nhận thiết kế đang trống bằng F9. Nhấn F10 để dừng.",
              flush=True)
        api.wait_key({9})
        for shape, outline, holes in positioned:
            api.press("esc")
            tool = shape.stitch
            if shape.needle_path:
                tool = "NEEDLE_PATH" if args.app == "wilcom" else "RUN"
            for point in profile["tools"][tool]:
                api.click(point)
            if not args.current_thread:
                kind = "run" if shape.stitch == "RUN" or shape.needle_path else "fill"
                palette = profile["colors"][kind]
                for point in palette[nearest_color(shape.color, palette)]:
                    api.click(point)
            print(f"Vùng {shape.region} · {shape.stitch} · {shape.color}", flush=True)
            draw_object(api, args.app, shape, outline, holes, corners, args.wilcom_angle_only)
            api.delay(0.22)
        api.press("esc")
        print("Đã gửi thao tác vẽ. Kiểm tra thiết kế đang mở và tự lưu khi sẵn sàng.", flush=True)
