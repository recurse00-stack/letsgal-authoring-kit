"""Local protocol and privacy regression tests. Never connect to an installed Studio."""
import base64
import contextlib
import queue
import uuid
import subprocess
import io
import json
import sys
import tempfile
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from unittest import TestCase, main, mock

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE/"channels"/"stable"/"skills"/"letsgal-authoring"/"scripts"))
import capture_preview as cp
import preview_media as pm


class Game:
    port = 1
    access = "full"
    project = "sample"
    pictures = 0
    advances = 0
    interrupt = False
    denied = False
    def tool(self,name,**opts):
        if name == "studio_get_status":
            identity = "other" if self.interrupt and self.pictures >= 2 else self.project
            return dict(studio={"version":"test"},connection={"access":self.access},
                        project={"id":identity},toolGroups={"enabled":["preview"]})
        if name == "preview_capture":
            if self.denied:
                raise cp.Stop("DENIED")
            assert opts == dict(target="game",waitForSettledMs=0)
            self.pictures += 1
            return b"\xff\xd8sample\xff\xd9"
        if name == "preview_control":
            assert opts["action"] == "advance"
            assert 1000 <= opts["timeoutMs"] <= 25000
            self.advances += 1
            return dict(outcome=dict(stoppedBecause="steps-done",steps=1,autoChoices=0,errors=[]))
        raise AssertionError(name)


