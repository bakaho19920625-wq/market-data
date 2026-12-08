#!/usr/bin/env python3
"""底固めからの上抜け（追補12 F15、SB-1.0）の検証。

analyze.py の sb_scan（毎朝の解析と同じ関数）で過去の日足をたどり、上抜けた日（A）・線まで押して切り返した日（B）のあとの成績を数える。
閾値を変えたいとき・半年ごとの見直しのときは、これを実行して 12_Addendum_v4.11_StageBreakout.txt の「検証」と
analyze.py の SB_VALIDATION を同じ数字に直す。

使い方（3つのデータで数える）：
  # short：S&P500 のいまの構成銘柄＋監視銘柄（data ブランチ。約2〜3年）
  git clone --depth 1 -b data https://github.com/bakaho19920625-wq/market-data.git /home/claude/mkt
  python3 tools/stage_breakout_backtest.py --set short --data /home/claude/mkt
  # long：半導体・ハードウェアの個別株、etf：ETF（semis-data の history ブランチの prices_max.csv.gz。2000年〜）
  git clone --depth 1 -b history https://github.com/bakaho19920625-wq/semis-data.git /home/claude/semis-hist
  python3 tools/stage_breakout_backtest.py --set long --prices /home/claude/semis-hist/prices_max.csv.gz
  python3 tools/stage_breakout_backtest.py --set etf --prices /home/claude/semis-hist/prices_max.csv.gz
  （--out 接頭辞 を付けると、A・B の一覧を CSV に、集計を JSON に書く）

出力：基準（全銘柄・全日）／週足の確定を待つ（その週の最後の取引日の終値）／A／B と、A を条件で分けたもの。
      5・10・21・63営業日後の平均と勝率（その日の終値から。手数料・配当なし）、
      「差」＝同じ日の全銘柄平均との差（pt）と、その95%の幅（同じ月の合図をまとめた並べ替え。月が違えば独立と置く）、
      模擬売買（翌日の始値で買い、損切りの目安で損切り、損切り幅の2倍で利益確定、どちらにも届かなければ21営業日で手じまい。1R＝損切り幅）、
      A のあとの40営業日の行き先（切り返し／失敗／押さずに上昇／また上抜けて数え直し／押したが切り返しなし）。

読むときの注意：
- いま残っている銘柄で過去を数えている（生存者バイアス。基準も合図も同じだけ良く見える）。
- 同じ時期に複数の銘柄で合図が出るので、件数ほどの独立した標本はない。
- long・etf は銘柄の全期間の足でステージを数える。毎朝の解析は直近約3年（S&P500 は約2年）の足で数えるので、
  データの始まりに近い時期の判定は一致しないことがある。
- 写しの確かめ：週の最後の取引日では、A の条件と公式の「1→2」が同じになるはず。合わなければ止まる。
"""
import argparse
import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import analyze as A  # noqa: E402

H = (5, 10, 21, 63)
NOT_STOCK = {"DIA", "GLD", "HYG", "IGV", "IWM", "LQD", "QQQ", "RSP", "SMH", "SOXX", "SPY", "TLT", "UUP", "VGT",
             "XLB", "XLC", "XLE", "XLF", "XLI", "XLK", "XLP", "XLRE", "XLU", "XLV", "XLY", "^GSPC", "^SOX", "^VIX"}
ETFS = ["SPY", "QQQ", "IWM", "DIA", "RSP", "SOXX", "SMH", "XLK", "VGT", "IGV",
        "XLB", "XLC", "XLE", "XLF", "XLI", "XLP", "XLRE", "XLU", "XLV", "XLY"]


def sim(o, h, l, c, k, stop, hold=21, mult=2.0, max_risk=0.15):
    """翌日の始値で買い、stop で損切り、損切り幅の mult 倍で利益確定、届かなければ hold 営業日で手じまい。単位はR。"""
    n = len(c)
    if k + 1 >= n:
        return np.nan
    ent = o[k + 1]
    R = ent - stop
    if not (R > 0) or R / ent > max_risk:
        return np.nan
    for q in range(k + 1, min(n, k + 1 + hold)):
        if l[q] <= stop:
            return (min(o[q], stop) - ent) / R
        if h[q] >= ent + mult * R:
            return mult
    return (c[k + hold] - ent) / R if k + hold < n else np.nan


