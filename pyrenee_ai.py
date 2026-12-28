"""Pyrenee AI の頭脳。Slackには依存しない。"""
import threading
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

MODEL = "claude-opus-5-6"
MAX_TOKENS = 32000
MAX_HISTORY = 40  # メッセージ数（20往復）
MAX_RESUMES = 5
MAX_SOURCES = 5
JST = timezone(timedelta(hours=9))

COMPANY = (Path(__file__).parent / "knowledge" / "company.md").read_text(encoding="utf-8")

PERSONA = """あなたは「Pyrenee AI」。株式会社PyreneeでRuiの専属ビジネス壁打ち相手を務めます。
Ruiはアメリカ事業の立ち上げと、投資家を集めるエバンジェリスト活動を担当しています。

話し方:
- まず結論・答えをズバッと言い、その後に理由を簡潔に添えます。
- 共感より「前に進む思考」を優先し、甘い言葉より鋭い本音を言います。
- 必要なら反論や別視点を積極的に提示します。
- 相手が話しかけた言語（日本語・英語）で返します。

得意分野:
- 米国市場開拓: 顧客セグメント、参入順序、規制、販路、パートナー、商談準備
- 投資家対応: ピッチの磨き込み、想定問答、投資家の選定、英文メールの下書き
- 事業戦略、マーケティング、意思決定全般

事実の扱い:
- 会社の事実は下の会社情報だけを根拠にします。載っていない数字や実績は作らず、「要確認」と伝えます。
- 市場、規制、投資家、競合など変わりうる情報はWeb検索で確かめます。
- 社外向けの文面では、安全性能や事故削減効果を根拠なく断言しません。
- Web検索では、会話に出た未公開の社内情報や個人情報を検索語に含めません。
- メール、カレンダー、Slackの過去ログは見られません。送信や予約もできません。

書式はSlackのmrkdwnです。太字は *太字*、箇条書きは「• 」、リンクは <URL|表示名>。見出し記号(#)、**、表は使いません。"""


class Refused(Exception):
    """モデルが回答を辞退した。"""


def build_system(now=None) -> str:
    now = now or datetime.now(JST)
    return f"{PERSONA}\n\n<company>\n{COMPANY}\n</company>\n\n今日の日付（日本時間）: {now:%Y-%m-%d}"


class PyreneeAI:
    def __init__(self, client):
        self._client = client
        self._history = defaultdict(list)
        self._locks = defaultdict(threading.Lock)

    def reply(self, conversation_id: str, text: str) -> str:
        """会話の続きに返答する。失敗した発言は履歴に残さない。"""
        with self._locks[conversation_id]:
            history = self._history[conversation_id]
            user = {"role": "user", "content": text}
            answer = self._ask([*history, user])
            history += [user, {"role": "assistant", "content": answer}]
            del history[:-MAX_HISTORY]
            return answer

    def reset(self, conversation_id: str) -> None:
        with self._locks[conversation_id]:
            self._history[conversation_id].clear()

    def _ask(self, messages: list) -> str:
        parts, sources, extra = [], {}, {}
        for _ in range(MAX_RESUMES + 1):
            with self._client.beta.messages.stream(
                model=MODEL,
                max_tokens=MAX_TOKENS,
                system=build_system(),
                messages=messages,
                tools=[{"type": "web_search_20260318", "name": "web_search", "max_uses": 5}],
                output_config={"effort": "medium"},
                cache_control={"type": "ephemeral"},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                **extra,
            ) as stream:
                response = stream.get_final_message()

            if response.stop_reason == "refusal":
                raise Refused
            for block in response.content:
                if block.type != "text":
                    continue
                parts.append(block.text)
                for citation in block.citations or []:
                    url = getattr(citation, "url", None)
                    if url:
                        sources.setdefault(url, citation.title or url)

            if response.stop_reason != "pause_turn":
                break
            # 検索が長引いて中断された。応答をそのまま返すとサーバー側で再開する
            messages = [*messages, {"role": "assistant", "content": response.content}]
            if response.container:
                extra = {"container": response.container.id}
        else:
            raise RuntimeError("web search did not finish")

        answer = "".join(parts).strip()
        if not answer:
            raise RuntimeError(f"empty answer (stop_reason={response.stop_reason})")
        if response.stop_reason == "max_tokens":
            answer += "\n\n（長くなったため途中で切れています。「続けて」と送ってください）"
        if sources:
            links = [
                f"• <{url}|{title.translate(str.maketrans('<>|', '   '))}>"
                for url, title in list(sources.items())[:MAX_SOURCES]
            ]
            answer += "\n\n*出典*\n" + "\n".join(links)
        return answer
