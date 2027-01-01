# ixbot – Paper-Trading-Bot nach dem IXTradingHub-Guidebook

Regelbasierter Nachbau der „IXStrategy“ (Retrace-Einstiege am SuperTrend im EMA1600-Regime).
Der Bot handelt **nur mit Spielgeld**: Er liest öffentliche Live-Kurse, simuliert die Orders
selbst und braucht keinen API-Key.

> Kein Anlagerat. Die Original-Indikatoren (IXTradingHub, IXCipher) sind geschlossene
> TradingView-Skripte; das „R“-Signal ist hier nach der Beschreibung im Guidebook nachgebaut
> und nicht identisch mit dem Original.

## Installation

```bash
pip install -r requirements.txt
```

## Paper-Trading starten

```bash
python -m ixbot.paper --exchange binance --symbols BTC/USDT ETH/USDT SOL/USDT
```

- `--exchange`: jeder ccxt-Name, der genug öffentliche Kerzen liefert (binance, bybit, okx …),
  oder `archiv` für das öffentliche Binance-Archiv. Das ist auch dort erreichbar, wo Binance
  selbst gesperrt ist, hinkt aber einen Tag hinterher.
- `--equity 10000`: Startkapital (Spielgeld)
- `--once`: nur ein Durchlauf (z. B. für cron)
- Zustand liegt in `paper_4h_state.json` und übersteht Neustarts, abgeschlossene Trades stehen
  in `paper_4h_trades.csv`. Jeder Zeitrahmen hat eigene Dateien und damit ein eigenes Konto.
- Der Rechner darf zwischendurch aus sein: Beim nächsten Start holt der Bot die verpassten
  Kerzen in der richtigen Reihenfolge nach, als wäre er durchgelaufen.

Der Bot wertet nur **abgeschlossene** Kerzen aus (wie „Once Per Bar Close“ im Guidebook) und
füllt ein Signal zum Eröffnungskurs der nächsten Kerze. Stops und Take-Profits werden
ebenfalls erst bei Kerzenschluss anhand von Hoch/Tief geprüft.

## Oberfläche (einfachster Start)

```bash
python -m ixbot.dashboard
```

Unter Windows genügt ein Doppelklick auf `start.bat`, unter macOS/Linux `./start.sh`.

Beim ersten Start richtet sich das Programm in einem eigenen Ordner (`.venv`) ein, das dauert
etwas. Danach startet der Bot sofort mit 20 Coins auf 4h (Standardregeln) und öffnet
`http://127.0.0.1:8765` im Browser. Die Seite zeigt Kontostand, Kontoverlauf und offene
Positionen; einzustellen gibt es nichts. Einstiege sind selten: Auf 20 Coins lagen zuletzt
meist einige Tage dazwischen, im längsten Fall gut vier Monate.

Die Seite ist nur vom eigenen Rechner aus erreichbar und nutzt dieselben Dateien wie
`ixbot.paper` – beide Programme also nicht gleichzeitig laufen lassen. Der Bot läuft nur,
solange dieses Programm läuft; das Browserfenster darf geschlossen werden. Ist die Börse nicht
erreichbar, versucht er es nach einer Minute erneut.

Die Kurve zeigt den Kontostand inklusive offener Positionen mit einem Punkt je Kerze, auch für
nachgeholte Kerzen; der Verlauf liegt in `paper_4h_state_equity.csv`.

## Ohne eigenen Rechner (GitHub)

`.github/workflows/paper-bot.yml` lässt den Bot jeden Morgen einmal auf GitHub laufen. Danach
stehen Kontostand, Kurve und offene Positionen auf einer Seite im Branch
[`paper-stand`](../../tree/paper-stand), die sich auch am Handy lesen lässt.

- Aktiv ist das, sobald die Datei im Branch `main` liegt. Sofort starten: auf GitHub unter
  „Actions“ → „Paper-Bot“ → „Run workflow“.
- Die Kurse kommen aus dem Binance-Archiv, der Stand ist also immer der von gestern Abend. Am
  Ergebnis ändert das praktisch nichts, weil der Bot jede Kerze nachholt. Kleine Abweichungen
  zum Backtest gibt es trotzdem, denn er rechnet mit den letzten 700 Tagen statt mit allen
  Kursen: Über drei Jahre waren 101 von 107 Trades identisch.
