#!/usr/bin/env python3
"""押し目待ち（追補11 F14、PB-1.0）の検証。

analyze.py の pb_scan（毎朝の解析と同じ関数）で過去の日足をたどり、合図のあとの成績を数える。
閾値を変えたいとき・件数がたまったときは、これを実行して 11_Addendum_v4.10_PullbackWatch.txt の「検証」と
analyze.py の PB_VALIDATION を同じ数字に直す。

使い方：
  git clone --depth 1 -b data https://github.com/bakaho19920625-wq/market-data.git /home/claude/mkt
  python3 tools/pullback_backtest.py --data /home/claude/mkt [--ma10 sma|ema] [--list TICKER,TICKER]

入力：prices_daily.csv.gz（監視銘柄、約3年）と prices_sp500.csv.gz（S&P500 のいまの構成銘柄、約2年）。指数・ETF は除く。
出力：基準（全銘柄・全日）／急騰の最後の日に買う／監視期間のどの日でも／R1〜R3 の合図の日。
      5・10・21営業日後の平均と勝率（合図の日の終値から）、地合い別（SPY が50日線の上か下か）、
      模擬売買（翌日の始値で買い、押し目の安値の1%下で損切り、損切り幅の2倍で利益確定、どちらにも届かなければ21営業日で手じまい）。

読むときの注意：
- いまの構成銘柄で過去を数えている（生存者バイアス。基準も合図も同じだけ良く見える）。
- 同じ日に複数の銘柄で合図が出るので、件数ほどの独立した標本はない。
- 期間は約3年（S&P500 は約2年）で、上昇相場が中心。
"""
import argparse
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import analyze as A  # noqa: E402

H = (5, 10, 21)


