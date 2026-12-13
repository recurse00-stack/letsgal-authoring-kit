"""Local media helpers for LetsGal game-preview review. No desktop or device input."""
import contextlib
import ctypes
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import threading

# Optional private installation. A binary is never downloaded by the recorder.
PRIVATE = Path.home() / ".letsgal-authoring" / "tools" / "preview-review"
PAC = {"__init__.py": "042c80d9c0a501e996e24145b33cca892ed5624b1c5dc71bd245f030293cc104",
       "ProcessAudioCapture.dll": "71f10edff39dde6568b9dac8a4aa7d0eee5546b57d250a1bc92f8013de9dafc5"}


class Stop(RuntimeError):
    """Diagnostic codes only. Never include RPC bodies, tokens, audio or private paths."""


def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def encoder(explicit=None):
    config = PRIVATE / "encoder.json"
    if explicit:
        path = Path(explicit)
        if not path.is_absolute() or path.name.casefold() not in ("ffmpeg.exe","ffmpeg"):
            raise Stop("CHECK_ENCODER_PATH")
    elif config.is_file():
        data = json.loads(config.read_bytes())
        path = Path(data["path"])
        if (not path.is_absolute() or path.name.casefold() not in ("ffmpeg.exe","ffmpeg")
                or not path.is_file() or digest(path) != data["sha256"]):
            raise Stop("ENCODER_CHANGED")
    else:
        name = shutil.which("ffmpeg")
        if not name:
            return '@windows' if sys.platform == 'win32' else None
        path = Path(name)
    if not path.is_absolute() or not path.is_file() or path.parent == Path.cwd():
        raise Stop("CHECK_ENCODER_PATH")
    return str(path)


