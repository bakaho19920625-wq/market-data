"""history/ の道具の自己点検（Yahoo に接続しない。作りものの入力で決まりどおりに動くかを確かめる）。
  python history/selftest.py
fetch_history.yml の最初でも実行する（壊れたまま何時間も取得しないため）。"""
import json
import os
import sys
import tempfile

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_universe as bu  # noqa: E402
import fetch_history as fh  # noqa: E402
import merge_check as mc  # noqa: E402
from hist_common import COLUMNS, clean_one, exclude_reason, stage2, to_long, yahoo_symbol  # noqa: E402

DAYS = pd.bdate_range("2024-01-02", periods=300)


def wide(tickers, days=DAYS, price=50.0, volume=1_000_000, by_ticker=True):
    """yfinance が返す横長の表のまねをする。"""
    if not tickers:
        return pd.DataFrame()
    cols = {}
    for k, t in enumerate(tickers):
        base = price + k + np.sin(np.arange(len(days)) / 9.0)
        for f, v in (("Open", base), ("High", base + 1), ("Low", base - 1), ("Close", base + 0.123456), ("Adj Close", base * 0.9), ("Volume", np.full(len(days), volume))):
            cols[(t, f) if by_ticker else (f, t)] = v
    df = pd.DataFrame(cols, index=days)
    df.columns = pd.MultiIndex.from_tuples(df.columns)
    return df


def test_rules():
    keep = [("AAPL", "Apple Inc. - Common Stock", "N", "N", "nasdaq"),
            ("BRK.B", "Berkshire Hathaway Inc. Common Stock", "N", "N", "other"),
            ("TSM", "Taiwan Semiconductor Manufacturing Company Ltd. American Depositary Shares (each representing the right to receive five shares)", "N", "N", "other"),
            ("KOF", "Coca Cola Femsa S.A.B. de C.V.  American Depositary Shares, each representing 10 units", "N", "N", "other"),
            ("EPD", "Enterprise Products Partners L.P. Common Units", "N", "N", "other"),
            ("GOOGL", "Alphabet Inc. - Class A Common Stock", "N", "N", "nasdaq")]
    drop = [("ZVZZT", "NASDAQ TEST STOCK", "N", "Y", "nasdaq", "test"),
            ("QQQ", "Invesco QQQ Trust, Series 1", "Y", "N", "nasdaq", "etf"),
            ("ABR$D", "Arbor Realty Trust 6.375% Series D Cumulative Redeemable Preferred Stock", "N", "N", "other", "symbol_form"),
            ("AAC.U", "Ares Acquisition Corporation III Units, each consisting of one Class A ordinary share", "N", "N", "other", "unit"),
            ("AACBR", "Artius II Acquisition Inc. - Rights", "N", "N", "nasdaq", "right"),
            ("ABCDW", "Example Corp - Warrant", "N", "N", "nasdaq", "warrant"),
            ("FITBI", "Fifth Third Bancorp - Depositary Shares", "N", "N", "nasdaq", "preferred"),
            ("XYZ", "Example Municipal Income Fund, Inc. Common Stock", "N", "N", "other", "fund"),
            ("ABCL", "Example Corp - 6.25% Senior Notes due 2030", "N", "N", "nasdaq", "debt")]
    for s, n, e, t, x in keep:
        assert exclude_reason(s, n, e, t, x) is None, (s, exclude_reason(s, n, e, t, x))
    for s, n, e, t, x, why in drop:
        assert exclude_reason(s, n, e, t, x) == why, (s, exclude_reason(s, n, e, t, x), why)
    assert yahoo_symbol("BRK.B") == "BRK-B"


