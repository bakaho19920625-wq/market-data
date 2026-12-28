"""長期データのまとめと検査。組ごとに取った日足を、公開する形（prices_00.csv.gz …）にまとめ、公開の前に検査する。

検査（1つでも外れたら公開しない。--trial のときは結果を記録するだけで止めない）：
  1. 取得できた銘柄の割合が 97% 以上
  2. 同じ銘柄・同じ日の重複が 0 件
  3. ありえない値（価格が 0 以下、高値が安値より低い、出来高がマイナス）が 0 件
  4. 最後の日付が、直近の営業日（nyse_calendar.expected_session）以降
  5. SPY の日付に、暦で 7 日を超える空白がない
  6. いまの data ブランチ（prices_sp500.csv.gz）と終値を突き合わせ、99% 以上の銘柄で一致（差 0.01 ドル以内）
  7. 1ファイル 45MB 以下、全体 600MB 以下
1日で 60% を超えて動いた日は、止めずに anomalies.csv に書き出す（株式分割の調整もれの疑い。本物の急騰・急落もあるので削除しない）。

使い方：
  python history/merge_check.py --shards-dir shards --universe-dir uni --out hist_out --data-dir databranch
"""
import argparse
import glob
import json
import os
import shutil
import sys
from datetime import datetime, timezone

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))          # nyse_calendar.py はリポジトリの直下
from hist_common import COLUMNS, JUMP_PCT, LIQ_MIN_USD, LIQ_WINDOW, START  # noqa: E402

MAX_ROWS_PER_FILE = 1_800_000      # 1行 17〜22 バイトなので、1ファイル 31〜40MB になる
DTYPES = {"ticker": str, "date": str}


def read_prices(path):
    return pd.read_csv(path, dtype=DTYPES, keep_default_na=False, na_values=[""])


class Writer:
    """銘柄の途中で切らずに、MAX_ROWS_PER_FILE 行ごとにファイルを分けて書く。"""

    def __init__(self, out, max_rows=MAX_ROWS_PER_FILE):
        self.out, self.max_rows = out, max_rows
        self.buf, self.rows, self.files, self.where = [], 0, [], {}

    def add(self, ticker, frame):
        if self.buf and self.rows + len(frame) > self.max_rows:
            self.flush()
        self.buf.append(frame)
        self.rows += len(frame)
        self.where[ticker] = f"prices_{len(self.files):02d}.csv.gz"

    def flush(self):
        if not self.buf:
            return
        name = f"prices_{len(self.files):02d}.csv.gz"
        df = pd.concat(self.buf, ignore_index=True)[COLUMNS]
        path = os.path.join(self.out, name)
        df.to_csv(path, index=False, compression="gzip")
        self.files.append({"name": name, "rows": int(len(df)), "tickers": int(df["ticker"].nunique()), "bytes": os.path.getsize(path)})
        self.buf, self.rows = [], 0


def inspect(df, state):
    """1つの表を検査して、state（件数や控え）に足す。"""
    state["duplicates"] += int(df.duplicated(["ticker", "date"]).sum())
    px = df[["open", "high", "low", "close"]]
    is_price = ~df["ticker"].str.contains(r"[\^=]")      # 指数（^）や先物（=F）は 0 以下になりうるので、価格の検査から外す
    bad = ((px <= 0).any(axis=1) & is_price) | (df["high"] < df["low"]) | (df["volume"] < 0)
    state["impossible"] += int(bad.sum())
    state["missing_ohl"] += int(px[["open", "high", "low"]].isna().any(axis=1).sum())
    prev = df.groupby("ticker", sort=False)["close"].shift(1)
    chg = df["close"] / prev - 1
    jump = (chg.abs() > JUMP_PCT) & is_price          # 指数（VIX など）の急な動きは本物なので書き出さない
    if jump.any():
        j = df.loc[jump, ["date", "ticker", "close"]].copy()
        j.insert(2, "prev_close", prev[jump])
        j["change_pct"] = (chg[jump] * 100).round(1)
        state["anomalies"].append(j)
    if state["sp_closes"] is not None:
        m = df["ticker"].isin(state["sp_set"]) & (df["date"] >= state["sp_from"])
        if m.any():
            state["sp_closes"].append(df.loc[m, ["ticker", "date", "close"]])
    spy = df[df["ticker"] == "SPY"]
    if len(spy):
        d = pd.to_datetime(spy["date"])
        state["spy_max_gap_days"] = int(d.diff().dt.days.max()) if len(d) > 1 else 0


