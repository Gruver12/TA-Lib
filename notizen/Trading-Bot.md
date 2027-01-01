---
title: Trading-Bot (ixbot)
aliases:
  - ixbot
  - Handelsbot
tags:
  - trading-bot
  - paper-trading
  - krypto
status: Paper-Trading, kein Echtgeld
aktualisiert: 2027-01-01
---

# Trading-Bot (ixbot)

> [!abstract] Stand in Kürze
> - Python-Bot für 20 Krypto-Coins auf 4h-Kerzen, handelt nur mit Spielgeld (Start 10.000).
> - Regeln sind ein eigener Nachbau der „IXStrategy“ aus dem Guidebook. Standard ist „nur Full“: nur der erste Rücksetzer nach einem Trendwechsel, Long und Short.
> - Oberfläche im Browser zeigt Kontostand, Chart und offene Positionen, zum Vergleich auch Bitcoin halten.
> - Läuft seit 2027-01-01 ohne eigenen Rechner: jeden Morgen auf GitHub, Ergebnis als Seite im Branch `paper-stand`.
> - Strengster Test, 383 nie benutzte Coins seit 2022: im Mittel +2,6 % im Jahr bei −15 % Rückgang, dieselben Coins gehalten −31 % im Jahr, nur Bitcoin +4,6 % bei −67 %.
> - **Kein Vorteil nachgewiesen, der echtes Geld rechtfertigt.** Der Gewinn hängt an wenigen Ausreißern.

## Vorgaben

- Handelsbot aus dem Kursmaterial bauen, der sich per Paper-Trading testen lässt.
- Kein TradingView, eine eigene Lösung.
- Regeln mit Daten verbessern, nicht nach Gefühl.
- Entscheidungen trifft Claude selbst; nur nachfragen, wenn es wirklich nötig ist.
- Oberfläche schlicht: Liste der Positionen und Chart reichen.
- Multi-Timeframe soll möglich sein, der Bot soll einfach laufen.
- Gründlich testen (Hilfsagenten, Vergleichsmaßstäbe) und so gut wie möglich machen, Ziel „bestes Tool auf dem Markt“.
- Kontext sparen: Relevantes aus jedem Prompt kommt in diese eine Notiz.

## Entscheidungen

| Thema | Entscheidung | Grund |
|---|---|---|
| Geld | nur Spielgeld, kein API-Key | kein nachgewiesener Vorteil |
| Regeln | „nur Full“ auf 4h ist Standard (bis 2027-01-01: v1 auf 1h) | v1 verliert auf fremden Coins, siehe unten |
| Ausnahme von der eigenen Hürde | „nur Full“ sollte erst ab t-Wert 2 Standard werden, erreicht sind 1,6 | es ist Spielgeld, und v1 zu behalten wäre schlechter; **gilt nicht als bewiesen** |
| Regeln nach der Prüfung vom 2027-01-01 | bleiben unverändert | kein Kandidat nahm die vorher festgelegte Hürde |
| Laufendes Konto | behält die Regeln, mit denen es begonnen hat | sonst sagt sein Ergebnis nichts mehr aus |
| Coin ohne Kurse (umbenannt, umgestellt, ausgelistet) | Meldung nach 3 Tagen, Verkauf nach 14 | vorher blieb die Position für immer stehen |
| Fehlender Tag im Archiv | zwei Tage warten, dann ohne ihn weiter | im Herbst 2024 kamen einzelne Tage offenbar erst nach Monaten, so lange galt ein lebender Coin als ausgelistet |
| Trendfolge aus der Forschung | nur Maßstab im Prüfprogramm | fiel auf neuen Coins durch |
| Kontogrenze | alle Coins zusammen höchstens 5 % Risiko und 3x Hebel, sonst fällt der Trade aus | Sicherung, falls alle Coins gleichzeitig kippen |
| Rechner aus | verpasste Kerzen werden zeitlich geordnet nachgeholt | dasselbe Ergebnis wie im Dauerlauf, geprüft bis 16 Monate Pause; zum Backtest kleine Abweichungen (über drei Jahre 101 von 107 Trades identisch) |
| Lauf ohne Rechner | jeden Morgen auf GitHub mit Archivkursen (Stand: gestern Abend) | kostet nichts, am Handy lesbar, kein eigener Rechner nötig |
| Testkonto auf GitHub | beginnt am 01.12.2026, Regeln bleiben unverändert | alle Regelprüfungen endeten am 30.11.2026, ab da ist es ein ehrlicher Test |
| Coins | feste Liste aus 20 statt Screener | einfacher, gut prüfbar |
| Multi-Timeframe | eingebaut (`mtf`), aber aus | brachte im Test nichts |
| Original-Indikatoren | nicht verfügbar, eigener Nachbau | geschlossene TradingView-Skripte |
| Kursvideos (ca. 4 h) | noch nicht ausgewertet | dafür braucht es Transkripte oder Untertitel als Text |

