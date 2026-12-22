"""米国（NYSE）の休場日・週の最後の取引日・四半期の配当落ち日。規則で決まるものだけで、毎年の手入れは要らない（臨時の休場は入らない）。
1998年からの SPY の取引日と、臨時の休場を除いて全部一致（2026-12-22 に確認）。
同じファイルを market-data と semis-data の両方に置いている（直すときは両方を直す）。
"""
from datetime import date, datetime, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo


def _easter(y):
    """復活祭の日付（グレゴリオ暦）。聖金曜日（休場）を求めるために使う。"""
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    mo, da = divmod(h + m - 7 * n + 114, 31)
    return date(y, mo, da + 1)


@lru_cache(maxsize=None)
def nyse_holidays(y):
    """NYSE が一日休みになる平日（その年の分）。土曜に当たる祝日は前の金曜、日曜に当たる祝日は次の月曜に振り替える（元日が土曜の年だけは振り替えない）。"""
    def nth(mo, wd, k):                                    # その月の k 回目の曜日（k=-1 は最後）
        if k > 0:
            f = date(y, mo, 1)
            return f + timedelta(days=(wd - f.weekday()) % 7 + 7 * (k - 1))
        e = (date(y, mo + 1, 1) if mo < 12 else date(y + 1, 1, 1)) - timedelta(days=1)
        return e - timedelta(days=(e.weekday() - wd) % 7)

    def observed(d):
        return d - timedelta(days=1) if d.weekday() == 5 else d + timedelta(days=1) if d.weekday() == 6 else d
    out = {nth(1, 0, 3), nth(2, 0, 3), _easter(y) - timedelta(days=2), nth(5, 0, -1), nth(9, 0, 1), nth(11, 3, 4),
           observed(date(y, 7, 4)), observed(date(y, 12, 25))}
    ny = date(y, 1, 1)
    if ny.weekday() != 5:
        out.add(observed(ny))
    if y >= 2022:
        out.add(observed(date(y, 6, 19)))
    return frozenset(out)


def is_session(d):
    """米国の取引日か（規則で決まる休場日だけを見る）。"""
    return d.weekday() < 5 and d not in nyse_holidays(d.year)


def week_done(ts):
    """その日が、その週（月〜金）の最後の取引日か。金曜が休場の週は木曜で True になる（2026-12-22。それまでは金曜だけを見ていた）。"""
    d = ts.date() if isinstance(ts, datetime) else ts   # pandas の Timestamp も datetime
    return not any(is_session(d + timedelta(days=k)) for k in range(1, 5 - d.weekday()))


def quarter_exdiv_days(y, mo):
    """3・6・9・12月の配当落ち日の規則：(SPY の日, 業種ETF・QQQ の日)＝(第3金曜。休場なら前の取引日, 第3金曜の次の取引日)。2020年以降の実績と一致。"""
    f = date(y, mo, 1)
    fri = f + timedelta(days=(4 - f.weekday()) % 7 + 14)
    a, b = fri, fri + timedelta(days=1)
    while not is_session(a):
        a -= timedelta(days=1)
    while not is_session(b):
        b += timedelta(days=1)
    return a, b


def expected_session(now=None):
    """いま終値が出ているはずの、いちばん新しい取引日（米国東部 16:20 を過ぎていればその日）。データ更新の待ち合わせに使う。"""
    now = now or datetime.now(ZoneInfo("America/New_York"))
    d = now.date()
    if now.hour * 60 + now.minute < 16 * 60 + 20:
        d -= timedelta(days=1)
    while not is_session(d):
        d -= timedelta(days=1)
    return d