- Das Konto beginnt am 01.12.2026 mit 10.000 Spielgeld. Alle Regelprüfungen endeten am
  30.11.2026, seitdem zeigt sich also, was die Regeln auf unbekannten Kursen wert sind. Es ist
  unabhängig vom Konto auf dem eigenen Rechner.
- Bleibt die Seite stehen, unter „Actions“ nachsehen. GitHub schaltet Zeitpläne ab, wenn in
  einem Repo 60 Tage lang nichts passiert.

Dasselbe von Hand: `python -m ixbot.report --dir stand --start 2026-12-01`

## Backtest

```bash
python -m ixbot.backtest --symbol ETHUSDT --months 48
python -m ixbot.backtest --csv meine_daten.csv --out trades.csv
```

Ohne `--csv` werden die Kerzen aus dem öffentlichen Binance-Archiv geladen.

## Die Regeln

| Baustein | Regel (Long; Short gespiegelt) | Quelle |
|---|---|---|
| Regime | Schlusskurs über EMA1600 | Kap. 5/12 |
| Tagesfilter | Tages-SuperTrend nicht bärisch („nie gegen den Daily-Dot“) | Kap. 8 |
| Momentum | SuperTrend (10, 3) bullisch | Kap. 12 |
| Pullback | Kurs kam in den letzten 6 Kerzen bis auf 0,75 ATR an die SuperTrend-Linie | Kap. 12 |
| Trigger | Bounce-Kerze: Schluss über dem Hoch der Vorkerze (alternativ Hull-Dreh) | Kap. 6/12 |
| Kein Hinterherlaufen | Schluss max. 2 ATR über SuperTrend, Range ≤ 85 % | Kap. 8/12 |
| MoneyFlow | offener Ersatz für IXCipher: > 0 oder steigend | Kap. 12 |
| Stop | hinter SuperTrend (Full/Swing: hinter SuperTrend und EMA800/1600), mind. 1 ATR | Kap. 12 |
| Größe | 1 % Kontorisiko pro Trade, Late-Entries halbe Größe | Kap. 4 |
| Kontogrenze | alle Coins zusammen höchstens 5 % Risiko und 3x Hebel, sonst fällt der Trade aus | eigene Ergänzung |
| Take-Profit | Late 2R, Swing 4R, Full-Swing läuft per Trailing | Kap. 4/12 |
| Absichern | ab +1,5R Stop auf Einstieg +0,25R („+30 %-Regel“) | Kap. 4 |
| Ausstieg | Late: SuperTrend-Flip. Full/Swing: Schluss unter EMA800/1600 | Kap. 12 |

Einstiegsarten: **full** = erster Retrace nach Kreuzen von EMA800 und EMA1600,
**swing** = Retrace nahe der EMA800–1600-Zone, **late** = alles weiter weg.
**Der Standard handelt nur „full“ auf 4h-Kerzen**, Long und Short. Die beiden anderen Arten
lassen sich mit `trade_swing` und `trade_late` zuschalten.

Alle Werte stehen in `ixbot/config.py` und lassen sich per JSON überschreiben
(`--config meine.json`, z. B. `{"trade_swing": true, "risk_pct": 0.5}`).

Zusätzliche Trend-Zeitrahmen (Multi-Timeframe) lassen sich mit `"mtf": "12h"` oder
`"mtf": "8h,12h"` zuschalten: Dann wird nur gehandelt, wenn der SuperTrend auf allen genannten
Zeitrahmen in Handelsrichtung zeigt. Standard ist aus – im Test (v1 auf 1h, Filter 4h) fielen
rund 30 % der Trades weg, das Ergebnis je Trade blieb aber gleich. Der Tagesfilter ist
unabhängig davon immer aktiv.

Nicht umgesetzt, weil das Guidebook dafür keine eindeutigen Regeln nennt: Order Blocks, FVGs,
Vector Candles, Divergenzen, Screener/Terminal, Gegen-Trend-Signale (White/Gray), Nachkaufen.

## Was die Daten zeigen

Alles nach Kosten (0,05 % Gebühr + 0,02 % Slippage pro Seite). R = der beim Trade riskierte
Betrag. Verglichen werden drei Versionen:

