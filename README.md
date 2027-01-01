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
python -m ixbot.paper --exchange binance --symbols BTC/USDT ETH/USDT SOL/USDT --timeframe 1h
```

- `--exchange`: jeder ccxt-Name mit öffentlichen Kerzen (binance, bybit, kraken, okx …)
- `--equity 10000`: Startkapital (Spielgeld)
- `--once`: nur ein Durchlauf (z. B. für cron)
- Zustand liegt in `paper_state.json` und übersteht Neustarts, abgeschlossene Trades stehen
  in `paper_trades.csv`.

Der Bot wertet nur **abgeschlossene** Kerzen aus (wie „Once Per Bar Close“ im Guidebook) und
füllt ein Signal zum Eröffnungskurs der nächsten Kerze. Stops und Take-Profits werden
ebenfalls erst bei Kerzenschluss anhand von Hoch/Tief geprüft.

## Oberfläche (einfachster Start)

```bash
python -m ixbot.dashboard
```

Unter Windows genügt ein Doppelklick auf `start.bat`, unter macOS/Linux `./start.sh`.

Der Bot startet sofort mit 20 Coins auf 1h (Standardregeln) und öffnet
`http://127.0.0.1:8765` im Browser. Die Seite zeigt Kontostand, Kontoverlauf und offene
Positionen; einzustellen gibt es nichts. Sie ist nur vom eigenen Rechner aus erreichbar und
nutzt dieselben Dateien wie `ixbot.paper` (`paper_state.json`, `paper_trades.csv`) – beide
Programme also nicht gleichzeitig laufen lassen. Der Bot läuft nur, solange dieses Programm
läuft; das Browserfenster darf geschlossen werden. Ist die Börse nicht erreichbar, versucht er
es von selbst erneut.

Die Kurve zeigt den Kontostand inklusive offener Positionen und wird bei jeder Prüfung (einmal
pro Kerze) fortgeschrieben; der Verlauf liegt in `paper_state_equity.csv`.

## Backtest

