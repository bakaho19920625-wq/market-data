"""検証2の集計：setups_bt.py が書き出した合図の一覧から、型ごとの成績を数える。
使い方: python3 tools/setups_backtest_report.py <tools/setups_backtest.py の --out と同じ接頭辞>
"""
import sys

import numpy as np
import pandas as pd

pre = sys.argv[1]
X = pd.read_csv(pre + "_signals.csv", parse_dates=["date"]); B = pd.read_csv(pre + "_base.csv", parse_dates=["date"])
F = pd.read_csv(pre + "_funnel.csv", index_col=0).iloc[:, 0]
JA = {"vcp": "VCP（値幅の収縮）", "cup_handle": "カップ・ウィズ・ハンドル", "flat_base": "フラットベース", "double_bottom": "ダブルボトム",
      "power_play": "パワープレイ", "pocket_pivot": "ポケットピボット", "基準_TT7": "基準：トレンド条件を満たす銘柄をいつでも"}
pd.set_option("display.width", 250, "display.max_columns", 40, "display.unicode.east_asian_width", True)


def boot(d, col, reps=2000, seed=7):
    d = d.dropna(subset=[col])
    if len(d) < 5:
        return (np.nan, np.nan)
    g = d.groupby(d["date"].dt.to_period("M"))[col].agg(["sum", "count"])
    s, c = g["sum"].values, g["count"].values
    pick = np.random.default_rng(seed).integers(0, len(s), size=(reps, len(s)))
    return tuple(np.percentile(s[pick].sum(1) / c[pick].sum(1), [2.5, 97.5]))


def line(name, d):
    v = d.dropna(subset=["f21"]); r = d.dropna(subset=["R"])
    lo, hi = boot(r, "R")
    return {"型": name, "件数": len(v), "合図の月数": v["date"].dt.to_period("M").nunique(),
            "終値から10日後%": v.f10.mean() * 100, "終値から21日後%": v.f21.mean() * 100, "同・勝率%": (v.f21 > 0).mean() * 100,
            "翌日始値から21日後%": v.g21.mean() * 100, "同・勝率%.": (v.g21 > 0).mean() * 100, "翌朝の窓%": v.gap_pct.mean(),
            "21日内に損切り線に触れた%": v.stop_touch21.mean() * 100,
            "模擬売買の件数": len(r), "模擬・勝率%": (r.R > 0).mean() * 100, "模擬・平均R": r.R.mean(), "平均Rの95%幅": f"{lo:+.2f}〜{hi:+.2f}" if lo == lo else "―",
            "損切りになった%": r.stopped.mean() * 100, "2倍に届いた%": r.hit2.mean() * 100, "損切り幅の中央値%": r.risk_open_pct.median()}


print(f"期間 {X.date.min().date()}〜{X.date.max().date()}｜合図 {len(X)}件｜基準 {len(B)}件")
print("\n=== 件数の流れ（買い場の表示 → 上抜け ／ 上抜け前に失敗） ===")
fl = {}
for k, v in F.items():
    p, t = k.split("|"); fl.setdefault(JA.get(p, p), {})[t] = int(v)
print(pd.DataFrame(fl).T.rename(columns={"new_ready": "買い場として表示", "breakout": "上抜け", "setup_failed": "上抜け前に失敗"}).fillna(0).astype(int).to_string())
rows = [line(JA[p], X[X.pattern == p]) for p in ("vcp", "cup_handle", "flat_base", "double_bottom", "power_play", "pocket_pivot") if (X.pattern == p).any()]
std = X[X.pattern.isin(["vcp", "cup_handle", "flat_base", "double_bottom"])]
rows.append(line("標準の4つの型の合計", std)); rows.append(line(JA["基準_TT7"], B))
T = pd.DataFrame(rows)
print("\n=== 型ごとの成績 ===")
print(T.round(2).to_string(index=False))
print("\n=== 条件で分けた場合（模擬売買の平均R／件数） ===")
cut = []
for name, d in (("標準の4つの型", std), ("ポケットピボット", X[X.pattern == "pocket_pivot"]), ("基準", B)):
    r = d.dropna(subset=["R"])
    if r.empty:
        continue
    row = {"対象": name, "全体": f"{r.R.mean():+.2f}／{len(r)}"}
    for lab, m in (("SPYが50日線の上", r.ok), ("SPYが50日線の下", ~r.ok)):
        row[lab] = f"{r[m].R.mean():+.2f}／{int(m.sum())}" if m.sum() else "―"
    if "rvol50" in r and name != "基準":
        for lab, m in (("出来高1.5倍以上", r.rvol50 >= 1.5), ("出来高1.5倍未満", r.rvol50 < 1.5)):
            row[lab] = f"{r[m].R.mean():+.2f}／{int(m.sum())}" if m.sum() else "―"
    if name == "標準の4つの型":
        for lab, m in (("翌朝の買値が基準線から5%以内", r.ext_pct <= 5), ("5%より上（追いかけ買い）", r.ext_pct > 5)):
            row[lab] = f"{r[m].R.mean():+.2f}／{int(m.sum())}" if m.sum() else "―"
    cut.append(row)
print(pd.DataFrame(cut).fillna("").to_string(index=False))
print("\n=== 年代で分けた場合（標準の4つの型：模擬売買の平均R／件数、基準の平均R） ===")
r, b = std.dropna(subset=["R"]), B.dropna(subset=["R"])
for lab, s, e in (("〜2009", None, "2009"), ("2010〜2019", "2010", "2019"), ("2020〜", "2020", None)):
    rs, bs = r.set_index("date").sort_index()[s:e], b.set_index("date").sort_index()[s:e]
    if len(rs):
        print(f"{lab}: 標準の型 {rs.R.mean():+.2f}R／{len(rs)}件（勝率 {(rs.R > 0).mean()*100:.0f}%）｜基準 {bs.R.mean():+.2f}R／{len(bs)}件")
print("\n=== 長く持った場合（63営業日・損切り幅の3倍で利益確定）：平均R ===")
for name, d in [(JA[p], X[X.pattern == p]) for p in ("vcp", "cup_handle", "flat_base", "double_bottom", "power_play", "pocket_pivot") if (X.pattern == p).any()] + [("基準", B)]:
    q = d.dropna(subset=["R63"])
    if len(q):
        print(f"{name}: {q.R63.mean():+.2f}R／{len(q)}件（勝率 {(q.R63 > 0).mean()*100:.0f}%）")
