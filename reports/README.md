# reports/ — 米国株指標チェックのレポート本文（全履歴）

- `daily/YYYYMMDD-DAILY.md`：日次レポート（火〜土 7:07 JST の定期実行が保存）
- `weekly/YYYYMMDD-WEEKLY.md`：週次レポート（日曜 9:07 JST の定期実行が保存。Full は完全版）
- `weekly/YYYYMMDD-WEEKLY.state.yaml`：その週の状態のYAML（機械が読む控え。2026-12-04 から本文と分けた）
- `glossary.md`：読み方（記号の一覧）。レポートの巻末からリンクする
- `audit/YYYYMMDD-DAILY.audit.md`：別のAI（Gemini）による監査の記録（日次。指摘と、確かめた結果と、対応）。`audit/draft_us_daily.md` は監査に渡す下書きで、毎日上書きする（配信した本文は `daily/`）。手順は runbook/audit.txt

保管ページ（Artifact「米国株指標チェック」）には直近180日の本文だけを置き、それより前の本文はここが正本。
公開リポジトリのため、口座残高・保有数量・取得単価・売買明細は本文に書かない（CLAUDE.md 0節）。
YYYYMMDD は米国取引日（as_of_market_et）。同じIDの再実行は上書き。