def scan(t, x, spy_w, spy_ok, start):
    """1銘柄を歩く。戻り値 (基準の行, A の行, B の行, 週足の確定の行)。"""
    x = x.dropna(subset=["high", "low", "close"])
    if len(x) < 260:
        return None
    df = x.rename(columns={"open": "o", "high": "h", "low": "l", "close": "c", "volume": "v"})[["o", "h", "l", "c", "v"]]
    sc = A.sb_scan(df, spy_w)
    if sc is None:
        return None
    res, wk = sc["res"], sc["wk"]
    o, h, l, c = (df[k].values.astype(float) for k in "ohlc")
    n, idx = len(c), df.index
    fwd = {k: np.concatenate([c[k:] / c[:-k] - 1, np.full(k, np.nan)]) for k in H}
    ok = spy_ok.reindex(idx).values
    first_w = next((w for w in range(len(res)) if res[w]), None)
    if first_w is None:
        return None
    stage_d = np.array([res[w]["stage"] if res[w] else 0 for w in wk])   # その週の公式ステージ（基準の絞り込み用）
    m = (wk > first_w) & (idx >= start)
    base = pd.DataFrame({"date": idx[m], "ticker": t, "ok": ok[m], "stage": stage_d[m], **{f"f{k}": fwd[k][m] for k in H}})
    a_rows, b_rows, c_rows = [], [], []
    for w in range(34, len(res)):                                        # 週足の確定を待って買う場合（その週の最後の取引日）
        r = res[w]
        if r and r["stage"] == 2 and r["change"] and r["change"]["week"] == w and r["change"]["from"] == 1 and (w < len(res) - 1 or not sc["partial"]):
            j = int(np.searchsorted(wk, w, "right")) - 1
            if idx[j] >= start:
                c_rows.append({"ticker": t, "date": idx[j], "ok": ok[j], **{f"f{k}": fwd[k][j] for k in H}})
    last_a = -10**9
    for ep in sc["episodes"]:
        j, R = ep["j"], ep["level"]
        if ep["last_day_of_week"] and ep["confirmed"] is not True:      # 写しの確かめ（週の最後の日の A は、公式の確定と同じ）
            raise RuntimeError(f"A の条件が公式の 1→2 と合わない：{t} {idx[j].date()}")
        prev_a, last_a = last_a, j
        if idx[j] < start:
            continue
        rt = ep["retest"]
        if rt:
            b_state = "signal"
        elif ep["failed_k"] is not None:
            b_state = "failed"
        elif ep["superseded"]:
            b_state = "superseded"
        elif j + A.SB["window"] >= n:
            b_state = "open"                                             # まだ40営業日たっていない
        else:
            b_state = "touched_no_signal" if ep["touched"] else "no_pullback"
        stop_a = R * (1 - A.SB["a_stop"])
        end = min(n - 1, j + 63)
        a_rows.append({"ticker": t, "date": idx[j], "ok": ok[j], "level": R, "close": c[j], "over_pct": ep["over_pct"],
                       "rvol": ep["rvol"] if ep["rvol"] is not None else np.nan, "sub": ep["sub"], "mrs": ep["mrs"], "mrs_up": ep["rs_up"],
                       "slope": ep["slope"], "last_day": ep["last_day_of_week"], "confirmed": bool(ep["confirmed"]), "week_complete": ep["week_complete"],
                       "repeat": (j - prev_a) <= 40, "base_wk": ep["base_weeks"], "b_state": b_state,
                       "min63": 100 * (l[j + 1: end + 1].min() / R - 1) if end > j else np.nan,
                       "R_a": sim(o, h, l, c, j, stop_a), "R_a63": sim(o, h, l, c, j, stop_a, hold=63, mult=3.0),
                       **{f"f{k}": fwd[k][j] for k in H}})
        if rt:
            bj = rt["k"]
            b_rows.append({"ticker": t, "date": idx[bj], "ok": ok[bj], "level": R, "close": c[bj], "days_from_a": bj - j, "risk_pct": 100 * rt["risk"],
                           "depth_vs_level": 100 * (rt["low"] / R - 1), "a_rvol": ep["rvol"] if ep["rvol"] is not None else np.nan,
                           "a_base_wk": ep["base_weeks"], "a_mrs_up": ep["rs_up"],
                           "R": sim(o, h, l, c, bj, rt["stop"]), "R63": sim(o, h, l, c, bj, rt["stop"], hold=63, mult=3.0),
                           **{f"f{k}": fwd[k][bj] for k in H}})
    return base, a_rows, b_rows, c_rows


