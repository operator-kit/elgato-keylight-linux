#!/usr/bin/env python3
"""Run the local Elgato Key Light controller."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
from urllib.parse import urlsplit
import webbrowser

from device import DeviceError, read_light, read_name, update_light
from discovery import discover

PAGE = Path(__file__).with_name("index.html")
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "elgato-keylight" / "lights.json"


def address(host, port=9123):
    if not isinstance(host, str):
        raise ValueError("Enter a light's IP address or hostname.")
    host = host.strip().rstrip(".").lower()
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    try:
        host = str(ipaddress.ip_address(host))
    except ValueError:
        label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
        if len(host) > 253 or not all(re.fullmatch(label, item) for item in host.split(".")):
            raise ValueError("Enter just the IP address or hostname.")
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("The port must be a number from 1 to 65535.")
    return host, port


class Registry:
    def __init__(self):
        self.lock = threading.RLock()
        self.entries = {}
        self.device_locks = {}
        try:
            saved = json.loads(CONFIG.read_text())
            for entry in saved:
                self.remember(*address(entry["host"], entry["port"]), entry["name"])
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, KeyError) as exc:
            print(f"Could not load saved lights: {exc}", file=sys.stderr)

    def remember(self, host, port, name):
        key = hashlib.sha256(f"{host}:{port}".encode()).hexdigest()[:20]
        with self.lock:
            self.entries[key] = dict(id=key, host=host, port=port, name=name or host)
            self.device_locks.setdefault(key, threading.Lock())
        return key

    def save(self):
        with self.lock:
            try:
                CONFIG.parent.mkdir(parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile(mode="w", dir=CONFIG.parent, delete=False) as out:
                    json.dump(list(self.entries.values()), out)
                os.replace(out.name, CONFIG)
            except OSError as exc:
                print(f"Could not save light addresses: {exc}", file=sys.stderr)

    def get(self, key, changes=None):
        with self.lock:
            entry = self.entries[key].copy()
            lock = self.device_locks[key]
        with lock:
            host, port = entry["host"], entry["port"]
            if changes is not None:
                return {**entry, **update_light(host, port, changes)}
            try:
                return {**entry, **read_light(host, port)}
            except DeviceError as exc:
                return {**entry, "error": str(exc)}

    def lights(self):
        with self.lock:
            keys = list(self.entries)
        with ThreadPoolExecutor(max_workers=8) as pool:
            return list(pool.map(self.get, keys))

    def scan(self):
        for item in discover():
            host, port = address(item["host"], item["port"])
            self.remember(host, port, read_name(host, port) or item["name"])
        self.save()
        return self.lights()

    def add(self, data):
        host, port = address(data.get("host"), data.get("port", 9123))
        state = read_light(host, port)
        key = self.remember(host, port, read_name(host, port))
        self.save()
        with self.lock:
            return {**self.entries[key], **state}


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, data, mime="application/json"):
        body = json.dumps(data).encode() if mime == "application/json" else data
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(body)

    def allowed(self):
        host = self.headers.get("Host", "")
        port = self.server.server_port
        if host not in (f"127.0.0.1:{port}", f"localhost:{port}") or self.headers.get("Origin", "http://" + host) != "http://" + host:
            self.reply(403, {"error": "Open the controller at its local address."})
            return False
        return True

    def do_GET(self):
        if not self.allowed():
            return
        path = urlsplit(self.path).path
        if path == "/":
            self.reply(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        elif path == "/api/lights":
            self.reply(200, {"lights": self.server.registry.lights()})
        else:
            self.reply(404, {"error": "Unknown path."})

    def do_POST(self):
        if not self.allowed():
            return
        path = urlsplit(self.path).path
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 <= length <= 4096:
                raise ValueError("Invalid request size.")
            if length and self.headers.get_content_type() != "application/json":
                raise ValueError("Send JSON with Content-Type application/json.")
            data = json.loads(self.rfile.read(length)) if length else {}
            if not isinstance(data, dict):
                raise ValueError("Expected a JSON object.")
            registry = self.server.registry
            if path == "/api/discover":
                result = {"lights": registry.scan()}
            elif path == "/api/add":
                result = {"light": registry.add(data)}
            elif path.startswith("/api/light/"):
                result = {"light": registry.get(path[len("/api/light/"):], data)}
            else:
                raise KeyError(path)
        except KeyError:
            self.reply(404, {"error": "Unknown light or path."})
        except ValueError as exc:
            self.reply(400, {"error": str(exc)})
        except OSError as exc:
            self.reply(502, {"error": str(exc)})
        else:
            self.reply(200, result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=9124, help="local browser port (default 9124)")
    parser.add_argument("--no-browser", action="store_true", help="print the URL without opening it")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("--port must be between 0 and 65535")
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    except OSError as exc:
        sys.exit(f"Could not start the controller: {exc}. If the port is busy, try --port 0.")
    with server:
        server.registry = Registry()
        url = f"http://127.0.0.1:{server.server_port}"
        print(f"Key Lights is running at {url}  (Ctrl+C to stop)", flush=True)
        if not args.no_browser:
            threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
