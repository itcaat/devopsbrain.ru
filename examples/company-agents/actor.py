"""Local-only lab. The two sandboxes use the same fixed set of operations."""

import subprocess
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from shutil import copyfile
from tempfile import mkdtemp

home = Path(mkdtemp())
repo = home / "repo"
origin = home / "origin.git"
debugger = None


def git(*args, cwd=repo):
    return subprocess.check_output(["git", *args], cwd=cwd, text=True,
                                   stderr=subprocess.STDOUT, timeout=15).strip()


def pdb_command(command):
    if command:
        debugger.stdin.write(command + "\n")
        debugger.stdin.flush()
    output = ""
    while not output.endswith("(Pdb) "):
        char = debugger.stdout.read(1)
        if not char:
            raise RuntimeError(output)
        output += char
    return output.removesuffix("(Pdb) ").strip()


def inspect_frame():
    if debugger is None or debugger.poll() is not None:
        return "pdb: no active session"
    return "(Pdb) p values\n" + pdb_command("p values")


def prepare():
    global debugger
    if not origin.exists():
        seed = home / "seed"
        git("init", "-b", "main", str(seed), cwd=home)
        copyfile("/opt/demo.py", seed / "demo.py")
        git("add", "demo.py", cwd=seed)
        git("commit", "-m", "Initial version", cwd=seed)
        git("clone", "--bare", "--no-local", str(seed), str(origin), cwd=home)
    if not repo.exists():
        git("clone", "--no-local", str(origin), str(repo), cwd=home)
    if git("branch", "--show-current") == "main":
        git("switch", "-c", "review")
    source = repo / "demo.py"
    source.write_text(source.read_text().replace(" // ", " / "))
    if git("status", "--porcelain"):
        git("commit", "-am", "Keep fractional part")
    git("push", "origin", "review")
    if debugger is None:
        debugger = subprocess.Popen(
            ["python3", "-u", "-m", "pdb", "-c", "break 5", "-c", "continue", "demo.py"],
            cwd=repo, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True)
        pdb_command("")
    return "origin/review: " + git("rev-parse", "--short", "review", cwd=origin) + "\n" + inspect_frame()


def clone(bundle):
    path = home / "review.bundle"
    path.write_bytes(bundle)
    if not repo.exists():
        git("clone", "-q", "-b", "review", str(path), str(repo), cwd=home)
    return status()


def status():
    return "HEAD: " + git("rev-parse", "--short", "HEAD") + "\n" + inspect_frame()


class Handler(BaseHTTPRequestHandler):
    def reply(self, body, code=200):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/ready":
            return self.reply("ok")
        if self.path == "/bundle":
            return self.reply(subprocess.check_output(
                ["git", "bundle", "create", "-", "review"], cwd=origin))
        if self.path == "/status":
            return self.reply(status())
        self.send_error(404)

    def do_POST(self):
        try:
            if self.path == "/prepare":
                return self.reply(prepare())
            if self.path == "/clone":
                length = int(self.headers.get("Content-Length", 0))
                if not 0 < length < 65536:
                    return self.send_error(400)
                return self.reply(clone(self.rfile.read(length)))
            if self.path == "/continue" and debugger is not None:
                return self.reply("(Pdb) return\n" + pdb_command("return"))
            self.send_error(404)
        except subprocess.CalledProcessError as error:
            self.reply(error.output or str(error), 500)
        except (RuntimeError, OSError, subprocess.SubprocessError) as error:
            self.reply(str(error), 500)


HTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
