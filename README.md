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

Nicht umgesetzt, weil das Guidebook dafür keine eindeutigen Regeln nennt: Order Blocks, FVGs,
Vector Candles, Divergenzen, Screener/Terminal, Gegen-Trend-Signale (White/Gray), Nachkaufen.

## Was der Backtest zeigt

8 Coins (BTC, ETH, SOL, BNB, XRP, DOGE, AVAX, LINK), 18 Monate Binance-Spot-Kerzen,
0,05 % Gebühr + 0,02 % Slippage pro Seite. Die Regeln wurden auf den ersten 12 Monaten
festgelegt und danach unverändert auf den letzten 6 Monaten geprüft.

| Zeitrahmen | Zeitraum | Trades | Trefferquote | Ø Ergebnis je Trade |
|---|---|---|---|---|
| 1h | erste 12 Monate | 166 | 42 % | +0,16 R |
| 1h | letzte 6 Monate (ungesehen) | 96 | 32 % | +0,13 R |
| 15m | erste 12 Monate | 727 | 33 % | −0,13 R |
| 15m | letzte 6 Monate (ungesehen) | 420 | 33 % | −0,16 R |

- **15m ist nach Kosten negativ.** Ohne Gebühren wäre es knapp positiv (+0,05 R); die engen
  Stops machen die Gebühren zu einem großen Teil des Risikos.
- **1h ist leicht positiv, aber nicht belastbar.** Im ungesehenen Zeitraum stammt der gesamte
  Gewinn aus 8 Full-Swing-Trades; die 80 Late-Entries waren zusammen negativ (−0,11 R).
  Bei 96 Trades ist das statistisch nicht von Zufall zu unterscheiden.

Deshalb ist 1h der Standard, und deshalb erst Paper-Trading.

## Tests

```bash
python -m pytest tests -q
```

Geprüft werden u. a.: kein Blick in die Zukunft, korrekte Kontoführung, Stop/TP-Logik und
dass der Paper-Loop nach einem Neustart dasselbe Ergebnis liefert.
