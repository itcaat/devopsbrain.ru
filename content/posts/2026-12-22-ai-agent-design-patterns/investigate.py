"""Учебный пример ReAct. Нужны openai, OPENAI_API_KEY и OPENAI_MODEL.
В API отправляются только вопрос и данные учебного снимка.
"""
import json
import os

from openai import OpenAI

snapshot = {
    "pods": "payment-api-7d9: CrashLoopBackOff, restarts=6",
    "previous_logs": "startup failed: connect postgres:5432: connection refused",
    "service": "postgres: port=5432, selector app=postgres, ready endpoints=0",
    "db_pods": "postgres-0: Ready, labels: app=postgresql",
}


def inspect_cluster(check):
    return snapshot[check]


client = OpenAI(timeout=30, max_retries=1)
model = os.environ["OPENAI_MODEL"]

tool = {
    "type": "function",
    "name": "inspect_cluster",
    "description": "Проверить payment-api или его зависимость PostgreSQL",
    "strict": True,
    "parameters": {
        "type": "object",
        "properties": {"check": {"type": "string", "enum": list(snapshot)}},
        "required": ["check"],
        "additionalProperties": False,
    },
}


def investigate(question):
    history = [{"role": "user", "content": question}]
    for _ in range(6):
        reply = client.responses.create(
            model=model, input=history, tools=[tool],
            parallel_tool_calls=False,
            instructions=(
                "Проверь причину сбоя. Подкрепи вывод данными инструментов. "
                "Если данных мало, укажи, чего не хватает."
            ),
        )
        history.extend(reply.output)
        calls = [item for item in reply.output if item.type == "function_call"]
        if not calls:
            return reply.output_text or "Нужна проверка дежурного"

        call = calls[0]
        args = json.loads(call.arguments)
        if call.name != "inspect_cluster" or args.get("check") not in snapshot:
            raise ValueError("Недопустимая проверка")
        result = inspect_cluster(args["check"])
        print(args["check"], result)
        history.append({
            "type": "function_call_output",
            "call_id": call.call_id,
            "output": result,
        })
    return "Лимит шагов исчерпан. Передайте историю дежурному"


if __name__ == "__main__":
    print(investigate("Почему не работает payment-api?"))
