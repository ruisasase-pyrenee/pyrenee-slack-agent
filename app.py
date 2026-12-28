"""Pyrenee AI のSlack接続（Socket Mode）。"""
import html
import logging
import os
import re

import anthropic
from dotenv import load_dotenv
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

from pyrenee_ai import PyreneeAI, Refused

log = logging.getLogger("pyrenee_ai")

CHUNK_SIZE = 3500  # Slackが推奨する1メッセージ4,000字に収める
RESET_WORDS = {"リセット", "reset"}
GREETING = "Pyrenee AIです。米国展開、投資家対応、事業の壁打ち、何から始めますか？"


def split_message(text: str, size: int = CHUNK_SIZE) -> list[str]:
    chunks = []
    while len(text) > size:
        cut = text.rfind("\n", 1, size)
        if cut == -1:
            cut = size
        chunks.append(text[:cut])
        text = text[cut:].lstrip("\n")
    return [*chunks, text]


def clean_input(text: str) -> str:
    return html.unescape(re.sub(r"<@[A-Z0-9]+(\|[^>]*)?>", "", text)).strip()


def error_message(error: Exception) -> str:
    if isinstance(error, Refused):
        return "この内容には回答できませんでした。聞き方を変えてもらえますか？"
    if isinstance(error, (anthropic.AuthenticationError, anthropic.PermissionDeniedError)):
        return "Claude APIの認証に失敗しました。ANTHROPIC_API_KEYを確認してください。"
    if isinstance(error, anthropic.RateLimitError):
        return "混み合っています。少し待ってからもう一度送ってください。"
    return "エラーで回答できませんでした。もう一度送ってください。"


def respond(ai, client, channel: str, conversation_id: str, raw_text: str, thread_ts=None) -> None:
    def post(text):
        return client.chat_postMessage(channel=channel, thread_ts=thread_ts, text=text)

    text = clean_input(raw_text)
    if not text:
        post(GREETING)
        return
    if text.lower() in RESET_WORDS:
        ai.reset(conversation_id)
        post("会話をリセットしました。")
        return

    placeholder = post("考え中…")
    try:
        answer = ai.reply(conversation_id, text)
    except Exception as error:
        log.exception("reply failed")
        answer = error_message(error)

    # <!channel> などの一斉通知を無効にする
    first, *rest = split_message(answer.replace("<!", "<\u200b!"))
    client.chat_update(channel=channel, ts=placeholder["ts"], text=first)
    for chunk in rest:
        post(chunk)


def register(app: App, ai) -> None:
    @app.event("app_mention")
    def handle_mention(event, client):
        """チャンネルではスレッドで返し、スレッドごとに会話を分ける。"""
        if event.get("bot_id"):
            return
        thread = event.get("thread_ts") or event["ts"]
        channel = event["channel"]
        respond(ai, client, channel, f"{channel}:{thread}", event.get("text", ""), thread)

    @app.event("message")
    def handle_dm(event, client):
        if event.get("channel_type") != "im" or event.get("subtype") or event.get("bot_id"):
            return
        thread = event.get("thread_ts")
        channel = event["channel"]
        respond(ai, client, channel, f"{channel}:{thread or 'dm'}", event.get("text", ""), thread)


def main() -> None:
    load_dotenv()
    logging.basicConfig(level=logging.INFO)
    app = App(token=os.environ["SLACK_BOT_TOKEN"])
    register(app, PyreneeAI(anthropic.Anthropic()))
    SocketModeHandler(app, os.environ["SLACK_APP_TOKEN"]).start()


if __name__ == "__main__":
    main()
