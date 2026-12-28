# history：長期の日足（検証用）

作成：2026-12-28T07:23:53Z（UTC）。期間：1995-01-01 〜 2026-12-24。246 銘柄、1,238,583 行。
作り方と決まりは main ブランチの history/README.md。このブランチは GitHub Actions（fetch_history.yml）が毎回まるごと置き換える。

- prices_NN.csv.gz：日足。列は date, ticker, open, high, low, close, adj_close, volume
  （close＝株式分割は調整済み・配当は未調整、adj_close＝配当込み。Yahoo Finance 非公式）
- manifest.json：銘柄ごとのファイル・最初と最後の日付・行数、取れなかった銘柄、保存しなかった銘柄、検査の結果、かかった時間
- anomalies.csv：1日で60%を超えて動いた日（削除していない）
- universe.csv／universe_excluded.csv：取る対象にした銘柄／一覧から除いた銘柄と理由

注意：いま上場している銘柄だけが入る（上場廃止の銘柄は入らない）。adj_close は配当のたびに過去の値も変わるので、使うときは作成日を控える。
