"""Sample only the approved LetsGal game preview. Python 3.11+, standard library for video frames."""
import argparse
import base64
import contextlib
import hashlib
from concurrent.futures import ThreadPoolExecutor
from itertools import count
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time
import tomllib
from urllib.parse import urlsplit

# The Windows embeddable interpreter omits the entry script directory.
if sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from preview_media import Stop, audio_driver, encoder, inspect_wave, mux, recording, review_slot, studio_guard


def address(raw):
    if not raw:
        source = Path(__file__).resolve()
        installed = source.parents[3]
        is_registered = (source.parents[2].name == "skills" and
                         (source.parents[1]/".install-receipt.json").is_file() and
                         (installed/"config.toml").is_file())
        home = Path(os.environ.get("CODEX_HOME") or (installed if is_registered else Path.home()/".codex"))
        server = tomllib.loads((home/"config.toml").read_text("utf-8-sig"))["mcp_servers"]["letsgal_studio"]
        if server.get("enabled") is False or any(k in server for k in ("bearer_token_env_var","http_headers","env_http_headers")):
            raise Stop("USE_AUTHORIZED_CLIENT")
        raw = server.get("url")
        if not raw:
            # Reviewed local stdio transports. Read the declared address only.
            # Never execute its command, copy its session or guess a port from unrelated arguments.
            args = server.get("args")
            if (set(server)-{"command","args","enabled"} or not isinstance(args,list) or len(args)!=4
                    or args[:2]!=["-I","-B"] or not all(isinstance(x,str) for x in args)):
                raise Stop("VERIFY_OFFICIAL_ENDPOINT")
            transport=Path(args[2])
            if (not transport.is_absolute() or transport.drive.startswith("\\") or transport.name!="studio_stdio.py"
                    or not transport.is_file() or transport.stat().st_size>65536 or transport.is_symlink()
                    or hashlib.sha256(transport.read_bytes()).hexdigest() not in {
                        "39d9779e3541900943af3b15a22570c3dc7ac62790b661acc6d32c960d7e5f36",
                        "3aa5b7e501ebc0faeadccf03cae79b64eb986512ba848a8cda514a78ecb65c81"}
                    or not re.fullmatch(r"http://(?:127\.0\.0\.1|localhost):[1-9][0-9]{0,4}/mcp(?:/[a-zA-Z0-9_-]+)?",args[3])):
                raise Stop("VERIFY_OFFICIAL_ENDPOINT")
            raw=args[3]
    url = urlsplit(raw)
    if (url.scheme != "http" or url.hostname not in ("127.0.0.1","localhost") or not url.port
            or url.username is not None or url.password is not None or url.query or url.fragment
            or not re.fullmatch(r"/mcp(?:/[a-zA-Z0-9_-]+)?", url.path)):
        raise Stop("REQUIRE_LOCAL_STUDIO_MCP")
    return url.port, url.path