def test_universe():
    nq = "Symbol|Security Name|Market Category|Test Issue|Financial Status|Round Lot Size|ETF|NextShares\n" \
         "AAPL|Apple Inc. - Common Stock|Q|N|N|100|N|N\nNA|Nano Labs Ltd - Class A Ordinary Shares|G|N|N|100|N|N\n" \
         "QQQ|Invesco QQQ Trust, Series 1|G|N|N|100|Y|N\nZVZZT|NASDAQ TEST STOCK|G|Y|N|100|N|N\nFile Creation Time: 1228202616:01|||||||\n"
    ot = "ACT Symbol|Security Name|Exchange|CQS Symbol|ETF|Round Lot Size|Test Issue|NASDAQ Symbol\n" \
         "BRK.B|Berkshire Hathaway Inc. Common Stock|N|BRK.B|N|100|N|BRK.B\nABR$D|Arbor Realty Trust 6.375% Preferred Stock|N|ABRpD|N|100|N|ABR-D\n" \
         "SPY|SPDR S&P 500|P|SPY|Y|100|N|SPY\nZZZ|Zed Corp Common Stock|N|ZZZ|N|100|N|ZZZ\nFile Creation Time: 1228202616:01|||||||\n"
    a, created, has_etf = bu.parse_listing(nq, "Q")
    b, _, _ = bu.parse_listing(ot)
    assert created == "1228202616:01" and has_etf and list(a["symbol"]) == ["AAPL", "NA", "QQQ", "ZVZZT"]      # 「NA」を欠損にしない
    uni, exc = bu.build(pd.concat([a, b], ignore_index=True), ["^GSPC", "SPY", "AAPL"], shards=2)
    assert list(uni["ticker"]) == ["AAPL", "BRK-B", "NA", "ZZZ", "^GSPC", "SPY"], list(uni["ticker"])
    assert dict(zip(uni["ticker"], uni["pinned"])) == {"AAPL": True, "BRK-B": False, "NA": False, "ZZZ": False, "^GSPC": True, "SPY": True}
    assert list(uni["shard"]) == [0, 0, 1, 1, 0, 0] and set(exc["reason"]) == {"etf", "test", "symbol_form"}
    uni2, _ = bu.build(pd.concat([a, b], ignore_index=True), ["SPY", "ZZZ"], shards=2, limit=1)
    assert list(uni2["ticker"]) == ["AAPL", "ZZZ", "SPY"], list(uni2["ticker"])                                 # 先頭1銘柄＋pinned
    uni3, _ = bu.build(pd.concat([a, b], ignore_index=True), ["SPY"], shards=8, only=["NA", "SPY"])
    assert list(uni3["ticker"]) == ["NA", "SPY"] and set(uni3["shard"]) == {0}


def test_clean():
    for by_ticker in (True, False):
        got, st = to_long(wide(["AAA", "BBB"], by_ticker=by_ticker), ["AAA", "BBB", "CCC"])
        assert set(got) == {"AAA", "BBB"} and list(got["AAA"].columns) == ["date"] + COLUMNS[2:]
    w = wide(["AAA"])
    w.loc[DAYS[5], ("AAA", "Close")] = np.nan          # 終値が空の行は捨てる
    w.loc[DAYS[6], ("AAA", "Close")] = 0.0             # 終値が0以下の行も捨てる
    w = pd.concat([w, w.iloc[[10]]])                   # 同じ日が2回
    old = wide(["AAA"], days=pd.bdate_range("1994-12-01", periods=5))
    one, st = clean_one(pd.concat([old, w])["AAA"])
    assert st == {"no_close": 2, "dups": 1} and len(one) == 298 and one["date"].min() == "2024-01-02", (st, len(one))
    assert one["date"].is_monotonic_increasing and one["close"].iloc[0] == round(50.0 + 0.123456, 4) and str(one["volume"].dtype) == "int64"
    assert stage2(to_long(wide(["A"], volume=200_000), ["A"])[0]["A"])[:2] == (True, "")                # 50ドル×20万株＝1,000万ドル
    assert stage2(to_long(wide(["A"], volume=50_000), ["A"])[0]["A"])[:2] == (False, "illiquid")        # 250万ドル
    assert stage2(to_long(wide(["A"], days=DAYS[:30]), ["A"])[0]["A"])[:2] == (False, "short")


