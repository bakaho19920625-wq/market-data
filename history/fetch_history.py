"""長期データの取得（1組分）。universe.csv のうち指定した組（shard）の銘柄を Yahoo から取る。

・20銘柄ずつ問い合わせる。例外が出たか、全銘柄が空で返ったら、30秒・60秒・120秒と間をあけて3回まで取り直す
・最後に、取れなかった銘柄だけをもう一度まとめて試す
・制限時間（既定95分）を過ぎたら、そこまでの分を保存して止まる（残りは「未着手」として記録し、失敗に数える）
・2段目の決まり（hist_common.stage2）に届かない銘柄は保存しない。tickers.txt の銘柄（pinned）は必ず保存する

使い方：
  python history/fetch_history.py --universe uni/universe.csv --shard 0 --out shards
出力（--out の中）：
  prices_shard_0.csv.gz   保存する銘柄の日足
  shard_0.json            取れた銘柄・保存しない銘柄・失敗した銘柄、かかった時間
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hist_common import COLUMNS, START, stage2, to_long  # noqa: E402

BATCH = 20
BACKOFF = (30, 60, 120)


def yahoo_download(batch, start):
    import yfinance as yf
    return yf.download(batch, start=start, interval="1d", auto_adjust=False, actions=False,
                       group_by="ticker", threads=True, progress=False)


def fetch_batch(batch, start, download_fn, sleep_fn, backoff=BACKOFF):
    """1回の問い合わせ。戻り値：({銘柄: 表}, 整えたときの件数, 取り直した回数)。"""
    retries = 0
    for i, wait in enumerate((0,) + tuple(backoff)):
        if wait:
            sleep_fn(wait)
            retries += 1
        try:
            got, stats = to_long(download_fn(batch, start), batch)
        except Exception as e:  # 通信エラーや一時的な制限
            print(f"retry {i + 1}/{len(backoff) + 1}: {type(e).__name__}: {e}", file=sys.stderr)
            continue
        if got:
            return got, stats, retries
        print(f"retry {i + 1}/{len(backoff) + 1}: {len(batch)} 銘柄が全部空で返った", file=sys.stderr)
    return {}, {"no_close": 0, "dups": 0}, retries


def batches(tickers, size=BATCH):
    """指数（^ で始まる）は1銘柄ずつ、株式・ETF は size 銘柄ずつ（fetch_data.py と同じ分け方）。"""
    idx = [t for t in tickers if t.startswith("^")]
    eq = [t for t in tickers if not t.startswith("^")]
    return [[t] for t in idx] + [eq[i:i + size] for i in range(0, len(eq), size)]


def run(tickers, pinned, start=START, download_fn=None, sleep_fn=None, clock=time.monotonic,
        budget_sec=95 * 60, pause=2.0, backoff=BACKOFF, retry_pause=60):
    """1組分を取る。戻り値：(保存する日足の表, 記録)。download_fn・sleep_fn は試験のときだけ差し替える。"""
    download_fn = download_fn or yahoo_download
    sleep_fn = sleep_fn or time.sleep
    t0 = clock()
    frames, dropped, failed, not_attempted = [], {}, [], []
    stats = {"no_close": 0, "dups": 0}
    retries, batch_secs, ok = 0, [], []

    def take(got):
        for t, one in got.items():
            ok.append(t)
            keep, why, peak = (True, "", None) if t in pinned else stage2(one)
            if keep:
                one = one.copy()
                one.insert(1, "ticker", t)
                frames.append(one[COLUMNS])
            else:
                dropped[t] = {"reason": why, "peak_usd": None if peak is None else round(peak)}

    missing = []
    parts = batches(tickers)
    for n, part in enumerate(parts):
        if clock() - t0 > budget_sec:
            not_attempted = [t for p in parts[n:] for t in p]
            print(f"制限時間を過ぎたので止める（未着手 {len(not_attempted)} 銘柄）", file=sys.stderr)
            break
        b0 = clock()
        got, st, r = fetch_batch(part, start, download_fn, sleep_fn, backoff)
        retries += r
        for k in stats:
            stats[k] += st[k]
        take(got)
        missing += [t for t in part if t not in got]
        batch_secs.append(round(clock() - b0, 1))
        sleep_fn(pause)

    # 取れなかった銘柄だけをもう一度（1回ずつ。Yahoo にデータの無い銘柄はここでも空で返る）
    second = 0
    if missing and not not_attempted and clock() - t0 <= budget_sec:
        sleep_fn(retry_pause)
        for part in batches(missing):
            if clock() - t0 > budget_sec:
                break
            got, st, _ = fetch_batch(part, start, download_fn, sleep_fn, backoff=())
            for k in stats:
                stats[k] += st[k]
            take(got)
            second += len(got)
            sleep_fn(pause)
    got_all = set(ok)
    failed = [t for t in missing if t not in got_all]

    data = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=COLUMNS)
    rec = {
        "requested": len(tickers), "ok": len(ok), "kept": int(data["ticker"].nunique()) if len(data) else 0,
        "dropped": dropped, "failed": sorted(failed), "not_attempted": sorted(not_attempted),
        "rows": int(len(data)), "rows_no_close": stats["no_close"], "rows_duplicate": stats["dups"],
        "seconds": round(clock() - t0, 1), "batches": len(batch_secs), "retries": retries,
        "recovered_on_second_try": second,
        "batch_seconds_median": float(pd.Series(batch_secs).median()) if batch_secs else None,
        "batch_seconds_max": max(batch_secs) if batch_secs else None,
    }
    return data, rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", required=True)
    ap.add_argument("--shard", type=int, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--start", default=START)
    ap.add_argument("--time-budget-min", type=float, default=95)
    a = ap.parse_args()

    uni = pd.read_csv(a.universe, dtype={"ticker": str}, keep_default_na=False)
    part = uni[uni["shard"].astype(int) == a.shard]
    tickers = list(part["ticker"])
    pinned = set(part[part["pinned"].astype(str).str.lower() == "true"]["ticker"])
    data, rec = run(tickers, pinned, start=a.start, budget_sec=a.time_budget_min * 60)

    os.makedirs(a.out, exist_ok=True)
    path = os.path.join(a.out, f"prices_shard_{a.shard}.csv.gz")
    data.to_csv(path, index=False, compression="gzip")
    try:
        import yfinance as yf
        ver = yf.__version__
    except Exception:
        ver = None
    rec.update({"shard": a.shard, "start": a.start, "bytes": os.path.getsize(path), "yfinance_version": ver,
                "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})
    json.dump(rec, open(os.path.join(a.out, f"shard_{a.shard}.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    show = {k: rec[k] for k in ("shard", "requested", "ok", "kept", "rows", "seconds", "retries")}
    show.update({"dropped": len(rec["dropped"]), "failed": len(rec["failed"]), "not_attempted": len(rec["not_attempted"])})
    print(json.dumps(show, ensure_ascii=False))


if __name__ == "__main__":
    main()