class Studio:
    """A fresh, scoped MCP session. Never adopt another client's session or permissions."""
    def __init__(self, endpoint):
        self.port, self.path = address(endpoint)
        self.headers = {"Content-Type":"application/json", "Accept":"application/json, text/event-stream"}
        self.serial = count(1)

    def start(self):
        result = self.rpc("initialize", dict(protocolVersion="2025-06-18", capabilities={},
                          clientInfo=dict(name="LetsGal AV Review", version="1.0")))
        if result["serverInfo"]["name"] != "letsgal-studio":
            raise Stop("WRONG_SERVER")
        self.headers["MCP-Protocol-Version"] = result["protocolVersion"]
        self.rpc("notifications/initialized", {})

    def close(self):
        if "Mcp-Session-Id" in self.headers:
            conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=2)
            try:
                conn.request("DELETE", self.path, headers=self.headers)
                conn.getresponse().close()
            except (OSError, http.client.HTTPException):
                pass
            finally:
                conn.close()

    def rpc(self, method, params):
        msg = dict(jsonrpc="2.0", method=method, params=params)
        if not method.startswith("notifications/"):
            msg["id"] = next(self.serial)
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request("POST", self.path, json.dumps(msg).encode(), self.headers)
            r = conn.getresponse()
            if r.status not in (200, 202, 204):
                raise Stop("MCP_HTTP_%d" % r.status)
            if method == "initialize" and r.getheader("Mcp-Session-Id"):
                self.headers["Mcp-Session-Id"] = r.getheader("Mcp-Session-Id")
            if "id" not in msg:
                return
            if "text/event-stream" in r.getheader("Content-Type", ""):
                budget = 4_000_000
                while budget > 0:
                    line = r.readline(budget)
                    if not line:
                        break
                    budget -= len(line)
                    if line.startswith(b"data:"):
                        obj = json.loads(line[5:])
                        if obj.get("id") == msg["id"]:
                            break
                else:
                    raise Stop("RESPONSE_LIMIT")
                if not line:
                    raise Stop("MISSING_RESULT")
            else:
                obj = json.loads(r.read(4_000_000))
            if obj.get("id") != msg["id"] or "error" in obj:
                raise Stop("CHECK_STUDIO_RESPONSE")
            return obj["result"]
        finally:
            conn.close()

    def tool(self, name, **kwargs):
        result = self.rpc("tools/call", dict(name=name, arguments=kwargs))
        content = result.get("content", [])
        if result.get("isError") or not (content or result.get("structuredContent")):
            text = str(content)
            code = next((x for x in ("SESSION_PENDING_APPROVAL","CONFIRM_PENDING","WINDOW_HIDDEN",
                                    "PROJECT_MISMATCH","READ_ONLY","TOOL_GROUP_DISABLED","DENIED")
                         if x in text), "STUDIO_TOOL_ERROR")
            raise Stop(code)
        if name == "preview_capture":
            images = [item for item in content if item.get("type") == "image" and item.get("mimeType") == "image/jpeg"]
            if len(images) != 1:
                raise Stop("NO_GAME_FRAME")
            return base64.b64decode(images[0]["data"], validate=True)
        data = result.get("structuredContent") or json.loads(content[0]["text"])
        if isinstance(data, dict) and data.get("code") in ("SESSION_PENDING_APPROVAL", "CONFIRM_PENDING", "DENIED"):
            raise Stop(data["code"])
        if not isinstance(data, dict) or data.get("error") or data.get("ok") is False:
            raise Stop("CHECK_STUDIO_RESPONSE")
        return data


def identity(api, args):
    status = api.tool("studio_get_status")
    access = status["connection"]["access"]
    if access == "pending":
        raise Stop("SESSION_PENDING_APPROVAL")
    if access not in ("full","read","write","edit","readOnly","readWrite","read-only","read-write","readonly","readwrite","approved"):
        raise Stop("CHECK_SESSION_ACCESS")
    if (args.at or args.start) and access in ("read","readOnly","read-only","readonly"):
        raise Stop("READ_ONLY")
    project = status.get("project") or {}
    if project.get("id") != args.project or status["studio"]["version"] != args.version:
        raise Stop("TARGET_CHANGED")
    if "preview" not in status["toolGroups"]["enabled"]:
        raise Stop("PREVIEW_DISABLED")
    return status


def authorize(api, args):
    cutoff = time.monotonic() + args.wait
    shown = False
    while True:
        try:
            identity(api, args)
            return
        except Stop as exc:
            if str(exc) != "SESSION_PENDING_APPROVAL" or time.monotonic() >= cutoff:
                raise
            if not shown:
                print("SESSION_PENDING_APPROVAL: LetsGal AV Review", flush=True)
                shown = True
                # status alone is public and does not prompt Studio 3.5. Ask once.
                # Discard the response and recheck identity before using any data.
                try:
                    api.tool("preview_get_state", sections=["position"])
                except Stop as pending:
                    if str(pending) != "SESSION_PENDING_APPROVAL":
                        raise
                continue
            time.sleep(min(2, max(0, cutoff-time.monotonic())))


def frame(api):
    data = api.tool("preview_capture", target="game", waitForSettledMs=0)
    if not data.startswith(b"\xff\xd8") or not data.endswith(b"\xff\xd9") or len(data) > 2_000_000:
        raise Stop("BAD_FRAME")
    return data


def play(api, **opts):
    state = api.tool("preview_control", **opts)
    outcome = state.get("outcome", state)
    if (not isinstance(outcome, dict) or state.get("error") or outcome.get("errors")
            or outcome.get("reached") is False or outcome.get("exact") is False
            or outcome.get("stoppedBecause") in ("error","choice","end","failed","timeout")):
        raise Stop("CHECK_PREVIEW_POSITION")
    if opts["action"] == "advance" and "outcome" in state and (
            outcome.get("stoppedBecause") != "steps-done" or outcome.get("steps") != 1
            or outcome.get("autoChoices")):
        raise Stop("CHECK_PREVIEW_POSITION")
    return state