- **Standard:** nur „full“, Long und Short, 4h.
- **v1** (`configs/v1_alle_einstiege.json`): alle drei Einstiegsarten, 1h. Bisheriger Standard.
- **v2** (`configs/v2_trend_long.json`): nur Long, ohne Late, ohne Take-Profit und Absichern, 1h.

**Breiter Test:** 159 Coins, die bei der Entwicklung nie benutzt wurden, auch inzwischen
ausgelistete (`configs/coins_breit.txt`), Januar 2021 – November 2026. „Konto“ steht für 60
Zufallsgruppen aus je 20 Coins, jede auf einem gemeinsamen Konto wie beim Bot.

| | Standard | v1 | v2 |
|---|---|---|---|
| Trades | 1587 | 20019 | 3813 |
| Treffer | 41 % | 34 % | 21 % |
| Ø je Trade | +0,80 R | −0,03 R | +1,19 R |
| Ø ohne die besten 1 % | +0,03 R | −0,10 R | +0,11 R |
| t-Wert (ab etwa 2 belastbar) | 1,5 | −0,8 | 1,2 |
| Konto im Median | +35 % | −44 % | +82 % |
| Größter Rückgang im Median | −29 % | −73 % | −59 % |
| Gruppen im Plus | 55/60 | 5/60 | 50/60 |

**Die 20 Coins des Bots** auf einem Konto, Dezember 2023 – November 2026:

| | Standard | v1 | v2 |
|---|---|---|---|
| Ergebnis | +73,8 % | −48,7 % | +29,4 % |
| Größter Rückgang | −18,9 % | −72,0 % | −48,4 % |
| Trades | 106 | 1550 | 175 |

Was daraus folgt:

- **v1 hat keinen Vorteil.** Gut 20.000 Trades auf fremden Coins enden nach Kosten im Minus.
  Die früher hier genannten guten Werte kamen von 20 Coins und einem günstigen Jahr.
- **Der Standard schwankt am wenigsten, ist aber nicht bewiesen.** Vorab festgelegt war ein
  t-Wert von mindestens 2, damit „nur full“ als bestätigt gilt. Erreicht wurden 1,6 (alle
  Daten ab 2019) und 1,5 (ab 2021). Er ist trotzdem Standard, weil v1 im breiten Test nichts
  brachte und es hier nur um Spielgeld geht.
- **Der Gewinn hängt an wenigen Ausreißern.** Ohne die besten 1 % der Trades bleibt fast nichts
  übrig. Lange Durststrecken sind normal, und ein einzelnes Jahr sagt wenig aus.
- **v2 ist eine Wette auf steigende Kurse.** Sie brachte im Median mehr als der Standard, aber
  mit doppelt so großem Rückgang und fast nur bis Ende 2024. Seitdem liegt sie im breiten Test
  im Minus (−0,2 R je Trade, nur 10 von 111 Coins im Plus). Der Standard blieb dort im Plus,
  allerdings auch nur dank weniger großer Treffer.
- **Die Kontogrenze ist eine Sicherung, kein Gewinnbringer.** Im breiten Test verkleinerte sie
  den größten Rückgang im Median von −32 % auf −29 % und kostete etwa 5 Punkte Ertrag.
- **Echte Ausführung wäre schlechter.** Die größten Gewinner sind kleine Coins mit Sprüngen von
  50 % und mehr in einer Stunde; dort bekommt man die berechneten Kurse oft nicht.

Fazit: Kein Vorteil, der echtes Geld rechtfertigt. Zum Beobachten im Paper-Trading gut genug.

Nachrechnen (lädt beim ersten Mal viele Archivdateien, das dauert einige Minuten):

```bash
python -m ixbot.research --months 107 --start 2023-12-01
python -m ixbot.research --months 95 --start 2021-01-01 --symbols @configs/coins_breit.txt --baskets 60
```

Für v1 und v2 jeweils `--timeframe 1h --configs configs/v1_alle_einstiege.json
configs/v2_trend_long.json` anhängen.

## Tests

```bash
python -m pytest tests -q
```

Geprüft werden u. a.: kein Blick in die Zukunft, korrekte Kontoführung, Stop/TP-Logik,
Kontogrenze und dass Backtest, Dauerlauf, täglicher Lauf und Betrieb mit Pausen dieselben
Trades liefern.
