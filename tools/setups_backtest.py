"""検証2：買いの形（セットアップ）を、合図の翌営業日の始値で買った場合に数え直す。
毎朝の解析（analyze.py）と同じ検出関数・同じ台帳の流れをそのまま使い、過去の日足をたどる。本番の仕組みには触れない。
追補07の「校正記録2」の数字は、これと tools/setups_backtest_report.py で出した。
使い方:
  # short：S&P500 のいまの構成銘柄＋監視銘柄（data ブランチのクローン）
  python3 tools/setups_backtest.py --set short --data /home/claude/mkt --out /tmp/setups_short
  # long：半導体・ハードウェアの個別株（semis-data の history ブランチの prices_max.csv.gz。約45分かかる）
  python3 tools/setups_backtest.py --set long --prices /home/claude/semis-hist/prices_max.csv.gz --out /tmp/setups_long
  python3 tools/setups_backtest_report.py /tmp/setups_long
"""
import argparse
import os
import sys
import time

import numpy as np
import pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument("--repo", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); ap.add_argument("--set", required=True, choices=["short", "long"])
ap.add_argument("--data"); ap.add_argument("--prices"); ap.add_argument("--out", required=True)
ap.add_argument("--start", default="2000-01-01"); ap.add_argument("--limit-days", type=int, default=0)
a = ap.parse_args()
sys.path.insert(0, a.repo)
import analyze as A  # noqa: E402

NOT_STOCK = {"DIA", "GLD", "HYG", "IGV", "IWM", "LQD", "QQQ", "RSP", "SMH", "SOXX", "SPY", "TLT", "UUP", "VGT", "XLB", "XLC", "XLE", "XLF",
             "XLI", "XLK", "XLP", "XLRE", "XLU", "XLV", "XLY", "^GSPC", "^SOX", "^VIX", "SOXL", "SOXS", "TQQQ", "QLD"}
HZ = (5, 10, 21)

if a.set == "short":
    uni, sp = A.load_prices(os.path.join(a.data, "prices_daily.csv.gz")), A.load_prices(os.path.join(a.data, "prices_sp500.csv.gz"))
    groups = A.parse_universe_groups(os.path.join(a.repo, "tickers.txt"))
    px = pd.concat([uni, sp[~sp["ticker"].isin(set(uni["ticker"]))]], ignore_index=True)
    stocks = sorted({t for t in uni["ticker"].unique() if A.is_stock_group(groups.get(t, ""))} | set(sp["ticker"].unique()))
else:
    px = pd.read_csv(a.prices, parse_dates=["date"])
    px = px[px["date"] >= pd.Timestamp("1999-01-01")]
    stocks = sorted(set(px["ticker"]) - NOT_STOCK)
    px = px[px["ticker"].isin(set(stocks) | {A.BENCH})]
P = A.Panel(px)
stocks = [t for t in stocks if t in P.C.columns]
n = len(P.dates)
O, Hh, Ll, Cc = (getattr(P, k) for k in "OHLC")
spy_ok = (P.C[A.BENCH] > P.C[A.BENCH].rolling(50).mean())
start_i = max(260, int(np.searchsorted(P.dates, pd.Timestamp(a.start))))
end_i = n if not a.limit_days else min(n, start_i + a.limit_days)
print(f"{a.set}｜銘柄 {len(stocks)}｜日足 {P.dates[0].date()}〜{P.dates[-1].date()}｜たどる期間 {P.dates[start_i].date()}〜{P.dates[end_i-1].date()}（{end_i-start_i}営業日）", flush=True)


def sim(t, k, stop, hold=21, mult=2.0, max_risk=0.15):
    """翌日の始値で買い、stop で損切り、損切り幅の mult 倍で利益確定、届かなければ hold 営業日で手じまい。単位はR。戻り値 (R, 損切りになったか, 目標に届いたか)。"""
    o, h, l, c = O[t].values, Hh[t].values, Ll[t].values, Cc[t].values
    if k + 1 >= n or np.isnan(o[k + 1]):
        return np.nan, np.nan, np.nan
    ent = o[k + 1]; R = ent - stop
    if not (R > 0) or R / ent > max_risk:
        return np.nan, np.nan, np.nan
    for q in range(k + 1, min(n, k + 1 + hold)):
        if l[q] <= stop:
            return (min(o[q], stop) - ent) / R, 1.0, 0.0
        if h[q] >= ent + mult * R:
            return mult, 0.0, 1.0
    return ((c[k + hold] - ent) / R, 0.0, 0.0) if k + hold < n else (np.nan, np.nan, np.nan)