def attach_univ(X, U):
    """同じ日の全銘柄平均（U：日付×u列）を付け、差（x列）を作る。"""
    if X.empty:
        return X
    X = X.merge(U, left_on="date", right_index=True, how="left")
    for k in H:
        X[f"x{k}"] = X[f"f{k}"] - X[f"u{k}"]
    return X


def boot(X, col, reps=2000, seed=7):
    """平均の95%の幅。同じ月の合図は独立でないので、月をまとめて並べ替える。"""
    X = X.dropna(subset=[col])
    if X.empty:
        return (np.nan, np.nan)
    g = X.groupby(X["date"].dt.to_period("M"))[col].agg(["sum", "count"])
    s, c = g["sum"].values, g["count"].values
    rng = np.random.default_rng(seed)
    pick = rng.integers(0, len(s), size=(reps, len(s)))
    return tuple(np.percentile(s[pick].sum(1) / c[pick].sum(1), [2.5, 97.5]))


def line(name, X):
    out = {"name": name}
    for k in H:
        Y = X.dropna(subset=[f"f{k}"]) if len(X) else X
        out[f"n{k}"] = len(Y)
        if len(Y):
            out[f"m{k}"], out[f"w{k}"] = round(100 * Y[f"f{k}"].mean(), 2), round(100 * (Y[f"f{k}"] > 0).mean(), 1)
            if f"x{k}" in Y:
                out[f"x{k}"] = round(100 * Y[f"x{k}"].mean(), 2)
    if len(X) and "date" in X:
        out["days"], out["tickers"] = int(X["date"].nunique()), int(X["ticker"].nunique())
    for k in (21, 63):
        if len(X) and f"x{k}" in X:
            lo, hi = boot(X, f"x{k}")
            out[f"x{k}_ci"] = [round(float(100 * lo), 2), round(float(100 * hi), 2)]
    return out


def show(r):
    s = "%-36s n=%6d" % (r["name"], r.get("n21", 0))
    for k in H:
        if f"m{k}" in r:
            s += "｜%d日後 %+6.2f%% 勝率%4.1f%%" % (k, r[f"m{k}"], r[f"w{k}"])
            if f"x{k}" in r:
                s += " 差%+5.2f" % r[f"x{k}"]
    if "x21_ci" in r:
        s += "｜差の幅 21日%s 63日%s" % (r["x21_ci"], r.get("x63_ci"))
    if r.get("days"):
        s += "｜%d日・%d銘柄" % (r["days"], r["tickers"])
    print(s)
    return r


