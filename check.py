"""Check what happened after a chart setup, next to what normally happens.

    python check.py BTC rsi_below --tf 4h --hours 24
    python check.py ETH drop_24h --level 10 --until 2026-12-24

Needs only Python 3.9+. Candles come from Binance's public futures API, no key.
Same code as https://www.signalview.xyz/evidence. Not financial advice.
"""
from __future__ import annotations
import argparse, datetime, json, math, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

TF_H = {"1h": 1, "4h": 4, "1d": 24}
MIN_CASES = 30
WARMUP = 200
FEE_ROUND_TRIP_PCT = 0.09
FROM_MS = 1_567_900_800_000
PAGE = 1500

SETUPS: dict[str, tuple] = {
    "rsi_below": (30, 5, 50, "RSI(14) dropped below {v}"),
    "rsi_above": (70, 50, 95, "RSI(14) rose above {v}"),
    "drop_24h": (10, 1, 60, "price fell {v}% or more in 24 hours"),
    "rise_24h": (10, 1, 100, "price rose {v}% or more in 24 hours"),
    "new_high": (30, 2, 365, "price closed at a new {v}-day high"),
    "new_low": (30, 2, 365, "price closed at a new {v}-day low"),
    "down_streak": (3, 2, 12, "{v} candles in a row closed down"),
    "up_streak": (3, 2, 12, "{v} candles in a row closed up"),
    "golden_cross": (None, None, None, "the 50-bar average crossed above the 200-bar average"),
    "death_cross": (None, None, None, "the 50-bar average crossed below the 200-bar average"),
    "macd_cross_up": (None, None, None, "MACD(12,26,9) crossed above its signal line"),
    "macd_cross_down": (None, None, None, "MACD(12,26,9) crossed below its signal line"),
}

RULE = (f"verdict: 'too_few_cases' under {MIN_CASES} cases; 'higher_than_normal' or 'lower_than_normal' when "
        "the normal rate lies outside the 95% interval of the setup's rate AND the setup is on that same side "
        "of normal in both the earlier and the later half of the history; otherwise 'no_clear_difference'.")


# ---------------------------------------------------------------------------
# indicators (plain lists, None until warm)

def rsi(x: list[float], n: int = 14) -> list[Optional[float]]:
    out: list[Optional[float]] = [None] * len(x)
    if len(x) <= n:
        return out
    g = sum(max(x[i] - x[i - 1], 0.0) for i in range(1, n + 1)) / n
    d = sum(max(x[i - 1] - x[i], 0.0) for i in range(1, n + 1)) / n

    def val() -> float:
        return 100.0 if d == 0 and g > 0 else 50.0 if d == 0 else 100.0 - 100.0 / (1.0 + g / d)
    out[n] = val()
    for i in range(n + 1, len(x)):
        ch = x[i] - x[i - 1]
        g = (g * (n - 1) + max(ch, 0.0)) / n
        d = (d * (n - 1) + max(-ch, 0.0)) / n
        out[i] = val()
    return out


def sma(x: list[float], n: int) -> list[Optional[float]]:
    out: list[Optional[float]] = [None] * len(x)
    s = 0.0
    for i, v in enumerate(x):
        s += v
        if i >= n:
            s -= x[i - n]
        if i >= n - 1:
            out[i] = s / n
    return out


def ema(x: list[float], n: int) -> list[float]:
    k, out = 2.0 / (n + 1), []
    for v in x:
        out.append(v if not out else v * k + out[-1] * (1 - k))
    return out


def _conditions(setup: str, v, close: list[float], tf: str) -> list[bool]:
    """True on every bar whose close satisfies the condition."""
    n = len(close)
    if setup in ("rsi_below", "rsi_above"):
        r = rsi(close)
        return [q is not None and (q < v if setup == "rsi_below" else q > v) for q in r]
    if setup in ("drop_24h", "rise_24h"):
        k = 24 // TF_H[tf]
        sgn = -1 if setup == "drop_24h" else 1
        return [i >= k and sgn * (close[i] / close[i - k] - 1) * 100 >= v - 1e-9 for i in range(n)]
    if setup in ("new_high", "new_low"):
        from collections import deque
        k, q, out = int(v) * 24 // TF_H[tf], deque(), []
        better = (lambda a, b: a >= b) if setup == "new_high" else (lambda a, b: a <= b)
        for i in range(n):                         # q[0] = best close of the k bars before i
            while q and q[0] < i - k:
                q.popleft()
            out.append(bool(i >= k and q and close[i] != close[q[0]] and better(close[i], close[q[0]])))
            while q and better(close[i], close[q[-1]]):
                q.pop()
            q.append(i)
        return out
    if setup in ("down_streak", "up_streak"):
        sgn, run, out = (-1 if setup == "down_streak" else 1), 0, [False]
        for i in range(1, n):
            run = run + 1 if sgn * (close[i] - close[i - 1]) > 0 else 0
            out.append(run >= int(v))
        return out
    if setup in ("golden_cross", "death_cross"):
        a, b = sma(close, 50), sma(close, 200)
        up = setup == "golden_cross"
        return [q is not None and (a[i] > q if up else a[i] < q) for i, q in enumerate(b)]
    f, s = ema(close, 12), ema(close, 26)
    m = [p - q for p, q in zip(f, s)]
    g = ema(m, 9)
    up = setup == "macd_cross_up"
    return [(p > q) if up else (p < q) for p, q in zip(m, g)]


# ---------------------------------------------------------------------------
# statistics

def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    p, z2 = k / n, z * z
    mid = (p + z2 / (2 * n)) / (1 + z2 / n)
    half = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / (1 + z2 / n)
    return max(0.0, mid - half), min(1.0, mid + half)


