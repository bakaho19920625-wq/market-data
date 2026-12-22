# market-data

米国株データの自動取得・解析（GitHub Actions）と、Claudeプロジェクト「米国株指標チェック」の仕様ファイル。

- main：プログラム（fetch_data.py、fetch_macro.py（金利・信用）、nyse_calendar.py（休場日と配当落ち日の規則。この2つは semis-data と同じファイル）、analyze.py、tools/archive_doc.py＝読む用の保管ページに入れる文書づくり、tools/check_report.py＝書き上がったレポートの点検、tools/state_docs.py＝保管ページ「米国株指標チェック」に入れる文書づくり、tools/pullback_backtest.py＝押し目待ちの検証の数え直し、tools/stage_breakout_backtest.py＝底固めからの上抜けの検証の数え直し）、監視銘柄（tickers.txt）、ナスダック100の一覧（ndx100_constituents.csv。追補09）、仕様（CLAUDE.md、00〜12、daily_runbook.txt、weekly_runbook.txt、runbook/）、レポート本文の全履歴と定期実行が更新する控え（reports/。控えは flows/fuel_latest.yaml＝買い戻しの燃料計、events/corporate_actions.yaml＝監視銘柄の買収・合併）、データ更新の起動用（refresh/）
  - 00 本文、01 原典メモ、02 ユーザー設定、03・04・06・07・08・09・10・11 追補（定義）、05 やさしい表記の対応表、手順書2本（日次・週次の段取り＝流れ）と runbook/（書き方の共通部分とひな形 daily_write.txt・weekly_write.txt、節ごとの書き方 daily/・weekly/、補完、読む用の保管ページへの保存、変更の履歴 CHANGELOG.txt）
- data：毎朝自動更新される最新データ（signals.json など）と、判定結果の日次履歴 history_signals.csv（1日1行で追記。初回は main の history_seed.csv から）
