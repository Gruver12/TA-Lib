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
from .paper import (DAY_MS, GONE_DAYS, SILENT_DAYS, PaperBot, account_files, describe_failures,
                    hold_btc, log)


def de(x: float, digits: int = 2, sign: bool = False) -> str:
    """Zahl in deutscher Schreibweise: 1.234,50 oder +3,20."""
    return f"{x:{'+' if sign else ''},.{digits}f}".translate(str.maketrans(",.-", ".,\u2212"))


def day(t) -> str:
    return f"{pd.Timestamp(t):%d.%m.%Y}"


def chart(lines: list, start: float) -> str:
    """Kontostaende im Verlauf als SVG, auch auf dem Handy lesbar.

    lines: [(Name, Farbe, [[Zeit, Konto], ...]), ...], das wichtigste Konto zuerst.
    """
    W, H, left, right, top, bottom = 600, 350, 76, 84, 54, 44
    pts = {name: [(pd.Timestamp(t).timestamp(), v) for t, v in p] for name, _, p in lines}
    times = [t for p in pts.values() for t, _ in p]
    values = [v for p in pts.values() for _, v in p] + [start]
    x0, x1, lo, hi = min(times), max(times), min(values), max(values)
    pad = max((hi - lo) * 0.12, start * 0.002)
    lo, hi = lo - pad, hi + pad
    X = lambda t: left + (t - x0) / max(x1 - x0, 1) * (W - left - right)
    Y = lambda v: top + (hi - v) / (hi - lo) * (H - top - bottom)
    step = next(n * 10 ** k for k in range(9) for n in (1, 2, 5) if (hi - lo) / (n * 10 ** k) <= 5)
    grid = [g * step for g in range(int(lo // step) + 1, int(hi // step) + 1)]
    first, last = (day(pd.Timestamp(t, unit="s")) for t in (x0, max(x0, x1 - 60)))  # 0 Uhr zaehlt zum Vortag
    small = 'font-size="15" fill="#666666"'
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" '
           'font-family="system-ui, -apple-system, Segoe UI, Roboto, sans-serif">',
           f"<title>Kontostand vom {first} bis {last}: "
           + ", ".join(f"{name} {de(p[-1][1], 0)}" for name, p in pts.items()) + "</title>",
           f'<rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="10" fill="#ffffff" stroke="#e3e3df"/>']
    for k, (name, color, _) in enumerate(lines):  # Legende
        at = 20 + k * 190
        out.append(f'<line x1="{at}" x2="{at + 22}" y1="26" y2="26" stroke="{color}" stroke-width="3" '
                   f'stroke-linecap="round"/><text x="{at + 30}" y="31" font-size="15" fill="#191919">{name}</text>')
    for g in grid:
        out.append(f'<line x1="{left}" x2="{W - right}" y1="{Y(g):.1f}" y2="{Y(g):.1f}" stroke="#ececea"/>'
                   f'<text x="{left - 8}" y="{Y(g) + 5:.1f}" text-anchor="end" {small}>{de(g, 0)}</text>')
    out.append(f'<line x1="{left}" x2="{W - right}" y1="{Y(start):.1f}" y2="{Y(start):.1f}" '
               'stroke="#666666" stroke-width="1.5" stroke-dasharray="6 4"/>')
    for text, anchor, at in ((first, "start", left), (last, "end", W - right)):
        out.append(f'<text x="{at}" y="{H - 15}" text-anchor="{anchor}" {small}>{text}</text>')
    for name, color, _ in reversed(lines):  # das wichtigste Konto liegt oben
        ex, ey = X(pts[name][-1][0]), Y(pts[name][-1][1])
        line = " ".join(f"{X(t):.1f},{Y(v):.1f}" for t, v in pts[name])
        out.append(f'<polyline points="{line}" fill="none" stroke="{color}" stroke-width="2" '
                   'stroke-linejoin="round" stroke-linecap="round"/>'
                   f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="5" fill="{color}" stroke="#ffffff" stroke-width="2"/>')
    used: list = []
    for name, _, _ in lines:  # Endstand daneben, solange Platz ist; alle Werte stehen auch in der Tabelle
        ey = Y(pts[name][-1][1])
        if all(abs(ey - u) >= 19 for u in used):
            used.append(ey)
            out.append(f'<text x="{W - right + 11}" y="{ey + 5:.1f}" font-size="16" font-weight="600" '
                       f'fill="#191919">{de(pts[name][-1][1], 0)}</text>')
    return "\n".join(out) + "\n</svg>\n"


def page(st: dict, until, missing: dict | None = None, btc: list = ()) -> str:
    """Statusseite in Markdown: Kontostand, Kurve, offene Positionen.

    missing: {Coin: letzter Tag mit Kursen, oder None bei einem kurzen Aussetzer}
    """
    start = st["start_equity"]
    num = lambda x: f"{x:.6g}".replace(".", ",")
    change = lambda total: f"{de(total - start, sign=True)} ({de(100 * (total / start - 1), 1, True)} %)"
    total, count = st["equity"] + st["open_pnl"], st["stats"]["count"]
    lines = [f"# Paper-Bot: Stand {day(until)}", "",
             "Spielgeld, keine echten Orders. 20 Coins auf 4h-Kerzen mit den Standardregeln. "
             "Die Seite erneuert sich jeden Morgen von selbst.", ""]
    missing = missing or {}
    short = [s.split("/")[0] for s, since in missing.items() if since is None]
    if short:
        lines += [f"**Hinweis:** Diesmal ohne Kurse für {', '.join(short)}. Der nächste Lauf holt das nach.", ""]
    for s, since in missing.items():
        if since is not None:
            lines += [f"**Achtung:** {s.split('/')[0]} liefert seit {day(since)} keine brauchbaren Kurse mehr, "
                      f"vermutlich umbenannt, umgestellt oder ausgelistet. Eine offene Position wird {GONE_DAYS} "
                      "Tage danach zum letzten Kurs verkauft.", ""]
    lines += ["| | Stand | Gewinn / Verlust |", "|---|--:|--:|", f"| **Bot** | **{de(total)}** | {change(total)} |"]
    if btc:
        lines.append(f"| zum Vergleich: Bitcoin halten | {de(btc[-1][1])} | {change(btc[-1][1])} |")
    lines += ["", "![Kontostand im Verlauf, gestrichelt das Startkapital](kurve.svg)", "",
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
    lines += ["", f"Bisher {count} {'beendeter Trade' if count == 1 else 'beendete Trades'}. "
              "Erst nach vielen Trades sagt das Ergebnis etwas aus."]
    return "\n".join(lines) + "\n"


def run(ex, out: str, start: str | None = None, timeframe: str = "4h", equity: float = 10_000.0) -> dict:
    os.makedirs(out, exist_ok=True)
    state, trades = (os.path.join(out, f) for f in account_files(timeframe))
    ctl = Controller("", DEFAULT_SYMBOLS, timeframe, "standard", equity, state, trades)
    bot = ctl.bot = PaperBot(ex, DEFAULT_SYMBOLS, timeframe, Config(), equity, state, trades, start)
    failed = bot.step()
    if failed:
        log("Fehler: " + describe_failures(failed, len(DEFAULT_SYMBOLS)))
    if len(failed) == len(DEFAULT_SYMBOLS):
        raise SystemExit("Keine Kurse bekommen, der alte Stand bleibt.")
    st = ctl.status()
    total = st["equity"] + st["open_pnl"]
    if bot.live:  # Boerse: bis jetzt
        until = pd.Timestamp.now(tz="UTC")
    else:         # Archiv: bis zum Schluss der letzten Kerze, also gestern Mitternacht
        until = pd.Timestamp(max(bot.last_bar.values()) + bot.tf_ms, unit="ms", tz="UTC") - pd.Timedelta("1min")
    if bot.live or not st["curve"]:  # am ersten Tag gibt es noch keine Kerze seit dem Start
        st["curve"].append([until, total])
    lines, btc = [("Bot", "#257de0", st["curve"])], []
    try:
        btc = hold_btc(ex, st["curve"][0][0], st["start_equity"])
        lines.append(("Bitcoin halten", "#9c9c9c", btc))
    except Exception as exc:  # nur der Massstab fehlt, die Seite soll trotzdem erscheinen
        log(f"Vergleich mit Bitcoin nicht moeglich: {type(exc).__name__}: {exc}")
    now = ex.milliseconds()
    missing = {s: pd.Timestamp(t, unit="ms") if now - t > SILENT_DAYS * DAY_MS else None
               for s, t in bot.silent.items() if s in failed}
    for name, text in (("README.md", page(st, until, missing, btc)), ("kurve.svg", chart(lines, st["start_equity"]))):
        with open(os.path.join(out, name), "w", encoding="utf-8") as fh:
            fh.write(text)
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