def _quant(xs: list[float], q: float) -> float:
    s = sorted(xs)
    pos = (len(s) - 1) * q
    lo = int(pos)
    return s[lo] + (s[min(lo + 1, len(s) - 1)] - s[lo]) * (pos - lo)


def _stat(rets: list[float]) -> dict:
    n = len(rets)
    if not n:
        return {"cases": 0, "up": 0, "up_rate": None, "median_return_pct": None, "avg_return_pct": None}
    up = sum(1 for r in rets if r > 0)
    return {"cases": n, "up": up, "up_rate": round(up / n, 4),
            "median_return_pct": round(_quant(rets, 0.5) * 100, 3),
            "avg_return_pct": round(sum(rets) / n * 100, 3)}


def measure(bars: list[tuple], setup: str, v, tf: str, hours: int) -> dict:
    """Pure. bars: closed (open_ms, open, high, low, close), oldest first."""
    h = hours // TF_H[tf]
    close = [b[4] for b in bars]
    cond = _conditions(setup, v, close, tf)
    last_start = len(bars) - 1 - h                 # entry i+1, exit at the open of bar i+1+h
    ev, base, busy, latest = [], [], -1, None
    for i in range(WARMUP, len(bars)):
        fired = cond[i] and not cond[i - 1]
        if fired:
            latest = bars[i][0] + TF_H[tf] * 3_600_000
        if i >= last_start:
            continue
        r = bars[i + 1 + h][1] / bars[i + 1][1] - 1
        base.append((bars[i][0], r))
        if fired and i + 1 >= busy:
            worst = min(b[3] for b in bars[i + 1:i + 1 + h]) / bars[i + 1][1] - 1
            ev.append((bars[i][0], r, worst))
            busy = i + 1 + h
    rets, norm = [e[1] for e in ev], [b[1] for b in base]
    after, normal = _stat(rets), _stat(norm)
    out = {"after_setup": after, "normal": normal}
    if not base:
        return {**out, "verdict": "too_few_cases", "true_now": bool(cond and cond[-1]), "last_seen_ms": latest}
    split = base[len(base) // 2][0]
    halves = {}
    for name, keep in (("earlier_half", lambda t: t < split), ("later_half", lambda t: t >= split)):
        a = _stat([e[1] for e in ev if keep(e[0])])
        b = _stat([x[1] for x in base if keep(x[0])])
        halves[name] = {"cases": a["cases"], "up_rate": a["up_rate"], "normal_up_rate": b["up_rate"]}
    n = after["cases"]
    verdict = "too_few_cases"
    if n:
        lo, hi = wilson(after["up"], n)
        after.update(up_rate_95=[round(lo, 4), round(hi, 4)],
                     avg_after_fee_pct=round(after["avg_return_pct"] - FEE_ROUND_TRIP_PCT, 3),
                     middle_half_pct=[round(_quant(rets, .25) * 100, 2), round(_quant(rets, .75) * 100, 2)],
                     median_worst_dip_pct=round(_quant([e[2] for e in ev], 0.5) * 100, 2))
    if n >= MIN_CASES:
        p = normal["up_rate"]
        gaps = [x["up_rate"] - x["normal_up_rate"] for x in halves.values() if x["cases"]]
        verdict = "no_clear_difference"
        if len(gaps) == 2 and p < after["up_rate_95"][0] and min(gaps) > 0:
            verdict = "higher_than_normal"
        elif len(gaps) == 2 and p > after["up_rate_95"][1] and max(gaps) < 0:
            verdict = "lower_than_normal"
    return {**out, **halves, "verdict": verdict, "true_now": bool(cond[-1]), "last_seen_ms": latest,
            "from_ms": bars[WARMUP][0], "to_ms": bars[-1][0] + TF_H[tf] * 3_600_000}



def load(symbol: str, tf: str, until: int) -> list[tuple]:
    ms = TF_H[tf] * 3_600_000
    start = max(FROM_MS, until - 1095 * 86_400_000) if tf == "1h" else FROM_MS

    def page(s: int) -> list:
        u = (f"https://fapi.binance.com/fapi/v1/klines?symbol={symbol}USDT&interval={tf}"
             f"&startTime={s}&endTime={s + PAGE * ms - 1}&limit={PAGE}")
        with urllib.request.urlopen(u, timeout=20) as r:
            return json.load(r)
    with ThreadPoolExecutor(4) as ex:
        rows = [r for p in ex.map(page, range(start, until, PAGE * ms)) for r in p]
    seen = {int(r[0]): (int(r[0]), *map(float, r[1:5])) for r in rows if int(r[0]) + ms <= until}
    return [seen[t] for t in sorted(seen)]


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("coin"); p.add_argument("setup", choices=SETUPS)
    p.add_argument("--tf", choices=TF_H, default="4h"); p.add_argument("--hours", type=int, default=24)
    p.add_argument("--level", type=float); p.add_argument("--until", help="YYYY-MM-DD, UTC")
    a = p.parse_args()
    until = int(datetime.datetime.fromisoformat(a.until + "T00:00:00+00:00").timestamp() * 1000) if a.until else int(time.time() * 1000)
    level = a.level if a.level is not None else SETUPS[a.setup][0]
    if a.hours % TF_H[a.tf] or a.hours < TF_H[a.tf]:
        p.error("--hours must be a multiple of the chart's candle length")
    m = measure(load(a.coin.upper(), a.tf, until), a.setup, level, a.tf, a.hours)
    x, n = m["after_setup"], m["normal"]
    if not x["cases"]:
        raise SystemExit("No completed cases.")
    print(f"{a.coin.upper()} {a.tf}: {x['up']} of {x['cases']} higher after {a.hours}h "
          f"({x['up_rate']:.1%}), normally {n['up_rate']:.1%} -> {m['verdict']}")
