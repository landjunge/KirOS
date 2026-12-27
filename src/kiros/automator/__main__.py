"""Loopback-only test harness. No provider, CLI, production storage or live trigger."""

import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from .card import Lab


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _reply(self, data, status=200):
        html = isinstance(data, bytes)
        body = data if html else json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header(
            "Content-Type", ("text/html" if html else "application/json") + "; charset=utf-8"
        )
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def _local(self):
        return self.headers.get("Host") == self.server.address

    def do_GET(self):
        if not self._local():
            return self._reply({}, 403)
        if self.path == "/":
            return self._reply(Path(__file__).with_name("ui.html").read_bytes())
        if self.path == "/api":
            return self._reply(self.server.lab.snapshot())
        self._reply({}, 404)

    def do_POST(self):
        if (
            not self._local()
            or self.path != "/api"
            or self.headers.get("Origin") != "http://" + self.server.address
            or self.headers.get_content_type() != "application/json"
        ):
            return self._reply({}, 403)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 8192:
                return self._reply({}, 413)
            request = json.loads(self.rfile.read(size))
            if not isinstance(request, dict):
                return self._reply({}, 400)
            data = self.server.lab.command(request)
        except (KeyError, TypeError, RecursionError, json.JSONDecodeError, UnicodeError):
            return self._reply({"error": "Ungültige Eingabe."}, 400)
        except ValueError as exc:
            return self._reply({"error": str(exc)}, 400)
        self._reply(data)


class Server(HTTPServer):
    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.address = f"127.0.0.1:{self.server_port}"
        self.lab = Lab()

    def get_request(self):
        connection, addr = super().get_request()
        connection.settimeout(3)
        return connection, addr

    def server_close(self):
        if hasattr(self, "lab"):
            self.lab.close()
        super().server_close()


if __name__ == "__main__":
    with Server() as server:
        print("http://" + server.address, flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
