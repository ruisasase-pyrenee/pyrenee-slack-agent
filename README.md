# Pyrenee AI (pyrenee-slack-agent)

Claudeで動く、Slack上のビジネス壁打ち相手。米国市場開拓と投資家対応が得意分野です。

- DMで話しかけるか、チャンネルで `@Pyrenee AI (Rui)` とメンション
- チャンネルではスレッドで返答し、スレッドごとに文脈を保持
- 最新情報はWeb検索で確認し、出典を表示
- `リセット` と送ると、その会話の文脈を消去

会話の文脈はメモリ上にあり、再起動すると消えます。

## Web版

`web/index.html` はclaude.aiのアーティファクトとして動くチャット画面です。APIキーは不要で、見る人自身のClaudeアカウントで動きます。会社情報と性格はこのファイル内の `COMPANY` と `RULES` にあり、Slack版とは別に更新します。

- 社内資料: 見る人自身のコネクタの権限で、Google Drive、Notion、Slackの公開チャンネルを検索して答えます
- 会社メモ: 社員が書き足せる共有メモ。ページのデータベースに保存され、このリポジトリには入りません

**このリポジトリは公開設定です。** 未公開の社内情報は `web/index.html` や `knowledge/company.md` に書かず、会社メモに入れてください。

## Slack版のセットアップ

1. https://api.slack.com/apps で「Create New App」→「From a manifest」を選び、`slack-manifest.yaml` を貼り付ける
2. 「Install App」でワークスペースに追加し、Bot Token（`xoxb-`）を控える
3. 「Basic Information」→「App-Level Tokens」で `connections:write` 権限のトークン（`xapp-`）を作る
4. `.env.example` を `.env` にコピーし、2つのトークンとAnthropic APIキーを記入
5. 起動する

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

動かしている間だけ応答します。常時使うには、サーバーなどで起動し続けてください。

## カスタマイズ

- 会社情報: `knowledge/company.md`
- 性格と得意分野: `pyrenee_ai.py` の `PERSONA`

## テスト

```bash
pip install pytest
python -m pytest
```
