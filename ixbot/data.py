"""Kursdaten laden: CSV, Binance-Archiv (data.binance.vision) oder live per ccxt."""
from __future__ import annotations

import glob
import io
import os
import time
import zipfile
from datetime import datetime, timezone
from functools import lru_cache
from itertools import takewhile
from multiprocessing.pool import ThreadPool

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


@lru_cache
def _session():
    """Verbindung zum Archiv, die kurze Aussetzer selbst wiederholt."""
    import requests
    from requests.adapters import HTTPAdapter
    from urllib3.util import Retry

    s = requests.Session()
    retry = Retry(3, backoff_factor=1, status_forcelist=(429, 500, 502, 503, 504))
    s.mount("https://", HTTPAdapter(pool_maxsize=8, max_retries=retry))
    return s


def _archive_file(symbol: str, timeframe: str, stamp: str) -> pd.DataFrame | None:
    """Eine Datei aus dem Binance-Archiv (Spot). stamp: Monat "2026-11" oder Tag "2026-12-31"."""
    kind = "monthly" if len(stamp) == 7 else "daily"
    r = _session().get(f"https://data.binance.vision/data/spot/{kind}/klines/{symbol}/{timeframe}/"
                       f"{symbol}-{timeframe}-{stamp}.zip", timeout=60)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        raw = pd.read_csv(z.open(z.namelist()[0]), header=None)
    raw = raw.iloc[:, :6]
    raw.columns = ["timestamp"] + COLS
    raw = raw[pd.to_numeric(raw["timestamp"], errors="coerce").notna()].astype(float)
    ts = raw["timestamp"]
    raw["timestamp"] = (ts.where(ts < 1e14, ts // 1000)).astype("int64")  # us -> ms
    return raw


@lru_cache
def _newest_month(timeframe: str) -> str:
    """Juengster veroeffentlichter Monat; die Dateien erscheinen erst um den 8. des Folgemonats."""
    last = pd.Timestamp.now(tz="UTC").tz_localize(None).to_period("M") - 1
    return str(last if _archive_file("BTCUSDT", timeframe, str(last)) is not None else last - 1)


def binance_archive(symbol: str, timeframe: str, months: int, cache_dir: str = "data") -> pd.DataFrame:
    """Die letzten `months` Monatsdateien eines Coins, z. B. 'BTCUSDT', mit Zwischenspeicher.

    Der Zwischenspeicher gilt, bis das Archiv einen neuen Monat hat.
    """
    os.makedirs(cache_dir, exist_ok=True)
    name = os.path.join(cache_dir, f"{symbol}_{timeframe}_{months}m")
    cache = f"{name}_{_newest_month(timeframe)}.csv"
    if os.path.exists(cache):
        return load_csv(cache)
    now = datetime.now(timezone.utc)
    y, m = now.year, now.month
    frames = []
    while len(frames) < months:
        m -= 1
        if m == 0:
            y, m = y - 1, 12
        raw = _archive_file(symbol, timeframe, f"{y}-{m:02d}")
        if raw is None:
            if frames:
                break
            if (now.year - y) * 12 + now.month - m > max(3, months):
                raise RuntimeError(f"Keine Archivdaten fuer {symbol} {timeframe}")
            continue  # Monat noch nicht veroeffentlicht oder Coin inzwischen ausgelistet
        frames.append(raw)
    df = pd.concat(frames).drop_duplicates("timestamp").sort_values("timestamp")
    for old in glob.glob(glob.escape(name) + "[_.]*csv"):
        os.remove(old)
    df.to_csv(cache, index=False)
    return load_csv(cache)


def segments(df: pd.DataFrame, min_len: int = 1) -> list[pd.DataFrame]:
    """Kursreihe an Bruechen trennen: Wurde ein Coin umgestellt oder neu ausgegeben (LUNA 2022),
    laeuft das Kuerzel mit einem ganz anderen Kurs weiter. Das ist kein Gewinn, sondern ein neuer Coin.
    """
    jump = df["open"] / df["close"].shift()
    gap = df.index.to_series().diff() > pd.Timedelta("3D")
    part = ((jump > 2) | (jump < 0.5) | gap).cumsum()
    return [g for _, g in df.groupby(part) if len(g) >= min_len]


class Archive:
    """Binance-Archiv als Kursquelle fuer den Paper-Bot (--exchange archiv).

    Ueberall erreichbar und ohne Anmeldung, dafuer endet es am Vortag. Dem Bot macht das
    nichts: Er holt die Kerzen der Reihe nach nach und kommt zu denselben Trades.
    """
    only_closed = True  # enthaelt nur abgeschlossene Tage, also nie eine laufende Kerze

    def parse_timeframe(self, timeframe: str) -> int:
        return int(pd.Timedelta(timeframe.replace("d", "D")).total_seconds())

    def milliseconds(self) -> int:
        return int(time.time() * 1000)

    def candles(self, symbol: str, timeframe: str, bars: int) -> pd.DataFrame:
        today = pd.Timestamp(self.milliseconds(), unit="ms").normalize()
        months = pd.period_range(today - bars * pd.Timedelta(self.parse_timeframe(timeframe), "s"), today,
                                 freq="M")[:-1]
        load = lambda stamp: _archive_file(symbol.replace("/", ""), timeframe, str(stamp))
        with ThreadPool(8) as pool:
            files = {m: f for m, f in zip(months, pool.map(load, months)) if f is not None}
            if not files:
                raise ValueError(f"Keine Archivdaten fuer {symbol} {timeframe}")
            # Was noch nicht als Monat vorliegt, gibt es tageweise; bei einer Luecke aufhoeren.
            # Mehr als zwei Monate fehlen nur bei ausgelisteten Coins, da kommt nichts mehr.
            days = pd.period_range((max(files) + 1).start_time, today - pd.Timedelta("1D"), freq="D")[:62]
            daily = list(takewhile(lambda f: f is not None, pool.map(load, days)))
        df = pd.concat([*files.values(), *daily]).drop_duplicates("timestamp").sort_values("timestamp")
        df.index = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
        return df[COLS].iloc[-bars:]


def make_exchange(name: str):
    if name == "archiv":
        return Archive()
    import ccxt

    opts: dict = {"enableRateLimit": True}
    if name == "binance":
        # ccxt laedt sonst auch die Futures-Maerkte mit. Die sind in manchen Laendern gesperrt,
        # und dann scheitert der ganze Abruf, obwohl der Bot nur Spot-Kurse braucht.
        opts["options"] = {"fetchMarkets": {"types": ["spot"]}}
    return getattr(ccxt, name)(opts)


def fetch_ohlcv(ex, symbol: str, timeframe: str, bars: int) -> pd.DataFrame:
    """Die letzten `bars` Kerzen (inkl. der noch laufenden) per ccxt, seitenweise."""
    if isinstance(ex, Archive):
        return ex.candles(symbol, timeframe, bars + 2)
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