def test_fetch():
    calls, slept = [], []
    universe = [f"T{i:02d}" for i in range(45)] + ["^IDX", "THIN", "GONE", "LATE"]

    def fake(batch, start):
        calls.append(list(batch))
        n = len(calls)
        if n == 2:
            raise RuntimeError("一時的な失敗")                 # 2回目の問い合わせは例外 → 取り直す
        if n == 4:
            return wide([])                                     # 全部空で返る（制限のまね）→ 取り直す
        have = [t for t in batch if t != "GONE" and not (t == "LATE" and sum("LATE" in c for c in calls) < 2)]
        return wide(have, volume=50_000 if "THIN" in have else 1_000_000) if have else wide([])

    data, rec = fh.run(universe, pinned={"^IDX"}, download_fn=fake, sleep_fn=slept.append, clock=lambda: 0.0)
    assert rec["requested"] == 49 and rec["failed"] == ["GONE"] and rec["not_attempted"] == [], rec
    assert rec["recovered_on_second_try"] == 1 and "LATE" in set(data["ticker"]) and rec["retries"] == 2, rec
    assert "^IDX" in set(data["ticker"]) and calls[0] == ["^IDX"]                                              # 指数は1銘柄ずつ、必ず保存
    assert set(rec["dropped"]) >= {"THIN"} and rec["dropped"]["THIN"]["reason"] == "illiquid"
    assert 30 in slept and 60 in slept and list(data.columns) == COLUMNS and not data.duplicated(["ticker", "date"]).any()
    ticks = iter(range(0, 10**6, 100))
    data, rec = fh.run([f"T{i:02d}" for i in range(60)], set(), download_fn=lambda b, s: wide(b), sleep_fn=lambda s: None,
                       clock=lambda: float(next(ticks)), budget_sec=250)
    assert rec["not_attempted"] and rec["kept"] + len(rec["not_attempted"]) == 60, rec                         # 制限時間で止まり、残りは未着手


def run_merge(tmp, shards, uni, extra=(), data=None, prev=None):
    sd, ud, out = (os.path.join(tmp, d) for d in ("shards", "uni", "out"))
    for d in (sd, ud, out):
        os.makedirs(d, exist_ok=True)
    for i, (df, rec) in enumerate(shards):
        df.to_csv(os.path.join(sd, f"prices_shard_{i}.csv.gz"), index=False, compression="gzip")
        json.dump({**rec, "shard": i, "yfinance_version": "test"}, open(os.path.join(sd, f"shard_{i}.json"), "w"))
    uni.to_csv(os.path.join(ud, "universe.csv"), index=False)
    argv = ["merge_check.py", "--shards-dir", sd, "--universe-dir", ud, "--out", out, "--expected-session", DAYS[-1].strftime("%Y-%m-%d"), *extra]
    if data is not None:
        dd = os.path.join(tmp, "data")
        os.makedirs(dd, exist_ok=True)
        data.to_csv(os.path.join(dd, "prices_sp500.csv.gz"), index=False, compression="gzip")
        argv += ["--data-dir", dd]
    if prev:
        argv += ["--prev-dir", prev]
    old, code = sys.argv, 0
    sys.argv = argv
    try:
        mc.main()
    except SystemExit as e:
        code = 0 if e.code in (None, 0) else 1
    finally:
        sys.argv = old
    return code, json.load(open(os.path.join(out, "manifest.json"))), out


