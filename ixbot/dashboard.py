"""Oberflaeche fuer den Paper-Bot: lokale Webseite im Browser.

  python -m ixbot.dashboard

Startet den Bot sofort mit 20 Coins auf 4h und oeffnet http://127.0.0.1:8765. Die Seite
zeigt Kontostand, Kontoverlauf und offene Positionen. Sie ist nur vom eigenen Rechner aus
erreichbar. Es werden keine echten Orders gesendet.
"""
from __future__ import annotations

import argparse
import csv
import http.client
import json
import os
import threading
import time
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import data
from .config import Config
from .paper import LOG_LINES, RETRY_S, PaperBot, account_files, describe_failures, hold_btc, log

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRESETS = {"standard": None,  # nur "full"-Einstiege, fuer 4h gedacht; die anderen beiden fuer 1h
           "v1": os.path.join(ROOT, "configs", "v1_alle_einstiege.json"),
           "trend_long": os.path.join(ROOT, "configs", "v2_trend_long.json")}
TIMEFRAMES = ["15m", "1h", "4h"]
# Die 20 liquiden Coins, auf denen die Regeln geprueft wurden (siehe README)
DEFAULT_SYMBOLS = [c + "/USDT" for c in ("BTC ETH SOL BNB XRP DOGE AVAX LINK ADA DOT LTC ATOM "
                                         "NEAR UNI AAVE TRX BCH ETC FIL INJ").split()]
HTML_PATH = os.path.join(os.path.dirname(__file__), "dashboard.html")


