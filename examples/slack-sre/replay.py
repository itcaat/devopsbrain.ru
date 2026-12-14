"""Тестовые события Slack, настоящий AgentHub и kind. В Slack ничего не уходит."""
import os
import sys
from uuid import uuid4

import hub

EXAMPLES = {
    "check": "Клиент получает Connection refused от checkout. В чём причина?",
    "compare": "Сравни с первым замером. Что изменилось у checkout? Проверь свежие данные.",
}


os.environ.update(SLACK_TEAM_ID="T1", SLACK_CHANNEL_ID="C1", SLACK_USERS="U1,U2")
root = "1700000000.000001"
event = {"type": "app_mention", "channel": "C1", "user": "U1",
         "ts": root, "text": "<@UBOT> " + EXAMPLES["check"]}
if sys.argv[1:] == ["compare"]:
    event.update(user="U2", text="<@UBOT> " + EXAMPLES["compare"],
                 thread_ts=root, ts="1700000300.000002")
elif sys.argv[1:] != ["check"]:
    sys.exit("python replay.py check | compare")

body = {"type": "event_callback", "team_id": "T1", "event_id": uuid4().hex,
        "event": event}
outbox = []
hub.handle(body, lambda **message: outbox.append(message), raise_errors=True)
hub.handle(body, lambda **message: outbox.append(message), raise_errors=True)
assert len(outbox) == 1 and outbox[0]["thread_ts"] == root
print("Actor:" if os.getenv("SRE_BACKEND") == "substrate" else "Сессия:",
      hub.actor_name(body))
print("Один ответ в тред", outbox[0]["thread_ts"])
print(outbox[0]["text"])