def line(name, X):
    X = X.dropna(subset=["f21"])
    if X.empty:
        return "%-26s n=0" % name
    return ("%-26s n=%6d｜5日後 平均%+5.2f%% 勝率%4.1f%%｜10日後 %+5.2f%% %4.1f%%｜21日後 平均%+5.2f%% 中央%+5.2f%% 勝率%4.1f%%"
            % (name, len(X), 100 * X.f5.mean(), 100 * (X.f5 > 0).mean(), 100 * X.f10.mean(), 100 * (X.f10 > 0).mean(),
               100 * X.f21.mean(), 100 * X.f21.median(), 100 * (X.f21 > 0).mean()))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, help="data ブランチのクローン（prices_daily.csv.gz と prices_sp500.csv.gz がある場所）")
    ap.add_argument("--tickers", default=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tickers.txt"))
    ap.add_argument("--ma10", default="sma", choices=["sma", "ema"], help="10日線の種類（既定は解析と同じ単純移動平均）")
    ap.add_argument("--list", default="", help="この銘柄の過去の合図を並べる（カンマ区切り）")
    a = ap.parse_args()

    uni = A.load_prices(os.path.join(a.data, "prices_daily.csv.gz"))
    sp = A.load_prices(os.path.join(a.data, "prices_sp500.csv.gz"))
    groups = A.parse_universe_groups(a.tickers)
    px = pd.concat([uni] + ([sp[~sp["ticker"].isin(set(uni["ticker"]))]] if sp is not None else []), ignore_index=True)
    watch = {t for t in uni["ticker"].unique() if A.is_stock_group(groups.get(t, "")) or A.PB_EXTRA_GROUP in groups.get(t, "")}
    stocks = sorted(watch | (set(sp["ticker"].unique()) if sp is not None else set()))
    spy = uni[uni["ticker"] == A.BENCH].set_index("date")["close"].sort_index()
    spy_ok = spy > spy.rolling(50).mean()

    base, chase, anyday, sig = [], [], [], []
    by = {t: g.sort_values("date").set_index("date") for t, g in px[px["ticker"].isin(stocks)].groupby("ticker")}
    for t in stocks:
        x = by.get(t)
        if x is None:
            continue
        x = x.dropna(subset=["high", "low", "close"])
        if len(x) <= A.PB["min_history"] + 30:
            continue
        o, h, l, c, v = (x[k].values.astype(float) for k in ("open", "high", "low", "close", "volume"))
        n, idx = len(c), x.index
        ok = spy_ok.reindex(idx).values
        fwd = {k: np.concatenate([c[k:] / c[:-k] - 1, np.full(k, np.nan)]) for k in H}
        m = ~np.isnan(fwd[21])
        m[:A.PB["min_history"]] = False
        base.append(pd.DataFrame({"f5": fwd[5][m], "f10": fwd[10][m], "f21": fwd[21][m], "ok": ok[m]}))
        sc = A.pb_scan(o, h, l, c, v, ma10=a.ma10)
        for ep in sc["episodes"]:
            j = ep["last_surge"]
            chase.append({"ticker": t, "date": idx[j], "f5": fwd[5][j], "f10": fwd[10][j], "f21": fwd[21][j], "ok": ok[j]})
            stop_at = ep["next"] if ep["next"] <= ep["end"] else ep["end"] + 1
            for k in range(j + 1, stop_at):
                anyday.append({"f5": fwd[5][k], "f10": fwd[10][k], "f21": fwd[21][k], "ok": ok[k]})
            for s in ep["signals"]:
                k = s["k"]
                res = np.nan
                if k + 1 < n:
                    ent, stop = o[k + 1], s["stop"]
                    R = ent - stop
                    if R > 0 and R / ent <= 0.15:
                        res = None
                        for q in range(k + 1, min(n, k + 22)):
                            if l[q] <= stop:
                                res = (min(o[q], stop) - ent) / R
                                break
                            if h[q] >= ent + 2 * R:
                                res = 2.0
                                break
                        if res is None:
                            res = (c[k + 21] - ent) / R if k + 21 < n else np.nan
                sig.append({"rule": s["rule"], "ticker": t, "date": idx[k], "depth_pct": round(100 * s["depth"], 1), "risk_pct": round(100 * s["risk"], 1),
                            "f5": fwd[5][k], "f10": fwd[10][k], "f21": fwd[21][k], "R": res, "ok": ok[k]})
    B, C, D, T = pd.concat(base, ignore_index=True), pd.DataFrame(chase), pd.DataFrame(anyday), pd.DataFrame(sig)

    print("押し目待ち（PB-1.0）の検証｜10日線＝%s｜期間 %s〜%s｜銘柄 %d｜急騰 %d回（%d銘柄）"
          % ("単純移動平均" if a.ma10 == "sma" else "EMA", px["date"].min().date(), px["date"].max().date(), len(base), len(C), C["ticker"].nunique()))
    for name, X in (("基準（全銘柄・全日）", B), ("急騰の最後の日に買う", C), ("監視期間のどの日でも", D)):
        print(line(name, X))
        print(line("  地合い良（SPY>50日線）", X[X.ok == True]))    # noqa: E712
        print(line("  地合い悪", X[X.ok == False]))                 # noqa: E712
    for r in ("R1", "R2", "R3"):
        X = T[T.rule == r]
        print(line("%s %s" % (r, A.PB_RULE_JA[r]), X))
        print(line("  地合い良", X[X.ok == True]))                  # noqa: E712
        print(line("  地合い悪", X[X.ok == False]))                 # noqa: E712
        Y = X.dropna(subset=["f21"])
        if len(Y):
            p = (Y.f21 > 0).mean()
            se = (p * (1 - p) / len(Y)) ** 0.5
            print("    21日後の勝率の幅（95%%）：%.1f〜%.1f%%｜合図の出た日 %d｜銘柄 %d" % (100 * (p - 1.96 * se), 100 * (p + 1.96 * se), Y["date"].nunique(), Y["ticker"].nunique()))
        for lab, Z in (("全体", X), ("地合い良", X[X.ok == True]), ("地合い悪", X[X.ok == False])):    # noqa: E712
            Z = Z.dropna(subset=["R"])
            if len(Z):
                print("    模擬売買 %s：n=%d 勝率%.1f%% 平均%+.2fR 損切り%.0f%% 2倍に到達%.0f%% 平均の損切り幅%.1f%%"
                      % (lab, len(Z), 100 * (Z.R > 0).mean(), Z.R.mean(), 100 * (Z.R <= -0.99).mean(), 100 * (Z.R >= 2).mean(), Z.risk_pct.mean()))
    print("年ごとの急騰の回数：", C.groupby(C["date"].dt.year).size().to_dict())
    if a.list:
        want = [t.strip().upper() for t in a.list.split(",") if t.strip()]
        Z = T[T["ticker"].isin(want)][["rule", "ticker", "date", "depth_pct", "risk_pct", "f21", "R"]].copy()
        Z["date"] = Z["date"].dt.strftime("%Y-%m-%d")
        Z["f21"] = (100 * Z["f21"]).round(1)
        Z["R"] = Z["R"].round(2)
        print(Z.to_string(index=False))


if __name__ == "__main__":
    main()