## Ergebnisse

Nach Kosten (0,05 % Gebühr + 0,02 % Slippage je Seite). R = riskierter Betrag je Trade. Sharpe = Ertrag im Verhältnis zur Schwankung, ab etwa 1 gut. Ausführlich im `README.md`.

**Strengster Test (2027-01-01, einmal ausgewertet, Hürden vorher festgelegt):** 383 nie benutzte Coins, auch ausgelistete, Jan 2022 – Nov 2026, Median aus 60 Zufallsgruppen zu 20 Coins auf je einem Konto.

| | im Jahr | Größter Rückgang | Sharpe | Gruppen im Plus |
|---|---|---|---|---|
| Regeln des Bots | +2,6 % | −14,9 % | 0,31 | 49/60 |
| Trendfolge aus der Forschung | −0,2 % | −3,7 % | −0,12 | 24/60 |
| halb / halb | +1,2 % | −8,8 % | 0,25 | 49/60 |
| dieselben Coins halten (gekauft und liegen gelassen) | −31,4 % | −87,5 % | −0,68 | 0/60 |
| nur Bitcoin halten | +4,6 % | −66,9 % | 0,34 | |

- Je Trade +0,23 R (1196 Trades), ohne die besten 1 % +0,04 R, t-Wert 1,2 (ab etwa 2 belastbar), Long und Short gleich gut. Seit April 2025 −0,10 R.
- Mischtest (gleiche Kerzen in zufälliger Reihenfolge): Keine von 49 Mischungen war so gut wie die echten Kurse, weder je Trade noch auf dem Konto; im Mittel verloren die Regeln darauf 0,13 R je Trade. Gegenprobe mit 74 durchgehend gehandelten Coins (bewegen sich auch gemischt voll gemeinsam): 1 bis 2 von 99, auf den 20 Bot-Coins ebenso. Die Regeln erkennen also echte Trends, nach Kosten bleibt davon aber nicht verlässlich etwas übrig.

**Die 20 Coins des Bots**, ein Konto, Dez 2023 – Nov 2026: +73,8 % (Rückgang −18,9 %, 106 Trades). Mit Pech oder Glück wären es −12 % bis +293 % gewesen. Zum Vergleich: Bitcoin halten +54,1 % (−53,0 %), alle 20 halten −8,2 % (−68,3 %).

**Ältere Versionen** auf 159 anderen Coins seit 2021, Konto im Median: Standard +36 % (Rückgang −29 %), v1 = alle Einstiege auf 1h −45 % (−75 %), v2 = nur Long auf 1h +79 % (−59 %). v2 lebt von steigenden Kursen und liegt seit Dez 2024 im Minus.

**Testkonto ab 01.12.2026** (Stand 31.12.2026): 10.195 von 10.000, Bitcoin halten wäre bei 8.278. Noch kein beendeter Trade, offen ist INJ Short seit 02.12. Ein Monat mit einem Trade sagt nichts aus.

