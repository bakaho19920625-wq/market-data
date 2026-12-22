"""
FREDから金利などの日次データを取得する（GitHub Actionsで毎日実行。APIキー不要）

出力（--out で指定したフォルダ。既定は out/）:
  macro_daily.csv     : date, series, value, source（直近約3年）
  macro_manifest.json : 取得結果（成功・失敗、各系列の最新日）
書き込みは一時ファイル経由（途中で落ちても前回のファイルが残る）。上の3系列が全部失敗なら終了コード2。
取れなかった系列は、間を空けて取り直す（全部で最大4回。2026-12-19 に HTTP 403 が続いた時の対策）。それでも駄目な系列は、--out に残っている前回の値をそのまま使い、
manifest の kept_previous に書く（値が古いだけで、行が消えないように）。
同じファイルを market-data と semis-data の両方に置いている（2026-12-22。直すときは両方を直す）。

系列:
  DGS10    : 米10年国債利回り（名目、%）
  DFII10   : 米10年TIPS利回り（実質金利、%）
  DTWEXBGS : 名目ドル指数（Broad）
  BAMLH0A0HYM2 : 米ハイイールド債のスプレッド（ICE BofA US High Yield OAS、%）。週次の反転リスク「AI投資の資金調達・信用」の参考値
  BAMLH0A3HYC  : 同 CCC格以下のスプレッド（%）。信用の弱い発行体ほど先に広がる
  DGS2     : 米2年国債利回り（%）。米国株指標チェックの日次（Broad）が Web 検索の代わりに読む参考値（2026-11-10 追加）
  （ICE BofA の系列は FRED 上の履歴が直近約3年に限られる。取れない日は optional_failed に入り、ほかの系列はそのまま出る。status は上の3系列だけで決める）
"""
import argparse
import io
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

import pandas as pd

SERIES = ["DGS10", "DFII10", "DTWEXBGS"]
# 参考の系列（追補 2026-11-10）。取れなくても status は変えない（optional_failed に書くだけ。採点に使う上の3系列と分ける）
OPTIONAL_SERIES = ["BAMLH0A0HYM2", "BAMLH0A3HYC", "DGS2"]
URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}&cosd={start}"
JST = timezone(timedelta(hours=9))


def parse_fred_csv(text, sid):
    """FREDのCSV（1列目が日付、2列目が値。欠損は '.' か空欄）を縦持ちに直す。"""
    df = pd.read_csv(io.StringIO(text), dtype=str)
    if df.shape[1] < 2:
        raise ValueError("unexpected FRED csv")
    df = df.iloc[:, :2]
    df.columns = ["date", "value"]
    df["value"] = pd.to_numeric(df["value"].str.strip().replace({".": None, "": None}), errors="coerce")
    df = df.dropna(subset=["value"])
    df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
    df.insert(1, "series", sid)
    df["source"] = "FRED"
    return df


def fetch(sid, start):
    req = urllib.request.Request(URL.format(sid=sid, start=start),
                                 headers={"User-Agent": "market-data-bot/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        df = parse_fred_csv(r.read().decode("utf-8"), sid)
    if df.empty:
        raise ValueError("empty")
    return df


def fetch_all(sids, start, waits=(20, 40, 60)):
    """全系列を1回ずつ取り、取れなかった系列だけを、間を空けて取り直す。戻り値：(取れた表, 残った失敗)"""
    got, err, left = {}, {}, list(sids)
    for k in range(len(waits) + 1):
        if k:
            time.sleep(waits[k - 1])
        for sid in list(left):
            try:
                got[sid] = fetch(sid, start)
                left.remove(sid)
                err.pop(sid, None)
            except Exception as e:  # 通信エラーや一時的な制限
                err[sid] = str(e)[:200]
        if not left:
            break
    return got, err


def previous_rows(out, sids):
    """前回の macro_daily.csv から、今回取れなかった系列の行を取り出す。"""
    p = os.path.join(out, "macro_daily.csv")
    if not sids or not os.path.exists(p):
        return {}
    try:
        df = pd.read_csv(p)
        return {sid: g for sid, g in df[df["series"].isin(sids)].groupby("series")}
    except Exception:
        return {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    start = (datetime.now(timezone.utc) - timedelta(days=3 * 365)).strftime("%Y-%m-%d")

    got, err = fetch_all(SERIES + OPTIONAL_SERIES, start)
    failed = [{"series": k, "error": v} for k, v in err.items() if k in SERIES]
    optional_failed = [{"series": k, "error": v} for k, v in err.items() if k in OPTIONAL_SERIES]
    core_ok = sum(k in SERIES for k in got)
    kept = previous_rows(a.out, list(err))
    frames = [d for d in (got.get(sid, kept.get(sid)) for sid in SERIES + OPTIONAL_SERIES) if d is not None]
    latest = {d["series"].iloc[0]: str(d["date"].iloc[-1]) for d in frames}

    # 書くのは、上の3系列の行がそろうときだけ（今回取れたか、前回の値が残っているか）。何も取れなかった回は前回のファイルのまま
    if core_ok or (got and set(SERIES) <= set(latest)):
        tmp = os.path.join(a.out, "macro_daily.csv.tmp")
        pd.concat(frames, ignore_index=True).to_csv(tmp, index=False)
        os.replace(tmp, os.path.join(a.out, "macro_daily.csv"))
    now = datetime.now(timezone.utc)
    manifest = {
        "generated_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generated_jst": now.astimezone(JST).strftime("%Y-%m-%d %H:%M JST"),
        "status": "ok" if not failed else ("partial" if core_ok else "failed"),
        "series_latest_date": latest,
        "failed": failed,
        "optional_failed": optional_failed,
        "kept_previous": sorted(kept),
        "source": "FRED (fredgraph.csv, no API key)",
    }
    tmp = os.path.join(a.out, "macro_manifest.json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    os.replace(tmp, os.path.join(a.out, "macro_manifest.json"))
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    if failed and not core_ok:
        print("FREDの取得にすべて失敗しました。", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
