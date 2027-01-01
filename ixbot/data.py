"""Kursdaten laden: CSV, Binance-Archiv (data.binance.vision) oder live per ccxt."""
from __future__ import annotations

import glob
import io
import os
import time
import zipfile
from email.utils import parsedate_to_datetime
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


def _archive_url(symbol: str, timeframe: str, stamp: str) -> str:
    """stamp: Monat "2026-11" oder Tag "2026-12-31"."""
    kind = "monthly" if len(stamp) == 7 else "daily"
    return (f"https://data.binance.vision/data/spot/{kind}/klines/{symbol}/{timeframe}/"
            f"{symbol}-{timeframe}-{stamp}.zip")


def _archive_file(symbol: str, timeframe: str, stamp: str) -> pd.DataFrame | None:
    """Eine Datei aus dem Binance-Archiv (Spot), None wenn es sie nicht gibt."""
    r = _session().get(_archive_url(symbol, timeframe, stamp), timeout=60)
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
def _newest_month(timeframe: str) -> pd.Period:
    """Juengster Monat, den es fuer alle Coins gibt. Die Dateien erscheinen um den 8. des Folgemonats,
    manche eine Stunde nach der von Bitcoin; deshalb zaehlt ein Monat erst einen Tag danach."""
    now = pd.Timestamp.now(tz="UTC")
    last = now.tz_localize(None).to_period("M") - 1
    r = _session().head(_archive_url("BTCUSDT", timeframe, str(last)), timeout=60)
    if r.status_code != 404:
        r.raise_for_status()
        if now - parsedate_to_datetime(r.headers["Last-Modified"]) > pd.Timedelta("1D"):
            return last
    return last - 1


def binance_archive(symbol: str, timeframe: str, months: int, cache_dir: str = "data") -> pd.DataFrame:
    """Die letzten `months` Monatsdateien eines Coins, z. B. 'BTCUSDT', mit Zwischenspeicher.

    Der Zwischenspeicher gilt, bis das Archiv einen neuen Monat hat.
    """
    os.makedirs(cache_dir, exist_ok=True)
    newest = _newest_month(timeframe)
    name = os.path.join(cache_dir, f"{symbol}_{timeframe}_{months}m")
    cache = f"{name}_{newest}.csv"
    if os.path.exists(cache):
        return load_csv(cache)
    frames, month = [], newest
    while len(frames) < months:
        raw = _archive_file(symbol, timeframe, str(month))
        if raw is not None:
            frames.append(raw)
        elif frames:  # davor gab es den Coin noch nicht
            break
        elif (newest - month).n >= max(3, months):
            raise RuntimeError(f"Keine Archivdaten fuer {symbol} {timeframe}")
        month -= 1  # auch ohne Datei weiter zurueck: Der Coin kann inzwischen ausgelistet sein
    df = pd.concat(frames).drop_duplicates("timestamp").sort_values("timestamp")
    for old in glob.glob(glob.escape(name) + "[_.]*csv"):
        os.remove(old)
    df.to_csv(cache + ".tmp", index=False)
    os.replace(cache + ".tmp", cache)  # ein Abbruch hinterlaesst so nie eine halbe Datei
    return load_csv(cache)


def segments(df: pd.DataFrame, min_len: int = 1, max_gap: str = "3D") -> list[pd.DataFrame]:
    """Kursreihe an Bruechen trennen: Wurde ein Coin umgestellt oder neu ausgegeben (LUNA 2022),
    laeuft das Kuerzel mit einem ganz anderen Kurs weiter. Das ist kein Gewinn, sondern ein neuer Coin.
    Eine Pause von mehr als max_gap trennt auch ohne Kurssprung.
    """
    jump = df["open"] / df["close"].shift()
    gap = df.index.to_series().diff() > pd.Timedelta(max_gap)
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
        # Mindestens 70 Tage zurueck, denn der letzte Monat erscheint erst um den 8.
        back = max(bars * pd.Timedelta(self.parse_timeframe(timeframe), "s"), pd.Timedelta("70D"))
        months = pd.period_range(today - back, today, freq="M")[:-1]
        load = lambda stamp: _archive_file(symbol.replace("/", ""), timeframe, str(stamp))
        with ThreadPool(8) as pool:
            files = {m: f for m, f in zip(months, pool.map(load, months)) if f is not None}
            if not files:
                raise ValueError(f"Keine Archivdaten fuer {symbol} {timeframe}")
            # Was noch nicht als Monat vorliegt, gibt es tageweise. Mehr als zwei Monate fehlen nur
            # bei ausgelisteten Coins, da kommt nichts mehr.
            days = pd.period_range((max(files) + 1).start_time, today - pd.Timedelta("1D"), freq="D")[:62]
            daily = dict(zip(days, pool.map(load, days)))
        # Fehlt ein Tag, zwei Tage auf ihn warten und dann ohne ihn weitermachen: Manche Dateien
        # kamen erst nach Monaten, und so lange darf ein Coin nicht als ausgelistet gelten.
        known = takewhile(lambda d: daily[d] is not None or today - d.start_time > pd.Timedelta("2D"), days)
        df = pd.concat([*files.values(), *(daily[d] for d in known if daily[d] is not None)])
        df = df.drop_duplicates("timestamp").sort_values("timestamp")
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
