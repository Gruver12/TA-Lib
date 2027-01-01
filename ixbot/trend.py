"""Trendfolge: zweites Regelwerk auf Tageskerzen, nur Long, ohne Hebel und ohne Shorts.

Niemand weiss vorher, welches Zeitfenster den naechsten Trend trifft. Darum laufen mehrere
gleichzeitig (5 bis 360 Tage) und stimmen ab:

  Kauf:    Tagesschluss auf dem hoechsten Stand der letzten n Tage.
  Verkauf: Tagesschluss unter der Mitte aus Hoch und Tief dieser n Tage; die Marke steigt nur.

Je mehr Fenster zustimmen, desto groesser der Anteil. Stark schwankende Coins bekommen weniger
Geld, ruhige mehr. Die Regeln stammen aus einer Veroeffentlichung (siehe README) und wurden
hier nicht nachoptimiert.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import TrendConfig


def channel(close: pd.DataFrame, n: int) -> np.ndarray:
    """Haelt das n-Tage-Fenster den Coin? Eine Zeile je Tag, eine Spalte je Coin."""
    hi, lo = close.rolling(n).max(), close.rolling(n).min()
    c, mid, at_high = close.to_numpy(), ((hi + lo) / 2).to_numpy(), (close >= hi).to_numpy()
    out = np.zeros(c.shape, dtype=bool)
    held, stop = np.zeros(c.shape[1], dtype=bool), np.full(c.shape[1], -np.inf)
    for i in range(len(c)):
        held = held & (c[i] >= stop)  # ohne Kurs (ausgelistet) gilt der Coin als verkauft
        new = at_high[i] & ~held
        stop = np.where(new, mid[i], np.where(held, np.fmax(stop, mid[i]), -np.inf))
        held = held | new
        out[i] = held
    return out


def targets(close: pd.DataFrame, cfg: TrendConfig = TrendConfig()) -> pd.DataFrame:
    """Gewuenschter Anteil jedes Coins am Konto, entschieden zum Tagesschluss (0 bis 1)."""
    vol = close.pct_change(fill_method=None).rolling(cfg.vol_days, min_periods=cfg.vol_min_days).std()
    votes = sum(channel(close, n) for n in cfg.windows) / len(cfg.windows)
    size = (cfg.vol_target_pct / 100 / (vol * np.sqrt(365))).clip(upper=cfg.max_size)
    known = close.notna() & vol.notna()
    w = (votes * size).where(known, 0.0).div(known.sum(axis=1).clip(lower=cfg.min_coins), axis=0)
    return w.div(w.sum(axis=1).clip(lower=1.0), axis=0)  # nie mehr als das Konto: kein Hebel


def simulate(close: pd.DataFrame, start: pd.Timestamp, equity: float = 10_000.0,
             cfg: TrendConfig = TrendConfig()) -> tuple[pd.Series, list[dict]]:
    """Konto ab dem Tag `start` nachrechnen: (Kontostand zum Schluss jedes Tages, offene Positionen).

    close: Tagesschlusskurse, eine Spalte je Coin, mit Vorlauf. Gekauft wird zum Schlusskurs des
    Tages, an dem die Entscheidung faellt; das ist zugleich der Eroeffnungskurs des naechsten.
    Gespeichert wird nichts: Dieselben Kurse ergeben immer dasselbe Konto.
    """
    w, px = targets(close, cfg).to_numpy(), close.ffill().to_numpy()
    first = int(close.index.searchsorted(start)) - 1
    if first < 0:
        raise ValueError("Kurse reichen nicht bis vor den Starttag zurueck")
    n = close.shape[1]
    qty, avg, since = np.zeros(n), np.zeros(n), [None] * n
    cash, curve = float(equity), []
    for i in range(first, len(close)):
        price = np.nan_to_num(px[i])
        total = cash + qty @ price
        want, have = w[i] * total, qty * price
        for k in np.flatnonzero(np.abs(want - have) > cfg.rebalance * want):
            if want[k] == have[k]:
                continue
            cash -= want[k] - have[k] + abs(want[k] - have[k]) * cfg.cost_pct / 100
            new = want[k] / price[k]
            if new > qty[k]:  # Durchschnittskurs aller Kaeufe
                avg[k] = (avg[k] * qty[k] + price[k] * (new - qty[k])) / new
            since[k] = (since[k] or close.index[i] + pd.Timedelta("1D")) if new > 0 else None
            qty[k] = new
        curve.append(cash + qty @ price)
    price = np.nan_to_num(px[-1])
    positions = [{"symbol": close.columns[k], "value": qty[k] * price[k], "entry": avg[k],
                  "price": price[k], "open_pnl": qty[k] * (price[k] - avg[k]), "entry_time": since[k]}
                 for k in np.argsort(-qty * price) if qty[k] > 0]
    return pd.Series(curve, index=close.index[first:]), positions
