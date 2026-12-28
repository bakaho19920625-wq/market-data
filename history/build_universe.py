"""長期データの対象銘柄の一覧（universe.csv）を作る。

人が銘柄を選ばず、Nasdaq Trader が公開している上場銘柄の一覧から、決まりだけで絞る（1段目）。
  除くもの：テスト用の銘柄、ETF、ファンド、ワラント、ユニット、権利、優先株、債券
  残すもの：普通株と米国預託証券（ADR）
tickers.txt の銘柄（指数・ETF・監視銘柄）は、比較の物差しとして必ず入れる（pinned）。

使い方：
  python history/build_universe.py --tickers tickers.txt --out uni --shards 8 --limit 200
出力（--out の中）：
  universe.csv           取る銘柄（ticker＝Yahoo の表記、symbol＝取引所の表記、name、exchange、pinned、shard）
  universe_excluded.csv  除いた銘柄と理由
  universe_meta.json     件数、一覧の作成時刻、読んだ場所
"""
import argparse
import io
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hist_common import exclude_reason, yahoo_symbol  # noqa: E402

# 一覧の置き場所（列の定義：https://www.nasdaqtrader.com/Trader.aspx?id=symboldirdefs）
SOURCES = [
    "https://www.nasdaqtrader.com/dynamic/symdir/{name}",
    "ftp://ftp.nasdaqtrader.com/symboldirectory/{name}",
]


def read_tickers(path):
    """tickers.txt を読む（fetch_data.py と同じ読み方）。# 以降はコメント、空行は無視、重複は除去。"""
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            s = line.split("#")[0].strip().upper()
            if s:
                out.append(s)
    return list(dict.fromkeys(out))


def download_text(name, retries=3, pause=10):
    """一覧のファイルを1つ取る。https で取れなければ ftp を試す。戻り値：(本文, 読んだ場所)。"""
    last = None
    for tmpl in SOURCES:
        url = tmpl.format(name=name)
        for attempt in range(retries):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "market-data history fetch"}) if url.startswith("http") else url
                with urllib.request.urlopen(req, timeout=60) as r:
                    text = r.read().decode("utf-8", errors="replace")
                if "|" in text and "Security Name" in text.splitlines()[0]:
                    return text, url
                last = f"{url}: 一覧の形ではない"
            except Exception as e:  # 通信の失敗
                last = f"{url}: {e}"
            print(f"retry {attempt + 1}/{retries}: {last}", file=sys.stderr)
            time.sleep(pause * (attempt + 1))
    raise RuntimeError(f"銘柄一覧 {name} を取れなかった（{last}）")


def parse_listing(text, default_exchange=""):
    """「|」区切りの一覧を、symbol・name・etf・test・exchange の表にする。戻り値：(表, 一覧の作成時刻, ETFの列があるか)。"""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    created = ""
    if lines and lines[-1].startswith("File Creation Time"):
        created = lines[-1].split("|")[0].replace("File Creation Time:", "").strip()
        lines = lines[:-1]
    df = pd.read_csv(io.StringIO("\n".join(lines)), sep="|", dtype=str, keep_default_na=False)
    cols = {c.strip(): c for c in df.columns}
    sym = cols.get("Symbol") or cols.get("ACT Symbol")
    if sym is None or "Security Name" not in cols:
        raise RuntimeError(f"一覧の列が想定と違う：{list(df.columns)}")
    exch = cols.get("Listing Exchange") or cols.get("Exchange")
    out = pd.DataFrame({
        "symbol": df[sym].str.strip(),
        "name": df[cols["Security Name"]].str.strip(),
        "etf": df[cols["ETF"]].str.strip() if "ETF" in cols else "",
        "test": df[cols["Test Issue"]].str.strip() if "Test Issue" in cols else "N",
        "exchange": df[exch].str.strip() if exch else default_exchange,
    })
    return out[out["symbol"] != ""], created, "ETF" in cols


def load_listings(nasdaq_file=None, other_file=None):
    """Nasdaq 上場分（nasdaqlisted.txt）とほかの取引所分（otherlisted.txt）を読んで1つにする。
    Nasdaq 上場分に ETF の列が無いときは、全取引所が1つに入った nasdaqtraded.txt を使う（ETF を名前だけでは見分けきれないため）。"""
    meta = {}

    def get(name, path):
        if path:
            with open(path, encoding="utf-8", errors="replace") as f:
                return f.read(), path
        return download_text(name)

    text, src = get("nasdaqlisted.txt", nasdaq_file)
    nq, created, has_etf = parse_listing(text, default_exchange="Q")
    meta["nasdaqlisted"] = {"source": src, "file_creation_time": created, "rows": int(len(nq))}
    if not has_etf and not nasdaq_file:
        text, src = download_text("nasdaqtraded.txt")
        allx, created, has_etf = parse_listing(text)
        if not has_etf:
            raise RuntimeError("ETF かどうかの列がどの一覧にも無い")
        meta["nasdaqtraded"] = {"source": src, "file_creation_time": created, "rows": int(len(allx))}
        return allx, meta
    text, src = get("otherlisted.txt", other_file)
    ot, created, _ = parse_listing(text)
    meta["otherlisted"] = {"source": src, "file_creation_time": created, "rows": int(len(ot))}
    return pd.concat([nq, ot], ignore_index=True), meta


