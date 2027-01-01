"""Trendfolge als Vergleichsmassstab im Pruefprogramm (research.py). Der Bot handelt sie nicht.

Tageskerzen, nur Long, ohne Hebel. Niemand weiss vorher, welches Zeitfenster den naechsten Trend
trifft. Darum laufen neun gleichzeitig (5 bis 360 Tage) und stimmen ab:

  Kauf:    Tagesschluss auf dem hoechsten Stand der letzten n Tage.
  Verkauf: Tagesschluss unter der Mitte aus Hoch und Tief dieser n Tage; die Marke steigt nur.

Jeder Coin hat hoechstens ein Zwanzigstel des Kontos zur Verfuegung. Je mehr Fenster zustimmen
und je ruhiger der Coin schwankt, desto mehr davon wird genutzt, der Rest bleibt Geld.

Die Regeln stammen aus "Catching Crypto Trends" (Zarattini, Pagani, Barbon 2025) und sind hier
nicht nachoptimiert. Eigene Ergaenzung: nie mehr als 100 % des Kontos, also kein Hebel.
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


def members(close: pd.DataFrame, turnover: pd.DataFrame, cfg: TrendConfig) -> pd.DataFrame:
    """Welche Coins duerfen gehandelt werden? Jeden Monat neu: die mit dem groessten Umsatz des
    Vormonats, lange genug gelistet und mit genug Handel."""
    days = close.notna().cumsum()
    enough = (days >= cfg.min_days) & (turnover.rolling(30).median() >= cfg.min_turnover) & close.notna()
    month = close.index.tz_localize(None).to_period("M")
    last = ~month.duplicated(keep="last")  # Stand am letzten Tag jedes Monats ...
    rank = turnover.groupby(month).median().where(enough[last].set_axis(month[last])).rank(
        axis=1, ascending=False, method="first")
    chosen = (rank <= cfg.slots).shift(1, fill_value=False)  # ... gilt fuer den naechsten Monat
    return chosen.reindex(month).set_axis(close.index)


def simulate(close: pd.DataFrame, turnover: pd.DataFrame, start: pd.Timestamp, equity: float = 10_000.0,
             cfg: TrendConfig = TrendConfig()) -> tuple[pd.Series, list[dict]]:
    """Konto ab dem Tag `start` nachrechnen: (Kontostand zum Schluss jedes Tages, offene Positionen).

    close, turnover: Schlusskurs und Umsatz in USDT je Tag, eine Spalte je Coin, mit Vorlauf.
    Gekauft wird zum Schlusskurs des Tages, an dem die Entscheidung faellt; das ist zugleich der
    Eroeffnungskurs des naechsten. Gespeichert wird nichts: Dieselben Kurse ergeben immer
    dasselbe Konto.
    """
    close = close.ffill(limit=3)  # fehlt ein Coin kurz, gilt sein letzter Kurs weiter
    vol = close.pct_change(fill_method=None).rolling(cfg.vol_days).std() * np.sqrt(365)
    votes = sum(channel(close, n) for n in cfg.windows) * members(close, turnover.fillna(0), cfg).to_numpy()
    size = (cfg.vol_target_pct / 100 / vol).clip(upper=cfg.max_size).fillna(0).to_numpy()
    w = votes / len(cfg.windows) * size / cfg.slots
    w /= np.maximum(w.sum(axis=1, keepdims=True), 1.0)

    first = int(close.index.searchsorted(start)) - 1
    if first < 0:
        raise ValueError("Kurse reichen nicht bis vor den Starttag zurueck")
    px = np.nan_to_num(close.ffill().to_numpy())
    n = close.shape[1]
    qty, avg, since, seen = np.zeros(n), np.zeros(n), [None] * n, np.zeros(n)
    cash, curve = float(equity), []
    for i in range(first, len(close)):
        have = qty * px[i]
        want = w[i] * (cash + have.sum())
        # Aendert sich die Abstimmung, wird sofort gehandelt; sonst erst ab 20 % Abweichung
        for k in np.flatnonzero((votes[i] != seen) | (np.abs(want - have) > cfg.rebalance * have)):
            diff = want[k] - have[k]
            cash -= diff + abs(diff) * cfg.cost_pct / 100
            new = want[k] / px[i, k] if want[k] else 0.0
            if new > qty[k]:  # Durchschnittskurs aller Kaeufe
                avg[k] = (avg[k] * qty[k] + px[i, k] * (new - qty[k])) / new
            since[k] = (since[k] or close.index[i] + pd.Timedelta("1D")) if new else None
            qty[k] = new
        seen = votes[i]
        curve.append(cash + qty @ px[i])
    value = qty * px[-1]
    positions = [{"symbol": close.columns[k], "value": value[k], "entry": avg[k], "price": px[-1, k],
                  "open_pnl": value[k] - qty[k] * avg[k], "entry_time": since[k]}
                 for k in np.argsort(-value) if qty[k] > 0]
    return pd.Series(curve, index=close.index[first:]), positions