def prepare(api, args):
    if not args.start:
        return
    chapter, fragment, block = args.start
    params = dict(action="run_to", chapter=chapter, fragment=fragment, blockId=block,
                  fresh=True, showPreview=True, reason="在指定片段起点预览，检查游戏画面与声音。")
    deadline = time.monotonic()+args.wait
    while True:
        try:
            check_idle(identity(api, args))
            play(api, **params)
            break
        except Stop as exc:
            if str(exc) != "CONFIRM_PENDING" or time.monotonic() >= deadline:
                raise
            print("CONFIRM_PENDING: approve only this preview in Studio", flush=True)
            time.sleep(3)
    live = api.tool("preview_get_state")
    position = live.get("position",{}).get("block",{})
    if (not isinstance(position, dict) or (position.get("blockId") or position.get("id")) != block
            or position.get("chapterId",chapter) != chapter or position.get("fragmentId",fragment) != fragment):
        raise Stop("CHECK_START_POSITION")


def check_audio_view(api, shared):
    view = api.tool("preview_get_state", sections=["position"]).get("visibility") or {}
    if (view.get("previewShownInModule") is not True or view.get("audioMuted") is not False
            or view.get("paused") is not False or view.get("documentVisibility") != "visible"
            or (shared and view.get("windowFocused") is not True)):
        raise Stop("CHECK_PREVIEW_AUDIO_WINDOW")


def sample(api, args, folder, driver=None, pid=None, guard=lambda: None, shared=False):
    info = dict(format=1, source="game", requested_fps=args.fps, requested_seconds=args.seconds,
                frames=[], advances=[], audio=None, warnings=[], video=None)
    frames = info["frames"]
    todo = list(args.at)
    wave = folder/"mix.wav"
    identity(api, args)
    guard()
    pending = None
    # Advance may wait for a whole transition. Only reads may overlap one advance.
    with ThreadPoolExecutor(max_workers=1) as worker, recording(driver, pid, wave, args.seconds):
        start = time.monotonic()
        deadline = start + args.seconds
        due = start
        while time.monotonic() < deadline:
            now = time.monotonic()
            if pending is not None and pending.done():
                pending.result()
                pending = None
            at = start + todo[0] if todo and pending is None else deadline
            if now < min(due, at):
                time.sleep(max(0, min(due, at, deadline)-now))
                continue
            guard()
            identity(api, args)
            if time.monotonic() >= deadline:
                break
            if todo and pending is None and time.monotonic() >= at:
                todo.pop(0)
                before = time.monotonic()
                pending = worker.submit(play, api, action="advance", steps=1, timeoutMs=2500,
                                        reason="向前推进一句，核对已指定的预览片段。")
                info["advances"].append(round(before-start, 5))
                continue
            before = time.monotonic()
            data = frame(api)
            after = time.monotonic()
            if after > deadline:
                break
            guard()
            identity(api, args)
            name = "frame-%04d.jpg" % len(frames)
            (folder/name).write_bytes(data)
            frames.append(dict(file=name, t=round((before+after)/2-start, 5),
                               request_s=round(after-before, 5)))
            due = max(due+1/args.fps, after)
        elapsed = time.monotonic()-start
    if pending is not None:
        pending.result()
        info["warnings"].append("ADVANCE_AT_BOUNDARY")
    guard()
    identity(api, args)
    if len(frames) < 2:
        raise Stop("INSUFFICIENT_FRAMES")
    if todo:
        info["warnings"].append("ADVANCE_INCOMPLETE")
    info["duration"] = round(min(elapsed,args.seconds), 5)
    times = [0]+[f["t"] for f in frames]+[info["duration"]]
    gap = max(b-a for a,b in zip(times,times[1:]))
    info.update(max_gap=round(gap, 5), actual_fps=round(len(frames)/info["duration"],2))
    if gap > max(2/args.fps, 0.25):
        info["warnings"].append("SPARSE_FRAMES")
    if any(f["request_s"] > 1/args.fps for f in frames):
        info["warnings"].append("SLOW_PREVIEW")
    if driver:
        assess_mix(info, wave, shared)
    return info


