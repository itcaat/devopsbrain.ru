"""Учебный AgentHub. Запуск без Slack: python hub.py ask 'Что с checkout?'"""
import asyncio
import hashlib
from html import escape
import json
import os
from pathlib import Path
import re
import signal
import sqlite3
from contextlib import closing
import subprocess as sp
import sys
import threading
from urllib.request import build_opener, ProxyHandler, Request
from uuid import uuid4

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

# Граница полномочий, порядок вызовов не задаётся.
TOOLS = {"ready_endpoints", "service_selector", "service_ports",
         "pod_health", "deployment_status"}
MAX_CALLS = 5
LOCAL = build_opener(ProxyHandler({}))
PORT = 18081
LOCK = threading.Lock()
SEEN = set()


def post(url, obj):
    req = Request(url, json.dumps(obj).encode(), {"Content-Type": "application/json"})
    with LOCAL.open(req, timeout=90) as response:
        return json.load(response)


def complete(chat):
    model = os.getenv("SRE_MODEL") or os.getenv("OLLAMA_MODEL")
    if not model:
        raise RuntimeError("Укажите SRE_MODEL с поддержкой tool calling")
    port = int(os.getenv("SRE_LLM_PORT", "11434"))
    payload = {"model": model, "messages": chat["messages"], "temperature": 0,
               "max_tokens": 1024, "stream": False}
    if chat["tools"]:
        payload["tools"] = chat["tools"]
        payload["parallel_tool_calls"] = False
    response = post(f"http://127.0.0.1:{port}/v1/chat/completions", payload)
    choice = response["choices"][0]
    if choice.get("finish_reason") not in ("stop", "tool_calls"):
        raise ValueError("Модель не завершила ответ")
    message = choice["message"]
    calls = message.get("tool_calls")
    if calls:
        return {"tool_calls": calls}
    if choice.get("finish_reason") == "tool_calls":
        raise ValueError("Нет запрошенного вызова инструмента")
    return {"content": message.get("content")}


def actor_name(body):
    event = body["event"]
    root = event.get("thread_ts") or event["ts"]
    key = [body["team_id"], event["channel"], root]
    return "inc-" + hashlib.sha256(json.dumps(key).encode()).hexdigest()[:16]


def ate(*args):
    return ["kubectl-ate", "--context", "kind-kind", *args, "-a", "sre-lab"]


def run(*args):
    return sp.run(ate(*args), check=True, text=True, capture_output=True,
                  timeout=100).stdout


async def exchange(mcp, question, event_id, send):
    catalog = (await mcp.list_tools()).tools
    tools = [{"type": "function", "function": {
        "name": t.name, "description": t.description, "parameters": t.inputSchema}}
        for t in catalog if t.name in TOOLS and not t.inputSchema.get("properties")]
    allowed = {t["function"]["name"] for t in tools}
    if not allowed:
        raise RuntimeError("Нет разрешённых инструментов MCP")
    used = set()

    def step(**kw):
        return send({"event": event_id, **kw})

    result = step(op="begin", question=question, tools=tools)
    for _ in range(MAX_CALLS + 1):
        if "text" in result:
            return result
        message = await asyncio.to_thread(complete, result["chat"])
        result = step(op="model", message=message)
        if "text" in result:
            return result
        names = result["calls"]
        if (not names or not set(names) <= allowed - used or len(names) != len(set(names))
                or len(used) + len(names) > MAX_CALLS):
            raise ValueError("Недопустимый набор вызовов MCP")
        observations = {}
        for name in names:
            used.add(name)
            response = await asyncio.wait_for(mcp.call_tool(name, {}), timeout=20)
            if response.isError:
                raise RuntimeError(f"Ошибка вызова {name}")
            observations[name] = (response.structuredContent
                                  if response.structuredContent is not None
                                  else json.loads(response.content[0].text))
            if os.getenv("SRE_TRACE") == "1":
                print(f"MCP → {name} {json.dumps(observations[name], ensure_ascii=False)}",
                      file=sys.stderr, flush=True)
        result = step(op="observe", observations=observations)
    raise RuntimeError("Превышено число шагов")


async def investigate(question, event_id, send):
    params = StdioServerParameters(
        command=sys.executable, args=[str(Path(__file__).with_name("tools_k8s.py"))],
        env={"KUBECONFIG": os.environ.get("KUBECONFIG", str(Path.home()/".kube/config"))})
    async with stdio_client(params) as streams, ClientSession(*streams) as mcp:
        await mcp.initialize()
        return await exchange(mcp, question, event_id, send)