def test_merge():
    quiet = lambda b, s: wide(b)                                                                                 # noqa: E731
    names = ["AAA", "BBB", "CCC", "DDD", "SPY"]
    uni = pd.DataFrame({"ticker": names, "symbol": names, "name": "", "exchange": "", "pinned": [False] * 4 + [True], "shard": [0, 0, 1, 1, 0]})
    parts = [fh.run(list(uni[uni.shard == i].ticker), {"SPY"}, download_fn=quiet, sleep_fn=lambda s: None, clock=lambda: 0.0) for i in (0, 1)]
    sp = pd.concat([d for d, _ in parts])[["date", "ticker", "close"]]
    sp = sp[sp.ticker.isin(["AAA", "CCC"])]

    with tempfile.TemporaryDirectory() as tmp:                                                                  # 全部そろっている → 合格
        code, man, out = run_merge(tmp, parts, uni, extra=["--max-rows-per-file", "700"], data=sp)
        assert code == 0 and man["passed"], man["checks"]
        assert man["counts"]["kept"] == 5 and man["rows"] == 1500 and len(man["files"]) == 3 and man["checks"]["crosscheck_match_pct"]["compared_tickers"] == 2
        back = pd.concat(mc.read_prices(os.path.join(out, f["name"])) for f in man["files"])
        assert len(back) == 1500 and all(man["tickers"][t]["rows"] == 300 for t in names)
        assert all(set(mc.read_prices(os.path.join(out, man["tickers"][t]["file"])).ticker) >= {t} for t in names)
        assert os.path.exists(os.path.join(out, "README.md")) and os.path.exists(os.path.join(out, "anomalies.csv"))

    def broken(change, **kw):
        d0, r0 = parts[0]
        d0, r0 = change(d0.copy(), dict(r0))
        with tempfile.TemporaryDirectory() as tmp:
            return run_merge(tmp, [(d0, r0), parts[1]], uni, data=kw.get("data", sp), extra=kw.get("extra", ()))[:2]

    def fails(code, man, key):
        assert code == 1 and not man["passed"] and [k for k, c in man["checks"].items() if not c["pass"]] == [key], man["checks"]

    fails(*broken(lambda d, r: (pd.concat([d, d.iloc[[3]]]), r)), "duplicates")
    fails(*broken(lambda d, r: (d.assign(low=d.low.where(d.index != 7, d.high + 5)), r)), "impossible_values")
    fails(*broken(lambda d, r: (d.assign(volume=d.volume.where(d.index != 7, -1)), r)), "impossible_values")
    fails(*broken(lambda d, r: (d[~((d.ticker == "SPY") & d.date.between("2024-03-04", "2024-03-15"))], r)), "spy_max_gap_days")
    fails(*broken(lambda d, r: (d[d.ticker != "AAA"], {**r, "failed": ["AAA"]})), "ok_pct")
    fails(*broken(lambda d, r: (d.assign(close=d.close.where(d.ticker != "AAA", d.close * 2)), r)), "crosscheck_match_pct")      # 分割の調整が食い違った銘柄
    fails(*broken(lambda d, r: (d, r), extra=["--max-total-mb", "0.001", "--max-file-mb", "1"]), "total_mb")
    code, man = broken(lambda d, r: (d[d.date <= "2024-12-31"], r))                                             # 最後の日付が古い（全銘柄ではないので last_date は合格のまま）
    assert code == 0, man["checks"]
    with tempfile.TemporaryDirectory() as tmp:                                                                  # 全銘柄の最後の日付が古い → 不合格
        old = [(d[d.date < DAYS[-1].strftime("%Y-%m-%d")], r) for d, r in parts]
        code, man, _ = run_merge(tmp, old, uni, data=sp)
        fails(code, man, "last_date")
    code, man = broken(lambda d, r: (pd.concat([d, d.iloc[[3]]]), r), extra=["--trial"])                        # お試しは止めずに記録だけ
    assert code == 0 and not man["passed"] and man["mode"] == "trial"
    jump = broken(lambda d, r: (d.assign(close=d.close.where(~((d.ticker == "BBB") & (d.date >= "2024-06-03")), d.close * 3),
                                         high=d.high.where(~((d.ticker == "BBB") & (d.date >= "2024-06-03")), d.high * 3)), r))
    assert jump[0] == 0 and jump[1]["counts"]["anomalies"] == 1                                                 # 急な動きは止めずに書き出す
    code, man = broken(lambda d, r: (pd.concat([d, d[d.ticker == "AAA"].tail(1).assign(date="2099-01-01")]), r))
    assert code == 0 and man["rows_trimmed_after_expected_session"] == 1 and man["last_date"] == DAYS[-1].strftime("%Y-%m-%d")

    with tempfile.TemporaryDirectory() as t1, tempfile.TemporaryDirectory() as t2:                              # 失敗分だけ取り直す
        d0, r0 = parts[0]
        code, man1, prev = run_merge(t1, [(d0[d0.ticker != "AAA"], {**r0, "failed": ["AAA"]}), parts[1]], uni, data=sp, extra=["--trial"])
        assert man1["tickers_failed"] == ["AAA"] and "AAA" not in man1["tickers"]
        uni_retry = uni[uni.ticker == "AAA"].assign(shard=0)
        retry = fh.run(["AAA"], set(), download_fn=quiet, sleep_fn=lambda s: None, clock=lambda: 0.0)
        code, man2, _ = run_merge(t2, [retry], uni_retry, data=sp, prev=prev)
        assert code == 0 and man2["passed"] and man2["mode"] == "only_failed" and man2["tickers_failed"] == [], man2["checks"]
        assert man2["counts"] == {**man2["counts"], "requested": 5, "ok": 5, "kept": 5} and man2["rows"] == 1500


if __name__ == "__main__":
    tests = [test_rules, test_universe, test_clean, test_fetch, test_merge]
    for t in tests:
        t()
        print("ok", t.__name__)
    print(f"自己点検 {len(tests)} 件すべて合格")
