"""Optional, dependency-free stdio transport for one local LetsGal Studio MCP session.

Usage: python -I -B studio_stdio.py <the exact local URL shown by Studio>
No listener, automatic discovery, retries, tokens or stored state. Only Studio
decides whether this new client is authorized. Prefer direct MCP when possible.
"""
import http.client
import json
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

LIMIT = 32 * 1024 * 1024
OUTPUT = threading.Lock()


def endpoint(value):
    match = re.fullmatch(r"http://(?:127\.0\.0\.1|localhost):([1-9][0-9]{0,4})(/mcp(?:/[A-Za-z0-9_-]+)?)", value)
    if not match or int(match[1]) > 65535:
        raise ValueError("Expected a local Studio address")
    return int(match[1]), match[2]


def emit(message):
    data = json.dumps(message, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    with OUTPUT:
        sys.stdout.buffer.write(data.encode("utf-8") + b"\n")
        sys.stdout.buffer.flush()


def failure(request_id):
    emit({"jsonrpc": "2.0", "id": request_id, "error": {
        "code": -32000, "message": "Studio connection interrupted. Check status and read back before retrying."}})


def events(response):
    if response.getheader("Content-Type", "").partition(";")[0].strip().lower() != "text/event-stream":
        payload = response.read(LIMIT + 1)
        if len(payload) > LIMIT:
            raise ValueError("Oversized reply")
        yield json.loads(payload)
        return
    data = []
    remaining = LIMIT
    while remaining > 0:
        line = response.readline(remaining + 1)
        remaining -= len(line)
        if remaining < 0:
            break
        field = line.rstrip(b"\r\n")
        if not field and data:
            yield json.loads(b"\n".join(data))
            data.clear()
        if not line:
            return
        if field.startswith(b"data:"):
            data.append(field[5:].lstrip(b" "))
    raise ValueError("Oversized event")


class Session:
    def __init__(self, address):
        self.port, self.path = endpoint(address)
        self.headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        self.ready = False

    def post(self, msg):
        init = msg.get("method") == "initialize"
        if init == self.ready:
            raise ValueError("Invalid session sequence")
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.connect()
            conn.sock.settimeout(15 if init else 310)
            conn.request("POST", self.path, json.dumps(msg, allow_nan=False).encode(), self.headers)
            response = conn.getresponse()
            if response.status not in (200, 202, 204):
                raise ValueError("Studio refused request")
            if "id" not in msg or "method" not in msg:
                return
            for obj in events(response):
                if not isinstance(obj, dict) or obj.get("jsonrpc") != "2.0":
                    raise ValueError("Unexpected reply")
                if not init and "method" in obj:
                    emit(obj)
                    continue
                if "id" not in obj or obj["id"] != msg["id"] or ("result" in obj) == ("error" in obj):
                    raise ValueError("Response mismatch")
                if init:
                    result = obj["result"]
                    if result["serverInfo"]["name"] != "letsgal-studio":
                        raise ValueError("Unexpected server")
                    protocol = result["protocolVersion"]
                    sid = response.getheader("Mcp-Session-Id")
                    if not re.fullmatch(r"\d{4}-\d\d-\d\d", protocol):
                        raise ValueError("Invalid protocol")
                    if sid is not None:
                        if not re.fullmatch(r"[!-~]{1,512}", sid):
                            raise ValueError("Invalid session")
                        self.headers["Mcp-Session-Id"] = sid
                    self.headers["MCP-Protocol-Version"] = protocol
                    self.ready = True
                emit(obj)
                return
            raise ValueError("Missing response")
        finally:
            conn.close()

    def dispatch(self, msg):
        try:
            self.post(msg)
        except Exception:
            if "id" in msg and "method" in msg:
                failure(msg["id"])
            else:
                raise

    def close(self):
        if "Mcp-Session-Id" in self.headers:
            conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
            try:
                conn.request("DELETE", self.path, headers=self.headers)
                conn.getresponse().close()
            except (OSError, http.client.HTTPException):
                pass
            finally:
                conn.close()


def run(url):
    session = Session(url)
    slots = threading.BoundedSemaphore(6)
    def perform(obj):
        try:
            session.dispatch(obj)
        finally:
            slots.release()
    try:
        with ThreadPoolExecutor(max_workers=6) as pool:
            while True:
                line = sys.stdin.buffer.readline(LIMIT + 1)
                if not line:
                    break
                if len(line) > LIMIT:
                    raise ValueError("Oversized message")
                msg = json.loads(line)
                if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
                    raise ValueError("Invalid request")
                if "id" not in msg or "method" not in msg or msg["method"] == "initialize" or not session.ready:
                    session.dispatch(msg)
                elif slots.acquire(blocking=False):
                    pool.submit(perform, msg)
                else:
                    emit({"jsonrpc": "2.0", "id": msg["id"], "error": {
                        "code": -32000, "message": "Studio transport busy. Request was not sent."}})
    finally:
        session.close()


if __name__ == "__main__":
    try:
        if len(sys.argv) != 2:
            raise ValueError("One URL required")
        run(sys.argv[1])
    except Exception:
        sys.exit("Studio MCP transport stopped. Check the local endpoint, client and Studio.")