class Controller:
    """Haelt die Einstellungen und laesst den Bot in einem Hintergrund-Thread laufen."""

    def __init__(self, exchange: str, symbols: list[str], timeframe: str, preset: str,
                 equity: float, state_file: str, trades_file: str,
                 exchange_factory=data.make_exchange):
        self.settings = {"exchange": exchange, "symbols": symbols, "timeframe": timeframe,
                         "preset": preset}
        self.equity, self.state_file, self.trades_file = equity, state_file, trades_file
        self.factory = exchange_factory
        self.bot: PaperBot | None = None
        self.thread: threading.Thread | None = None
        self.error: str | None = None
        self.btc: list = []  # zum Vergleich: dasselbe Startgeld in Bitcoin
        self.last_check = self.next_check = 0.0
        self._stop = False
        self._evt = threading.Event()
        self._lock = threading.Lock()

    @property
    def running(self) -> bool:
        return bool(self.thread and self.thread.is_alive())

    def start(self, new: dict | None = None) -> None:
        with self._lock:
            if self.running:
                return
            if new:
                self._apply(new)
            self._stop, self.error = False, None
            self._evt.clear()
            self.thread = threading.Thread(target=self._loop, daemon=True)
            self.thread.start()

    def _apply(self, new: dict) -> None:
        syms = [s.strip().upper() for s in new.get("symbols", []) if s.strip()]
        if not syms or any("/" not in s or len(s) > 20 for s in syms) or len(syms) > 30:
            raise ValueError("Coins bitte als Paare angeben, z. B. BTC/USDT")
        if new.get("timeframe") not in TIMEFRAMES:
            raise ValueError("Unbekannter Zeitrahmen")
        if new.get("preset") not in PRESETS:
            raise ValueError("Unbekannte Regelversion")
        self.settings.update(symbols=syms, timeframe=new["timeframe"], preset=new["preset"])

    def stop(self) -> None:
        self._stop = True
        self._evt.set()

    def check_now(self) -> None:
        self._evt.set()

    def _loop(self) -> None:
        s = self.settings
        while True:  # Start so lange wiederholen, bis die Boerse erreichbar ist
            try:
                ex = self.factory(s["exchange"])
                cfg = Config.load(PRESETS[s["preset"]])
                self.bot = PaperBot(ex, s["symbols"], s["timeframe"], cfg, self.equity,
                                    self.state_file, self.trades_file)
                tf_s = ex.parse_timeframe(s["timeframe"])
                break
            except Exception as exc:
                self.error = f"{type(exc).__name__}: {exc}"
                log(f"Start fehlgeschlagen, neuer Versuch in {RETRY_S} s: {self.error}")
                if self._evt.wait(RETRY_S) and self._stop:
                    return
                self._evt.clear()
        log(f"Bot gestartet: {', '.join(s['symbols'])} auf {s['timeframe']}")
        total = len(s["symbols"])
        while not self._stop:
            failed: dict[str, str] = {}
            try:
                failed = self.bot.step()
                self.error = describe_failures(failed, total) if failed else None
            except Exception as exc:
                self.error = f"{type(exc).__name__}: {exc}"
            if self.error:
                log(f"Fehler: {self.error}")
            if len(failed) < total:
                self._compare(ex)
            self.last_check = time.time()
            self.next_check = self.last_check - self.last_check % tf_s + tf_s + 5
            if len(failed) == total:  # Boerse nicht erreichbar: nicht bis zur naechsten Kerze warten
                self.next_check = min(self.next_check, self.last_check + RETRY_S)
            self._evt.clear()
            while not self._stop and time.time() < self.next_check:
                if self._evt.wait(min(60.0, max(0.5, self.next_check - time.time()))):
                    break
                self._refresh_prices(ex)
        log("Bot gestoppt.")

    def _compare(self, ex) -> None:
        curve = self._curve()
        try:
            self.btc = hold_btc(ex, curve[0][0], self.bot.start_equity) if curve else []
        except Exception as exc:  # nur der Massstab fehlt, der Bot laeuft normal weiter
            log(f"Vergleich mit Bitcoin nicht moeglich: {type(exc).__name__}: {exc}")

    def _refresh_prices(self, ex) -> None:
        if not hasattr(ex, "fetch_ticker"):
            return
        for sym, eng in self.bot.engines.items():
            if eng.pos:
                try:
                    price = float(ex.fetch_ticker(sym)["last"])
                    if 0.5 < price / self.bot.last_price[sym] < 2:  # sonst wurde der Coin umgestellt
                        self.bot.last_price[sym] = price
                except Exception:
                    pass

    # ---- Daten fuer die Seite ----
    def _trades(self) -> list[dict]:
        if not os.path.exists(self.trades_file):
            return []
        with open(self.trades_file, newline="") as fh:
            rows = list(csv.DictReader(fh))
        for r in rows:
            for k in ("entry", "exit", "qty", "pnl", "r", "equity"):
                r[k] = float(r[k])
        return rows

    def _curve(self, limit: int = 1500) -> list[list]:
        path = os.path.splitext(self.state_file)[0] + "_equity.csv"
        if not os.path.exists(path):
            return []
        with open(path, newline="") as fh:
            rows = [[r["time"], float(r["equity"])] for r in csv.DictReader(fh)]
        thin = rows[::max(1, len(rows) // limit)]  # lange Verlaeufe ausduennen
        return thin if not rows or thin[-1] is rows[-1] else thin + rows[-1:]

    def _saved_state(self) -> dict:
        if os.path.exists(self.state_file):
            with open(self.state_file) as fh:
                return json.load(fh)
        return {}

    def status(self) -> dict:
        trades = self._trades()
        bot = self.bot
        # Die Datei nur lesen, solange kein Bot laeuft: Unter Windows koennte er sie sonst
        # nicht ersetzen, waehrend die Seite sie gerade offen hat.
        st = {} if bot else self._saved_state()
        equity = bot.acc.equity if bot else st.get("equity", self.equity)
        start = bot.start_equity if bot else st.get("start_equity", self.equity)
        positions = []
        engines = ({s: e.state()["pos"] for s, e in bot.engines.items()} if bot
                   else {s: e.get("pos") for s, e in st.get("engines", {}).items()})
        for sym, p in engines.items():
            if not p:
                continue
            price = bot.last_price.get(sym) if bot else None
            open_pnl = p["side"] * (price - p["entry"]) * p["qty"] - p["entry_fee"] if price else None
            positions.append({
                "symbol": sym, "side": "long" if p["side"] == 1 else "short", "kind": p["kind"],
                "entry": p["entry"], "stop": p["stop"], "tp": p["tp"], "qty": p["qty"],
                "entry_time": p["entry_time"], "price": price, "open_pnl": open_pnl,
                "open_r": open_pnl / p["risk_amount"] if open_pnl is not None and p["risk_amount"] else None,
            })
        wins = sum(1 for t in trades if t["pnl"] > 0)
        return {
            "running": self.running, "error": self.error, "settings": self.settings,
            "timeframes": TIMEFRAMES, "presets": list(PRESETS),
            "equity": equity, "start_equity": start,
            "last_check": self.last_check, "next_check": self.next_check if self.running else 0,
            "positions": positions, "trades": trades, "curve": self._curve(), "btc": self.btc,
            "open_pnl": sum(p["open_pnl"] or 0.0 for p in positions),
            "stats": {"count": len(trades),
                      "win_rate": 100 * wins / len(trades) if trades else None,
                      "avg_r": sum(t["r"] for t in trades) / len(trades) if trades else None},
            "log": list(LOG_LINES)[-80:],
        }


def make_handler(ctl: Controller):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # Konsole nicht mit Seitenaufrufen fluten
            pass

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code: int = 200) -> None:
            self._send(code, json.dumps(obj).encode(), "application/json")

        def do_GET(self):
            if self.path == "/":
                with open(HTML_PATH, "rb") as fh:
                    self._send(200, fh.read(), "text/html; charset=utf-8")
            elif self.path == "/api/status":
                self._json(ctl.status())
            else:
                self._send(404, b"not found", "text/plain")

        def do_POST(self):
            # Eigener Header: fremde Webseiten koennen ihn nicht ohne CORS-Freigabe senden
            if self.headers.get("X-IXBot") != "1":
                return self._json({"error": "forbidden"}, 403)
            n = int(self.headers.get("Content-Length") or 0)
            try:
                body = json.loads(self.rfile.read(n) or b"{}") if n < 10_000 else {}
                if self.path == "/api/start":
                    ctl.start(body or None)
                elif self.path == "/api/stop":
                    ctl.stop()
                elif self.path == "/api/check":
                    ctl.check_now()
                else:
                    return self._json({"error": "not found"}, 404)
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
            self._json({"ok": True})

    return Handler


class Server(ThreadingHTTPServer):
    # Unter Windows liesse diese Option zwei Programme gleichzeitig auf denselben Port
    allow_reuse_address = os.name != "nt"


def serve(ctl: Controller, port: int) -> Server:
    return Server(("127.0.0.1", port), make_handler(ctl))


def is_running(port: int) -> bool:
    """Antwortet auf diesem Port schon eine ixbot-Oberflaeche?"""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://127.0.0.1:{port}/api/status", timeout=3) as r:
            st = json.load(r)
        return isinstance(st, dict) and "start_equity" in st
    except (OSError, ValueError, http.client.HTTPException):
        return False


def main() -> None:
    ap = argparse.ArgumentParser(description="Oberflaeche fuer den IXStrategy-Paper-Bot")
    ap.add_argument("--exchange", default="binance", help="ccxt-Name (binance, bybit, okx) oder archiv")
    ap.add_argument("--symbols", nargs="+", default=DEFAULT_SYMBOLS)
    ap.add_argument("--timeframe", default="4h", choices=TIMEFRAMES)
    ap.add_argument("--preset", default="standard", choices=list(PRESETS))
    ap.add_argument("--equity", type=float, default=10_000.0)
    ap.add_argument("--state", help="Datei des Kontos, Standard: paper_<Zeitrahmen>_state.json")
    ap.add_argument("--trades", help="Standard: neben der Datei des Kontos, mit der Endung _trades.csv")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-autostart", action="store_true", help="Bot nicht sofort starten")
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    url = f"http://127.0.0.1:{a.port}"
    if is_running(a.port):
        # z. B. start.bat ein zweites Mal geoeffnet. Zwei Bots auf denselben Dateien wuerden
        # sich gegenseitig den Kontostand ueberschreiben, also nur die Seite zeigen.
        print(f"Der Bot laeuft bereits: {url}", flush=True)
        if not a.no_browser:
            webbrowser.open(url)
        return
    ctl = Controller(a.exchange, a.symbols, a.timeframe, a.preset, a.equity,
                     *account_files(a.timeframe, a.state, a.trades))
    try:
        srv = serve(ctl, a.port)
    except OSError as exc:
        raise SystemExit(f"Port {a.port} ist belegt ({exc}). Mit --port eine andere Nummer waehlen.")
    print(f"Oberflaeche laeuft auf {url}  (Beenden mit Strg+C)", flush=True)
    if not a.no_autostart:
        ctl.start()
    if not a.no_browser:
        threading.Timer(0.5, webbrowser.open, args=(url,)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        ctl.stop()
        print("Beendet.")


if __name__ == "__main__":
    main()
