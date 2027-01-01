"""Backtest: python -m ixbot.backtest --symbol BTCUSDT --timeframe 4h --months 36"""
from __future__ import annotations

import argparse

import numpy as np
import pandas as pd

from .config import Config
from .engine import Account, Engine, process_bar
from .strategy import compute_features, min_bars

ROW_COLS = ["open", "high", "low", "close", "atr", "st_line", "st_dir", "ema_trail",
            "major_hi", "major_lo", "sig", "kind", "sig_stop"]


def run_backtest(df: pd.DataFrame, cfg: Config, equity: float = 10_000.0,
                 symbol: str = "", start=None):
    """start: Trades erst ab diesem Zeitpunkt (davor nur Indikator-Vorlauf)."""
    f = compute_features(df, cfg)
    acc = Account(equity=equity)
    eng = Engine(cfg, acc, symbol)
    idx = f.index
    arr = f[ROW_COLS].to_numpy()
    first = 0 if start is None else int(idx.searchsorted(pd.Timestamp(start)))
    curve = np.full(len(f), float(equity))
    for i in range(first, len(f)):
        row = dict(zip(ROW_COLS, arr[i]))
        eng.fill_pending(idx[i], row["open"])
        eng.on_bar(idx[i], row)
        p = eng.pos  # offene Position zum Schlusskurs mitbewerten
        curve[i] = acc.equity + (p.side * (row["close"] - p.entry) * p.qty - p.entry_fee if p else 0.0)
    trades = pd.DataFrame(acc.trades)
    return trades, pd.Series(curve, index=idx)[first:]


def run_portfolio(frames: dict, cfg: Config, equity: float = 10_000.0, start=None):
    """Alle Coins auf EINEM Konto, Kerze fuer Kerze wie der Paper-Bot.

    frames: {Coin: OHLC-Kerzen}; Kerzen mit fertigen Signalen (compute_features) werden direkt
    benutzt. Gibt (Trades, Kontoverlauf inkl. offener Positionen, Anzahl Positionen) zurueck.
    """
    acc = Account(equity=equity)
    engines = [Engine(cfg, acc, s) for s in frames]
    feats = [d if "sig" in d else compute_features(d, cfg) for d in frames.values()]
    idx = pd.DatetimeIndex(sorted(set().union(*(f.index for f in feats))))
    arrs = [f[ROW_COLS].reindex(idx).to_numpy() for f in feats]
    has_bar = [~np.isnan(a[:, 0]) for a in arrs]
    has_sig = [b & (a[:, ROW_COLS.index("sig")] != 0) for a, b in zip(arrs, has_bar)]
    close = ROW_COLS.index("close")
    # Endet ein Coin deutlich vor den anderen, wurde er ausgelistet: {letzte Kerze: [Coin, ...]}
    gone: dict = {}
    for k, f in enumerate(feats):
        if idx[-1] - f.index[-1] > pd.Timedelta("3D"):
            gone.setdefault(int(idx.searchsorted(f.index[-1])), []).append(k)
    last = [0.0] * len(engines)
    first = 0 if start is None else int(idx.searchsorted(pd.Timestamp(start)))
    curve, n_open = np.full(len(idx), float(equity)), np.zeros(len(idx), dtype=int)
    for i in range(first, len(idx)):
        rows = [(e, dict(zip(ROW_COLS, arrs[k][i]))) for k, e in enumerate(engines)
                if has_bar[k][i] and (e.pos or e.pending or has_sig[k][i])]
        if rows:
            process_bar(idx[i], rows)
        for k in gone.get(i, ()):
            engines[k].delist(idx[i], arrs[k][i, close])
        curve[i] = acc.equity
        for k, e in enumerate(engines):
            if e.pos:
                last[k] = arrs[k][i, close] if has_bar[k][i] else last[k]
                curve[i] += e.pos.side * (last[k] - e.pos.entry) * e.pos.qty - e.pos.entry_fee
                n_open[i] += 1
    return (pd.DataFrame(acc.trades), pd.Series(curve, index=idx)[first:],
            pd.Series(n_open, index=idx)[first:])


def summarize(trades: pd.DataFrame, curve: pd.Series) -> dict:
    out = {"trades": len(trades)}
    if trades.empty:
        return out
    wins = trades[trades["pnl"] > 0]["pnl"].sum()
    losses = -trades[trades["pnl"] <= 0]["pnl"].sum()
    dd = (curve / curve.cummax() - 1).min() * 100
    out.update({
        "win_rate_%": round(100 * (trades["pnl"] > 0).mean(), 1),
        "avg_R": round(trades["r"].mean(), 3),
        "total_R": round(trades["r"].sum(), 1),
        "profit_factor": round(wins / losses, 2) if losses > 0 else float("inf"),
        "return_%": round(100 * (curve.iloc[-1] / curve.iloc[0] - 1), 1),
        "max_drawdown_%": round(dd, 1),
    })
    return {k: float(v) if isinstance(v, np.floating) else v for k, v in out.items()}


def report(trades: pd.DataFrame, curve: pd.Series, df: pd.DataFrame) -> str:
    lines = [f"Zeitraum: {curve.index[0]} bis {curve.index[-1]} ({len(curve)} Kerzen)"]
    bh = 100 * (df["close"].iloc[-1] / df["close"].loc[curve.index[0]] - 1)
    lines.append(f"Buy & Hold im selben Zeitraum: {bh:+.1f} %")
    lines.append(f"Gesamt: {summarize(trades, curve)}")
    if not trades.empty:
        for key in ("kind", "side", "reason"):
            g = trades.groupby(key)["r"].agg(["count", "mean", "sum"]).round(2)
            lines.append(f"\nNach {key}:\n{g.to_string()}")
    return "\n".join(lines)


def main() -> None:
    from . import data

    ap = argparse.ArgumentParser(description="IXStrategy-Backtest")
    ap.add_argument("--csv", help="eigene OHLCV-CSV (timestamp,open,high,low,close,volume)")
    ap.add_argument("--symbol", default="BTCUSDT")
    ap.add_argument("--timeframe", default="4h")
    ap.add_argument("--months", type=int, default=36, help="inkl. Vorlauf (auf 4h rund 9 Monate)")
    ap.add_argument("--config")
    ap.add_argument("--equity", type=float, default=10_000.0)
    ap.add_argument("--out", help="Trades als CSV speichern")
    a = ap.parse_args()
    cfg = Config.load(a.config)
    df = data.load_csv(a.csv) if a.csv else data.binance_archive(a.symbol, a.timeframe, a.months)
    if len(df) <= min_bars(cfg) + 1:
        raise SystemExit(f"Zu wenig Kerzen: {len(df)}, allein der Vorlauf braucht {min_bars(cfg)}. Mehr --months laden.")
    # Erst nach dem Vorlauf kann der Bot handeln, erst ab da ist auch der Vergleich mit Halten fair
    trades, curve = run_backtest(df, cfg, a.equity, a.symbol, start=df.index[min_bars(cfg)])
    print(report(trades, curve, df))
    if a.out:
        trades.to_csv(a.out, index=False)


if __name__ == "__main__":
    main()
