"""Regeln mit Daten pruefen: Training/Blindtest ueber viele Coins + Permutationstest.

  python -m ixbot.research --months 36 --configs configs/v2_trend_long.json --perms 100

Aufbau: Die ersten 2/3 der Historie sind "Training" (dort darf man Regeln vergleichen),
das letzte Drittel ist der Blindtest (nur einmal ansehen). Der Permutationstest mischt
die Kerzen (bar_permute.py) und prueft, ob das echte Ergebnis besser ist als auf
Zufallskursen mit gleicher Drift und Schwankung.
"""
from __future__ import annotations

import argparse
from multiprocessing import Pool

import numpy as np
import pandas as pd

from . import data
from .backtest import run_backtest
from .config import Config

DEFAULT_SYMBOLS = ("BTC ETH SOL BNB XRP DOGE AVAX LINK ADA DOT LTC ATOM NEAR UNI AAVE "
                   "TRX BCH ETC FIL INJ").split()


def _run(args):
    sym, tf, months, cfg_dict, split, perm = args
    df = data.binance_archive(sym + "USDT", tf, months)[["open", "high", "low", "close"]]
    if perm:
        from bar_permute import get_permutation  # liegt im Repo-Hauptordner
        df = get_permutation(df, seed=perm * 1000 + sum(map(ord, sym)))
    cut = int(len(df) * 2 / 3)
    if split == "train":
        tr, cv = run_backtest(df.iloc[:cut], Config(**cfg_dict), symbol=sym)
    elif split == "test":
        tr, cv = run_backtest(df, Config(**cfg_dict), symbol=sym, start=df.index[cut])
    else:
        tr, cv = run_backtest(df, Config(**cfg_dict), symbol=sym)
    return tr, cv.resample("1D").last().pct_change().dropna()


def evaluate(pool, symbols, tf, months, cfg_dict, split, perm=0) -> dict:
    res = pool.map(_run, [(s, tf, months, cfg_dict, split, perm) for s in symbols])
    frames = [r[0] for r in res if len(r[0])]
    port = pd.concat([r[1] for r in res], axis=1).fillna(0).mean(axis=1)
    coin_ret = np.array([(1 + r[1]).prod() - 1 for r in res]) * 100
    out = {"trades": 0, "portfolio_return_%": round(100 * ((1 + port).prod() - 1), 2),
           "sharpe": round(port.mean() / port.std() * np.sqrt(365), 2) if port.std() > 0 else 0.0,
           "coins_positive": f"{int((coin_ret > 0).sum())}/{len(symbols)}"}
    if frames:
        t = pd.concat(frames)
        out.update({"trades": len(t), "win_%": round(100 * (t["pnl"] > 0).mean(), 1),
                    "avg_R": round(t["r"].mean(), 3), "total_R": round(t["r"].sum(), 1),
                    "avg_R_ohne_Top2": round(t["r"].sort_values().iloc[:-2].mean(), 3)
                    if len(t) > 2 else float("nan")})
    return {k: float(v) if isinstance(v, np.floating) else v for k, v in out.items()}


def main() -> None:
    ap = argparse.ArgumentParser(description="Regelvarianten vergleichen")
    ap.add_argument("--symbols", nargs="+", default=DEFAULT_SYMBOLS, help="ohne USDT, z.B. BTC ETH")
    ap.add_argument("--timeframe", default="1h")
    ap.add_argument("--months", type=int, default=36)
    ap.add_argument("--configs", nargs="*", default=[], help="JSON-Dateien; Standardregeln laufen immer mit")
    ap.add_argument("--perms", type=int, default=0, help="Anzahl Permutationen (0 = aus)")
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    variants = {"standard": {}}
    for path in a.configs:
        variants[path] = Config.load(path).to_dict()
    for s in a.symbols:  # Daten einmal laden, damit die Worker nur den Cache lesen
        data.binance_archive(s + "USDT", a.timeframe, a.months)
    with Pool(a.workers) as pool:
        for name, cfg in variants.items():
            print(f"\n=== {name} ===")
            for split in ("train", "test"):
                print(f"{split:5s}", evaluate(pool, a.symbols, a.timeframe, a.months, cfg, split))
            if a.perms:
                real = evaluate(pool, a.symbols, a.timeframe, a.months, cfg, "all")
                perm = [evaluate(pool, a.symbols, a.timeframe, a.months, cfg, "all", k)
                        for k in range(1, a.perms + 1)]
                vals = np.array([p["portfolio_return_%"] for p in perm])
                p = (1 + (vals >= real["portfolio_return_%"]).sum()) / (a.perms + 1)
                print(f"Permutationstest: echt {real['portfolio_return_%']:+.2f} %, "
                      f"Zufall Median {np.median(vals):+.2f} %, p = {p:.3f}")


if __name__ == "__main__":
    main()