def row(t, k, pattern, pivot, stop, extra=None):
    c, o = Cc[t].values, O[t].values
    r = {"ticker": t, "date": P.dates[k], "pattern": pattern, "pivot": pivot, "stop": stop, "close": c[k], "ok": bool(spy_ok.iloc[k])}
    ent = o[k + 1] if k + 1 < n else np.nan
    r["gap_pct"] = 100 * (ent / c[k] - 1); r["ext_pct"] = 100 * (ent / pivot - 1) if pivot else np.nan
    r["risk_close_pct"] = 100 * (c[k] - stop) / c[k]; r["risk_open_pct"] = 100 * (ent - stop) / ent if ent == ent else np.nan
    for hz in HZ:
        r[f"f{hz}"] = c[k + hz] / c[k] - 1 if k + hz < n else np.nan           # 合図の日の終値から（今の検証と同じ）
        r[f"g{hz}"] = c[k + hz] / ent - 1 if k + hz < n else np.nan            # 翌日の始値から、同じ日まで
    r["R"], r["stopped"], r["hit2"] = sim(t, k, stop)
    r["R63"], _, _ = sim(t, k, stop, hold=63, mult=3.0)
    lo = Ll[t].values[k + 1: min(n, k + 22)]
    r["stop_touch21"] = float((lo <= stop).any()) if len(lo) == 21 else np.nan
    r.update(extra or {})
    return r


ledger, stages, rows, funnel, base_tt = {}, {}, [], {}, []
t0 = time.time()
for j in range(start_i, end_i):
    day = P.dates[j]; tstr = str(day.date())
    tt = P.tt7(j)
    if not stages or (j - start_i) % 5 == 0:
        spy_w, _ = A.weekly_bars(P, A.BENCH, j)
        stages = {t: A.weekly_stage(P, t, j, spy_w) for t in stocks}
    setups, passers = [], []
    for t in stocks:
        if bool(tt.loc[t, "tt7_pass"]):
            passers.append(t)
            vcp = A.detect_vcp(P, t, j)
            if vcp:
                vcp["base_low"] = round(float(P.L[t].iloc[P.dates.get_loc(pd.Timestamp(vcp["base_start"])): j + 1].min()), 2)
                setups.append({"ticker": t, **vcp})
            for det in (A.detect_cup, A.detect_flat_base, A.detect_double_bottom):
                x = det(P, t, j)
                if x:
                    setups.append({"ticker": t, **x})
        pp = A.detect_power_play(P, t, j)
        if pp:
            setups.append({"ticker": t, **pp})
    for s in setups:
        s["setup_type"] = "standard" if s["pattern"] in A.STANDARD_PATTERNS else "power_play"
        s["base_count"], s["base_count_status"] = None, "補完"
    pps = []
    for t in stocks:
        x = A.detect_pocket_pivot(P, t, j, tt.loc[t].to_dict(), stages[t])
        if x and x["qualified"]:
            pps.append(x)
    ev = A.update_ledger(ledger, P, setups, day, j)
    ev += A.register_pocket_pivots(ledger, pps, tstr, P, j)
    by = {(s["ticker"], s["pattern"], s["pivot"]): s for s in ledger["setups"]}
    for e in ev:
        if e["type"] in ("new_ready", "breakout", "setup_failed"):
            funnel[(e["pattern"], e["type"])] = funnel.get((e["pattern"], e["type"]), 0) + 1
        if e["type"] == "breakout":
            s = by.get((e["ticker"], e["pattern"], e["pivot"]))
            if s:
                rows.append(row(e["ticker"], j, e["pattern"], s["pivot"], s["stop"], {"rvol50": e.get("rvol50"), "weak": e.get("weak"), "registered": s["registered"]}))
        elif e["type"] == "pocket_pivot" and not e.get("repeat_within_5d"):
            rows.append(row(e["ticker"], j, "pocket_pivot", None, e["stop"], {"rvol50": e.get("rvol50"), "kind": e.get("kind"), "with_breakout": e.get("with_breakout")}))
    if (j - start_i) % 3 == 0:                                   # 基準：トレンドの条件7つを満たす銘柄を、3営業日おきに全部（損切りは買値の7%下）
        for t in passers:
            if j + 1 < n and not np.isnan(O[t].values[j + 1]):
                base_tt.append(row(t, j, "基準_TT7", None, O[t].values[j + 1] * 0.93))
    if (j - start_i) % 250 == 0:
        print(f"  {tstr} まで {time.time()-t0:.0f}秒、合図 {len(rows)}件", flush=True)

X = pd.DataFrame(rows); B = pd.DataFrame(base_tt)
X.to_csv(a.out + "_signals.csv", index=False); B.to_csv(a.out + "_base.csv", index=False)
pd.Series({f"{k[0]}|{k[1]}": v for k, v in funnel.items()}).to_csv(a.out + "_funnel.csv")
print(f"完了 {time.time()-t0:.0f}秒｜合図 {len(X)}件｜基準 {len(B)}件")
print("件数の流れ（買い場→上抜け／上抜け前に失敗）:", {k: v for k, v in sorted(funnel.items())})