def build(listing, pinned, shards=8, limit=0, only=None):
    """1段目の決まりで絞り、shard（何組目で取るか）を振る。戻り値：(取る銘柄の表, 除いた銘柄の表)。
    limit＞0 のときは、銘柄コードの順で先頭 limit 銘柄だけ（お試し用）。pinned は limit に関係なく入れる。
    only を渡すと、その銘柄だけにする（失敗分の取り直し用）。"""
    listing = listing.copy()
    listing["why"] = [
        exclude_reason(s, n, e, t, listing="nasdaq" if x == "Q" else "other")
        for s, n, e, t, x in zip(listing["symbol"], listing["name"], listing["etf"], listing["test"], listing["exchange"])
    ]
    excluded = listing[listing["why"].notna()][["symbol", "name", "exchange", "why"]].rename(columns={"why": "reason"})
    keep = listing[listing["why"].isna()].copy()
    keep["ticker"] = keep["symbol"].map(yahoo_symbol)
    keep = keep.drop_duplicates("ticker").sort_values("ticker").reset_index(drop=True)
    pinned = list(dict.fromkeys(pinned))
    pin = set(pinned)
    if limit and limit > 0:
        keep = pd.concat([keep.head(limit), keep[keep["ticker"].isin(pin)]]).drop_duplicates("ticker").sort_values("ticker").reset_index(drop=True)
    keep["pinned"] = keep["ticker"].isin(pin)
    n = max(len(keep), 1)
    keep["shard"] = [min(i * shards // n, shards - 1) for i in range(len(keep))]   # 銘柄コードの順に等分
    listed = set(keep["ticker"])
    extra = pd.DataFrame({
        "symbol": [t for t in pinned if t not in listed], "name": "", "exchange": "",
        "ticker": [t for t in pinned if t not in listed], "pinned": True, "shard": 0,   # 指数・ETF は0組目で取る
    })
    uni = pd.concat([keep[["ticker", "symbol", "name", "exchange", "pinned", "shard"]], extra[["ticker", "symbol", "name", "exchange", "pinned", "shard"]]], ignore_index=True)
    if only is not None:
        only = set(only)
        uni = uni[uni["ticker"].isin(only)].reset_index(drop=True)
        m = max(len(uni), 1)
        k = max(1, min(shards, (len(uni) + 199) // 200))      # 少ないときは組の数も減らす（1組 約200銘柄まで）
        uni["shard"] = [min(i * k // m, k - 1) for i in range(len(uni))]
    return uni, excluded


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tickers", default="tickers.txt")
    ap.add_argument("--out", required=True)
    ap.add_argument("--shards", type=int, default=8)
    ap.add_argument("--limit", type=int, default=0, help="お試し：先頭から何銘柄だけ取るか（0＝全部）")
    ap.add_argument("--only-failed-from", default="", help="前回の manifest.json。失敗した銘柄だけを取り直す")
    ap.add_argument("--nasdaq-file", default="", help="手元の nasdaqlisted.txt を使う（試験用）")
    ap.add_argument("--other-file", default="", help="手元の otherlisted.txt を使う（試験用）")
    a = ap.parse_args()

    os.makedirs(a.out, exist_ok=True)
    listing, meta = load_listings(a.nasdaq_file or None, a.other_file or None)
    pinned = read_tickers(a.tickers)
    only = None
    if a.only_failed_from:
        prev = json.load(open(a.only_failed_from, encoding="utf-8"))
        only = list(prev.get("tickers_failed", []))
        print(f"前回失敗した {len(only)} 銘柄だけを取り直す", file=sys.stderr)
    uni, excluded = build(listing, pinned, a.shards, a.limit, only)
    if uni.empty:
        sys.exit("取る銘柄が1つも無い（失敗分の取り直しなら、前回の失敗が0件）")
    uni.to_csv(os.path.join(a.out, "universe.csv"), index=False)
    excluded.to_csv(os.path.join(a.out, "universe_excluded.csv"), index=False)
    meta.update({
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "limit": a.limit, "only_failed": bool(a.only_failed_from),
        "listed_rows": int(len(listing)), "excluded": excluded["reason"].value_counts().to_dict(),
        "universe": int(len(uni)), "pinned": int(uni["pinned"].sum()),
        "shards": sorted(int(s) for s in uni["shard"].unique()),
    })
    json.dump(meta, open(os.path.join(a.out, "universe_meta.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(json.dumps({k: meta[k] for k in ("listed_rows", "universe", "pinned", "shards", "excluded")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