- Rechenkern bestätigt: Ein getrennt geschriebener Nachbau kommt auf den 20 Coins auf dieselben 283 Trades.
- Der Gewinn hängt an Ausreißern: Auf den 159 Coins tragen drei Trades rund 80 %, auf den 383 Coins 40 %. Es sind echte Kursbewegungen, aber oft kleine Coins mit Sprüngen von 50 % und mehr in einer Stunde, echte Ausführung wäre dort schlechter.
- Haltekosten bei Futures (Funding) fehlen in der Rechnung, nachgemessen 0,02 bis 0,04 R je Trade.
- Einstiege sind selten: bei 20 Coins im Mittel alle 4 Tage, längste Pause 132 Tage.
- Marktvergleich: Fertige Programme wie Freqtrade können mehr (echte Orders, viele Börsen, Funding). Ein unabhängiger Beleg, dass Nutzer mit irgendeinem davon Geld verdienen, war nicht zu finden. „Bestes Tool“ lässt sich also nicht beweisen, gute Prüfung schon.

## Schon getestet, ohne Nutzen

- Trendfolge statt oder neben den eigenen Regeln: siehe Tabelle oben.
- 100 statt 20 Coins mit 0,25 % Risiko je Trade: etwas besser (+3,8 % im Jahr, Rückgang −14,5 %, Sharpe 0,46), aber knapp unter der vorher festgelegten Hürde.
- v1 auf 1h (Vergleichswert −0,067 R): ohne Tagesfilter −0,038, ohne MoneyFlow −0,063, ohne Range-Filter −0,127, ohne Late-Entries +0,001, SuperTrend-Faktor 2 −0,008 / 4 −0,065, nur Long +0,013, nur Short −0,139, Multi-Timeframe −0,055 bis −0,067. 15-Minuten-Kerzen sind nach Kosten negativ.
- „Nur Full“ auf 4h (Vergleichswert +0,59 R, 20 Coins seit 2018): andere EMA-Längen, SuperTrend-Werte, Abstände oder Filter liegen alle zwischen +0,44 und +0,65 R, 1h / 2h / 6h bei +0,29 bis +0,32 R. Nicht empfindlich, aber durch Feintuning ist auch nichts zu holen.
- Einfacher Trendfilter (Kurs über EMA1600 und Tages-SuperTrend bullisch, nur Long): besser als Kaufen und Halten, verlor aber 2018, 2022 und 2025.
- Kontogrenze: drückt den Rückgang im Median von −32 % auf −29 % und kostet etwa 5 Punkte Ertrag.

## Nächste Schritte

- [ ] Ab und zu nachsehen, ob die Seite `paper-stand` jeden Morgen auf den Vortag springt. Wenn nicht: auf GitHub unter Actions → Paper-Bot nachsehen.
- [ ] Testkonto laufen lassen und erst nach vielen Trades bewerten, nicht nach einzelnen Wochen.
- [ ] Alle vorhandenen Coins sind jetzt zum Prüfen verbraucht. Neue Regelideen (auch „100 Coins mit kleinem Risiko“) lassen sich nur noch auf Kursen ab Dez 2026 ehrlich prüfen, Hürde vorher festlegen.

## Technik

- Code in `ixbot/`, alle Stellschrauben in `ixbot/config.py`, Regeln und Ergebnisse im `README.md`.
- Start: `start.bat` (Windows) oder `./start.sh`, dann `http://127.0.0.1:8765`.
- Täglicher Lauf: `.github/workflows/paper-bot.yml` ruft `python -m ixbot.report --dir stand --start 2026-12-01` auf. Von Hand geht das genauso.
- Regeln vergleichen: `python -m ixbot.research --months 107 --start 2023-12-01`; strengster Test mit `--start 2022-01-01 --symbols @configs/coins_neu.txt --baskets 60`, die 159 Coins mit `--months 95 --start 2021-01-01 --symbols @configs/coins_breit.txt --baskets 60`. Der erste Lauf lädt jeweils einige Minuten. `--perms 99` ist der Mischtest, `--size 100` ändert die Gruppengröße.
- Tests: `python -m pytest tests -q` (rund 2 Minuten; schneller gleichzeitig in Teilen mit `-k replay`, `-k "downtime or daily_report"` und dem Rest).
- Kurse aus der Cloud: `api.binance.com` ist gesperrt (Fehler 451), das Archiv `data.binance.vision` geht (`--exchange archiv`). Tagesdateien erscheinen 2 bis 3,5 Stunden nach Mitternacht UTC, Monatsdateien erst um den 8.
- Das Repo ist öffentlich: hier keine persönlichen Daten und keinen Kurstext im Wortlaut eintragen.

