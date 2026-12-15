"""Trusted local client for the lab. Each invocation starts with an empty client."""
import argparse
import json
import os
from urllib.request import build_opener, ProxyHandler, Request

parser = argparse.ArgumentParser()
parser.add_argument("port", type=int)
parser.add_argument("question")
args = parser.parse_args()
actor = f"http://127.0.0.1:{args.port}"
model_port = int(os.environ.get("MODEL_PORT", "11434"))
model = os.environ["MODEL"]
http = build_opener(ProxyHandler({}))


def request(url, payload=None):
    data = None if payload is None else json.dumps(payload).encode()
    req = Request(url, data, {"Content-Type": "application/json"})
    with http.open(req, timeout=180) as response:
        return json.load(response)


session = request(actor + "/session")
tool = session["tool"]
turn = [{"role": "user", "content": args.question}]
print("Инструмент сеанса:", tool["function"]["name"])
for step in range(4):
    payload = {"model": model, "messages": session["messages"] + turn,
               "temperature": 0, "max_tokens": 768, "tools": [tool]}
    result = request(f"http://127.0.0.1:{model_port}/v1/chat/completions", payload)
    choice = result["choices"][0]
    message = choice["message"]
    calls = message.get("tool_calls")
    if calls:
        turn.append({"role": "assistant", "content": "", "tool_calls": calls})
        for call in calls:
            fn = call["function"]
            params = json.loads(fn["arguments"])
            if fn["name"] != tool["function"]["name"] or set(params) != {"id"}:
                raise ValueError("Модель запросила недоступную операцию")
            print(f'Вызов: {fn["name"]}({params["id"]})')
            value = request(actor + "/tool", {"name": fn["name"], "id": params["id"]})
            turn.append({"role": "tool", "tool_call_id": call["id"],
                         "content": json.dumps(value, ensure_ascii=False)})
        continue
    answer = (message.get("content") or "").strip()
    if not answer or choice["finish_reason"] != "stop":
        raise RuntimeError("Неполный ответ модели")
    turn.append({"role": "assistant", "content": answer})
    saved = request(actor + "/commit", {"turn": session["turn"], "messages": turn})
    print(answer)
    print(f'Сеанс: {saved["session"]}   Ход: {saved["turn"]}')
    break
else:
    raise RuntimeError("Модель не завершила ответ за четыре шага")
