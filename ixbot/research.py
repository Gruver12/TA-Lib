"""Regeln mit Daten pruefen: viele Coins, zwei Zeitabschnitte und ein gemeinsames Konto.

  python -m ixbot.research --months 107 --start 2023-12-01
  python -m ixbot.research --months 95 --start 2021-01-01 --symbols @configs/coins_breit.txt --baskets 60

Zwei Abschnitte: Auf den ersten 2/3 darf man Regeln vergleichen, das letzte Drittel ist der
Blindtest (nur einmal ansehen). Das gemeinsame Konto rechnet wie der Paper-Bot; mit --baskets
bekommt jede zufaellige Gruppe aus 20 Coins ein eigenes. Der Permutationstest (--perms) mischt
die Kerzen (bar_permute.py) und prueft, ob das echte Ergebnis besser ist als auf Zufallskursen
mit gleicher Drift und Schwankung.
"""
from __future__ import annotations

import argparse
import os
import tempfile
from multiprocessing import Pool
from multiprocessing.pool import ThreadPool

import numpy as np
import pandas as pd

from . import data
from .backtest import ROW_COLS, run_portfolio
from .config import Config
from .strategy import compute_features, min_bars

DEFAULT_SYMBOLS = ("BTC ETH SOL BNB XRP DOGE AVAX LINK ADA DOT LTC ATOM NEAR UNI AAVE "
                   "TRX BCH ETC FIL INJ").split()
BASKET = 20  # so viele Coins handelt der Bot


def _prepare(args) -> str | None:
    """Signale eines Coins einmal berechnen und ablegen (None: zu wenig Historie)."""
    sym, tf, months, cfg, start, perm, tmp = args
    df = data.binance_archive(sym + "USDT", tf, months)[["open", "high", "low", "close"]]
    if perm:
        from bar_permute import get_permutation  # liegt im Repo-Hauptordner
        df = get_permutation(df, seed=perm * 1000 + sum(map(ord, sym)))
    if len(df) <= min_bars(cfg) or df.index[-1] < start:
        return None
    f = compute_features(df, cfg)[ROW_COLS]
    f[f.index >= start].to_pickle(os.path.join(tmp, sym + ".pkl"))
    return sym


def _trade(args):
    """Die Coins einer Gruppe auf einem gemeinsamen Konto handeln."""
    syms, cfg, tmp = args
    trades, curve, n_open = run_portfolio(
        {s: pd.read_pickle(os.path.join(tmp, s + ".pkl")) for s in syms}, cfg)
    return trades, curve.resample("1D").last(), int(n_open.max())


def evaluate(res: list, lo, hi) -> dict:
    """Jeder Coin hat sein eigenes Konto: Sind die Regeln an sich gut?"""
    t = pd.concat([r[0] for r in res if len(r[0])] or [pd.DataFrame({"entry_time": []})])
    when = pd.to_datetime(t["entry_time"], utc=True)
    t = t[(when >= lo) & (when < hi)]
    if len(t) < 3:
        return {"trades": len(t)}
    days = pd.concat([r[1].pct_change() for r in res], axis=1).loc[lo:hi].fillna(0).mean(axis=1)
    month = t.groupby(t["entry_time"].str[:7])["r"].sum()
    coin = t.groupby("symbol")["r"].sum()
    best = max(2, int(np.ceil(len(t) / 100)))  # traegt das Ergebnis auch ohne die Ausreisser?
    out = {"trades": len(t), "win_%": round(100 * (t["pnl"] > 0).mean(), 1),
           "avg_R": round(t["r"].mean(), 3),
           "avg_R_ohne_beste_1%": round(t["r"].sort_values().iloc[:-best].mean(), 3),
           "t_wert": round(month.mean() / month.std() * np.sqrt(len(month)), 2),
           "coins_positive": f"{(coin > 0).sum()}/{len(coin)}",
           "portfolio_return_%": round(100 * ((1 + days).prod() - 1), 2),
           "sharpe": round(days.mean() / days.std() * np.sqrt(365), 2)}
    return {k: float(v) if isinstance(v, np.floating) else v for k, v in out.items()}


