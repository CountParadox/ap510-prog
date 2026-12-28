"""Local web server: serves the page and runs one radio job at a time."""
import argparse
import base64
import json
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .config import Config, ConfigError
from .radio import Cancelled, Radio, RadioError, list_ports, open_port

ROOT = Path(__file__).resolve().parent.parent
BACKUPS = ROOT / "backups"


def describe(cfg):
    return {"raw": base64.b64encode(cfg.dump()).decode(), "firmware": cfg.firmware,
            "supported": cfg.supported, "settings": cfg.settings()}


def load(raw):
    return Config.parse(base64.b64decode(raw, validate=True))


def save_backup(cfg):
    BACKUPS.mkdir(exist_ok=True)
    call = "".join(c for c in cfg.fields["01"][:6] if c.isalnum()) or "radio"
    path = BACKUPS / ("%s-%s.ap510" % (call, time.strftime("%Y%m%d-%H%M%S")))
    path.write_bytes(cfg.dump())
    return path.name


class Job:
    """The single radio operation in progress (or the last one finished)."""

    def __init__(self):
        self.lock = threading.Lock()
        self.state = {"phase": "idle"}
        self.stop = threading.Event()

    def start(self, work, port):
        with self.lock:
            if self.state["phase"] in ("opening", "waiting", "reading", "writing"):
                raise RadioError("The radio is busy.")
            self.stop.clear()
            self.state = {"phase": "opening"}
        threading.Thread(target=self._run, args=(work, port), daemon=True).start()

    def _run(self, work, name):
        port = None
        try:
            port = open_port(name)
            radio = Radio(port, self.stop.is_set)
            radio.connect(on_wait=lambda: self.set(phase="waiting"))
            self.set(phase="reading")
            self.state = dict(phase="done", **work(radio))
        except Cancelled:
            self.set(phase="cancelled")
        except RadioError as e:
            self.set(phase="error", message=str(e))
        except OSError as e:  # includes serial errors: cable pulled mid-way
            self.set(phase="error", message="Lost the connection to the radio. Check the cable and "
                     "read the radio again before writing. (%s)" % e)
        except Exception as e:
            self.set(phase="error", message="Unexpected problem: %s" % e)
        finally:
            if port:
                port.close()

    def set(self, **kw):
        self.state = {**kw}

    def read(self, port):
        def work(radio):
            cfg = radio.read()
            return dict(describe(cfg), action="read", backup=None if port == "demo" else save_backup(cfg))
        self.start(work, port)

    def write(self, port, target):
        def work(radio):
            before = radio.read()
            if before.firmware != target.firmware:
                raise RadioError("This configuration came from firmware “%s” but the radio has “%s”. "
                                 "Nothing was written." % (target.firmware, before.firmware))
            if not before.supported:
                raise RadioError("Writing to this firmware isn't supported. Nothing was written.")
            backup = None if port == "demo" else save_backup(before)
            after, wrong = radio.write(before, target, lambda done, total:
                                       self.set(phase="writing", done=done, total=total))
            if wrong:
                raise RadioError("The radio didn't keep every setting (fields %s). The previous "
                                 "configuration is saved as %s." % (", ".join(wrong), backup))
            return dict(describe(after), action="write", backup=backup)
        self.start(work, port)


JOB = Job()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, body, status=200, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def allowed(self):
        # Blocks other web sites (DNS rebinding, cross-site posts) from reaching the radio.
        port = self.server.server_address[1]
        ok = self.headers.get("Host") in ("127.0.0.1:%d" % port, "localhost:%d" % port)
        if ok and self.path.startswith("/api/"):
            ok = self.headers.get("X-AP510") == "1"
        if not ok:
            self.reply({"error": "Not allowed."}, 403)
        return ok

    def do_GET(self):
        if not self.allowed():
            return
        if self.path == "/":
            self.reply((ROOT / "web" / "index.html").read_bytes(), kind="text/html; charset=utf-8")
        elif self.path == "/api/ports":
            self.reply(list_ports())
        elif self.path == "/api/job":
            self.reply(JOB.state)
        elif self.path == "/api/backups":
            files = sorted(BACKUPS.glob("*.ap510*"), key=lambda p: p.stat().st_mtime, reverse=True)
            self.reply([{"name": p.name, "time": p.stat().st_mtime} for p in files[:100]])
        else:
            self.reply({"error": "Not found."}, 404)

    def do_POST(self):
        if not self.allowed():
            return
        try:
            size = int(self.headers.get("Content-Length", 0))
            if size > 100_000:
                raise ValueError("That file is too large.")
            body = json.loads(self.rfile.read(size) or b"{}")
            if self.path == "/api/read":
                JOB.read(body["port"])
                self.reply({})
            elif self.path == "/api/write":
                JOB.write(body["port"], load(body["raw"]).apply(body["values"]))
                self.reply({})
            elif self.path == "/api/cancel":
                JOB.stop.set()
                self.reply({})
            elif self.path == "/api/decode":
                self.reply(describe(load(body["raw"])))
            elif self.path == "/api/build":
                self.reply(describe(load(body["raw"]).apply(body["values"])))
            elif self.path == "/api/backup":
                names = {p.name: p for p in BACKUPS.glob("*.ap510*")}
                self.reply(describe(Config.parse(names[body["name"]].read_bytes())))
            else:
                self.reply({"error": "Not found."}, 404)
        except ConfigError as e:
            self.reply({"error": str(e), "field": e.field}, 400)
        except KeyError:
            self.reply({"error": "Something was missing from that request."}, 400)
        except (ValueError, RadioError) as e:
            self.reply({"error": str(e)}, 400)


def main():
    ap = argparse.ArgumentParser(prog="ap510", description="AP510 programmer")
    ap.add_argument("--port", type=int, default=8510, help="web page port (default 8510)")
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    url = "http://127.0.0.1:%d/" % args.port
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    except OSError:
        print("Already running? Opening", url)
        webbrowser.open(url)
        return
    print("AP510 programmer is running at %s\nClose this window to stop it." % url, flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
