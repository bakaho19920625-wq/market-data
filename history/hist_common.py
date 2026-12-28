"""長期データ（history ブランチ）づくりで共通に使う決まりと小さな道具。

列の形は semis-data の prices_max.csv.gz と同じ：
date, ticker, open, high, low, close, adj_close, volume
（close＝株式分割は調整済み・配当は未調整、adj_close＝配当込み。Yahoo Finance 非公式）
"""
import re

import pandas as pd

START = "1995-01-01"          # 取り始める日
COLUMNS = ["date", "ticker", "open", "high", "low", "close", "adj_close", "volume"]
PRICE_COLS = ["open", "high", "low", "close", "adj_close"]
FIELDS = {"Open": "open", "High": "high", "Low": "low", "Close": "close", "Adj Close": "adj_close", "Volume": "volume"}

# 2段目（保存する銘柄）：期間中に一度でも、50日間の売買代金（終値×出来高）の中央値が1日500万ドル以上
LIQ_WINDOW = 50
LIQ_MIN_USD = 5_000_000

# 1日でこれを超えて動いた日は anomalies.csv に書き出す（削除はしない）
JUMP_PCT = 0.60


# ---------- 1段目：一覧から除く決まり ----------
# 名前の「種類」の部分（Nasdaq の一覧は「会社名 - 種類」。ほかの取引所は名前の全体）に当てる
# 「When-Issued」（発行前の取引）は名前では除かない：上場後も名前に残っている銘柄がある（CEG、SNDK。2026-12 の一覧）
_NAME_RULES = [
    ("test", re.compile(r"\btest (stock|issue|security|symbol)\b|nasdaq test", re.I)),
    ("warrant", re.compile(r"\bwarrants?\b", re.I)),
    ("right", re.compile(r"\brights?\b", re.I)),
    ("preferred", re.compile(r"preferred|\bpreference\b", re.I)),
    ("debt", re.compile(r"\bnotes?\b|debentures?|\bbonds?\b", re.I)),
    ("fund", re.compile(r"\bETFs?\b|\bETNs?\b|exchange[- ]traded|\bfunds?\b", re.I)),
]
# 米国預託証券（ADR）は株式として残す。説明文に「権利」「ユニット」の語が入ることがあるので、先に見分ける
_ADS = re.compile(r"american deposit[ao]ry|\bADSs?\b|\bADRs?\b", re.I)
# 「American」の付かない預託株式は、優先株を小分けにしたもの
_DEPOSITARY = re.compile(r"deposit[ao]ry shares?", re.I)
_UNIT = re.compile(r"\bunits?\b", re.I)
# 「ユニット」でも株式として扱うもの（共同事業体の持ち分など）
_UNIT_OK = re.compile(r"common units?|limited partner|partnership|depositary units?|units? of beneficial", re.I)
_SYMBOL_NASDAQ = re.compile(r"^[A-Z]{1,5}$")
_SYMBOL_OTHER = re.compile(r"^[A-Z]{1,5}(\.[A-Z])?$")


def exclude_reason(symbol, name, etf="N", test="N", listing="nasdaq"):
    """一覧の1行を残すかどうか。除くときは理由（英字の短い名前）、残すときは None を返す。"""
    symbol, name = str(symbol).strip(), str(name).strip()
    if str(test).strip().upper() == "Y":
        return "test"
    if str(etf).strip().upper() == "Y":
        return "etf"
    pat = _SYMBOL_NASDAQ if listing == "nasdaq" else _SYMBOL_OTHER
    if not pat.match(symbol):
        return "symbol_form"          # 優先株（$）、ワラント（.WS）など、記号の形で分かるもの
    kind = name.rsplit(" - ", 1)[-1] if " - " in name else name
    if _ADS.search(kind):
        return "preferred" if re.search(r"preferred|\bpreference\b", kind, re.I) else None
    if _DEPOSITARY.search(kind):
        return "preferred"
    for reason, rx in _NAME_RULES:
        if rx.search(kind):
            return reason
    if _UNIT.search(kind) and not _UNIT_OK.search(kind):
        return "unit"
    if "." in symbol and symbol.rsplit(".", 1)[-1] in ("U", "W", "R"):
        return "symbol_suffix"        # 名前で分からなかったユニット・ワラント・権利
    return None


