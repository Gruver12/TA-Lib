"""Indikatoren - reine Funktionen ohne Blick in die Zukunft."""
from __future__ import annotations

import numpy as np
import pandas as pd


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False).mean()


def rma(s: pd.Series, n: int) -> pd.Series:
    """Wilder-Glaettung (wie TradingView ta.rma)."""
    return s.ewm(alpha=1.0 / n, adjust=False).mean()


def atr(df: pd.DataFrame, n: int) -> pd.Series:
    pc = df["close"].shift()
    tr = pd.concat(
        [df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()], axis=1
    ).max(axis=1)
    return rma(tr, n)


def supertrend(df: pd.DataFrame, period: int, mult: float):
    """Gibt (Linie, Richtung) zurueck. Richtung +1 = bullisch, -1 = baerisch."""
    a = atr(df, period).to_numpy()
    h, l, c = (df[k].to_numpy(dtype=float) for k in ("high", "low", "close"))
    hl2 = (h + l) / 2.0
    ub, lb = hl2 + mult * a, hl2 - mult * a
    n = len(c)
    line = np.full(n, np.nan)
    direction = np.zeros(n, dtype=int)
    fub, flb = ub.copy(), lb.copy()
    for i in range(n):
        if i == 0 or np.isnan(a[i - 1]):
            direction[i] = 1
            line[i] = flb[i]
            continue
        fub[i] = ub[i] if (ub[i] < fub[i - 1] or c[i - 1] > fub[i - 1]) else fub[i - 1]
        flb[i] = lb[i] if (lb[i] > flb[i - 1] or c[i - 1] < flb[i - 1]) else flb[i - 1]
        if direction[i - 1] == 1:
            direction[i] = -1 if c[i] < flb[i] else 1
        else:
            direction[i] = 1 if c[i] > fub[i] else -1
        line[i] = flb[i] if direction[i] == 1 else fub[i]
    return pd.Series(line, index=df.index), pd.Series(direction, index=df.index)


def wma(s: pd.Series, n: int) -> pd.Series:
    w, out = np.arange(n, 0, -1, dtype=float), np.full(len(s), np.nan)
    if len(s) >= n:
        out[n - 1:] = np.convolve(s.to_numpy(dtype=float), w, "valid") / w.sum()
    return pd.Series(out, index=s.index)


def hma(s: pd.Series, n: int) -> pd.Series:
    """Hull Moving Average."""
    half, root = max(n // 2, 1), max(int(round(np.sqrt(n))), 1)
    return wma(2 * wma(s, half) - wma(s, n), root)


def range_pct(df: pd.DataFrame, n: int) -> pd.Series:
    """Lage des Schlusskurses in der Hoch/Tief-Spanne der letzten n Kerzen (0-100)."""
    hi = df["high"].rolling(n, min_periods=n // 4).max()
    lo = df["low"].rolling(n, min_periods=n // 4).min()
    return 100.0 * (df["close"] - lo) / (hi - lo).replace(0, np.nan)


def money_flow(df: pd.DataFrame, n: int) -> pd.Series:
    """Offener MoneyFlow-Ersatz: geglaettete Kerzenkoerper-Staerke (-1..+1)."""
    rng = (df["high"] - df["low"]).replace(0, np.nan)
    return ((df["close"] - df["open"]) / rng).fillna(0.0).rolling(n).mean()


def daily_direction(df: pd.DataFrame, period: int, mult: float,
                    daily: pd.DataFrame | None = None) -> pd.Series:
    """SuperTrend-Richtung des letzten ABGESCHLOSSENEN Tages, auf df.index gelegt."""
    if daily is None:
        daily = df.resample("1D").agg(
            {"open": "first", "high": "max", "low": "min", "close": "last"}
        ).dropna()
    if len(daily) < period + 2:
        return pd.Series(0, index=df.index)
    _, d = supertrend(daily, period, mult)
    d = d.shift(1)  # Tag D wird erst ab D+1 verwendet
    out = d.reindex(df.index.union(d.index)).ffill().reindex(df.index)
    return out.fillna(0).astype(int)


def htf_direction(df: pd.DataFrame, rule: str, period: int, mult: float) -> pd.Series:
    """SuperTrend-Richtung der letzten ABGESCHLOSSENEN Kerze eines hoeheren Zeitrahmens
    (z. B. "4h"), aus df hochgerechnet und auf df.index gelegt."""
    htf = df.resample(rule).agg(
        {"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
    if len(htf) < period + 2:
        return pd.Series(0, index=df.index)
    _, d = supertrend(htf, period, mult)
    d = d.shift(1)  # Kerze erst nach ihrem Schluss verwenden
    out = d.reindex(df.index.union(d.index)).ffill().reindex(df.index)
    return out.fillna(0).astype(int)
