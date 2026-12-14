"""Локальные проверки без Slack, модели и кластера."""
import asyncio
from copy import deepcopy
import os
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

import agent
import hub


def event(user="U1", root="1"):
    return {"team_id": "T", "event_id": "E",
            "event": {"type": "app_mention", "text": "<@UBOT> проверь checkout",
                      "channel": "C", "user": user, "ts": "2", "thread_ts": root}}


class FakeMCP:
    def __init__(self):
        self.calls = []
        self.error = False

    async def list_tools(self):
        return SimpleNamespace(tools=[
            SimpleNamespace(name=name, description="данные " + name,
                            inputSchema={"type": "object", "properties": {}})
            for name in sorted(hub.TOOLS | {"delete_pod"})])

    async def call_tool(self, name, args):
        self.calls.append((name, args))
        return SimpleNamespace(isError=self.error, structuredContent={"value": 7})


def call(name, args="{}"):
    return {"tool_calls": [{"type": "function", "id": "id_" + name,
                            "function": {"name": name, "arguments": args}}]}


class LabTest(unittest.TestCase):
    def setUp(self):
        self.mcp = FakeMCP()
        self.incident = agent.Incident()
        self.chats = []
        hub.SEEN.clear()

    def ask(self, *answers, event_id="e"):
        pending = iter(answers)

        def model(chat):
            self.chats.append(deepcopy(chat))
            return next(pending)

        with patch("hub.complete", model):
            return asyncio.run(hub.exchange(self.mcp, "почему?", event_id, self.incident.step))

    def test_follow_up_depends_on_observation(self):
        def choose(chat):
            last = chat["messages"][-1]
            available = {t["function"]["name"] for t in chat["tools"]}
            self.assertNotIn("delete_pod", available)
            if last["role"] == "user":
                self.assertIn("почему?", last["content"])
                return call("pod_health")
            self.assertEqual(last["role"], "tool")
            self.assertEqual(last["content"], '{"value": 7}')
            self.assertEqual(chat["messages"][-2]["tool_calls"][0]["id"], last["tool_call_id"])
            self.assertNotIn("pod_health", available)
            if last["tool_call_id"] == "id_pod_health":
                return call("deployment_status")
            return {"content": "Вывод модели"}

        with patch("hub.complete", choose):
            result = asyncio.run(hub.exchange(self.mcp, "почему?", "e", self.incident.step))
        self.assertEqual(result["text"], "Вывод модели")
        self.assertEqual(self.mcp.calls, [("pod_health", {}), ("deployment_status", {})])
        self.assertEqual(self.ask(), result)

    def test_single_call(self):
        result = self.ask(call("service_ports"), {"content": "80"})
        self.assertEqual(result["trace"], ["service_ports"])

    def test_no_calls(self):
        result = self.ask({"content": "Уточните вопрос"})
        self.assertIn("нет", result["text"])
        self.assertFalse(self.incident.history)
        self.assertEqual(self.mcp.calls, [])

    def test_reject_unsafe(self):
        for msg in (call("service_ports", '{"cmd":"x"}'), call("delete_pod"),
                    call("missing"), call("service_ports", "{"), {"content": ""}):
            with self.assertRaises(ValueError):
                self.ask(msg)
        self.assertFalse(self.mcp.calls)

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            self.ask(call("ready_endpoints"), call("ready_endpoints"))
        self.assertEqual(len(self.mcp.calls), 1)
        self.assertFalse(self.incident.history)

    @patch("hub.MAX_CALLS", 1)
    def test_limit(self):
        with self.assertRaises(ValueError):
            self.ask(call("ready_endpoints"), call("service_ports"))
        self.assertEqual(len(self.mcp.calls), 1)

    def test_failure_does_not_replace_baseline(self):
        answer = self.ask(call("pod_health"), {"content": "1"})
        initial = deepcopy(self.incident.history)
        self.mcp.error = True
        with self.assertRaises(RuntimeError):
            self.ask(call("service_selector"), event_id="b")
        self.assertEqual(initial, self.incident.history)
        self.mcp.error = False
        new = self.ask(call("service_ports"), {"content": "2"}, event_id="c")
        self.assertEqual(answer["marker"], new["marker"])
        self.assertIn('"first"', self.chats[-1]["messages"][1]["content"])

    @patch.dict(os.environ, SRE_MODEL="local")
    @patch("hub.post")
    def test_api(self, post):
        post.return_value = {"choices": [{"finish_reason": "tool_calls",
                                         "message": call("pod_health")}]}
        chat = {"messages": [], "tools": [{"type": "function"}]}
        self.assertEqual(hub.complete(chat), call("pod_health"))
        self.assertEqual(post.call_args.args[1]["tools"], chat["tools"])
        post.return_value["choices"][0]["finish_reason"] = "length"
        with self.assertRaises(ValueError):
            hub.complete(chat)

    def test_sqlite_separation(self):
        async def fake(question, event_id, send):
            return await hub.exchange(self.mcp, question, event_id, send)

        with tempfile.TemporaryDirectory() as d, patch("hub.investigate", fake), \
                patch("hub.complete", side_effect=[call("pod_health"), {"content": "1"},
                                                    {"content": "2"}, {"content": "3"}]) as llm:
            prev = os.getcwd()
            try:
                os.chdir(d)
                hub.local("a", "initial", "1")
                hub.local("b", "next", "2")
                hub.local("a", "next", "3")
            finally:
                os.chdir(prev)
            prompts = [args.args[0]["messages"][1]["content"] for args in llm.call_args_list]
            self.assertNotIn("initial", prompts[2])
            self.assertIn("initial", prompts[3])

    def test_identity(self):
        parent = event()
        parent["event"].pop("thread_ts")
        parent["event"]["ts"] = "1"
        self.assertEqual(hub.actor_name(parent), hub.actor_name(event("U2")))
        self.assertNotEqual(hub.actor_name(parent), hub.actor_name(event(root="3")))

    @patch.dict(os.environ, SLACK_TEAM_ID="T", SLACK_CHANNEL_ID="C", SLACK_USERS="U1")
    @patch("hub.invoke", return_value={"text": "OK"})
    def test_delivery(self, call):
        replies = []
        denied = event("U2")
        wrong_channel = event()
        wrong_channel["event"]["channel"] = "elsewhere"
        for msg in (denied, wrong_channel, event(), event()):
            hub.handle(msg, lambda **r: replies.append(r))
        self.assertEqual(len(replies), 1)
        self.assertEqual(replies[0]["thread_ts"], "1")
        self.assertEqual(replies[0]["text"], "OK")
        call.assert_called_once_with(hub.actor_name(event()), "проверь checkout", "E")

    @patch.dict(os.environ, SLACK_TEAM_ID="T", SLACK_CHANNEL_ID="C", SLACK_USERS="U1",
                SLACK_BOT_TOKEN="xoxb-offline", SLACK_APP_TOKEN="xapp-offline")
    def test_bolt_socket_event(self):
        from slack_bolt.request import BoltRequest
        from slack_sdk import WebClient
        class Auth(dict):
            headers = {}

        auth = Auth(ok=True, team_id="T", user_id="UBOT", bot_id="B1")
        with patch.object(WebClient, "auth_test", return_value=auth), \
                patch.object(WebClient, "chat_postMessage") as post, \
                patch("slack_bolt.adapter.socket_mode.SocketModeHandler") as sock, \
                patch("hub.invoke", return_value={"text": "OK"}):
            hub.slack()
            app = sock.call_args.args[0]
            body = {**event(), "type": "event_callback", "api_app_id": "A1"}
            response = app.dispatch(BoltRequest(body=body, mode="socket_mode"))
            self.assertEqual(response.status, 200)
            app._listener_runner.listener_executor.shutdown(wait=True)
            post.assert_called_once_with(channel="C", thread_ts="1", text="OK", mrkdwn=False,
                                         unfurl_links=False, unfurl_media=False)


if __name__ == "__main__":
    unittest.main()