```bash
python -m ixbot.backtest --symbol ETHUSDT --timeframe 1h --months 18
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
| Größe | 1 % Kontorisiko pro Trade, Late-Entries halbe Größe, max. 5x Hebel | Kap. 4 |
| Take-Profit | Late 2R, Swing 4R, Full-Swing läuft per Trailing | Kap. 4/12 |
| Absichern | ab +1,5R Stop auf Einstieg +0,25R („+30 %-Regel“) | Kap. 4 |
| Ausstieg | Late: SuperTrend-Flip. Full/Swing: Schluss unter EMA800/1600 | Kap. 12 |

Einstiegsarten: **full** = erster Retrace nach Kreuzen von EMA800 und EMA1600,
**swing** = Retrace nahe der EMA800–1600-Zone, **late** = alles weiter weg.

Alle Werte stehen in `ixbot/config.py` und lassen sich per JSON überschreiben
(`--config meine.json`, z. B. `{"trade_late": false, "risk_pct": 0.5}`).

Zusätzliche Trend-Zeitrahmen (Multi-Timeframe) lassen sich mit `"mtf": "4h"` oder
`"mtf": "2h,4h"` zuschalten: Dann wird nur gehandelt, wenn der SuperTrend auf allen genannten
Zeitrahmen in Handelsrichtung zeigt. Standard ist aus – im Test (20 Coins, 24 Monate Training)
fielen dadurch rund 30 % der Trades weg, das Ergebnis je Trade blieb aber gleich (−0,06 R
statt −0,07 R). Der Tagesfilter ist unabhängig davon immer aktiv.

Nicht umgesetzt, weil das Guidebook dafür keine eindeutigen Regeln nennt: Order Blocks, FVGs,
Vector Candles, Divergenzen, Screener/Terminal, Gegen-Trend-Signale (White/Gray), Nachkaufen.

## Was die Daten zeigen

Grundlage: 20 Coins (BTC, ETH, SOL, BNB, XRP, DOGE, AVAX, LINK, ADA, DOT, LTC, ATOM, NEAR,
UNI, AAVE, TRX, BCH, ETC, FIL, INJ), 36 Monate Binance-Stundenkerzen (Dez 2023 – Nov 2026),
0,05 % Gebühr + 0,02 % Slippage pro Seite. Die ersten 24 Monate sind Training (dort wurden
rund 60 Regelvarianten verglichen), die letzten 12 Monate sind der Blindtest.

Zwei Regelversionen:

- **Standard (v1):** Long und Short, alle drei Einstiegsarten, Take-Profit und Absichern.
- **Trend-Long (v2, `configs/v2_trend_long.json`):** nur Long, keine Late-Entries, kein
  Take-Profit, kein Absichern – Ausstieg nur per Stop oder Bruch der EMA800/1600.

| Version | Zeitraum | Trades | Treffer | Ø je Trade | Ø ohne die 2 besten Trades | Coins im Plus | Sharpe |
|---|---|---|---|---|---|---|---|
| v1 | Training | 1097 | 33 % | −0,07 R | −0,11 R | 6/20 | −0,42 |
| v1 | Blindtest | 535 | 37 % | +0,12 R | +0,07 R | 16/20 | +1,22 |
| v2 | Training | 159 | 18 % | +1,05 R | −0,08 R | 6/20 | +0,81 |
| v2 | Blindtest | 63 | 18 % | +0,22 R | −0,35 R | 8/20 | +0,31 |

Sharpe = Kennzahl des gleichgewichteten Portfolios aus allen 20 Coins.

**Permutationstest** (150 Durchläufe, alle 36 Monate): Auf gemischten Kursen mit gleicher
Drift und Schwankung verlieren beide Versionen (Median v1 −3,0 %, v2 −0,6 % je Coin). Auf den
echten Kursen liegen sie darüber (v1 +0,7 %, p = 0,046; v2 +8,3 %, p = 0,033).

Was daraus folgt:

- **Die Regeln fangen echte Trendstruktur ein**, aber der Vorteil ist klein. v1 landet über
  drei Jahre nach Kosten ungefähr bei null.
- **Das Ergebnis hängt stark von der Marktphase ab.** Im Bullenmarkt (Training) verloren die
  Shorts, im schwachen Blindtest-Jahr (Buy & Hold dort klar negativ) verdienten sie. Deshalb
  schnitt v1 im Blindtest besser ab als v2 – umgekehrt wie im Training.
- **v2 lebt von wenigen Ausnahme-Trades.** Zwei Trades (XRP, DOGE) liefern mehr als den
  gesamten Gewinn; ohne sie ist der Schnitt negativ. Das ist typisch für Trendfolge, aber
  nichts, worauf man sich in einem einzelnen Jahr verlassen kann.
- **Einstiegs-Feintuning bringt nichts Messbares.** Trigger, Abstände, SuperTrend-Parameter
  und Filter verschieben das Ergebnis nur im Rauschen. 15-Minuten-Kerzen sind nach Kosten
  negativ.
- Die p-Werte sind nicht für die vielen verglichenen Varianten korrigiert, und v2 wurde auf
  zwei Dritteln desselben Zeitraums ausgewählt – sie sind also eher zu optimistisch.

Fazit: Keine der beiden Versionen hat einen Vorteil, der echtes Geld rechtfertigt. Zum
Beobachten im Paper-Trading taugen beide; Standard bleibt v1 auf 1h.

Nachrechnen:

```bash
python -m ixbot.research --months 36 --configs configs/v2_trend_long.json --perms 150
```

## Tests

```bash
python -m pytest tests -q
```

Geprüft werden u. a.: kein Blick in die Zukunft, korrekte Kontoführung, Stop/TP-Logik und
dass der Paper-Loop nach einem Neustart dasselbe Ergebnis liefert.