def assess_mix(info, wave, shared):
    """A known quiet opening can disprove a clean take. It cannot prove isolation."""
    warnings = info["warnings"]
    info["audio"] = None
    try:
        audio = inspect_wave(wave)
    except (Stop, OSError, ValueError):
        warnings.append("AUDIO_UNVERIFIED")
        return
    if not audio["signal"]:
        warnings.append("NO_CONFIRMED_SOUND")
    if abs(audio["duration"] - info["duration"]) > 0.12:
        warnings.append("AUDIO_CLOCK_DIFFERS")
    if shared:
        intro = audio["rms_100ms"][:5]
        if audio["duration"] < 0.5 or len(intro) < 5 or not audio["signal"]:
            warnings.append("SHARED_AUDIO_UNVERIFIED")
            return
        if not all(0 <= level <= 0.00001 for level in intro):
            warnings.append("SHARED_INTRO_NOT_QUIET")
            return
        audio["quiet_intro_ms"] = 500
        warnings.append("SHARED_AUDIO_REVIEW_REQUIRED")
    audio.update(scope="studio_process_tree", shared=shared)
    info["audio"] = audio


def observe(api, args, folder):
    shared = args.allow_shared_studio_audio
    suppressed = False
    driver = None
    pid, guard = None, lambda: None
    if args.audio or args.audio_if_isolated:
        if args.audio:
            driver = audio_driver()
        try:
            pid, process_check = studio_guard(api.port, allow_shared=shared)
        except Stop as exc:
            if not args.audio_if_isolated or str(exc) != "REQUIRE_ONE_VISIBLE_STUDIO_WINDOW":
                raise
            # Never move the cursor, start another sound or substitute a different
            # scene when isolation failed for an explicitly requested replay.
            if args.start or args.at:
                raise Stop("SHARED_STUDIO_NO_REPLAY") from exc
            suppressed = True
        else:
            if driver is None:
                driver = audio_driver()
            def guard():
                process_check()
                check_audio_view(api, shared)
            process_check()
            if shared:
                # A background window must not be brought forward by run_to.
                check_audio_view(api, True)

    prepare(api, args)
    identity(api, args)
    frame(api)  # Test access before starting any audio capture.
    guard()
    result = sample(api, args, folder, driver, pid, guard, shared)
    if suppressed:
        result["warnings"].append("SHARED_STUDIO_VIDEO_ONLY")
    return result


def check_idle(status):
    project = status["project"]
    editing = project.get("userEditing") or {}
    advanced = status.get("advanced") or {}
    if (project.get("loading") or project.get("pendingSaves") or project.get("lastSaveFailed")
            or editing.get("pendingEditorCommits") or editing.get("activeFragmentComposing")
            or editing.get("activeFragmentPendingCommit") or advanced.get("historyRestoreInProgress")
            or advanced.get("fileEditSession")):
        raise Stop("STUDIO_EDITOR_BUSY")


def current_position(api):
    state = api.tool("preview_get_state", sections=["position"])
    position = state.get("position") or {}
    block = position.get("block") or {}
    key = (block.get("chapterId"), block.get("fragmentId"), block.get("blockId") or block.get("id"))
    if not all(key) or (state.get("preview") or {}).get("settling"):
        raise Stop("STUDIO_PREVIEW_MOVED")
    return (*key, position.get("opIndex"))


@contextlib.contextmanager
def playback_slot(api, args):
    if not (args.audio or args.audio_if_isolated or args.start or args.at):
        yield None
        return
    before = None

    def waiting():
        nonlocal before
        print("STUDIO_REVIEW_QUEUED", file=sys.stderr, flush=True)
        if not args.start:
            before = current_position(api)

    with review_slot(args.queue_wait, on_wait=waiting) as queue:
        # Session, target, editor and implicit cursor can change while waiting.
        check_idle(identity(api, args))
        if before is not None and current_position(api) != before:
            raise Stop("STUDIO_PREVIEW_MOVED")
        if os.path.lexists(args.out):
            raise Stop("OUTPUT_ALREADY_EXISTS")
        yield queue