class Tests(TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder=Path(temp.name)
        self.args=cp.options(["--out",str(self.folder/"clip"),"--project","sample","--version","test","--seconds","1","--fps","5","--wait","0"])
        self.game=Game()
        isolate=mock.patch.object(pm,"_QUEUE",r"Local\LetsGal.Tests." + uuid.uuid4().hex)
        isolate.start()
        self.addCleanup(isolate.stop)
        patch=mock.patch.object(cp,"encoder",return_value=None)
        patch.start()
        self.addCleanup(patch.stop)
    def test_one_minimal_approval_request_then_recheck(self):
        self.args.wait=10
        status=self.game.tool("studio_get_status")
        waiting=dict(status,connection={"access":"pending"},project={"open":True})
        for result in (status,dict(status,project={"id":"wrong"})):
            replies=[waiting,cp.Stop("SESSION_PENDING_APPROVAL"),waiting,result]
            with mock.patch.object(self.game,"tool",side_effect=replies) as tool, mock.patch.object(cp.time,"sleep"):
                if result is status:
                    cp.authorize(self.game,self.args)
                else:
                    with self.assertRaisesRegex(cp.Stop,"TARGET_CHANGED"):
                        cp.authorize(self.game,self.args)
                self.assertEqual(tool.call_args_list,[mock.call("studio_get_status"),
                    mock.call("preview_get_state",sections=["position"]),mock.call("studio_get_status"),
                    mock.call("studio_get_status")])

    def test_declined_probe_stops(self):
        self.args.wait=10
        with mock.patch.object(self.game,"tool",side_effect=[{"connection":{"access":"pending"}},cp.Stop("DENIED")]) as tool:
            with self.assertRaisesRegex(cp.Stop,"DENIED"):
                cp.capture(self.game,self.args)
            self.assertEqual(tool.call_count,2)
        self.assertFalse(self.args.allow_shared_studio_audio)

    def test_nested_stop_is_not_success(self):
        for outcome in ({"stoppedBecause":"timeout"},{"errors":["stop"]},{"steps":0},
                        {"stoppedBecause":"steps-done","steps":1,"autoChoices":1}):
            with mock.patch.object(self.game,"tool",return_value={"outcome":outcome}):
                with self.assertRaisesRegex(cp.Stop,"CHECK_PREVIEW_POSITION"):
                    cp.play(self.game,action="advance")

    def test_window_safety(self):
        view=dict(previewShownInModule=True,windowFocused=True,documentVisibility="visible",
                  audioMuted=False,paused=False)
        with mock.patch.object(self.game,"tool",return_value={"visibility":view}):
            cp.check_audio_view(self.game,True)
        for overrides in (dict(windowFocused=False),dict(audioMuted=True),dict(paused=True),
                          dict(previewShownInModule=False),dict(documentVisibility="hidden")):
            with mock.patch.object(self.game,"tool",return_value={"visibility":dict(view,**overrides)}):
                with self.assertRaisesRegex(cp.Stop,"CHECK_PREVIEW_AUDIO_WINDOW"):
                    cp.check_audio_view(self.game,True)

    def test_shared_opt_in_requires_audio(self):
        with mock.patch("sys.stderr",io.StringIO()), self.assertRaises(SystemExit):
            cp.options(["--project","sample","--version","test","--out",str(self.args.out),
                        "--allow-shared-studio-audio"])

    def test_multiwindow_observation_never_starts_audio(self):
        self.args.audio_if_isolated=True
        with mock.patch.object(cp,"studio_guard",side_effect=cp.Stop("REQUIRE_ONE_VISIBLE_STUDIO_WINDOW")) as g, \
                mock.patch.object(cp,"audio_driver") as driver:
            result=cp.capture(self.game,self.args)
            g.assert_called_once_with(self.game.port, allow_shared=False)
            driver.assert_not_called()
        self.assertFalse(result["audio"])
        self.assertTrue(result["frames"])
        self.assertIn("SHARED_STUDIO_VIDEO_ONLY",result["warnings"])
        self.assertFalse((self.args.out/"mix.wav").exists())
        self.assertEqual(self.game.advances,0)

    def test_no_replay_or_retries_when_shared(self):
        self.args.audio_if_isolated=True
        for start,at in ((["a","b","c"],[]),(None,[0.9])):
            self.args.start,self.args.at=start,at
            with mock.patch.object(cp,"studio_guard",side_effect=cp.Stop("REQUIRE_ONE_VISIBLE_STUDIO_WINDOW")), \
                    mock.patch.object(cp,"audio_driver") as driver:
                with self.assertRaisesRegex(cp.Stop,"SHARED_STUDIO_NO_REPLAY"):
                    cp.capture(self.game,self.args)
                driver.assert_not_called()
        self.assertEqual(self.game.advances,0)
        self.assertEqual(self.game.pictures,0)
        self.assertEqual(list(self.folder.iterdir()),[])

    def test_no_fallback_on_any_other_guard_error(self):
        self.args.audio_if_isolated=True
        for code in ("NOT_STUDIO","AMBIGUOUS_ENDPOINT","STUDIO_CHANGED"):
            with mock.patch.object(cp,"studio_guard",side_effect=cp.Stop(code)):
                with self.assertRaisesRegex(cp.Stop,code):
                    cp.capture(self.game,self.args)
        self.assertFalse(self.game.pictures)

    def test_invalid_sharing_flags(self):
        for extra in (["--audio-if-isolated","--allow-shared-studio-audio"],
                      ["--audio-if-isolated","--audio"],
                      ["--audio","--allow-shared-studio-audio","--advance-at","0.4"]):
            with mock.patch("sys.stderr",io.StringIO()), self.assertRaises(SystemExit):
                cp.options(["--project","p","--version","v","--out",str(self.args.out),*extra])

    def test_shared_quiet_opening_is_only_a_veto(self):
        source=self.folder/"probe.wav"
        audible=b"\x10\x20"*8000
        silent=bytes(16000)
        for data,warning,kept in [(silent+audible,"SHARED_AUDIO_REVIEW_REQUIRED",True),
                                  (audible+silent,"SHARED_INTRO_NOT_QUIET",False),
                                  (audible[:1200],"SHARED_AUDIO_UNVERIFIED",False),
                                  (silent+silent,"SHARED_AUDIO_UNVERIFIED",False)]:
            with wave.open(str(source),"wb") as stream:
                stream.setparams((1,2,16000,0,"NONE",""))
                stream.writeframes(data)
            result={"warnings":[],"duration":1}
            cp.assess_mix(result,source,True)
            self.assertIn(warning,result["warnings"])
            self.assertEqual(bool(result["audio"]),kept)
            if kept:
                self.assertTrue(result["audio"]["shared"])
                self.assertEqual(result["audio"]["quiet_intro_ms"],500)

    def test_contaminated_audio_never_reaches_encoder(self):
        self.args.audio=True
        self.args.allow_shared_studio_audio=True
        def tool(name,**opts):
            if name=="preview_get_state":
                return {"visibility":dict(previewShownInModule=True,windowFocused=True,
                             audioMuted=False,paused=False,documentVisibility="visible")}
            return Game.tool(self.game,name,**opts)
        @contextlib.contextmanager
        def record(driver,pid,path,seconds):
            yield
            with wave.open(str(path),"wb") as stream:
                stream.setparams((1,2,16000,0,"NONE",""))
                stream.writeframes(b"\x00\x20"*16000)
        def encode(folder,report,program):
            self.assertIsNone(report["audio"])
            self.assertFalse((folder/"mix.wav").exists())
            return False
        with mock.patch.object(self.game,"tool",side_effect=tool), \
                mock.patch.object(cp,"studio_guard",return_value=(42,lambda:None)), \
                mock.patch.object(cp,"recording",side_effect=record),mock.patch.object(cp,"audio_driver"), \
                mock.patch.object(cp,"encoder",return_value="stub"),mock.patch.object(cp,"mux",side_effect=encode) as mux:
            r=cp.capture(self.game,self.args)
            mux.assert_called_once()
        self.assertIn("SHARED_INTRO_NOT_QUIET",r["warnings"])
        self.assertIsNone(r["audio"])
        self.assertFalse((self.args.out/"mix.wav").exists())
        self.assertTrue((self.args.out/"review.json").is_file())

    def test_busy_never_controls_even_on_video_only(self):
        self.args.at=[0.5]
        with mock.patch.object(cp,"review_slot",side_effect=cp.Stop("STUDIO_REVIEW_BUSY")):
            with self.assertRaisesRegex(cp.Stop,"STUDIO_REVIEW_BUSY"):
                cp.capture(self.game,self.args)
        self.assertFalse(self.game.advances)
        self.assertFalse(self.game.pictures)
        self.assertEqual(list(self.folder.iterdir()),[])

    def test_windows_cross_process_lock_and_release(self):
        if sys.platform!="win32":
            self.skipTest("Windows session lock")
        command=[sys.executable,"-I","-B","-c",
            "import sys;sys.path.insert(0,sys.argv[1]);import preview_media as pm;pm._QUEUE=sys.argv[2]\n"
            "try:\n with pm.review_slot(0): print('OK')\n"
            "except pm.Stop as e: print(e);sys.exit(2)",str(Path(pm.__file__).parent),pm._QUEUE]
        def run():
            p=subprocess.run(command,capture_output=True,timeout=15)
            self.assertFalse(p.stderr)
            return p.returncode,p.stdout.strip()
        with self.assertRaisesRegex(RuntimeError,"fixture error"):
            with pm.review_slot():
                self.assertEqual(run(),(2,b"STUDIO_REVIEW_BUSY"))
                raise RuntimeError("fixture error")
        self.assertEqual(run(),(0,b"OK"))

    def contender(self, seconds=15):
        code = """import sys
sys.path.insert(0,sys.argv[1])
import preview_media as pm
pm._QUEUE=sys.argv[2]
try:
    with pm.review_slot(float(sys.argv[3]), on_wait=lambda:print('queued')) as info:
        print('handoff' if info['waited'] else 'entered')
        sys.stdin.readline()
except pm.Stop as e:
    print(e)
    sys.exit(2)
"""
        p = subprocess.Popen([sys.executable, "-I", "-B", "-u", "-c", code,
                              str(Path(pm.__file__).parent), pm._QUEUE, str(seconds)],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True)
        events = queue.Queue()
        def read():
            for line in p.stdout:
                events.put(line.strip())
        thread = Thread(target=read, daemon=True)
        thread.start()
        def cleanup():
            if p.poll() is None:
                p.kill()
            p.wait(timeout=5)
            thread.join(5)
            p.stdin.close()
            p.stdout.close()
        self.addCleanup(cleanup)
        return p, events

    def test_fifo_across_processes(self):
        if sys.platform != "win32":
            self.skipTest("Windows session queue")
        waiting = []
        with pm.review_slot(0):
            for _ in range(3):
                p, events = self.contender()
                self.assertEqual(events.get(timeout=8), "queued")
                waiting.append((p, events))
        for i, (p, events) in enumerate(waiting):
            self.assertEqual(events.get(timeout=8), "handoff")
            for _, later in waiting[i+1:]:
                with self.assertRaises(queue.Empty):
                    later.get(timeout=0.13)
            p.stdin.write("done\n")
            p.stdin.flush()
            self.assertEqual(p.wait(timeout=5), 0)

    def test_killed_holder_and_cancelled_waiter(self):
        if sys.platform != "win32":
            self.skipTest("Windows session queue")
        owner, first = self.contender()
        self.assertEqual(first.get(timeout=8), "entered")
        cancelled, second = self.contender()
        self.assertEqual(second.get(timeout=8), "queued")
        last, third = self.contender()
        self.assertEqual(third.get(timeout=8), "queued")
        for p in (cancelled, owner):
            p.kill()
            p.wait(timeout=5)
        self.assertEqual(third.get(timeout=8), "handoff")
        last.stdin.close()
        self.assertEqual(last.wait(timeout=5), 0)

    def test_legacy_holder_and_timeout(self):
        if sys.platform != "win32":
            self.skipTest("Windows session queue")
        with contextlib.ExitStack() as old:
            self.assertTrue(pm._claim(old,pm._QUEUE))
            p, events = self.contender(0.25)
            self.assertEqual(events.get(timeout=8), "queued")
            next_p, next_events = self.contender()
            self.assertEqual(next_events.get(timeout=8), "queued")
            self.assertEqual(events.get(timeout=8), "STUDIO_REVIEW_TIMEOUT")
            self.assertEqual(p.wait(timeout=5), 2)
            with self.assertRaisesRegex(cp.Stop,"STUDIO_REVIEW_BUSY"):
                with pm.review_slot(0):
                    self.fail()
        self.assertEqual(next_events.get(timeout=8), "handoff")
        next_p.stdin.close()
        self.assertEqual(next_p.wait(timeout=5), 0)

    def test_queue_options_and_passive_observer(self):
        argv=["--out",str(self.args.out),"--project","sample","--version","test"]
        self.assertEqual(cp.options(argv).queue_wait,90)
        for value in ["0","600"]:
            self.assertEqual(cp.options(argv+["--queue-wait",value]).queue_wait,int(value))
        for value in ["-1","601","nan"]:
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                cp.options(argv+["--queue-wait",value])
        with mock.patch.object(cp,"review_slot") as locked:
            with cp.playback_slot(self.game,self.args) as info:
                self.assertIsNone(info)
            locked.assert_not_called()

    def test_wait_aborts_if_preview_position_changes(self):
        self.args.at=[0.5]
        @contextlib.contextmanager
        def delayed(seconds,on_wait):
            on_wait()
            yield dict(waited=True,wait_ms=120)
        status=self.game.tool("studio_get_status")
        def pos(idx):
            return dict(position=dict(block=dict(chapterId="c",fragmentId="f",blockId="b"),opIndex=idx))
        with mock.patch.object(cp,"review_slot",delayed), contextlib.redirect_stderr(io.StringIO()):
            for new in [pos(2), {}, dict(pos(1),preview=dict(settling=True))]:
                with mock.patch.object(self.game,"tool",side_effect=[status,pos(1),status,new]), \
                        self.assertRaisesRegex(cp.Stop,"STUDIO_PREVIEW_MOVED"):
                    cp.capture(self.game,self.args)
        self.assertEqual(list(self.folder.iterdir()),[])

    def test_recheck_before_replay(self):
        self.args.start=["c","f","b"]
        @contextlib.contextmanager
        def delayed(seconds,on_wait):
            on_wait()
            yield dict(waited=True,wait_ms=100)
        ok=self.game.tool("studio_get_status")
        editing=dict(ok["project"],userEditing=dict(activeFragmentComposing=True))
        with mock.patch.object(cp,"review_slot",delayed), contextlib.redirect_stderr(io.StringIO()):
            for change,code in [(dict(project=dict(id="other")),"TARGET_CHANGED"),
                                (dict(connection=dict(access="read")),"READ_ONLY"),
                                (dict(project=editing),"STUDIO_EDITOR_BUSY"),
                                (dict(toolGroups=dict(enabled=[])),"PREVIEW_DISABLED")]:
                with mock.patch.object(self.game,"tool",side_effect=[ok,dict(ok,**change)]) as tool, \
                        self.assertRaisesRegex(cp.Stop,code):
                    cp.capture(self.game,self.args)
                self.assertEqual([call.args[0] for call in tool.call_args_list],["studio_get_status"]*2)
        self.assertEqual(list(self.folder.iterdir()),[])

    def test_queue_timeout_never_replays(self):
        if sys.platform != "win32":
            self.skipTest("Windows session queue")
        self.args.start=["c","f","b"]
        self.args.queue_wait=0.15
        msg=io.StringIO()
        with pm.review_slot(0), contextlib.redirect_stderr(msg), \
                self.assertRaisesRegex(cp.Stop,"STUDIO_REVIEW_TIMEOUT"):
            cp.capture(self.game,self.args)
        self.assertEqual(msg.getvalue().strip(),"STUDIO_REVIEW_QUEUED")
        self.assertFalse(self.game.advances or self.game.pictures)
        self.assertEqual(list(self.folder.iterdir()),[])

    def test_endpoint(self):
        for endpoint in ["https://example.test/mcp","http://user@127.0.0.1:1234/mcp",
                         "http://127.0.0.1:1234/mcp?key=secret","http://localhost:1234/other"]:
            with self.assertRaises(cp.Stop):
                cp.address(endpoint)
    def test_wrong_target(self):
        for access in ["pending","denied","revoked"]:
            self.game.access=access
            with self.assertRaises(cp.Stop):
                cp.capture(self.game,self.args)
        self.game.access="full"
        self.game.project="different"
        with self.assertRaisesRegex(cp.Stop,"TARGET_CHANGED"):
            cp.capture(self.game,self.args)
        self.assertEqual(self.game.pictures,0)
    def test_read_only(self):
        self.game.access="readOnly"
        self.args.at=[0.25]
        with self.assertRaisesRegex(cp.Stop,"READ_ONLY"):
            cp.capture(self.game,self.args)
        self.assertFalse(self.game.advances)
    def test_revocation(self):
        self.game.interrupt=True
        with self.assertRaisesRegex(cp.Stop,"TARGET_CHANGED"):
            cp.capture(self.game,self.args)
        self.assertEqual(list(self.folder.iterdir()),[])
    def test_no_audio_after_refused_capture(self):
        self.args.audio=True
        self.game.denied=True
        with mock.patch.object(cp,"audio_driver") as driver, mock.patch.object(cp,"studio_guard",return_value=(1,lambda:None)):
            with self.assertRaisesRegex(cp.Stop,"DENIED"):
                cp.capture(self.game,self.args)
            driver.return_value.assert_not_called()
    def test_ambiguous_audio(self):
        self.args.audio=True
        with mock.patch.object(cp,"audio_driver"), mock.patch.object(cp,"studio_guard",side_effect=cp.Stop("MULTIPLE")):
            with self.assertRaisesRegex(cp.Stop,"MULTIPLE"):
                cp.capture(self.game,self.args)
        self.assertEqual(self.game.pictures,0)
    def test_silent(self):
        out=self.folder/"test.wav"
        with wave.open(str(out),"wb") as f:
            f.setparams((1,2,16000,0,"NONE",""))
            f.writeframes(bytes(32000))
        data=pm.inspect_wave(out)
        self.assertFalse(data["signal"])
        self.assertEqual(data["duration"],1.0)
        out.write_bytes(b"invalid")
        with self.assertRaises(cp.Stop):
            pm.inspect_wave(out)
    def test_no_overwrite_and_bounds(self):
        self.args.out.mkdir()
        with mock.patch("sys.stderr",io.StringIO()):
            for p,d in [(self.args.out,"2"),(self.folder/"other","nan"),(self.folder/"other","46")]:
                with self.assertRaises(SystemExit):
                    cp.options(["--out",str(p),"--project","sample","--version","test","--seconds",d])
    def test_start_checks_live_position(self):
        self.args.start=["chapter","fragment","block"]
        status=self.game.tool("studio_get_status")
        for current in ("other","block"):
            with mock.patch.object(self.game,"tool",side_effect=[status,{},{"position":{"block":{"blockId":current}}}]) as tool:
                if current=="block":
                    cp.prepare(self.game,self.args)
                else:
                    with self.assertRaisesRegex(cp.Stop,"CHECK_START_POSITION"):
                        cp.prepare(self.game,self.args)
                self.assertEqual(tool.call_args_list[1].kwargs["action"],"run_to")
                self.assertEqual(tool.call_count,3)
    def test_control_is_not_retried_on_unknown_result(self):
        self.args.start=["chapter","fragment","block"]
        status=self.game.tool("studio_get_status")
        with mock.patch.object(self.game,"tool",side_effect=[status,TimeoutError]) as tool:
            with self.assertRaises(TimeoutError):
                cp.prepare(self.game,self.args)
            self.assertEqual(tool.call_count,2)
    def test_no_microphone_or_global_fallback(self):
        self.args.audio=True
        with mock.patch.object(cp,"audio_driver",side_effect=cp.Stop("PROCESS_AUDIO_UNAVAILABLE")):
            with self.assertRaisesRegex(cp.Stop,"PROCESS_AUDIO_UNAVAILABLE"):
                cp.capture(self.game,self.args)
        self.assertEqual(list(self.folder.iterdir()),[])
    def test_http_replay(self):
        game=self.game
        events=[]
        class Stub(BaseHTTPRequestHandler):
            def log_message(self,*a):pass
            def do_DELETE(self):
                assert self.headers["Mcp-Session-Id"]=="test-session"
                events.append("closed")
                self.send_response(204)
                self.end_headers()
            def do_POST(self):
                data=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                method=data["method"]
                events.append(method)
                if method=="notifications/initialized":
                    self.send_response(202)
                    self.end_headers()
                    return
                if method=="initialize":
                    result=dict(serverInfo={"name":"letsgal-studio"},protocolVersion="2025-06-18")
                else:
                    assert self.headers["Mcp-Session-Id"]=="test-session"
                    params=data["params"]
                    value=game.tool(params["name"],**params["arguments"])
                    part=(dict(type="image",mimeType="image/jpeg",data=base64.b64encode(value).decode())
                          if isinstance(value,bytes) else dict(type="text",text=json.dumps(value)))
                    result=dict(content=[part])
                raw=json.dumps(dict(id=data["id"],jsonrpc="2.0",result=result)).encode()
                self.send_response(200)
                self.send_header("Mcp-Session-Id","test-session")
                if data["id"]%2:
                    raw=b"event: message\ndata: "+raw+b"\n\n"
                    self.send_header("Content-Type","text/event-stream")
                else:
                    self.send_header("Content-Type","application/json")
                self.send_header("Content-Length",str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
        game.port=1
        self.args.at=[0.25,0.65]
        with ThreadingHTTPServer(("127.0.0.1",0),Stub) as server:
            thread=Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                with cp.contextlib.closing(cp.Studio("http://127.0.0.1:%s/mcp"%server.server_port)) as client:
                    client.start()
                    report=cp.capture(client,self.args)
            finally:
                server.shutdown()
                thread.join()
        self.assertEqual(events[-1],"closed")
        self.assertEqual(game.advances,2)
        self.assertIsNone(report["audio"])
        self.assertGreaterEqual(len(report["frames"]),2)
        self.assertIn("FRAMES_ONLY_VIDEO",report["warnings"])
        self.assertNotIn("test-session",(self.args.out/"review.json").read_text())
    def test_process_audio_is_inclusion_only(self):
        driver=mock.MagicMock()
        sink=self.folder/"game.wav"
        with pm.recording(driver,71,sink,3):
            driver.return_value.__enter__.return_value.start.assert_called_once()
        driver.assert_called_once_with(71,str(sink),mode=0)
        driver.return_value.__exit__.assert_called_once()

    def test_muted_preview_cannot_start_capture(self):
        self.args.audio=True
        status=self.game.tool("studio_get_status")
        muted={"visibility":dict(previewShownInModule=True,paused=False,windowFocused=True,
                                 audioMuted=True,documentVisibility="visible")}
        replies=[status,status,status,b"\xff\xd8test\xff\xd9",muted]
        with mock.patch.object(cp,"audio_driver") as driver, mock.patch.object(cp,"studio_guard",
                return_value=(71,lambda:None)), mock.patch.object(self.game,"tool",side_effect=replies):
            with self.assertRaisesRegex(cp.Stop,"CHECK_PREVIEW_AUDIO_WINDOW"):
                cp.capture(self.game,self.args)
            driver.return_value.assert_not_called()
        self.assertFalse(self.args.out.exists())

    def test_audio_stops_on_error(self):
        driver=mock.MagicMock()
        stream=driver.return_value.__enter__.return_value
        with self.assertRaisesRegex(cp.Stop,"interrupt"):
            with pm.recording(driver,42,self.folder/"a.wav",2):
                raise cp.Stop("interrupt")
        driver.assert_called_once_with(42,str(self.folder/"a.wav"),mode=0)
        stream.start.assert_called_once()
        driver.return_value.__exit__.assert_called_once()


class StudioTransportTests(TestCase):
    def test_endpoint_is_local_and_exact(self):
        import studio_stdio as relay
        self.assertEqual(relay.endpoint("http://localhost:1234/mcp/fixture-1"), (1234,"/mcp/fixture-1"))
        for item in ("localhost:0/mcp","localhost:65536/mcp","localhost:1/mcp?x","localhost:1/other","x@localhost:1/mcp","localhost:1/mcp/aa/bb"):
            with self.assertRaises(ValueError):relay.endpoint("http://"+item)

    def test_id_and_protocol_preserved(self):
        import studio_stdio as relay
        response=mock.MagicMock()
        response.getheader.return_value="text/event-stream; charset=utf-8"
        response.readline.side_effect=[b": keepalive\r\n", b"data: "+json.dumps({"id":"msg","jsonrpc":"2.0","result":{}}).encode()+b"\n",b"\n",b""]
        self.assertEqual(list(relay.events(response)),[dict(id="msg",jsonrpc="2.0",result={})])

    def test_read_config_without_starting_process(self):
        import os
        with tempfile.TemporaryDirectory() as tmp:
            script=Path(cp.__file__).with_name("studio_stdio.py").resolve()
            conf=Path(tmp)/"config.toml"
            args=["-I","-B",str(script),"http://localhost:1234/mcp/sample"]
            with mock.patch.dict(os.environ,CODEX_HOME=tmp),mock.patch("subprocess.Popen") as process:
                conf.write_text("[mcp_servers.letsgal_studio]\ncommand='python'\nargs="+json.dumps(args),encoding="utf8")
                self.assertEqual(cp.address(None),(1234,"/mcp/sample"))
                altered=Path(tmp)/script.name
                altered.write_bytes(script.read_bytes()+b"# altered")
                args[2]=str(altered)
                conf.write_text("[mcp_servers.letsgal_studio]\ncommand='python'\nargs="+json.dumps(args),encoding="utf8")
                with self.assertRaisesRegex(cp.Stop,"VERIFY_OFFICIAL_ENDPOINT"):cp.address(None)
                process.assert_not_called()


if __name__=="__main__":
    main()
