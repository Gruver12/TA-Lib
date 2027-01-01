"""Bot einmal laufen lassen und den Stand als Seite schreiben (README.md und kurve.svg).

  python -m ixbot.report --dir stand --start 2026-12-01

Gedacht fuer den taeglichen Lauf auf GitHub ohne eigenen Rechner, siehe
.github/workflows/paper-bot.yml. Die Kurse kommen aus dem Binance-Archiv und enden am Vortag.
"""
from __future__ import annotations

import argparse
import os

import pandas as pd

from . import data
from .config import Config
from .dashboard import DEFAULT_SYMBOLS, Controller
from .paper import PaperBot, default_files, describe_failures, log


def de(x: float, digits: int = 2, sign: bool = False) -> str:
    """Zahl in deutscher Schreibweise: 1.234,50 oder +3,20."""
    return f"{x:{'+' if sign else ''},.{digits}f}".translate(str.maketrans(",.-", ".,\u2212"))


def day(t) -> str:
    return f"{pd.Timestamp(t):%d.%m.%Y}"


def chart(points: list, start: float) -> str:
    """Kontostand im Verlauf als SVG, auch auf dem Handy lesbar. points: [[Zeit, Konto], ...]"""
    W, H, left, right, top, bottom = 600, 320, 76, 84, 24, 44
    x = [pd.Timestamp(t).timestamp() for t, _ in points]
    y = [v for _, v in points]
    lo, hi = min(*y, start), max(*y, start)
    pad = max((hi - lo) * 0.12, start * 0.002)
    lo, hi = lo - pad, hi + pad
    X = lambda v: left + (v - x[0]) / max(x[-1] - x[0], 1) * (W - left - right)
    Y = lambda v: top + (hi - v) / (hi - lo) * (H - top - bottom)
    step = next(n * 10 ** k for k in range(9) for n in (1, 2, 5) if (hi - lo) / (n * 10 ** k) <= 5)
    grid = [g * step for g in range(int(lo // step) + 1, int(hi // step) + 1)]
    small = 'font-size="15" fill="#666666"'
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" '
           'font-family="system-ui, -apple-system, Segoe UI, Roboto, sans-serif">',
           f"<title>Kontostand vom {day(points[0][0])} bis {day(points[-1][0])}: {de(y[-1])}</title>",
           f'<rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="10" fill="#ffffff" stroke="#e3e3df"/>']
    for g in grid:
        out.append(f'<line x1="{left}" x2="{W - right}" y1="{Y(g):.1f}" y2="{Y(g):.1f}" stroke="#ececea"/>'
                   f'<text x="{left - 8}" y="{Y(g) + 5:.1f}" text-anchor="end" {small}>{de(g, 0)}</text>')
    out.append(f'<line x1="{left}" x2="{W - right}" y1="{Y(start):.1f}" y2="{Y(start):.1f}" '
               'stroke="#666666" stroke-width="1.5" stroke-dasharray="6 4"/>')
    for t, anchor, at in ((points[0][0], "start", left), (points[-1][0], "end", W - right)):
        out.append(f'<text x="{at}" y="{H - 15}" text-anchor="{anchor}" {small}>{day(t)}</text>')
    line = " ".join(f"{X(a):.1f},{Y(b):.1f}" for a, b in zip(x, y))
    ex, ey = X(x[-1]), Y(y[-1])
    out.append(f'<polyline points="{line}" fill="none" stroke="#257de0" stroke-width="2" '
               'stroke-linejoin="round" stroke-linecap="round"/>'
               f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="5" fill="#257de0" stroke="#ffffff" stroke-width="2"/>'
               f'<text x="{ex + 11:.1f}" y="{ey + 5:.1f}" font-size="16" font-weight="600" '
               f'fill="#191919">{de(y[-1], 0)}</text></svg>')
    return "\n".join(out) + "\n"


def page(st: dict, until, missing: list = ()) -> str:
    """Statusseite in Markdown: Kontostand, Kurve, offene Positionen."""
    total = st["equity"] + st["open_pnl"]
    gain = total - st["start_equity"]
    num = lambda x: f"{x:.6g}".replace(".", ",")
    lines = [f"# Paper-Bot: Stand {day(until)}", "",
             "Spielgeld, keine echten Orders. 20 Coins auf 4h-Kerzen mit den Standardregeln. "
             "Die Seite erneuert sich jeden Morgen von selbst.", ""]
    if missing:
        lines += [f"**Hinweis:** Diesmal ohne Kurse für {', '.join(missing)}. "
                  "Der nächste Lauf holt das nach.", ""]
    lines += ["| Kontostand | Gewinn / Verlust | Beendete Trades |", "|---|---|---|",
              f"| **{de(total)}** | {de(gain, sign=True)} ({de(100 * gain / st['start_equity'], 1, True)} %) "
              f"| {st['stats']['count']} |", "",
              "![Kontostand im Verlauf, gestrichelt das Startkapital](kurve.svg)", "",
              "## Offene Positionen", ""]
    if st["positions"]:
        # Das Wichtigste nach links: Am Handy ist nur der Anfang der Tabelle zu sehen
        lines += ["| Coin | Richtung | Offen | Einstieg | Kurs | Stop | Seit |",
                  "|---|---|--:|--:|--:|--:|---|"]
        for p in st["positions"]:
            lines.append(f"| {p['symbol'].split('/')[0]} | {p['side'].capitalize()} "
                         f"| {de(p['open_pnl'], sign=True)} | {num(p['entry'])} | {num(p['price'])} "
                         f"| {num(p['stop'])} | {day(p['entry_time'])} |")
    else:
        lines.append("Keine offene Position. Einstiege sind selten, oft vergehen Tage bis Wochen.")
    return "\n".join(lines) + "\n"


def run(ex, out: str, start: str | None = None, timeframe: str = "4h", equity: float = 10_000.0) -> dict:
    os.makedirs(out, exist_ok=True)
    state, trades = (os.path.join(out, f) for f in default_files(timeframe))
    ctl = Controller("", DEFAULT_SYMBOLS, timeframe, "standard", equity, state, trades)
    bot = ctl.bot = PaperBot(ex, DEFAULT_SYMBOLS, timeframe, Config(), equity, state, trades, start)
    failed = bot.step()
    if failed:
        log("Fehler: " + describe_failures(failed, len(DEFAULT_SYMBOLS)))
    if len(failed) == len(DEFAULT_SYMBOLS):
        raise SystemExit("Keine Kurse bekommen, der alte Stand bleibt.")
    st = ctl.status()
    # Die letzte Kerze gilt dem Bot als laufend. Ihr Kurs steckt schon im Kontostand.
    end = pd.Timestamp(max(bot.last_bar.values()) + 2 * bot.tf_ms, unit="ms", tz="UTC")
    until = min(end - pd.Timedelta("1min"), pd.Timestamp.now(tz="UTC"))
    with open(os.path.join(out, "README.md"), "w", encoding="utf-8") as fh:
        fh.write(page(st, until, list(failed)))
    with open(os.path.join(out, "kurve.svg"), "w", encoding="utf-8") as fh:
        fh.write(chart(st["curve"] + [[until, st["equity"] + st["open_pnl"]]], st["start_equity"]))
    log(bot.status())
    return st


def main() -> None:
    ap = argparse.ArgumentParser(description="Paper-Bot einmal laufen lassen und Statusseite schreiben")
    ap.add_argument("--dir", default="stand", help="Ordner fuer Konto, Trades und Seite")
    ap.add_argument("--start", help="erster Tag eines neuen Kontos (JJJJ-MM-TT)")
    ap.add_argument("--exchange", default="archiv", help="archiv oder ein ccxt-Name")
    a = ap.parse_args()
    run(data.make_exchange(a.exchange), a.dir, a.start)


if __name__ == "__main__":
    main()