def crosscheck(history_closes, data_closes):
    """data ブランチの終値と突き合わせる。戻り値：(比べた銘柄数, 一致した銘柄の割合％, 一致しなかった銘柄)。"""
    if not history_closes:
        return 0, None, []
    h = pd.concat(history_closes, ignore_index=True)
    m = h.merge(data_closes, on=["ticker", "date"], suffixes=("", "_data"))
    if m.empty:
        return 0, None, []
    m["same"] = (m["close"] - m["close_data"]).abs() <= 0.01
    rate = m.groupby("ticker")["same"].mean()
    bad = sorted(rate[rate < 0.99].index)
    return int(len(rate)), round(100 * float((rate >= 0.99).mean()), 2), bad


def write_readme(out, man):
    c = man["counts"]
    lines = [
        "# history：長期の日足（検証用）",
        "",
        f"作成：{man['generated_utc']}（UTC）。期間：{man['start']} 〜 {man['last_date']}。{c['kept']} 銘柄、{man['rows']:,} 行。",
        "作り方と決まりは main ブランチの history/README.md。このブランチは GitHub Actions（fetch_history.yml）が毎回まるごと置き換える。",
        "",
        "- prices_NN.csv.gz：日足。列は date, ticker, open, high, low, close, adj_close, volume",
        "  （close＝株式分割は調整済み・配当は未調整、adj_close＝配当込み。Yahoo Finance 非公式）",
        "- manifest.json：銘柄ごとのファイル・最初と最後の日付・行数、取れなかった銘柄、保存しなかった銘柄、検査の結果、かかった時間",
        "- anomalies.csv：1日で60%を超えて動いた日（削除していない）",
        "- universe.csv／universe_excluded.csv：取る対象にした銘柄／一覧から除いた銘柄と理由",
        "",
        "注意：いま上場している銘柄だけが入る（上場廃止の銘柄は入らない）。adj_close は配当のたびに過去の値も変わるので、使うときは作成日を控える。",
    ]
    open(os.path.join(out, "README.md"), "w", encoding="utf-8").write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shards-dir", required=True)
    ap.add_argument("--universe-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--data-dir", default="", help="data ブランチを置いた場所（prices_sp500.csv.gz がある）")
    ap.add_argument("--prev-dir", default="", help="前回の history ブランチ（失敗分だけ取り直したとき）")
    ap.add_argument("--trial", action="store_true", help="お試し：検査の結果を記録するだけで、外れても止めない")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--expected-session", default="", help="直近の営業日（YYYY-MM-DD）。省くと nyse_calendar で決める")
    ap.add_argument("--min-ok-pct", type=float, default=97.0)
    ap.add_argument("--max-file-mb", type=float, default=45.0)
    ap.add_argument("--max-total-mb", type=float, default=600.0)
    ap.add_argument("--max-rows-per-file", type=int, default=MAX_ROWS_PER_FILE)
    a = ap.parse_args()

    os.makedirs(a.out, exist_ok=True)
    if a.expected_session:
        expected = a.expected_session
    else:
        from nyse_calendar import expected_session
        expected = expected_session().isoformat()

    recs = sorted((json.load(open(p, encoding="utf-8")) for p in glob.glob(os.path.join(a.shards_dir, "shard_*.json"))), key=lambda r: r["shard"])
    if not recs:
        sys.exit("組ごとの記録（shard_*.json）が1つも無い")
    uni = pd.read_csv(os.path.join(a.universe_dir, "universe.csv"), dtype={"ticker": str}, keep_default_na=False)
    requested = int(len(uni))
    got_shards = {r["shard"] for r in recs}
    lost = uni[~uni["shard"].astype(int).isin(got_shards)]["ticker"].tolist()      # 組ごと落ちた分
    failed = sorted(set(t for r in recs for t in r["failed"] + r["not_attempted"]) | set(lost))
    dropped = {t: v for r in recs for t, v in r["dropped"].items()}
    new_ok = set(uni["ticker"]) - set(failed)

    prev = None
    if a.prev_dir:
        prev = json.load(open(os.path.join(a.prev_dir, "manifest.json"), encoding="utf-8"))
        requested = int(prev["counts"]["requested"])
        dropped = {**prev.get("tickers_dropped", {}), **dropped}

    data_closes = None
    sp_path = os.path.join(a.data_dir, "prices_sp500.csv.gz") if a.data_dir else ""
    if sp_path and os.path.exists(sp_path):
        data_closes = pd.read_csv(sp_path, usecols=["date", "ticker", "close"], dtype=DTYPES, keep_default_na=False, na_values=[""]).rename(columns={"close": "close_data"}).dropna()

    state = {"duplicates": 0, "impossible": 0, "missing_ohl": 0, "anomalies": [], "spy_max_gap_days": None, "trimmed": 0,
             "sp_closes": [] if data_closes is not None else None,
             "sp_set": set(data_closes["ticker"]) if data_closes is not None else set(),
             "sp_from": data_closes["date"].min() if data_closes is not None else ""}
    writer = Writer(a.out, a.max_rows_per_file)
    info, seen_twice = {}, []

    sources = [(os.path.join(a.shards_dir, f"prices_shard_{r['shard']}.csv.gz"), None) for r in recs]
    if prev:
        sources += [(os.path.join(a.prev_dir, f["name"]), new_ok) for f in prev["files"]]      # 取り直した銘柄は新しい方を使う
    for path, skip in sources:
        df = read_prices(path)
        if skip:
            df = df[~df["ticker"].isin(skip)]
        n = len(df)
        df = df[df["date"] <= expected]             # 取引時間中に取った当日の足（未確定）は入れない
        state["trimmed"] += n - len(df)
        if df.empty:
            continue
        df = df.sort_values(["ticker", "date"], kind="stable").reset_index(drop=True)
        inspect(df, state)
        for t, one in df.groupby("ticker", sort=False):
            if t in info:
                seen_twice.append(t)
                continue
            info[t] = {"first": one["date"].iloc[0], "last": one["date"].iloc[-1], "rows": int(len(one))}
            writer.add(t, one)
    writer.flush()
    for t, f in writer.where.items():
        info[t]["file"] = f

    anomalies = pd.concat(state["anomalies"], ignore_index=True) if state["anomalies"] else pd.DataFrame(columns=["date", "ticker", "prev_close", "close", "change_pct"])
    anomalies.to_csv(os.path.join(a.out, "anomalies.csv"), index=False)
    for name in ("universe.csv", "universe_excluded.csv", "universe_meta.json"):
        src = os.path.join(a.universe_dir, name)
        if os.path.exists(src) and not prev:
            shutil.copy(src, os.path.join(a.out, name))
        elif prev and os.path.exists(os.path.join(a.prev_dir, name)):
            shutil.copy(os.path.join(a.prev_dir, name), os.path.join(a.out, name))

    rows = sum(f["rows"] for f in writer.files)
    total_bytes = sum(f["bytes"] for f in writer.files)
    last_date = max((v["last"] for v in info.values()), default="")
    ok_pct = round(100 * (requested - len(failed)) / requested, 2) if requested else 0.0
    n_cmp, match_pct, mismatched = crosscheck(state["sp_closes"], data_closes) if data_closes is not None else (0, None, [])
    max_file_mb = max((f["bytes"] for f in writer.files), default=0) / 1e6       # 比べるのは丸める前の値
    total_mb = total_bytes / 1e6
    dup = state["duplicates"] + len(seen_twice)
    checks = {
        "ok_pct": {"value": ok_pct, "need": f">= {a.min_ok_pct}", "pass": ok_pct >= a.min_ok_pct},
        "duplicates": {"value": dup, "need": "== 0", "pass": dup == 0},
        "impossible_values": {"value": state["impossible"], "need": "== 0", "pass": state["impossible"] == 0},
        "last_date": {"value": last_date, "need": f">= {expected}", "pass": bool(last_date) and last_date >= expected},
        "spy_max_gap_days": {"value": state["spy_max_gap_days"], "need": "<= 7", "pass": state["spy_max_gap_days"] is not None and state["spy_max_gap_days"] <= 7},
        "crosscheck_match_pct": {"value": match_pct, "need": ">= 99", "compared_tickers": n_cmp, "mismatched": mismatched[:50],
                                 "pass": match_pct is not None and match_pct >= 99},
        "max_file_mb": {"value": round(max_file_mb, 3), "need": f"<= {a.max_file_mb}", "pass": max_file_mb <= a.max_file_mb},
        "total_mb": {"value": round(total_mb, 3), "need": f"<= {a.max_total_mb}", "pass": total_mb <= a.max_total_mb},
    }
    passed = all(c["pass"] for c in checks.values())
    man = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "mode": "only_failed" if prev else ("trial" if a.trial else "full"), "limit": a.limit,
        "source": "Yahoo Finance via yfinance (unofficial)", "yfinance_version": next((r.get("yfinance_version") for r in recs if r.get("yfinance_version")), None),
        "start": START, "expected_session": expected, "last_date": last_date,
        "stage2": {"window_days": LIQ_WINDOW, "min_median_dollar_volume": LIQ_MIN_USD},
        "rows": int(rows), "bytes": int(total_bytes), "bytes_per_row": round(total_bytes / rows, 2) if rows else None,
        "rows_trimmed_after_expected_session": int(state["trimmed"]), "rows_missing_open_high_low": int(state["missing_ohl"]),
        "counts": {"requested": requested, "ok": requested - len(failed), "kept": len(info), "dropped": len(dropped),
                   "dropped_short": sum(1 for v in dropped.values() if v.get("reason") == "short"),
                   "dropped_illiquid": sum(1 for v in dropped.values() if v.get("reason") == "illiquid"),
                   "failed": len(failed), "anomalies": int(len(anomalies))},
        "timing": {"fetch_seconds_total": round(sum(r["seconds"] for r in recs), 1),
                   "shards": [{k: r.get(k) for k in ("shard", "requested", "ok", "seconds", "batches", "retries", "recovered_on_second_try", "batch_seconds_median", "batch_seconds_max")} for r in recs]},
        "checks": checks, "passed": passed,
        "files": writer.files, "tickers": info, "tickers_failed": failed, "tickers_dropped": dropped,
    }
    json.dump(man, open(os.path.join(a.out, "manifest.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    write_readme(a.out, man)

    print(json.dumps({"mode": man["mode"], "counts": man["counts"], "rows": rows, "total_mb": round(total_mb, 1), "bytes_per_row": man["bytes_per_row"],
                      "fetch_seconds_total": man["timing"]["fetch_seconds_total"]}, ensure_ascii=False))
    for k, c in checks.items():
        print(f"{'OK ' if c['pass'] else 'NG '} {k}: {c['value']}（基準 {c['need']}）")
    if not passed and not a.trial:
        sys.exit("検査に外れた項目があるので公開しない（結果は manifest.json の checks）")


if __name__ == "__main__":
    main()
