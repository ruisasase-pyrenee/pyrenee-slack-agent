import json
import sys
from pathlib import Path

import anthropic
import httpx2
import pytest
from slack_bolt import App
from slack_bolt.authorization import AuthorizeResult
from slack_bolt.request import BoltRequest
from slack_sdk import WebClient

sys.path.insert(0, str(Path(__file__).parent.parent))
import app as slack_app
from pyrenee_ai import MAX_HISTORY, PyreneeAI, Refused


def sse(content, stop_reason="end_turn", container=None):
    """実際のSDKに読ませる、APIのストリーミング応答を組み立てる。"""
    message = {"id": "msg_1", "type": "message", "role": "assistant", "model": "m", "content": [],
               "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}
    events = [{"type": "message_start", "message": message}]
    for i, block in enumerate(content):
        events += [{"type": "content_block_start", "index": i, "content_block": block},
                   {"type": "content_block_stop", "index": i}]
    events += [{"type": "message_delta", "usage": {"output_tokens": 1},
                "delta": {"stop_reason": stop_reason, "stop_sequence": None, "container": container}},
               {"type": "message_stop"}]
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)


def text(value, citations=None):
    return {"type": "text", "text": value, "citations": citations}


def make_ai(*replies):
    requests, queue = [], list(replies)

    def handler(request):
        requests.append(json.loads(request.content))
        reply = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(reply, int):
            return httpx2.Response(reply, json={"type": "error", "error": {"type": "x", "message": "x"}})
        return httpx2.Response(200, text=reply, headers={"content-type": "text/event-stream"})

    client = anthropic.Anthropic(
        api_key="test", base_url="http://test", max_retries=0,
        http_client=httpx2.Client(transport=httpx2.MockTransport(handler)))
    return PyreneeAI(client), requests


class FakeSlack:
    def __init__(self):
        self.posts, self.updates = [], []

    def chat_postMessage(self, **kw):
        self.posts.append(kw)
        return {"ts": "9.9"}

    def chat_update(self, **kw):
        self.updates.append(kw)


def test_history_is_kept_per_conversation():
    ai, requests = make_ai(sse([text("はい")]))
    ai.reply("a", "一")
    ai.reply("a", "二")
    ai.reply("b", "三")
    assert [m["content"] for m in requests[1]["messages"]] == ["一", "はい", "二"]
    assert len(requests[2]["messages"]) == 1
    assert "株式会社Pyrenee" in requests[0]["system"]


def test_history_is_trimmed_and_starts_with_user():
    ai, requests = make_ai(sse([text("x")]))
    for i in range(MAX_HISTORY):
        ai.reply("a", str(i))
    sent = requests[-1]["messages"]
    assert len(sent) == MAX_HISTORY + 1
    assert sent[0]["role"] == "user"


def test_paused_search_resumes_and_shows_sources():
    cite = {"type": "web_search_result_location", "url": "https://e.com", "title": "A|B",
            "cited_text": "c", "encrypted_index": "z"}
    ai, requests = make_ai(
        sse([text("前半")], "pause_turn", {"id": "ctr_1", "expires_at": "2027-01-01T00:00:00Z"}),
        sse([text("後半", [cite])]))
    answer = ai.reply("a", "調べて")
    assert answer.startswith("前半後半")
    assert "<https://e.com|A B>" in answer
    assert requests[1]["container"] == "ctr_1"
    assert requests[1]["messages"][-1]["role"] == "assistant"


def test_failed_turn_is_not_remembered():
    ai, requests = make_ai(sse([], "refusal"), 429, sse([text("ok")]))
    with pytest.raises(Refused):
        ai.reply("a", "1")
    with pytest.raises(anthropic.RateLimitError):
        ai.reply("a", "2")
    ai.reply("a", "3")
    assert [m["content"] for m in requests[-1]["messages"]] == ["3"]


def test_mention_reply_in_thread_without_mass_ping():
    ai, requests = make_ai(sse([text("<!channel> 結論")]))
    slack = FakeSlack()
    slack_app.respond(ai, slack, "C1", "C1:1.0", "<@U1> R&amp;D は？", "1.0")
    assert requests[0]["messages"][0]["content"] == "R&D は？"
    assert slack.posts[0]["thread_ts"] == "1.0"
    assert "<!channel>" not in slack.updates[0]["text"]


def test_api_error_is_shown_to_user():
    ai, _ = make_ai(401)
    slack = FakeSlack()
    slack_app.respond(ai, slack, "D1", "D1:dm", "hi")
    assert "ANTHROPIC_API_KEY" in slack.updates[0]["text"]


def test_long_message_is_split_without_loss():
    body = "\n".join("あ" * 99 for _ in range(100))
    chunks = slack_app.split_message(body)
    assert all(len(c) <= slack_app.CHUNK_SIZE for c in chunks)
    assert "\n".join(chunks) == body


def test_events_are_routed(monkeypatch):
    monkeypatch.setattr(WebClient, "api_call", lambda self, method, **kw: {"ok": True, "ts": "9.9"})
    seen = []

    class Ai:
        def reply(self, conversation_id, text):
            seen.append((conversation_id, text))
            return "ok"

    bolt = App(token="xoxb-t", signing_secret="s", token_verification_enabled=False,
               process_before_response=True,
               authorize=lambda: AuthorizeResult(enterprise_id=None, team_id="T", bot_user_id="UB",
                                                 bot_id="BB", bot_token="xoxb-t"))
    slack_app.register(bolt, Ai())

    def send(**event):
        body = {"type": "event_callback", "team_id": "T", "event": {"user": "U1", "ts": "1.0", **event}}
        assert bolt.dispatch(BoltRequest(body=body, mode="socket_mode")).status == 200

    send(type="app_mention", channel="C1", text="<@UB> 質問")
    send(type="message", channel="D1", channel_type="im", text="DM")
    send(type="message", channel="C1", channel_type="channel", text="無関係")
    send(type="message", channel="D1", channel_type="im", subtype="message_changed", text="編集")
    assert seen == [("C1:1.0", "質問"), ("D1:dm", "DM")]
