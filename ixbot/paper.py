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

from . import data
from .backtest import ROW_COLS
from .config import Config
from .engine import Account, Engine, process_bar
from .strategy import compute_features, min_bars

TRADE_FIELDS = ["symbol", "side", "kind", "entry_time", "exit_time", "entry", "exit",
                "qty", "pnl", "r", "reason", "equity"]
RETRY_S = 60  # Wartezeit, wenn die Boerse gar nicht erreichbar war

LOG_LINES: deque = deque(maxlen=200)  # fuer die Oberflaeche (ixbot.dashboard)


def log(msg: str) -> None:
    line = f"[{datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S}] {msg}"
    LOG_LINES.append(line)
    print(line, flush=True)


def describe_failures(failed: dict[str, str], total: int) -> str:
    """Eine Zeile fuer Protokoll und Oberflaeche."""
    names = "alle" if len(failed) == total else ", ".join(failed)
    return f"{len(failed)} von {total} Coins ausgelassen ({names}): {next(iter(failed.values()))}"


def default_files(timeframe: str) -> tuple[str, str]:
    """Je Zeitrahmen ein eigenes Konto, damit sich die Ergebnisse nicht vermischen."""
    return f"paper_{timeframe}_state.json", f"paper_{timeframe}_trades.csv"


class PaperBot:
    def __init__(self, ex, symbols, timeframe, cfg: Config, equity: float,
                 state_file: str, trades_file: str):
        self.ex, self.symbols, self.tf, self.cfg = ex, symbols, timeframe, cfg
        self.state_file, self.trades_file = state_file, trades_file
        self.equity_file = os.path.splitext(state_file)[0] + "_equity.csv"
        self.acc = Account(equity=equity)
        self.engines = {s: Engine(cfg, self.acc, s) for s in symbols}
        self.last_bar: dict[str, int] = {}
        self.last_price: dict[str, float] = {}
        self.start_equity = equity
        self.bars = cfg.ema_major2 * 2 + cfg.range_len // 2
        # Der Tagesfilter muss das ganze Kerzenfenster abdecken, nicht nur die letzten Tage
        self.days = max(120, self.bars * ex.parse_timeframe(timeframe) // 86400 + 50)
        self._load()

    def _load(self) -> None:
        if not os.path.exists(self.state_file):
            return
        with open(self.state_file) as fh:
            st = json.load(fh)
        self.acc.equity = st["equity"]
        self.start_equity = st.get("start_equity", self.start_equity)
        self.last_bar = st.get("last_bar", {})
        for s, e in st.get("engines", {}).items():
            if s in self.engines:
                self.engines[s].restore(e)
        log(f"Zustand geladen: Konto {self.acc.equity:.2f}")

    def _save(self) -> None:
        st = {"equity": self.acc.equity, "start_equity": self.start_equity,
              "last_bar": self.last_bar,
              "engines": {s: e.state() for s, e in self.engines.items()}}
        tmp = self.state_file + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(st, fh, indent=1)
        os.replace(tmp, self.state_file)

    def _flush_trades(self) -> None:
        if not self.acc.trades:
            return
        new = not os.path.exists(self.trades_file)
        with open(self.trades_file, "a", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=TRADE_FIELDS)
            if new:
                w.writeheader()
            w.writerows(self.acc.trades)
        self.acc.trades.clear()

    def step(self) -> dict[str, str]:
        """Neue abgeschlossene Kerzen aller Coins verarbeiten, in zeitlicher Reihenfolge.

        War der Rechner aus, werden die verpassten Kerzen nachgeholt, als waere der Bot
        durchgelaufen. Ein Fehler bei einem Coin haelt die anderen nicht auf; seine Kerzen
        kommen bei der naechsten Pruefung dran. Gibt {Symbol: Fehlertext} zurueck.
        """
        failed: dict[str, str] = {}
        bars: dict = {}     # Kerzenzeit -> [(Engine, Kerze), ...]
        forming: dict = {}  # Symbol -> laufende Kerze
        for sym in self.symbols:
            try:
                new, forming[sym] = self._load_bars(sym)
            except Exception as exc:
                failed[sym] = f"{type(exc).__name__}: {exc}"
                continue
            for t, r in new.iterrows():
                bars.setdefault(t, []).append((self.engines[sym], r.to_dict()))
        for t in sorted(bars):
            for m in process_bar(t, bars[t]):
                log(m)
            for eng, _ in bars[t]:
                self.last_bar[eng.symbol] = int(t.value // 10**6)
        for sym, bar in forming.items():  # frische Signale zum Open der laufenden Kerze fuellen
            m = self.engines[sym].fill_pending(bar.name, float(bar["open"]))
            if m:
                log(m)
        if forming:
            self._flush_trades()
            self._save()
            self._snapshot()
        return failed

    def _load_bars(self, sym: str):
        """Kurse holen und auswerten: (neue abgeschlossene Kerzen mit Signalen, laufende Kerze)."""
        df = data.fetch_ohlcv(self.ex, sym, self.tf, self.bars)
        need = min_bars(self.cfg) + 2  # Vorlauf + eine auswertbare + die laufende Kerze
        if len(df) < need:  # sonst kaeme nie ein Signal, ohne dass man merkt, warum
            raise ValueError(f"Boerse liefert nur {len(df)} Kerzen, gebraucht werden {need}")
        daily = data.fetch_ohlcv(self.ex, sym, "1d", self.days) if self.cfg.use_daily_filter else None
        forming, closed = df.iloc[-1], df.iloc[:-1]
        self.last_price[sym] = float(forming["close"])
        f = compute_features(closed, self.cfg, daily)
        last = self.last_bar.get(sym)
        new = f[f.index.as_unit("ms").astype("int64") > last] if last else f.iloc[-1:]
        return new[ROW_COLS], forming

    def open_pnl(self) -> float:
        """Unrealisierter Gewinn/Verlust aller offenen Positionen zum letzten Kurs."""
        total = 0.0
        for sym, eng in self.engines.items():
            p, px = eng.pos, self.last_price.get(sym)
            if p and px:
                total += p.side * (px - p.entry) * p.qty
        return total

    def _snapshot(self) -> None:
        """Kontostand inkl. offener Positionen fuer die Verlaufskurve festhalten."""
        if any(e.pos and s not in self.last_price for s, e in self.engines.items()):
            return  # nach einem Neustart fehlt noch ein Kurs: keinen falschen Punkt zeichnen
        new = not os.path.exists(self.equity_file)
        with open(self.equity_file, "a", newline="") as fh:
            w = csv.writer(fh)
            if new:
                w.writerow(["time", "equity"])
            w.writerow([datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        round(self.acc.equity + self.open_pnl(), 2)])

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
    ap.add_argument("--exchange", default="binance", help="ccxt-Name, z.B. binance, bybit, okx")
    ap.add_argument("--symbols", nargs="+", default=["BTC/USDT"])
    ap.add_argument("--timeframe", default="4h")
    ap.add_argument("--equity", type=float, default=10_000.0, help="Startkapital (Spielgeld)")
    ap.add_argument("--config")
    ap.add_argument("--state", help="Standard: paper_<Zeitrahmen>_state.json")
    ap.add_argument("--trades", help="Standard: paper_<Zeitrahmen>_trades.csv")
    ap.add_argument("--once", action="store_true", help="nur einen Durchlauf, dann beenden")
    a = ap.parse_args()
    state, trades = default_files(a.timeframe)
    bot = PaperBot(data.make_exchange(a.exchange), a.symbols, a.timeframe,
                   Config.load(a.config), a.equity, a.state or state, a.trades or trades)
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