def yahoo_symbol(symbol):
    """取引所の表記を Yahoo の表記にする（BRK.B → BRK-B）。"""
    return str(symbol).strip().upper().replace(".", "-")


# ---------- Yahoo の表を、1行＝1銘柄1日の形にする ----------
def _wide_by_ticker(df):
    """列が（銘柄, 項目）でも（項目, 銘柄）でも、（銘柄, 項目）にそろえる。"""
    if not isinstance(df.columns, pd.MultiIndex):
        return df
    if set(df.columns.get_level_values(0)) <= set(FIELDS):
        return df.swaplevel(axis=1)
    return df


def clean_one(sub):
    """1銘柄分の表を整える。戻り値：(整えた表, {'no_close': 終値が無くて捨てた行数, 'dups': 重複で捨てた行数})。"""
    stats = {"no_close": 0, "dups": 0}
    sub = sub.rename(columns=FIELDS)
    if "close" not in sub.columns:
        return pd.DataFrame(columns=COLUMNS[:1] + COLUMNS[2:]), stats
    keep = [c for c in PRICE_COLS + ["volume"] if c in sub.columns]
    sub = sub[keep].copy()
    for c in keep:
        sub[c] = pd.to_numeric(sub[c], errors="coerce")
    bad = sub["close"].isna() | (sub["close"] <= 0)
    stats["no_close"] = int((bad & sub.notna().any(axis=1)).sum())
    sub = sub[~bad]
    if sub.empty:
        return pd.DataFrame(columns=COLUMNS[:1] + COLUMNS[2:]), stats
    idx = pd.to_datetime(sub.index)
    if getattr(idx, "tz", None) is not None:
        idx = idx.tz_localize(None)
    sub.index = idx.strftime("%Y-%m-%d")
    sub = sub[sub.index >= START]
    n = len(sub)
    sub = sub[~sub.index.duplicated(keep="last")].sort_index()
    stats["dups"] = n - len(sub)
    for c in PRICE_COLS:
        if c not in sub.columns:
            sub[c] = float("nan")
        sub[c] = sub[c].round(4)
    sub["volume"] = sub["volume"].fillna(0).round().astype("int64") if "volume" in sub.columns else 0
    sub.index.name = "date"
    return sub.reset_index()[["date"] + PRICE_COLS + ["volume"]], stats


def to_long(df, tickers):
    """yfinance の横長の表を {銘柄: 整えた表} にする。データの無い銘柄は入らない。"""
    out, stats = {}, {"no_close": 0, "dups": 0}
    if df is None or len(df) == 0:
        return out, stats
    df = _wide_by_ticker(df)
    if isinstance(df.columns, pd.MultiIndex):
        have = set(df.columns.get_level_values(0))
        parts = [(t, df[t]) for t in tickers if t in have]
    elif len(tickers) == 1:
        parts = [(tickers[0], df)]
    else:
        parts = []
    for t, sub in parts:
        one, st = clean_one(sub)
        for k in stats:
            stats[k] += st[k]
        if not one.empty:
            out[t] = one
    return out, stats


# ---------- 2段目：保存する銘柄 ----------
def liquidity_peak(frame):
    """50日間の売買代金（終値×出来高）の中央値の、期間中の最大値。50日に満たなければ None。"""
    if len(frame) < LIQ_WINDOW:
        return None
    dollar = frame["close"].astype("float64") * frame["volume"].astype("float64")
    med = dollar.rolling(LIQ_WINDOW, min_periods=LIQ_WINDOW).median()
    peak = med.max()
    return None if pd.isna(peak) else float(peak)


def stage2(frame):
    """保存するかどうか。戻り値：(保存するか, 理由, 最大値)。"""
    peak = liquidity_peak(frame)
    if peak is None:
        return False, "short", None            # 50営業日に満たない（上場したばかり）
    if peak < LIQ_MIN_USD:
        return False, "illiquid", peak
    return True, "", peak