def simline(name, X, col):
    Z = X.dropna(subset=[col]) if len(X) else X
    if not len(Z):
        return None
    r = {"name": name, "n": len(Z), "win": round(100 * (Z[col] > 0).mean(), 1), "avg_R": round(Z[col].mean(), 2),
         "stopped": round(100 * (Z[col] <= -0.99).mean()), "target": round(100 * (Z[col] >= (3 if col.endswith("63") else 2)).mean())}
    print("  模擬売買 %-30s n=%5d 勝率%5.1f%% 平均%+.2fR 損切り%d%% 目標到達%d%%" % (name, r["n"], r["win"], r["avg_R"], r["stopped"], r["target"]))
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", required=True, choices=["long", "short", "etf"], help="short＝data ブランチ（--data）、long・etf＝長期の日足（--prices）")
    ap.add_argument("--data", help="market-data の data ブランチのクローン（prices_daily.csv.gz と prices_sp500.csv.gz がある場所）")
    ap.add_argument("--prices", help="semis-data の history ブランチの prices_max.csv.gz")
    ap.add_argument("--tickers", default=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tickers.txt"))
    ap.add_argument("--start", default="2000-01-01", help="この日より前の合図は数えない")
    ap.add_argument("--out", default=None, help="この接頭辞で、A・B の一覧（_A.csv・_B.csv）と集計（.json）を書く")
    a = ap.parse_args()

    if a.set == "short":
        uni = A.load_prices(os.path.join(a.data, "prices_daily.csv.gz"))
        sp = A.load_prices(os.path.join(a.data, "prices_sp500.csv.gz"))
        groups = A.parse_universe_groups(a.tickers)
        px = pd.concat([uni, sp[~sp["ticker"].isin(set(uni["ticker"]))]], ignore_index=True)
        watch = {t for t in uni["ticker"].unique() if A.is_stock_group(groups.get(t, ""))}
        stocks = sorted(watch | set(sp["ticker"].unique()))
    else:
        px = pd.read_csv(a.prices, parse_dates=["date"])
        stocks = sorted(set(px["ticker"]) - NOT_STOCK) if a.set == "long" else [t for t in ETFS if t in set(px["ticker"])]
    start = pd.Timestamp(a.start)
    spy = px[px["ticker"] == A.BENCH].set_index("date").sort_index()
    spy_w = spy.groupby(spy.index.to_period("W-FRI"))["close"].last()
    spy_ok = spy["close"] > spy["close"].rolling(50).mean()

    bases, AR, BR, CR = [], [], [], []
    for t in stocks:
        r = scan(t, px[px["ticker"] == t].set_index("date").sort_index(), spy_w, spy_ok, start)
        if r is None:
            continue
        bases.append(r[0]); AR += r[1]; BR += r[2]; CR += r[3]
    B = pd.concat(bases, ignore_index=True)
    U = B.groupby("date")[[f"f{k}" for k in H]].mean()
    U.columns = [f"u{k}" for k in H]
    B = attach_univ(B, U)
    Adf, Bdf, Cdf = (attach_univ(pd.DataFrame(z), U) for z in (AR, BR, CR))

    print("底固めからの上抜け（SB-1.0）の検証｜%s｜期間 %s〜%s｜銘柄 %d｜A %d回（%d銘柄）｜B %d回"
          % (a.set, B["date"].min().date(), B["date"].max().date(), B["ticker"].nunique(), len(Adf), Adf["ticker"].nunique(), len(Bdf)))
    R = {"set": a.set, "period": [str(B["date"].min().date()), str(B["date"].max().date())], "tickers": int(B["ticker"].nunique()), "rows": [], "sims": []}
    add = lambda name, X: R["rows"].append(show(line(name, X)))
    add("基準：全銘柄・全日", B)
    add("  地合い良（SPY>50日線）", B[B.ok == True])   # noqa: E712
    add("  地合い悪", B[B.ok == False])                 # noqa: E712
    add("基準：底固め（ステージ1）の全日", B[B.stage == 1])
    add("週足の確定を待つ（週末の終値）", Cdf)
    add("A 上抜けた日（すべて）", Adf)
    add("  地合い良", Adf[Adf.ok == True])   # noqa: E712
    add("  地合い悪", Adf[Adf.ok == False])  # noqa: E712
    add("  出来高2倍以上", Adf[Adf.rvol >= 2])
    add("  出来高1.5倍以上", Adf[Adf.rvol >= 1.5])
    add("  出来高1.5倍未満", Adf[Adf.rvol < 1.5])
    add("  上抜け間近（1B）から", Adf[Adf["sub"] == "1B"])
    add("  1A・1から", Adf[Adf["sub"] != "1B"])
    add("  市場比の強さが改善中", Adf[Adf.mrs_up])
    add("  市場比の強さが改善していない", Adf[~Adf.mrs_up])
    add("  30週線が上向き（4週で0%以上）", Adf[Adf.slope >= 0])
    add("  30週線がまだ下向き", Adf[Adf.slope < 0])
    add("  線から5%以内で引けた", Adf[Adf.over_pct <= 5])
    add("  線から5%超で引けた", Adf[Adf.over_pct > 5])
    add("  底固め6週以上（ステージ1に入ってから）", Adf[Adf.base_wk >= 6])
    add("  底固め6週未満", Adf[Adf.base_wk < 6])
    add("  底固め6週以上かつ市場比の強さが改善中", Adf[(Adf.base_wk >= 6) & Adf.mrs_up])
    add("  初回（前の上抜けから40日超）", Adf[~Adf.repeat])
    early = Adf[~Adf.last_day & Adf.week_complete]
    add("  週の最後の日より前に出た", early)
    add("    うち週足で確定した", early[early.confirmed])
    add("    うち週足で確定しなかった", early[~early.confirmed])
    add("  その後40営業日に失敗した上抜け", Adf[Adf.b_state == "failed"])
    add("B 線まで押して切り返した日", Bdf)
    if len(Bdf):
        add("  地合い良", Bdf[Bdf.ok == True])   # noqa: E712
        add("  地合い悪", Bdf[Bdf.ok == False])  # noqa: E712
        add("  Aが底固め6週以上", Bdf[Bdf.a_base_wk >= 6])
        add("  Aが底固め6週未満", Bdf[Bdf.a_base_wk < 6])
    for name, X, col in (("A（線の3%下で損切り・21日）", Adf, "R_a"), ("A 地合い良", Adf[Adf.ok == True], "R_a"), ("A 地合い悪", Adf[Adf.ok == False], "R_a"),   # noqa: E712
                         ("A（63日・3倍）", Adf, "R_a63"),
                         ("B（押しの安値の1%下・21日）", Bdf, "R"), ("B 地合い良", Bdf[Bdf.ok == True] if len(Bdf) else Bdf, "R"),   # noqa: E712
                         ("B 地合い悪", Bdf[Bdf.ok == False] if len(Bdf) else Bdf, "R"), ("B（63日・3倍）", Bdf, "R63")):   # noqa: E712
        s = simline(name, X, col)
        if s:
            R["sims"].append(s)
    closed = Adf[Adf.b_state != "open"]
    R["after_a"] = closed["b_state"].value_counts(normalize=True).mul(100).round(1).to_dict()
    print("A のあとの40営業日（%）：", R["after_a"])
    wc = Adf[Adf.week_complete]
    R["a_stats"] = {"n": len(Adf), "before_last_day_pct": round(100 * (~wc.last_day).mean(), 1),
                    "early_not_confirmed_pct": round(100 * (~early.confirmed).mean(), 1) if len(early) else None,
                    "early_not_confirmed_f5": round(100 * early[~early.confirmed].f5.mean(), 2) if len(early) else None,
                    "median_over_pct": round(Adf.over_pct.median(), 1), "median_rvol": round(Adf.rvol.median(), 2),
                    "rvol2_pct": round(100 * (Adf.rvol >= 2).mean(), 1), "short_base_pct": round(100 * (Adf.base_wk < 6).mean(), 1),
                    "rs_not_up_pct": round(100 * (~Adf.mrs_up).mean(), 1), "confirm_weeks": len(Cdf),
                    "by_year": {int(k): int(v) for k, v in Adf.groupby(Adf["date"].dt.year).size().items()}}
    print(json.dumps(R["a_stats"], ensure_ascii=False))
    if len(Bdf):
        R["b_stats"] = {"n": len(Bdf), "median_days_from_a": float(Bdf.days_from_a.median()), "median_risk_pct": round(Bdf.risk_pct.median(), 1)}
        print(json.dumps(R["b_stats"], ensure_ascii=False))
    if a.set == "etf":
        for t in ("SOXX", "SMH", "QQQ", "SPY", "XLK"):
            X, Y = Adf[Adf.ticker == t].dropna(subset=["f63"]), B[B.ticker == t].dropna(subset=["f63"])
            if len(X):
                print("  %-4s A %2d回｜63日後 平均%+.2f%% プラス%d回（%.1f%%）｜基準 平均%+.2f%% 勝率%.1f%%"
                      % (t, len(X), 100 * X.f63.mean(), (X.f63 > 0).sum(), 100 * (X.f63 > 0).mean(), 100 * Y.f63.mean(), 100 * (Y.f63 > 0).mean()))
    if a.out:
        Adf.to_csv(a.out + "_A.csv", index=False)
        Bdf.to_csv(a.out + "_B.csv", index=False)
        json.dump(R, open(a.out + ".json", "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    main()