def audio_driver():
    if sys.platform != "win32" or sys.getwindowsversion().build < 20348:
        raise Stop("PROCESS_AUDIO_UNAVAILABLE")
    lib = PRIVATE / "process_audio_capture"
    if not lib.exists():
        spec = importlib.util.find_spec("process_audio_capture")
        if not spec or not spec.origin:
            raise Stop("NEED_PROCESS_AUDIO_CAPTURE_1_0_0")
        lib = Path(spec.origin).parent
    for name, checksum in PAC.items():
        if not (lib / name).is_file() or digest(lib / name) != checksum:
            raise Stop("CHECK_AUDIO_DEPENDENCY")
    spec = importlib.util.spec_from_file_location("_preview_audio", lib / "__init__.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    if not mod.ProcessAudioCapture.is_supported():
        raise Stop("PROCESS_AUDIO_UNAVAILABLE")
    return mod.ProcessAudioCapture


_QUEUE = r"Local\LetsGal.Authoring.PreviewReview"


def _claim(stack, name):
    """Keep a named object alive only in its creator. No persistent lock files."""
    from ctypes import wintypes as w
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateMutexW
    create.argtypes = [w.LPVOID, w.BOOL, w.LPCWSTR]
    create.restype = w.HANDLE
    ctypes.set_last_error(0)
    handle = create(None, False, name)
    error = ctypes.get_last_error()
    if not handle:
        raise Stop("STUDIO_REVIEW_LOCK_UNAVAILABLE")
    if error == 183:  # ERROR_ALREADY_EXISTS
        kernel.CloseHandle(w.HANDLE(handle))
        return False
    stack.callback(kernel.CloseHandle, w.HANDLE(handle))
    return True


@contextlib.contextmanager
def review_slot(timeout=90, on_wait=None):
    """One Windows session, FIFO by registration. No user data in shared memory.

    The short gate protects the two counters. Only the oldest live ticket may
    claim the original recorder name, also respected by older assistants.
    Windows drops markers on exit, including cancellation or a killed process.
    """
    if not 0 <= timeout <= 600:
        raise Stop("CHECK_QUEUE_WAIT")
    if sys.platform != "win32":
        yield None
        return
    import mmap
    import time
    start = time.monotonic()
    deadline = start + timeout
    ticket = None
    waited = False
    marker = _QUEUE + ".ticket."
    try:
        counters = mmap.mmap(-1, 16, tagname=_QUEUE + ".fifo.v1")
    except (OSError, ValueError) as exc:
        raise Stop("STUDIO_REVIEW_LOCK_UNAVAILABLE") from exc
    with counters, contextlib.ExitStack() as held:
        while True:
            if waited and time.monotonic() >= deadline:
                raise Stop("STUDIO_REVIEW_TIMEOUT")
            acquired = False
            with contextlib.ExitStack() as gate:
                registered = _claim(gate, _QUEUE + ".gate")
                if registered:
                    head, tail = struct.unpack_from("<QQ", counters)
                    if head > tail or tail == 2**64 - 1:
                        raise Stop("STUDIO_REVIEW_LOCK_UNAVAILABLE")
                    if ticket is None:
                        ticket = tail
                        if not _claim(held, marker + str(ticket)):
                            raise Stop("STUDIO_REVIEW_LOCK_UNAVAILABLE")
                        counters[8:] = struct.pack("<Q", tail + 1)
                    elif not head <= ticket < tail:
                        raise Stop("STUDIO_REVIEW_LOCK_UNAVAILABLE")
                    # A vanished marker means finished, cancelled, timed out or dead.
                    # Limit the work per turn even after a long run of cancellations.
                    for _ in range(64):
                        if head == ticket or not _claim(gate, marker + str(head)):
                            break
                        head += 1
                    counters[:8] = struct.pack("<Q", head)
                    acquired = head == ticket and _claim(held, _QUEUE)
            # Never hold the gate across RPCs, playback, sleeps or callbacks.
            now = time.monotonic()
            if timeout and now >= deadline:
                raise Stop("STUDIO_REVIEW_TIMEOUT")
            if acquired:
                yield dict(waited=waited, wait_ms=round(1000 * (now - start)))
                return
            if timeout == 0:
                raise Stop("STUDIO_REVIEW_BUSY")
            if not waited and on_wait:
                on_wait()
            waited = True
            time.sleep(min(0.08 if registered else 0.01, max(0, deadline - time.monotonic())))


def studio_guard(port, allow_shared=False):
    """Bind the endpoint and Studio window(s) to one verified process tree."""
    if sys.platform != "win32":
        raise Stop("PROCESS_AUDIO_UNAVAILABLE")
    from ctypes import wintypes as w
    import socket
    size = w.DWORD()
    tcp = ctypes.WinDLL("iphlpapi").GetExtendedTcpTable
    # Windows IPv4 listener table, filter by the configured endpoint only.
    def owner():
        tcp(None, ctypes.byref(size), False, 2, 3, 0)
        buf = ctypes.create_string_buffer(size.value)
        if tcp(buf, ctypes.byref(size), False, 2, 3, 0):
            raise Stop("STUDIO_LISTENER_UNREADABLE")
        found = set()
        for n in range(struct.unpack_from("<I", buf)[0]):
            _, addr, local, _, _, process = struct.unpack_from("<6I", buf, 4 + 24*n)
            if socket.ntohs(local & 65535) == port and addr in (0, 0x0100007f):
                found.add(process)
        if len(found) != 1 or 0 in found:
            raise Stop("AMBIGUOUS_ENDPOINT")
        return found.pop()
    pid = owner()
    kernel = ctypes.WinDLL("kernel32")
    user = ctypes.WinDLL("user32")
    kernel.OpenProcess.restype = w.HANDLE
    def process_info(process):
        handle = kernel.OpenProcess(0x1000, False, process)
        if not handle:
            raise Stop("PROCESS_UNAVAILABLE")
        try:
            path = ctypes.create_unicode_buffer(32768)
            length = w.DWORD(len(path))
            birth, end, cpu, used = (ctypes.c_uint64() for i in range(4))
            if not kernel.QueryFullProcessImageNameW(w.HANDLE(handle), 0, path, ctypes.byref(length)):
                raise Stop("PROCESS_UNAVAILABLE")
            if Path(path.value).name.casefold() != "letsgal studio.exe":
                raise Stop("NOT_STUDIO")
            if not kernel.GetProcessTimes(w.HANDLE(handle), *[ctypes.byref(x) for x in (birth, end, cpu, used)]):
                raise Stop("PROCESS_UNAVAILABLE")
            return birth.value, os.path.normcase(path.value)
        finally:
            kernel.CloseHandle(w.HANDLE(handle))
    def parent_of(process):
        class Entry(ctypes.Structure):
            _fields_ = [("size", w.DWORD), ("usage", w.DWORD), ("pid", w.DWORD),
                        ("heap", ctypes.c_size_t), ("module", w.DWORD), ("threads", w.DWORD),
                        ("parent", w.DWORD), ("priority", w.LONG), ("flags", w.DWORD),
                        ("file", w.WCHAR * 260)]
        kernel.CreateToolhelp32Snapshot.restype = w.HANDLE
        snap = kernel.CreateToolhelp32Snapshot(2, 0)
        if snap == w.HANDLE(-1).value:
            raise Stop("PROCESS_UNAVAILABLE")
        try:
            entry = Entry()
            entry.size = ctypes.sizeof(entry)
            ok = kernel.Process32FirstW(w.HANDLE(snap), ctypes.byref(entry))
            while ok:
                if entry.pid == process:
                    return entry.parent
                ok = kernel.Process32NextW(w.HANDLE(snap), ctypes.byref(entry))
        finally:
            kernel.CloseHandle(w.HANDLE(snap))
        raise Stop("PROCESS_UNAVAILABLE")

    original = process_info(pid)
    def windows(process):
        handles = []
        @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        def collect(hwnd, _):
            p = w.DWORD()
            h = w.HWND(hwnd)
            user.GetWindowThreadProcessId(h, ctypes.byref(p))
            if p.value == process:
                name = ctypes.create_unicode_buffer(128)
                user.GetClassNameW(h, name, len(name))
                # Count minimized and hidden top-level project windows as possible
                # peers too. Chrome also creates invisible non-project helpers.
                if (name.value.startswith("Chrome_WidgetWin_") and not user.GetWindow(h, 4)
                        and (user.IsWindowVisible(h) or name.value == "Chrome_WidgetWin_1")):
                    handles.append(hwnd)
            return True
        if not user.EnumWindows(collect, 0):
            raise Stop("WINDOWS_UNAVAILABLE")
        return frozenset(handles)

    # Electron 3.5 listens in the renderer. The audio service is its sibling.
    # Never ascend past one direct parent or accept a different executable.
    root = pid if windows(pid) else parent_of(pid)
    main = process_info(root)
    if main[1] != original[1] or main[0] > original[0]:
        raise Stop("STUDIO_PARENT_MISMATCH")
    def visible():
        handles = windows(root)
        if not handles or not any(user.IsWindowVisible(w.HWND(h)) and not user.IsIconic(w.HWND(h))
                                  for h in handles):
            raise Stop("REQUIRE_VISIBLE_STUDIO_WINDOW")
        if not allow_shared and len(handles) != 1:
            raise Stop("REQUIRE_ONE_VISIBLE_STUDIO_WINDOW")
        return handles
    initial = visible()
    def check():
        if (owner() != pid or process_info(pid) != original or process_info(root) != main
                or visible() != initial):
            raise Stop("STUDIO_CHANGED")
    check()
    return root, check


@contextlib.contextmanager
def recording(driver, pid, wav, seconds):
    if driver is None:
        yield
        return
    # process-audio-capture 1.0.0 mode 0 = include this process tree only.
    with driver(pid, str(wav), mode=0) as stream:
        stream.start()
        timer = threading.Timer(seconds, stream.stop)
        timer.daemon = True
        timer.start()
        try:
            yield
        finally:
            timer.cancel()
            timer.join()


def inspect_wave(path):
    data = path.read_bytes()
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise Stop("INVALID_WAVE")
    pos = 12
    fmt = raw = None
    while pos + 8 <= len(data):
        tag, length = struct.unpack_from("<4sI", data, pos)
        chunk = data[pos+8:pos+8+length]
        if len(chunk) != length:
            raise Stop("TRUNCATED_WAVE")
        if tag == b"fmt ":
            fmt = chunk
        if tag == b"data":
            raw = chunk
        pos += 8 + length + length % 2
    if not fmt or not raw:
        raise Stop("AUDIO_EMPTY")
    codec, channels, rate, _, stride, bits = struct.unpack_from("<HHIIHH", fmt)
    if codec == 65534:
        codec = struct.unpack_from("<H", fmt, 24)[0]
    typ = {(1, 16):"h", (1, 32):"i", (3, 32):"f"}.get((codec, bits))
    if not typ or channels < 1 or stride != channels * bits // 8 or not rate or len(raw) % stride:
        raise Stop("AUDIO_FORMAT")
    scale = 1 if typ == "f" else 2**(bits-1)
    samples = memoryview(raw).cast(typ)
    step = max(1, rate // 10) * channels
    rms = []
    peak = 0
    for start in range(0, len(samples), step):
        block = samples[start:start+step]
        peak = max(peak, abs(min(block)), abs(max(block)))
        rms.append(round(math.sqrt(sum(float(v)*v for v in block) / len(block))/scale, 7))
    return dict(file=path.name, rate=rate, channels=channels, duration=round(len(raw)/stride/rate, 5),
                rms_100ms=rms, peak=round(peak/scale, 6), signal=peak/scale > 1e-5)


def mux(folder, report, program):
    """Keep measured sample timing. Gaps are held frames, never interpolated evidence."""
    if program == '@windows':
        # Bound codec work separately from the playback slot. A missing codec must
        # never trigger capture retries or creation of a replacement audio track.
        video = folder/"preview.mp4"
        worker = Path(__file__).with_name("win_video.py").resolve()
        payload = {k:report[k] for k in ("frames","duration","requested_fps")}
        payload["audio"] = bool(report["audio"])
        try:
            done = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(worker)],
                                  cwd=folder, input=json.dumps(payload,allow_nan=False).encode(),
                                  capture_output=True,timeout=100,creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if done.returncode or not video.is_file() or video.stat().st_size < 64:
                return False
            with video.open("rb") as handle:
                if handle.read(8)[4:] != b"ftyp":
                    return False
            report["video_encoder"] = "windows_media_foundation"
            return True
        except (OSError,subprocess.TimeoutExpired):
            return False
    frames = report["frames"]
    rows = ["ffconcat version 1.0"]
    for i, frame in enumerate(frames):
        end = frames[i+1]["t"] if i+1 < len(frames) else report["duration"]
        start = frame["t"] if i else 0
        rows.extend(["file " + frame["file"], "duration %.6f" % max(0.001, end-start)])
    rows.append("file " + frames[-1]["file"])
    (folder/"frames.ffconcat").write_text("\n".join(rows)+"\n", encoding="ascii")
    args = [program, "-nostdin", "-hide_banner", "-loglevel", "error", "-n",
            "-f", "concat", "-safe", "1", "-i", "frames.ffconcat"]
    if report["audio"]:
        args += ["-i", "mix.wav", "-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac", "-b:a", "160k"]
    args += ["-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "-fps_mode", "vfr", "-c:v", "libx264",
             "-pix_fmt", "yuv420p", "-preset", "veryfast", "-movflags", "+faststart", "preview.mp4"]
    try:
        result = subprocess.run(args, cwd=folder, capture_output=True, timeout=90, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return result.returncode == 0 and (folder/"preview.mp4").stat().st_size > 0
    except (OSError, subprocess.TimeoutExpired):
        return False
