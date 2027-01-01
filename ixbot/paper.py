"""Paper-Trading mit Live-Kursen und Spielgeld. Kein API-Key, keine echten Orders.

  python -m ixbot.paper --exchange binance --symbols BTC/USDT ETH/USDT --timeframe 4h

Zustand (Konto, offene Positionen) liegt in paper_4h_state.json und uebersteht Neustarts.
Abgeschlossene Trades stehen in paper_4h_trades.csv.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import time
from collections import deque
from datetime import datetime, timezone

import pandas as pd

from . import data
from .backtest import ROW_COLS
from .config import Config
from .engine import Account, Engine, process_bar
from .strategy import compute_features, min_bars

TRADE_FIELDS = ["symbol", "side", "kind", "entry_time", "exit_time", "entry", "exit",
                "qty", "pnl", "r", "reason", "equity"]
RETRY_S = 60  # Wartezeit, wenn die Boerse gar nicht erreichbar war
DAY_MS = 86_400_000
SILENT_DAYS, GONE_DAYS = 3, 14  # so lange ohne neue Kurse: melden bzw. Position schliessen

LOG_LINES: deque = deque(maxlen=200)  # fuer die Oberflaeche (ixbot.dashboard)


def log(msg: str) -> None:
    line = f"[{datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S}] {msg}"
    LOG_LINES.append(line)
    print(line, flush=True)


def describe_failures(failed: dict[str, str], total: int) -> str:
    """Eine Zeile fuer Protokoll und Oberflaeche."""
    names = "alle" if len(failed) == total else ", ".join(failed)
    return f"{len(failed)} von {total} Coins ausgelassen ({names}): {next(iter(failed.values()))}"


def hold_btc(ex, since, equity: float) -> list[list]:
    """Massstab: [[Zeit, Wert], ...], haette man am ersten Tag des Kontos nur Bitcoin gekauft."""
    begin = pd.Timestamp(since).normalize()
    today = pd.Timestamp(ex.milliseconds(), unit="ms", tz="UTC").normalize()
    close = data.fetch_ohlcv(ex, "BTC/USDT", "1d", (today - begin).days + 1)["close"]
    close = close[(close.index >= begin - pd.Timedelta("1D")) & (close.index < today)]
    if close.empty or close.index[0] >= begin:
        raise ValueError("keine Bitcoin-Kurse vom Starttag")
    cost = (Config().fee_pct + Config().slippage_pct) / 100
    return [[(t + pd.Timedelta("1D")).strftime("%Y-%m-%dT%H:%M:%SZ"), round(equity * (1 - cost) * c / close.iloc[0], 2)]
            for t, c in close.items()]


def count_lines(path: str) -> int:
    if not os.path.exists(path):
        return 0
    with open(path, "rb") as fh:
        return sum(1 for _ in fh)


def trim(path: str, lines: int) -> None:
    """Zeilen entfernen, die der gespeicherte Zustand nicht kennt (Absturz mitten im Schreiben).
    Der Bot verarbeitet dieselben Kerzen gleich noch einmal, sonst staende alles doppelt da."""
    if count_lines(path) > lines:
        with open(path, "rb") as fh:
            keep = fh.readlines()[:lines]
        with open(path + ".tmp", "wb") as fh:
            fh.writelines(keep)
        os.replace(path + ".tmp", path)


def to_disk(fh) -> None:
    """Nicht im Zwischenspeicher lassen: Nach einem Stromausfall waere die Datei sonst leer."""
    fh.flush()
    os.fsync(fh.fileno())


def append(path: str, header: list, rows: list) -> None:
    """Zeilen an eine CSV-Datei haengen, eine neue oder leere bekommt zuerst die Kopfzeile."""
    new = count_lines(path) == 0
    with open(path, "a", newline="") as fh:
        csv.writer(fh).writerows(([header] if new else []) + rows)
        to_disk(fh)


def put_aside(path: str) -> str:
    """Datei umbenennen, ohne eine frueher beiseitegelegte zu ueberschreiben."""
    k = 1
    while os.path.exists(f"{path}.{k}.alt"):
        k += 1
    os.replace(path, f"{path}.{k}.alt")
    return f"{path}.{k}.alt"


def account_files(timeframe: str, state: str | None = None, trades: str | None = None) -> tuple[str, str]:
    """Dateien fuer Zustand und Trades. Jeder Zeitrahmen und jeder eigene Name fuer den Zustand
    (--state) ist ein eigenes Konto, damit sich die Ergebnisse nicht vermischen."""
    state = state or f"paper_{timeframe}_state.json"
    return state, trades or os.path.splitext(state)[0].removesuffix("_state") + "_trades.csv"


class PaperBot:
    def __init__(self, ex, symbols, timeframe, cfg: Config, equity: float,
                 state_file: str, trades_file: str, start: str | None = None):
        """start: Ein NEUES Konto beginnt mit der ersten Kerze dieses Tages (JJJJ-MM-TT).

        cfg gilt nur fuer ein neues Konto. Ein bestehendes behaelt die Regeln, mit denen es
        begonnen hat, sonst waere sein Ergebnis nach einer Regelaenderung nichts mehr wert.
        """
        st = {}
        if os.path.exists(state_file):
            with open(state_file) as fh:
                st = json.load(fh)
        if "config" in st:
            kept = Config.restore(st["config"])
            if kept != cfg:
                log("Hinweis: Dieses Konto behaelt seine bisherigen Regeln. Neue Regeln brauchen ein "
                    "neues Konto, also eine eigene Datei (--state).")
            cfg = kept
        self.ex, self.symbols, self.tf, self.cfg = ex, symbols, timeframe, cfg
        self.state_file, self.trades_file = state_file, trades_file
        self.equity_file = os.path.splitext(state_file)[0] + "_equity.csv"
        self.acc = Account(equity=equity)
        self.engines = {s: Engine(cfg, self.acc, s) for s in symbols}
        self.last_bar: dict[str, int] = {}
        self.last_price: dict[str, float] = {}
        self.silent: dict[str, int] = {}  # Coin -> seit wann er keine Kurse mehr liefert
        self.live = False                 # liefert die Boerse auch die gerade laufende Kerze?
        self.curve: list = []
        self.start_equity = equity
        self.bars = cfg.ema_major2 * 2 + cfg.range_len // 2
        self.tf_ms = ex.parse_timeframe(timeframe) * 1000
        # Die Tagesrichtung entsteht aus den Kerzen selbst; nur kurze Fenster (15m) brauchen Tageskerzen
        self.need_daily = cfg.use_daily_filter and self.bars * self.tf_ms < 120 * DAY_MS
        if st:
            self._load(st)
        else:  # neues Konto: Reste eines anderen nicht mit hineinmischen
            for path in (self.trades_file, self.equity_file):
                if os.path.exists(path):
                    log(f"{path} gehoert zu keinem gespeicherten Konto und heisst jetzt {put_aside(path)}")
        if start and not self.last_bar:
            self.last_bar = {s: int(pd.Timestamp(start, tz="UTC").timestamp() * 1000) - self.tf_ms
                             for s in symbols}

    def _load(self, st: dict) -> None:
        self.acc.equity = st["equity"]
        self.start_equity = st.get("start_equity", self.start_equity)
        self.last_bar = {s: t for s, t in st.get("last_bar", {}).items() if s in self.engines}
        self.last_price = {s: p for s, p in st.get("last_price", {}).items() if s in self.engines}
        self.silent = {s: t for s, t in st.get("silent", {}).items() if s in self.engines}
        if "lines" not in st:  # Stand einer aelteren Version: ab jetzt mitzaehlen
            self._write({**st, "lines": self._lines()})
        else:
            trim(self.trades_file, st["lines"]["trades"])
            trim(self.equity_file, st["lines"]["equity"])
        for s, e in st.get("engines", {}).items():
            if s in self.engines:
                self.engines[s].restore(e)
            elif e.get("pos"):  # Coin aus der Liste genommen: Position nicht einfach vergessen
                old = Engine(self.cfg, self.acc, s)
                old.restore(e)
                t = pd.Timestamp(st["last_bar"][s] + self.tf_ms, unit="ms", tz="UTC")
                log(old.delist(t, st.get("last_price", {}).get(s, old.pos.entry)))
                self.acc.engines.remove(old)
        log(f"Zustand geladen: Konto {self.acc.equity:.2f}")

    def _lines(self) -> dict:
        return {"trades": count_lines(self.trades_file), "equity": count_lines(self.equity_file)}

    def _save(self) -> None:
        """Erst Trades und Kurve, zuletzt der Zustand: Bricht es vorher ab, gilt der alte und die
        Kerzen laufen noch einmal durch."""
        if self.acc.trades:
            append(self.trades_file, TRADE_FIELDS, [[t[k] for k in TRADE_FIELDS] for t in self.acc.trades])
            self.acc.trades.clear()
        append(self.equity_file, ["time", "equity"], self.curve)
        self.curve.clear()
        self._write({"equity": self.acc.equity, "start_equity": self.start_equity, "config": self.cfg.to_dict(),
                     "last_bar": self.last_bar, "last_price": self.last_price, "silent": self.silent,
                     "lines": self._lines(), "engines": {s: e.state() for s, e in self.engines.items()}})

    def _write(self, st: dict) -> None:
        tmp = self.state_file + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(st, fh, indent=1)
            to_disk(fh)
        os.replace(tmp, self.state_file)

    def step(self) -> dict[str, str]:
        """Neue abgeschlossene Kerzen aller Coins verarbeiten, in zeitlicher Reihenfolge.

        War der Rechner aus, werden die verpassten Kerzen nachgeholt, als waere der Bot
        durchgelaufen. Ein Fehler bei einem Coin haelt die anderen nicht auf; seine Kerzen
        kommen bei der naechsten Pruefung dran. Gibt {Symbol: Fehlertext} zurueck.
        """
        failed: dict[str, str] = {}
        bars: dict = {}     # Kerzenzeit -> [(Engine, Kerze), ...]
        running: dict = {}  # Symbol -> laufende Kerze (das Archiv liefert keine)
        now, newest = self.ex.milliseconds(), max(self.last_bar.values(), default=0)
        paused = now - newest > SILENT_DAYS * DAY_MS  # der Bot selbst war laenger weg
        for sym in self.symbols:
            try:
                new, running[sym], end = self._load_bars(sym)
            except Exception as exc:
                failed[sym] = f"{type(exc).__name__}: {exc}"
                continue
            self.silent.pop(sym, None)
            if now - end > SILENT_DAYS * DAY_MS:
                self.silent[sym] = end
                failed[sym] = f"keine Kurse mehr seit {pd.Timestamp(end, unit='ms'):%d.%m.%Y}"
                if sym not in self.last_bar:  # schon beim Start des Kontos tot: gar nicht erst handeln
                    continue
            for t, r in new.iterrows():
                bars.setdefault(t, []).append((self.engines[sym], r.to_dict()))
        if not running:  # gar nichts bekommen: eher ein Netzproblem, also nichts anfassen
            return failed
        for t in sorted(bars):
            for m in process_bar(t, bars[t]):
                log(m)
            for eng, r in bars[t]:
                self.last_bar[eng.symbol] = int(t.value // 10**6)
                self.last_price[eng.symbol] = r["close"]
            if t.value // 10**6 > newest:  # sonst holt nur ein ausgefallener Coin alte Kerzen nach
                self._mark(t)
        # Umbenannt, umgestellt oder ausgelistet: nach zwei Wochen zum letzten Kurs verkaufen. Fehlen
        # alle Coins, liegt es an der Boerse und nicht am Coin. Antwortet einer nur gleich nach einer
        # Pause nicht, kann das ein Aussetzer sein: die naechste Pruefung abwarten.
        for sym in failed if len(failed) < len(self.symbols) else ():
            eng, gone = self.engines[sym], now - self.silent.setdefault(sym, now) > GONE_DAYS * DAY_MS
            if eng.pos and gone and (sym in running or not paused):
                t = pd.Timestamp(self.last_bar[sym] + self.tf_ms, unit="ms", tz="UTC")
                log(eng.delist(t, self.last_price[sym]))
        self.live = False
        for sym, bar in running.items():  # frische Signale zum Open der laufenden Kerze fuellen
            if bar is None:
                continue
            self.live = True
            self.last_price[sym] = float(bar["close"])
            m = self.engines[sym].fill_pending(bar.name, float(bar["open"]))
            if m:
                log(m)
        self._save()
        return failed

    def _load_bars(self, sym: str):
        """Kurse holen und auswerten: (neue abgeschlossene Kerzen mit Signalen, laufende Kerze oder
        None, Ende der letzten abgeschlossenen Kerze in ms)."""
        last = self.last_bar.get(sym)
        # Nach einer Pause entsprechend mehr laden, damit auch die aelteste Kerze vollen Vorlauf hat
        missed = (self.ex.milliseconds() - last) // self.tf_ms if last else 0
        df = data.fetch_ohlcv(self.ex, sym, self.tf, self.bars + missed)
        need = min_bars(self.cfg) + 2  # Vorlauf + eine auswertbare + die laufende Kerze
        # Wurde der Coin umgestellt (1 alter = 100 neue), endet er hier wie im Backtest mit dem alten
        # Kurs; der neue zaehlt erst mit genug Vorlauf. Luecken im Archiv trennen dagegen nicht.
        parts = data.segments(df, need, max_gap="999D")
        if not parts:  # sonst kaeme nie ein Signal, ohne dass man merkt, warum
            raise ValueError(f"Boerse liefert nur {len(df)} Kerzen, gebraucht werden {need}")
        closed, running = parts[-1], None
        # Das Archiv kennt nur fertige Kerzen, bei einer Boerse laeuft die letzte noch. Die eigene
        # Uhr entscheidet das bewusst nicht: Geht sie vor, wuerde sonst eine halbe Kerze ausgewertet.
        if closed.index[-1] == df.index[-1] and not getattr(self.ex, "only_closed", False):
            closed, running = closed.iloc[:-1], closed.iloc[-1]
        daily = (data.fetch_ohlcv(self.ex, sym, "1d", 120 + missed * self.tf_ms // DAY_MS)
                 if self.need_daily else None)
        f = compute_features(closed, self.cfg, daily)
        new = f[f.index.as_unit("ms").astype("int64") > last] if last else f.iloc[-1:]
        return new[ROW_COLS], running, int(closed.index[-1].value // 10**6) + self.tf_ms

    def open_pnl(self) -> float:
        """Gewinn/Verlust aller offenen Positionen zum letzten Kurs, abzueglich Einstiegsgebuehr."""
        total = 0.0
        for sym, eng in self.engines.items():
            p, px = eng.pos, self.last_price.get(sym)
            if p and px:
                total += p.side * (px - p.entry) * p.qty - p.entry_fee
        return total

    def _mark(self, t) -> None:
        """Punkt der Verlaufskurve: Kontostand inkl. offener Positionen zum Schluss der Kerze t."""
        if all(s in self.last_price for s, e in self.engines.items() if e.pos):
            self.curve.append([(t + pd.Timedelta(self.tf_ms, "ms")).strftime("%Y-%m-%dT%H:%M:%SZ"),
                               round(self.acc.equity + self.open_pnl(), 2)])
        # sonst fehlt noch ein Kurs (Konto aus einer aelteren Version): keinen falschen Punkt zeichnen

    def status(self) -> str:
        parts = [f"Konto {self.acc.equity:.2f}"]
        for s, e in self.engines.items():
            if e.pos:
                p = e.pos
                parts.append(f"{s}: {'LONG' if p.side == 1 else 'SHORT'} [{p.kind}] "
                             f"@ {p.entry:.6g} stop {p.stop:.6g}")
        return " | ".join(parts)

    def run(self) -> None:
        tf_s = self.ex.parse_timeframe(self.tf)
        log(f"Paper-Bot gestartet: {self.symbols} {self.tf} | {self.status()}")
        while True:
            failed: dict[str, str] = {}
            try:
                failed = self.step()
                if failed:
                    log("Fehler: " + describe_failures(failed, len(self.symbols)))
                log(self.status())
            except Exception as exc:  # z. B. Datei nicht schreibbar: weiterlaufen
                log(f"Fehler: {type(exc).__name__}: {exc}")
            wait = tf_s - time.time() % tf_s + 5  # kurz nach Kerzenschluss
            time.sleep(min(wait, RETRY_S) if len(failed) == len(self.symbols) else wait)


def main() -> None:
    ap = argparse.ArgumentParser(description="IXStrategy Paper-Trading")
    ap.add_argument("--exchange", default="binance", help="ccxt-Name (binance, bybit, okx) oder archiv")
    ap.add_argument("--symbols", nargs="+", default=["BTC/USDT"])
    ap.add_argument("--timeframe", default="4h")
    ap.add_argument("--equity", type=float, default=10_000.0, help="Startkapital (Spielgeld)")
    ap.add_argument("--config")
    ap.add_argument("--state", help="Datei des Kontos, Standard: paper_<Zeitrahmen>_state.json")
    ap.add_argument("--trades", help="Standard: neben der Datei des Kontos, mit der Endung _trades.csv")
    ap.add_argument("--once", action="store_true", help="nur einen Durchlauf, dann beenden")
    a = ap.parse_args()
    bot = PaperBot(data.make_exchange(a.exchange), a.symbols, a.timeframe, Config.load(a.config),
                   a.equity, *account_files(a.timeframe, a.state, a.trades))
    if a.once:
        failed = bot.step()
        if failed:
            log("Fehler: " + describe_failures(failed, len(a.symbols)))
        log(bot.status())
    else:
        try:
            bot.run()
        except KeyboardInterrupt:
            log("Beendet.")


if __name__ == "__main__":
    main()
