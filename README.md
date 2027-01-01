# ixbot – Paper-Trading-Bot nach dem IXTradingHub-Guidebook

Der Bot beobachtet 20 Krypto-Coins auf 4-Stunden-Kerzen. Dreht der große Trend eines Coins,
wartet er den ersten Rücksetzer ab und steigt dann in Trendrichtung ein, auf steigende (Long)
oder fallende Kurse (Short). Je Trade riskiert er 1 % des Kontos. Geht es schief, greift der
Stop. Läuft es gut, zieht er den Stop nach und lässt den Gewinn laufen.

Er handelt **nur mit Spielgeld**: Er liest öffentliche Kurse, simuliert die Orders selbst und
braucht keinen API-Key. Die Regeln sind ein Nachbau der „IXStrategy“ aus dem Guidebook.

**Was er taugt, kurz gesagt:** Auf 383 Coins, die bei der Entwicklung nie benutzt wurden, blieb
er seit 2022 leicht im Plus, während dieselben Coins im Schnitt 85 % verloren haben. Ein
bewiesener Vorteil ist das nicht, und nur Bitcoin zu halten hätte mehr gebracht, bei viel
größeren Rückgängen. Einzelheiten unter [Was die Daten zeigen](#was-die-daten-zeigen).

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
  Kerzen in der richtigen Reihenfolge nach, als wäre er durchgelaufen, auch nach Monaten.
- Ein Konto behält die Regeln, mit denen es begonnen hat, sonst wäre sein Ergebnis nach einer
  Regeländerung nichts mehr wert. Neue Regeln brauchen ein neues Konto, also eine eigene Datei,
  z. B. `--state paper_neu_state.json`. Trades und Verlauf bekommen dann auch eigene Dateien.
- Liefert ein Coin keine brauchbaren Kurse mehr (umbenannt, umgestellt oder ausgelistet), meldet
  der Bot das nach 3 Tagen und verkauft eine offene Position nach 14 Tagen zum letzten Kurs.
- Liegen beim Start eines neuen Kontos noch Trades eines alten herum, heißen diese Dateien
  danach `….1.alt`, `….2.alt` und so weiter.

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
Positionen, dazu als Maßstab, was aus demselben Geld mit Bitcoin geworden wäre; einzustellen
gibt es nichts. Einstiege sind selten: Auf 20 Coins lagen zuletzt meist einige Tage dazwischen,
im längsten Fall gut vier Monate.

Die Seite ist nur vom eigenen Rechner aus erreichbar und nutzt dieselben Dateien wie
`ixbot.paper` – beide Programme also nicht gleichzeitig laufen lassen. Der Bot läuft nur,
solange dieses Programm läuft; das Browserfenster darf geschlossen werden. Ist die Börse nicht
erreichbar, versucht er es nach einer Minute erneut.

Die Kurve zeigt den Kontostand inklusive offener Positionen mit einem Punkt je Kerze, auch für
nachgeholte Kerzen; der Verlauf liegt in `paper_4h_state_equity.csv`.

## Ohne eigenen Rechner (GitHub)

`.github/workflows/paper-bot.yml` lässt den Bot jeden Morgen einmal auf GitHub laufen. Danach
stehen Kontostand, Kurve, offene Positionen und der Vergleich mit Bitcoin auf einer Seite im
Branch [`paper-stand`](../../tree/paper-stand), die sich auch am Handy lesen lässt.

- Aktiv ist das, sobald die Datei im Branch `main` liegt. Sofort starten: auf GitHub unter
  „Actions“ → „Paper-Bot“ → „Run workflow“.
- Die Kurse kommen aus dem Binance-Archiv, der Stand ist also immer der von gestern Abend. Fehlt
  dort ein einzelner Tag, wartet der Bot zwei Tage auf ihn und macht dann ohne ihn weiter. Am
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

Ohne `--csv` werden die Kerzen aus dem öffentlichen Binance-Archiv geladen. Die ersten 1602
Kerzen (bei 4h rund neun Monate) sind Vorlauf für die Durchschnitte, erst danach wird gehandelt
und mit Halten verglichen.

## Die Regeln

| Baustein | Regel (Long; Short gespiegelt) | Quelle |
|---|---|---|
| Regime | Schlusskurs über EMA1600 | Kap. 5/12 |
| Tagesfilter | SuperTrend des letzten fertigen Tages nicht bärisch („nie gegen den Daily-Dot“) | Kap. 8 |
| Momentum | SuperTrend (10, 3) bullisch | Kap. 12 |
| Pullback | Kurs kam in den letzten 6 Kerzen bis auf 0,75 ATR an die SuperTrend-Linie | Kap. 12 |
| Trigger | Bounce-Kerze: Schluss über dem Hoch der Vorkerze, und die Vorkerze war noch keine (alternativ Hull-Dreh) | Kap. 6/12 |
| Kein Hinterherlaufen | Schluss max. 2 ATR über SuperTrend und in den unteren 85 % der Spanne der letzten 2000 Kerzen | Kap. 8/12 |
| MoneyFlow | offener Ersatz für IXCipher: Mittel aus (Schluss − Eröffnung) / (Hoch − Tief) über 60 Kerzen, muss über 0 sein oder steigen | Kap. 12 |
| Stop | 0,25 ATR hinter SuperTrend (Full/Swing: hinter SuperTrend, EMA800 und EMA1600), mind. 1 ATR weit; über 8 ATR kein Trade | Kap. 12 |
| Größe | 1 % Kontorisiko pro Trade, höchstens 3x Hebel, Late-Entries halbe Größe | Kap. 4 |
| Kontogrenze | alle Coins zusammen höchstens 5 % Risiko und 3x Hebel, sonst fällt der Trade aus | eigene Ergänzung |
| Take-Profit | Late 2R, Swing 4R, Full-Swing läuft per Trailing | Kap. 4/12 |
| Absichern | sobald ein Schlusskurs +1,5R erreicht: Stop auf Einstieg +0,25R („+30 %-Regel“), danach folgt er 0,25 ATR hinter der EMA200, nie zurück | Kap. 4 |
| Ausstieg | Late: SuperTrend-Flip. Full/Swing: Schluss unter EMA800 und EMA1600. Verkauft wird zu diesem Schlusskurs | Kap. 12 |

Einstiegsarten:

- **full** = erster Retrace, nachdem der Kurs über EMA800 und EMA1600 gestiegen ist. Die Kerze,
  die beide überschreitet, zählt schon mit. Liegt dieser erste Retrace mehr als 6 ATR über den
  beiden Linien oder bräuchte er einen Stop über 8 ATR, verfällt er ohne Trade, und der Bot
  wartet auf den nächsten Trendwechsel.
- **swing** = Retrace nahe der EMA800–1600-Zone (bis 3 ATR).
- **late** = alles weiter weg.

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
Betrag. Sharpe = Ertrag im Verhältnis zur Schwankung, ab etwa 1 gut. Der t-Wert sagt, wie
belastbar ein Ergebnis ist, ab etwa 2 spricht man von einem Beleg.

### Der strengste Test: 383 nie benutzte Coins

Alle übrigen Coins mit USDT-Paar bei Binance, auch ausgelistete (`configs/coins_neu.txt`),
Januar 2022 – November 2026. Kandidaten und Hürden standen vorher fest, entschieden wurde nach
einer einzigen Auswertung. Die Zahlen hier sind mit dem Prüfprogramm nachgerechnet und weichen
davon nur leicht ab, weil die Zufallsgruppen andere sind. Median aus 60 Zufallsgruppen zu je 20
Coins, jede auf einem gemeinsamen Konto wie beim Bot:

| | im Jahr | Größter Rückgang | Sharpe | Gruppen im Plus |
|---|--:|--:|--:|--:|
| **Regeln des Bots** | +2,6 % | −14,9 % | 0,31 | 49/60 |
| Trendfolge aus der Forschung | −0,2 % | −3,7 % | −0,12 | 24/60 |
| halb Bot, halb Trendfolge | +1,2 % | −8,8 % | 0,25 | 49/60 |
| dieselben Coins halten | −31,4 % | −87,5 % | −0,68 | 0/60 |
| nur Bitcoin halten | +4,6 % | −66,9 % | 0,34 | |

Die Trendfolge stammt aus „Catching Crypto Trends“ (Zarattini, Pagani, Barbon 2025) und ist in
`ixbot/trend.py` mit den Werten der Veröffentlichung nachgebaut, nur ohne Hebel. Sie dient als
Maßstab, der Bot handelt sie nicht. „Halten“ heißt: von jedem Coin gleich viel kaufen und liegen
lassen.

- **Die Regeln halten auf fremden Coins stand, aber knapp.** 1196 Trades brachten im Schnitt
  +0,23 R, Long und Short gleich gut. Ohne die besten 1 % bleiben +0,04 R, der t-Wert ist 1,2.
  Das letzte Drittel (ab April 2025) lag mit −0,10 R je Trade im Minus.
- **Das Umfeld war hart.** Die Hälfte dieser Coins verlor mehr als 94 %, nur 11 von 383
  Kursreihen endeten über dem Schlusskurs ihrer ersten Kerze. Nur Bitcoin zu halten brachte mehr
  als der Bot, bei einem mehr als viermal so großen Rückgang.
- **Die Regeln erkennen echte Trends, verdienen damit aber nicht verlässlich Geld.** Zur Probe
  wurden die Kerzen aller Coins 49-mal in neuer Reihenfolge gemischt, bei gleichem Anfangs- und
  Endkurs. Darauf verloren die Regeln im Mittel 0,13 R je Trade, und keine Mischung war so gut wie
  die echten Kurse, weder je Trade noch auf dem Konto. Bei 74 Coins, die seit Juli 2022 durchgehend
  gehandelt wurden und sich deshalb auch gemischt voll gemeinsam bewegen, schafften das 1 bis 2 von
  99 Mischungen. Besser als Zufall heißt aber nicht, dass nach Kosten sicher etwas übrig bleibt:
  Dafür ist der t-Wert zu klein.
- **Kein Kandidat war gut genug, um die Regeln zu ersetzen.** Die Trendfolge fiel klar durch.
  100 statt 20 Coins mit 0,25 % Risiko je Trade waren etwas besser (+3,8 % im Jahr, Rückgang
  −14,5 %, Sharpe 0,46), verfehlten die vorher festgelegte Hürde aber knapp.
- **Diese Coins sind damit verbraucht.** Wer weiter an den Regeln dreht, braucht für eine
  ehrliche Prüfung neue Kurse, also die Zeit ab Dezember 2026. Genau die sammelt das Testkonto.

### Die 20 Coins des Bots

Ein gemeinsames Konto, Dezember 2023 – November 2026:

| | Ergebnis | Größter Rückgang | Sharpe |
|---|--:|--:|--:|
| **Regeln des Bots** (106 Trades) | +73,8 % | −18,9 % | 0,98 |
| Trendfolge aus der Forschung | +22,7 % | −10,7 % | 0,87 |
| alle 20 Coins halten | −8,2 % | −68,3 % | 0,26 |
| nur Bitcoin halten | +54,1 % | −53,0 % | 0,54 |

Die +73,8 % sind kein Versprechen: Mit etwas Pech oder Glück bei der Reihenfolge der Tage wären
daraus −12 % bis +293 % geworden (90 von 100 Fällen), in 5 von 100 Fällen mit einem Rückgang
über 39 %. Außerdem sind das 20 Coins, die heute noch groß sind. Die untergegangenen fehlen, und
das schönt auch das Halten.

### Ältere Regelversionen

- **Standard:** nur „full“, Long und Short, 4h.
- **v1** (`configs/v1_alle_einstiege.json`): alle drei Einstiegsarten, 1h. Früherer Standard.
- **v2** (`configs/v2_trend_long.json`): nur Long, ohne Late, ohne Take-Profit und Absichern, 1h.

159 andere Coins (`configs/coins_breit.txt`), ebenfalls mit ausgelisteten, Januar 2021 –
November 2026, wieder 60 Zufallsgruppen zu 20 Coins:

| | Standard | v1 | v2 |
|---|---|---|---|
| Trades | 1587 | 19888 | 3795 |
| Treffer | 41 % | 34 % | 21 % |
| Ø je Trade | +0,80 R | −0,03 R | +1,20 R |
| Ø ohne die besten 1 % | +0,03 R | −0,10 R | +0,12 R |
| t-Wert | 1,5 | −0,8 | 1,2 |
| Konto im Median | +36 % | −45 % | +79 % |
| Größter Rückgang im Median | −29 % | −75 % | −59 % |
| Gruppen im Plus | 55/60 | 5/60 | 51/60 |
| Die 20 Coins des Bots ab Dezember 2023 | +73,8 % | −48,7 % | +29,4 % |

- **v1 hat keinen Vorteil.** Fast 20.000 Trades auf fremden Coins enden nach Kosten im Minus.
- **Der Standard schwankt am wenigsten, ist aber nicht bewiesen.** Vorab festgelegt war ein
  t-Wert von mindestens 2. Erreicht wurden hier 1,5 und auf den 383 Coins oben 1,2. Er bleibt
  Standard, weil nichts anderes besser war und es nur um Spielgeld geht.
- **Der Gewinn hängt an wenigen Ausreißern.** Hier tragen drei Trades rund 80 % des Gewinns, auf
  den 383 Coins 40 %. Lange Durststrecken sind normal, ein einzelnes Jahr sagt wenig aus.
- **v2 ist eine Wette auf steigende Kurse.** Seit Dezember 2024 liegt sie im Minus (−0,2 R je
  Trade, nur 10 von 111 Coins im Plus).
- **Die Kontogrenze ist eine Sicherung, kein Gewinnbringer.** Sie verkleinerte den größten
  Rückgang im Median von −32 % auf −29 % und kostete etwa 5 Punkte Ertrag.

### Was in den Zahlen fehlt

- **Haltekosten.** Auf fallende Kurse setzt man in der Praxis mit Futures, und die kosten
  laufend Geld (Funding). Mit den echten Sätzen nachgerechnet sind das 0,02 bis 0,04 R je
  Trade: Aus +0,80 R werden auf den 159 Coins +0,76 R.
- **Schlechtere Ausführung.** Die größten Gewinner sind kleine Coins mit Sprüngen von 50 % und
  mehr in einer Stunde; dort bekommt man die berechneten Kurse oft nicht.

Fazit: Kein Vorteil, der echtes Geld rechtfertigt. Zum Beobachten im Paper-Trading gut genug.

### Im Vergleich zu fertigen Programmen

Programme wie Freqtrade können mehr: echte Orders, viele Börsen, Haltekosten. Dieser Bot ist
bewusst klein und nur zum Beobachten da. Dafür sind seine Regeln auf Hunderten fremder Coins
geprüft, mit vorher festgelegten Hürden, dem Vergleich mit Halten und einer Angabe, wie viel
Glück im Ergebnis steckt. Einen unabhängigen Beleg, dass Nutzer mit einem der bekannten
Programme Geld verdienen, haben wir bei der Suche nicht gefunden.

### Nachrechnen

```bash
python -m ixbot.research --months 107 --start 2022-01-01 --symbols @configs/coins_neu.txt --baskets 60
python -m ixbot.research --months 107 --start 2023-12-01
python -m ixbot.research --months 95 --start 2021-01-01 --symbols @configs/coins_breit.txt --baskets 60
```

Das Programm zeigt immer auch die Vergleichswerte (Trendfolge, halb/halb, Halten). Beim ersten
Mal lädt es viele Archivdateien, das dauert einige Minuten. Für 100 Coins je Gruppe `--size 100`
anhängen, für den Vergleich mit gemischten Kerzen `--perms 49` (rund eine Viertelstunde), für v1
und v2 `--timeframe 1h --configs configs/v1_alle_einstiege.json configs/v2_trend_long.json`.
Wechselt ein Kürzel auf einen anderen Coin oder reißen die Kurse länger ab (LUNA 2022), zählt es
danach als neuer Coin.

## Tests

```bash
python -m pytest tests -q
```

Geprüft werden u. a.: kein Blick in die Zukunft, korrekte Kontoführung, Stop/TP-Logik,
Kontogrenze, ausgelistete und umgestellte Coins, fehlende Tage im Archiv, Abstürze mitten im
Schreiben und dass Backtest, Dauerlauf, täglicher Lauf und Betrieb mit Pausen dieselben Trades
liefern.

Zusätzlich wurden die Regeln einmal völlig getrennt nachprogrammiert und mit dem Backtest
verglichen: Auf den 20 Coins kamen beide auf dieselben 283 Trades.
