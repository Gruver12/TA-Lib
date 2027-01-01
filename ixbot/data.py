"""Kursdaten laden: CSV, Binance-Archiv (data.binance.vision) oder live per ccxt."""
from __future__ import annotations

import io
import os
import time
import zipfile
from datetime import datetime, timezone

import pandas as pd

COLS = ["open", "high", "low", "close", "volume"]


def load_csv(path: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    df.columns = [c.lower() for c in df.columns]
    tcol = next(c for c in df.columns if c in ("timestamp", "date", "time", "open_time"))
    t = df[tcol]
    if pd.api.types.is_numeric_dtype(t):
        unit = "ms" if t.iloc[0] > 1e11 else "s"
        df.index = pd.to_datetime(t, unit=unit, utc=True)
    else:
        df.index = pd.to_datetime(t, utc=True)
    return df[COLS].astype(float).sort_index()


def binance_archive(symbol: str, timeframe: str, months: int, cache_dir: str = "data") -> pd.DataFrame:
    """Monatsdateien von data.binance.vision (Spot). symbol z.B. 'BTCUSDT'."""
    import requests

    os.makedirs(cache_dir, exist_ok=True)
    cache = os.path.join(cache_dir, f"{symbol}_{timeframe}_{months}m.csv")
    if os.path.exists(cache):
        return load_csv(cache)
    now = datetime.now(timezone.utc)
    y, m = now.year, now.month
    frames = []
    while len(frames) < months:
        m -= 1
        if m == 0:
            y, m = y - 1, 12
        url = (f"https://data.binance.vision/data/spot/monthly/klines/{symbol}/{timeframe}/"
               f"{symbol}-{timeframe}-{y}-{m:02d}.zip")
        r = requests.get(url, timeout=60)
        if r.status_code == 404:
            if frames:
                break
            if (now.year - y) * 12 + now.month - m > max(3, months):
                raise RuntimeError(f"Keine Archivdaten fuer {symbol} {timeframe}")
            continue  # Monat noch nicht veroeffentlicht oder Coin inzwischen ausgelistet
        r.raise_for_status()
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            raw = pd.read_csv(z.open(z.namelist()[0]), header=None)
        raw = raw.iloc[:, :6]
        raw.columns = ["timestamp"] + COLS
        raw = raw[pd.to_numeric(raw["timestamp"], errors="coerce").notna()].astype(float)
        ts = raw["timestamp"]
        raw["timestamp"] = (ts.where(ts < 1e14, ts // 1000)).astype("int64")  # us -> ms
        frames.append(raw)
    df = pd.concat(frames).drop_duplicates("timestamp").sort_values("timestamp")
    df.to_csv(cache, index=False)
    return load_csv(cache)


def make_exchange(name: str):
    import ccxt

    opts: dict = {"enableRateLimit": True}
    if name == "binance":
        # ccxt laedt sonst auch die Futures-Maerkte mit. Die sind in manchen Laendern gesperrt,
        # und dann scheitert der ganze Abruf, obwohl der Bot nur Spot-Kurse braucht.
        opts["options"] = {"fetchMarkets": {"types": ["spot"]}}
    return getattr(ccxt, name)(opts)


def fetch_ohlcv(ex, symbol: str, timeframe: str, bars: int) -> pd.DataFrame:
    """Die letzten `bars` Kerzen (inkl. der noch laufenden) per ccxt, seitenweise."""
    tf_ms = ex.parse_timeframe(timeframe) * 1000
    since = ex.milliseconds() - (bars + 2) * tf_ms
    rows: list = []
    while len(rows) < bars + 2:
        chunk = ex.fetch_ohlcv(symbol, timeframe, since=since, limit=1000)
        if not chunk:
            break
        rows += chunk
        nxt = chunk[-1][0] + tf_ms
        if nxt <= since or nxt > ex.milliseconds():
            break
        since = nxt
        time.sleep(ex.rateLimit / 1000)
    df = pd.DataFrame(rows, columns=["timestamp"] + COLS).drop_duplicates("timestamp")
    df.index = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
    return df[COLS].astype(float).sort_index()
