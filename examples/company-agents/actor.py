"""One session per process. Only the role-specific catalog is built into the image."""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from uuid import uuid4

catalog = json.loads(Path("/catalog.json").read_text())
messages = [{"role": "system", "content": catalog["instruction"]}]
tool = {"type": "function", "function": {
    "name": catalog["tool"], "description": catalog["description"],
    "parameters": {"type": "object", "properties": {"id": {"type": "string"}},
                   "required": ["id"], "additionalProperties": False}}}
version = 0
marker = None


class Handler(BaseHTTPRequestHandler):
    def reply(self, body, status=200):
        data = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/ready":
            return self.reply({"ready": True})
        if self.path == "/session":
            return self.reply({"messages": messages, "tool": tool, "turn": version})
        self.send_error(404)

    def do_POST(self):
        global version, marker
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 65536:
                return self.send_error(413)
            body = json.loads(self.rfile.read(size))
            if self.path == "/tool":
                if body["name"] != catalog["tool"]:
                    return self.reply({"error": "tool unavailable"}, 403)
                return self.reply(catalog["records"].get(body["id"], {"error": "unknown id"}))
            if self.path == "/commit":
                if body["turn"] != version:
                    return self.reply({"error": "session already changed"}, 409)
                turn = body["messages"]
                if not isinstance(turn, list) or not turn or turn[0].get("role") != "user" or turn[-1].get("role") != "assistant":
                    return self.send_error(400)
                messages.extend(turn)
                version += 1
                marker = marker or uuid4().hex[:12]
                return self.reply({"turn": version, "session": marker})
            self.send_error(404)
        except (ValueError, KeyError, TypeError, AttributeError):
            self.send_error(400)


HTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