## Verlauf

- **2026-12-31** Bot nach dem Guidebook gebaut (PR 1). TradingView verworfen. Regeln auf 20 Coins geprüft, v2 und Permutationstest ergänzt (PR 2). Oberfläche gebaut und auf Positionen und Chart reduziert. Multi-Timeframe ergänzt.
- **2027-01-01** Auftrag in der alten Sitzung: Oberfläche per Pull Request mergen. Der Lauf wurde dort abgebrochen; die ungesicherten Korrekturen (Binance nur Spot, Fehler je Coin, kein Doppelstart, eigene Python-Umgebung) sind hier übernommen und getestet.
- **2027-01-01** Neue Sitzung, Auftrag: hier weitermachen und jeden relevanten Prompt in dieser Notiz festhalten. Breiter Test gebaut, Standard auf „nur Full“ 4h umgestellt, Kontogrenze ergänzt, Bot und Backtest laufen jetzt in derselben Reihenfolge.
- **2027-01-01** `start.bat` mit Windows-Python unter Wine geprüft (nicht auf echtem Windows) und robuster gemacht: ohne Python kommt eine klare Meldung, der erste und der zweite Start klappen. Täglichen Lauf über GitHub samt Statusseite gebaut und komplett nachgespielt: erster Lauf, Wiederholung und elf Tage Pause ergeben bis auf Cents dasselbe Konto.
- **2027-01-01** Freigabe erhalten: Stand nach `main` übernommen (PR 3). Damit ist der tägliche Lauf auf GitHub eingeschaltet, und neue Sitzungen kennen diese Notiz.
- **2027-01-01** Auftrag: Bot erklären, mit Hilfsagenten und Vergleichsmaßstäben gründlich testen und so gut wie möglich machen („bestes Tool auf dem Markt“). Ergebnis: Rechenkern durch einen getrennten Nachbau bestätigt, Regeln nach dem Test auf 383 neuen Coins unverändert. Behoben: ausgelistete Coins froren ein, eine Regeländerung stellte laufende Konten still um, nach einem Absturz standen Trades doppelt da, die Statusseite hinkte eine Kerze hinterher, der Zwischenspeicher für Kurse veraltete, der Mischtest mischte jeden Coin für sich und war dadurch zu günstig. Ein zweiter Hilfsagent prüfte diese Änderungen und fand noch zwölf Mängel, alle behoben und mit Tests abgesichert; die wichtigsten: Fehlte ein einzelner Tag im Archiv, hätte der Bot einen lebenden Coin nach 14 Tagen verkauft; die Trades-Datei konnte ihre Kopfzeile verlieren; der Maßstab „Coins halten“ war täglich umgeschichtet statt liegen gelassen und dadurch zu schlecht. Selbst gefunden: Nach mehr als 14 Monaten Pause fehlte beim Nachholen der Vorlauf. Neu: Vergleich mit Bitcoin auf Statusseite und Oberfläche, Vergleichswerte und Glücksspanne im Prüfprogramm.
- **2027-01-01** Freigabe erhalten: Verbesserungen nach `main` übernommen (PR 4), sie gelten ab jetzt im täglichen Lauf. Vorher mit einer frischen Kopie geprüft: alle 39 Tests unter Python 3.10 und 3.14 bestanden, ein nachgestellter täglicher Lauf auf dem echten Testkonto ergab denselben Kontostand.