def local(name, question, event_id):
    from agent import Incident
    with closing(sqlite3.connect("incidents.sqlite3")) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS investigations (id TEXT PRIMARY KEY, history TEXT)")
        row = db.execute("SELECT history FROM investigations WHERE id=?", (name,)).fetchone()
        incident = Incident(json.loads(row[0]) if row else None)
        answer = asyncio.run(investigate(question, event_id, incident.step))
        if incident.history:
            db.execute("INSERT OR REPLACE INTO investigations VALUES (?, ?)",
                       (name, json.dumps(incident.history)))
        return {"text": answer["text"], "trace": answer["trace"]}


def invoke(name, question, event_id):
    backend = os.getenv("SRE_BACKEND", "local")
    if backend == "local":
        return local(name, question, event_id)
    if backend != "substrate":
        raise ValueError("SRE_BACKEND должен быть local или substrate")
    actors = json.loads(run("get", "actors", "-o", "json"))
    if not any(a["metadata"]["name"] == name for a in actors.get("actors", [])):
        run("create", "actor", name, "--template", "sre")
    # Один локальный процесс AgentHub, один прокси на время запроса.
    url = f"http://127.0.0.1:{PORT}/step"
    with sp.Popen(ate("proxy", "actor", name, f"{PORT}:8080"),
                  stdout=sp.PIPE, stderr=sp.STDOUT, text=True) as proxy:
        timer = threading.Timer(680, proxy.terminate)
        timer.start()
        try:
            for line in proxy.stdout:
                if f"Proxying 127.0.0.1:{PORT} ->" in line:
                    break
            else:
                raise RuntimeError("Прокси не запустился")
            result = asyncio.run(investigate(question, event_id, lambda obj: post(url, obj)))
        finally:
            timer.cancel()
            if proxy.poll() is None:
                proxy.send_signal(signal.SIGINT)
                try:
                    proxy.wait(timeout=5)
                except sp.TimeoutExpired:
                    proxy.kill()
            run("suspend", "actor", name, "--mode=sync")
    return result


def handle(body, reply, *, raise_errors=False):
    event = body["event"]
    if event.get("bot_id") or event.get("subtype") or event["type"] != "app_mention":
        return
    if (body.get("team_id") != os.environ["SLACK_TEAM_ID"] or
            event["channel"] != os.environ["SLACK_CHANNEL_ID"] or
            event.get("user") not in os.environ["SLACK_USERS"].split(",")):
        return
    with LOCK:
        event_id = body["event_id"]
        if event_id in SEEN:
            return
        try:
            question = re.sub(r"<@[^>]+>", "", event["text"]).strip()
            if not question or len(question) > 1600:
                text = "Задайте вопрос о checkout длиной до 1600 символов."
            else:
                text = invoke(actor_name(body), question, event_id)["text"]
        except Exception as exc:
            if raise_errors:
                raise
            print("Ошибка проверки:", type(exc).__name__, file=sys.stderr)
            text = "Не удалось завершить проверку. Сверьте состояние кластера вручную."
        reply(channel=event["channel"], thread_ts=event.get("thread_ts") or event["ts"],
              text=escape(text, quote=False)[:3500], mrkdwn=False, unfurl_links=False, unfurl_media=False)
        SEEN.add(event_id)


def slack():
    from slack_bolt import App
    from slack_bolt.adapter.socket_mode import SocketModeHandler
    for key in ("SLACK_TEAM_ID", "SLACK_CHANNEL_ID", "SLACK_USERS",
                "SLACK_BOT_TOKEN", "SLACK_APP_TOKEN"):
        if not os.environ.get(key):
            raise SystemExit(f"Задайте {key}")
    app = App(token=os.environ["SLACK_BOT_TOKEN"])

    @app.event("app_mention")
    def mention(body, client):
        handle(body, client.chat_postMessage)

    SocketModeHandler(app, os.environ["SLACK_APP_TOKEN"]).start()


if __name__ == "__main__":
    if not (os.getenv("SRE_MODEL") or os.getenv("OLLAMA_MODEL")):
        sys.exit("Укажите SRE_MODEL с поддержкой tool calling")
    if sys.argv[1:] == ["slack"]:
        slack()
    else:
        if len(sys.argv) == 3 and sys.argv[1] == "ask" and 0 < len(sys.argv[2]) <= 1600:
            question = sys.argv[2]
        else:
            sys.exit("python hub.py ask 'вопрос' | slack")
        result = invoke("inc-42", question, uuid4().hex)
        print(result["text"])
        print("MCP:", " → ".join(result["trace"]) or "нет вызовов")
        if result.get("marker"):
            print("Метка сеанса:", result["marker"])