def capture(api, args):
    authorize(api, args)
    program = encoder(args.ffmpeg)
    dest = args.out
    with tempfile.TemporaryDirectory(prefix=".review-", dir=dest.parent) as scratch:
        folder = Path(scratch)
        with playback_slot(api, args) as queue:
            result = observe(api, args, folder)
        if queue is not None:
            result["queue"] = queue
        # Never pass a rejected take to an encoder or copy it to the destination.
        track = folder / "mix.wav"
        if result["audio"] is None and track.is_file():
            track.unlink()
        if program and mux(folder,result,program):
            result["video"] = "preview.mp4"
        else:
            result["warnings"].append("FRAMES_ONLY_VIDEO")
        # Bind each sample to its take without disclosing any project path or title.
        result["target_digest"] = hashlib.sha256(args.project.encode("utf8")).hexdigest()
        result["studio_version"] = args.version
        for frame_info in result["frames"]:
            frame_info["sha256"] = hashlib.sha256((folder/frame_info["file"]).read_bytes()).hexdigest()
        if result["audio"]:
            result["audio"]["sha256"] = hashlib.sha256(track.read_bytes()).hexdigest()
        (folder/"review.json").write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf8")
        dest.mkdir(mode=0o700)
        # Publish the manifest last, only after the target is rechecked and audio stops.
        names = [r["file"] for r in result["frames"]]
        if result["audio"]:
            names.append("mix.wav")
        if result["video"]:
            names.append("preview.mp4")
        for name in names+["review.json"]:
            with (folder/name).open("rb") as src, (dest/name).open("xb") as out:
                shutil.copyfileobj(src, out)
        return result


def options(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--endpoint", help="Local Studio MCP URL without credentials. Default uses the Codex entry.")
    p.add_argument("--version", required=True)
    p.add_argument("--project", required=True)
    p.add_argument("--out", type=Path, required=True, help="New, absolute, private directory")
    p.add_argument("--seconds", type=float, default=6)
    p.add_argument("--fps", type=int, default=6)
    p.add_argument("--queue-wait", type=int, default=90,
                   help="Windows review queue in seconds (0 fails immediately if busy, maximum 600)")
    p.add_argument("--wait", type=int, default=60, help="Seconds for a new Studio session approval")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--audio", action="store_true", help="Require the Studio audio route before preview control")
    mode.add_argument("--audio-if-isolated", action="store_true",
                      help="On multiple windows observe pictures only, or stop before a requested replay")
    p.add_argument("--allow-shared-studio-audio", action="store_true",
                   help="Requires explicit consent, silent peers and a known silent first half-second")
    p.add_argument("--ffmpeg")
    p.add_argument("--start", nargs=3, metavar=("CHAPTER","FRAGMENT","BLOCK"), help="Explicitly authorized fresh start")
    p.add_argument("--advance-at", type=float, nargs="+", dest="at", default=[], help="Times in seconds to advance one step")
    args = p.parse_args(argv)
    if args.allow_shared_studio_audio and not args.audio:
        p.error("Shared Studio output requires --audio and separate approval.")
    if args.allow_shared_studio_audio and args.at and args.at[0] < 0.8:
        p.error("Leave the first half-second silent and advance no earlier than 0.8 seconds.")
    if not 1 <= args.seconds <= 45 or not 1 <= args.fps <= 12 or not 0 <= args.wait <= 300:
        p.error("Use 1..45 seconds, 1..12 fps and 0..300 seconds for approval.")
    if not 0 <= args.queue_wait <= 600:
        p.error("Use 0..600 seconds for the queue.")
    if not args.project.strip() or not args.version.strip():
        p.error("Project and full Studio version are required.")
    if args.at != sorted(set(args.at)) or any(not 0 < t < args.seconds for t in args.at) or len(args.at)>20:
        p.error("Use increasing, distinct times inside this clip (at most 20).")
    out = args.out
    if (not out.is_absolute() or out.drive.startswith("\\\\") or not out.parent.is_dir()
            or os.path.lexists(out) or Path(__file__).resolve().parents[1] in out.resolve().parents):
        p.error("Use a new private folder outside the Skill with an existing local parent.")
    return args


def main():
    args = options()
    try:
        with contextlib.closing(Studio(args.endpoint)) as api:
            api.start()
            result = capture(api,args)
        print(json.dumps(dict(status="CAPTURED", frames=len(result["frames"]), max_gap=result["max_gap"],
                              audio=bool(result["audio"]), video=result["video"],
                              queue=result.get("queue"), warnings=result["warnings"])))
        return 0
    except Stop as exc:
        print(str(exc), file=sys.stderr)
    except Exception as exc:
        print("REVIEW_FAILED",type(exc).__name__,file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