def account(res: list) -> str:
    """Ein Konto fuer alle Coins: Was waere mit dem Geld passiert? Bei mehreren Gruppen der Median."""
    ret = np.array([100 * (c.iloc[-1] / c.iloc[0] - 1) for _, c, _ in res])
    dd = np.median([100 * (c / c.cummax() - 1).min() for _, c, _ in res])
    text = (f"{np.median(ret):+.1f} %, groesster Rueckgang {dd:.1f} %, "
            f"{np.median([len(t) for t, _, _ in res]):.0f} Trades, "
            f"bis zu {np.median([n for _, _, n in res]):.0f} Positionen")
    if len(res) == 1:
        return "Ein Konto: " + text
    q1, q3 = np.percentile(ret, [25, 75])
    return (f"{len(res)} Zufallsgruppen zu {BASKET} Coins, je ein Konto, Median: {text}; "
            f"mittlere Haelfte {q1:+.0f} bis {q3:+.0f} %, im Plus {(ret > 0).sum()}/{len(res)}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Regelvarianten vergleichen", fromfile_prefix_chars="@")
    ap.add_argument("--symbols", nargs="+", default=DEFAULT_SYMBOLS,
                    help="ohne USDT, z.B. BTC ETH, oder @datei mit einem Coin je Zeile")
    ap.add_argument("--timeframe", default="4h")
    ap.add_argument("--months", type=int, default=60, help="so viel Historie laden, inkl. Vorlauf")
    ap.add_argument("--start", help="Trades erst ab diesem Datum (JJJJ-MM-TT), davor nur Vorlauf")
    ap.add_argument("--configs", nargs="*", default=[], help="JSON-Dateien; Standardregeln laufen immer mit")
    ap.add_argument("--baskets", type=int, default=0, help="Anzahl Zufallsgruppen aus 20 Coins")
    ap.add_argument("--perms", type=int, default=0, help="Anzahl Permutationen (0 = aus)")
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    with ThreadPool(16) as tp:  # einmal laden, danach lesen alle nur noch den Cache
        idx = tp.map(lambda s: data.binance_archive(s + "USDT", a.timeframe, a.months).index, a.symbols)
    lo = pd.Timestamp(a.start, tz="UTC") if a.start else min(i[0] for i in idx)
    hi = max(i[-1] for i in idx) + pd.Timedelta("1s")
    cut = (lo + (hi - lo) * 2 / 3).normalize()
    print(f"{len(a.symbols)} Coins, {a.timeframe}, {lo:%d.%m.%Y} bis {hi:%d.%m.%Y}, Schnitt {cut:%d.%m.%Y}")
    with Pool(a.workers) as pool, tempfile.TemporaryDirectory() as tmp:
        for name in [None, *a.configs]:
            cfg = Config.load(name)
            print(f"\n=== {name or 'standard'} ===")

            def prepare(perm=0):
                jobs = [(s, a.timeframe, a.months, cfg, lo, perm, tmp) for s in a.symbols]
                return [s for s in pool.map(_prepare, jobs, chunksize=1) if s]

            def trade(groups):
                return pool.map(_trade, [(g, cfg, tmp) for g in groups], chunksize=1)

            syms = prepare()
            single = trade([[s] for s in syms])
            for label, x, y in (("erste 2/3", lo, cut), ("letztes 1/3", cut, hi), ("alles", lo, hi)):
                print(f"{label:11s}", evaluate(single, x, y))
            groups = [np.random.default_rng(k).choice(syms, BASKET, replace=False)
                      for k in range(a.baskets)]
            print(account(trade(groups or [syms])))
            if a.perms:
                real = evaluate(single, lo, hi)["portfolio_return_%"]
                vals = np.array([evaluate(trade([[s] for s in prepare(k)]), lo, hi)["portfolio_return_%"]
                                 for k in range(1, a.perms + 1)])
                p = (1 + (vals >= real).sum()) / (a.perms + 1)
                print(f"Permutationstest: echt {real:+.2f} %, Zufall Median {np.median(vals):+.2f} %, p = {p:.3f}")


if __name__ == "__main__":
    main()
