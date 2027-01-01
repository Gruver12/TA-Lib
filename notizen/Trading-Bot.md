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
> - Oberfläche im Browser zeigt Kontostand, Chart und offene Positionen.
> - Läuft seit 2027-01-01 ohne eigenen Rechner: jeden Morgen auf GitHub, Ergebnis als Seite im Branch `paper-stand`.
> - **Noch kein Vorteil nachgewiesen, der echtes Geld rechtfertigt.** Der Gewinn hängt an wenigen Ausreißern.

## Vorgaben

- Handelsbot aus dem Kursmaterial bauen, der sich per Paper-Trading testen lässt.
- Kein TradingView, eine eigene Lösung.
- Regeln mit Daten verbessern, nicht nach Gefühl.
- Entscheidungen trifft Claude selbst; nur nachfragen, wenn es wirklich nötig ist.
- Oberfläche schlicht: Liste der Positionen und Chart reichen.
- Multi-Timeframe soll möglich sein, der Bot soll einfach laufen.
- Kontext sparen: Relevantes aus jedem Prompt kommt in diese eine Notiz.

## Entscheidungen

| Thema | Entscheidung | Grund |
|---|---|---|
| Geld | nur Spielgeld, kein API-Key | kein nachgewiesener Vorteil |
| Regeln | „nur Full“ auf 4h ist Standard (bis 2027-01-01: v1 auf 1h) | v1 verliert auf fremden Coins, siehe unten |
| Ausnahme von der eigenen Hürde | „nur Full“ sollte erst ab t-Wert 2 Standard werden, erreicht sind 1,6 | es ist Spielgeld, und v1 zu behalten wäre schlechter; **gilt nicht als bewiesen** |
| Kontogrenze | alle Coins zusammen höchstens 5 % Risiko und 3x Hebel, sonst fällt der Trade aus | Sicherung, falls alle Coins gleichzeitig kippen |
| Rechner aus | verpasste Kerzen werden zeitlich geordnet nachgeholt | praktisch dasselbe Ergebnis wie im Dauerlauf (über drei Jahre 101 von 107 Trades identisch) |
| Lauf ohne Rechner | jeden Morgen auf GitHub mit Archivkursen (Stand: gestern Abend) | kostet nichts, am Handy lesbar, kein eigener Rechner nötig |
| Testkonto auf GitHub | beginnt am 01.12.2026, Regeln bleiben unverändert | alle Regelprüfungen endeten am 30.11.2026, ab da ist es ein ehrlicher Test |
| Coins | feste Liste aus 20 statt Screener | einfacher, gut prüfbar |
| Multi-Timeframe | eingebaut (`mtf`), aber aus | brachte im Test nichts |
| Original-Indikatoren | nicht verfügbar, eigener Nachbau | geschlossene TradingView-Skripte |
| Kursvideos (ca. 4 h) | noch nicht ausgewertet | dafür braucht es Transkripte oder Untertitel als Text |

## Ergebnisse

Nach Kosten (0,05 % Gebühr + 0,02 % Slippage je Seite). R = riskierter Betrag je Trade. v1 = alle Einstiege, 1h. v2 = nur Long, 1h.

**Breiter Test:** 159 Coins, die bei der Entwicklung nie benutzt wurden, auch ausgelistete, Jan 2021 – Nov 2026. „Konto“ = 60 Zufallsgruppen zu 20 Coins auf je einem gemeinsamen Konto.

| | Standard | v1 | v2 |
|---|---|---|---|
| Trades | 1587 | 20019 | 3813 |
| Ø je Trade | +0,80 R | −0,03 R | +1,19 R |
| Ø ohne die besten 1 % | +0,03 R | −0,10 R | +0,11 R |
| t-Wert (ab etwa 2 belastbar) | 1,5 | −0,8 | 1,2 |
| Konto im Median | +35 % | −44 % | +82 % |
| Größter Rückgang im Median | −29 % | −73 % | −59 % |
| Gruppen im Plus | 55/60 | 5/60 | 50/60 |

**Die 20 Coins des Bots**, ein Konto, Dez 2023 – Nov 2026: Standard +73,8 % (Rückgang −18,9 %, 106 Trades), v1 −48,7 % (−72,0 %), v2 +29,4 % (−48,4 %).

**Testkonto ab 01.12.2026** (Stand 31.12.2026): 10.195 von 10.000, noch kein beendeter Trade, offen ist INJ Short seit 02.12. Ein Monat mit einem Trade sagt nichts aus.

- Die Ausreißer sind echte Kursbewegungen, keine Datenfehler, aber oft kleine Coins mit Sprüngen von 50 % und mehr in einer Stunde. Echte Ausführung wäre dort schlechter.
- Einstiege sind selten: bei 20 Coins im Mittel alle 4 Tage, längste Pause 132 Tage.
- v2 lebt von steigenden Kursen und liegt seit Dez 2024 im Minus (−0,2 R je Trade).
- Die Kontogrenze drückt den Rückgang im Median von −32 % auf −29 % und kostet etwa 5 Punkte Ertrag.
- Frühere Erfolgsmeldungen zu v1 (+0,12 R im „Blindtest“, p = 0,046) waren zu optimistisch: nur 20 Coins, ein günstiges Jahr, teils schon vorher angesehene Daten.

## Schon getestet, ohne Nutzen

- v1 auf 1h (Vergleichswert −0,067 R): ohne Tagesfilter −0,038, ohne MoneyFlow −0,063, ohne Range-Filter −0,127, ohne Late-Entries +0,001, SuperTrend-Faktor 2 −0,008 / 4 −0,065, nur Long +0,013, nur Short −0,139, Multi-Timeframe −0,055 bis −0,067. 15-Minuten-Kerzen sind nach Kosten negativ.
- „Nur Full“ auf 4h (Vergleichswert +0,59 R, 20 Coins seit 2018): andere EMA-Längen, SuperTrend-Werte, Abstände oder Filter liegen alle zwischen +0,44 und +0,65 R, 1h / 2h / 6h bei +0,29 bis +0,32 R. Nicht empfindlich, aber durch Feintuning ist auch nichts zu holen.
- Einfacher Trendfilter (Kurs über EMA1600 und Tages-SuperTrend bullisch, nur Long): besser als Kaufen und Halten, verlor aber 2018, 2022 und 2025.

## Nächste Schritte

- [ ] Ab und zu nachsehen, ob die Seite `paper-stand` jeden Morgen auf den Vortag springt. Wenn nicht: auf GitHub unter Actions → Paper-Bot nachsehen.
- [ ] Testkonto laufen lassen und erst nach vielen Trades bewerten, nicht nach einzelnen Wochen
- [ ] Neue Regelideen immer zuerst auf der breiten Coin-Liste prüfen, Hürde vorher festlegen

## Technik

- Code in `ixbot/`, alle Stellschrauben in `ixbot/config.py`, Regeln und Ergebnisse im `README.md`.
- Start: `start.bat` (Windows) oder `./start.sh`, dann `http://127.0.0.1:8765`.
- Täglicher Lauf: `.github/workflows/paper-bot.yml` ruft `python -m ixbot.report --dir stand --start 2026-12-01` auf. Von Hand geht das genauso.
- Regeln vergleichen: `python -m ixbot.research --months 107 --start 2023-12-01`; breiter Test mit `--months 95 --start 2021-01-01 --symbols @configs/coins_breit.txt --baskets 60` (erster Lauf lädt rund 8 Minuten).
- Tests: `python -m pytest tests -q` (rund 70 s; schneller getrennt mit `-k replay` und `-k "not replay"`).
- Kurse aus der Cloud: `api.binance.com` ist gesperrt (Fehler 451), das Archiv `data.binance.vision` geht (`--exchange archiv`). Tagesdateien erscheinen 2 bis 3,5 Stunden nach Mitternacht UTC, Monatsdateien erst um den 8.
- Das Repo ist öffentlich: hier keine persönlichen Daten und keinen Kurstext im Wortlaut eintragen.

## Verlauf

- **2026-12-31** Bot nach dem Guidebook gebaut (PR 1). TradingView verworfen. Regeln auf 20 Coins geprüft, v2 und Permutationstest ergänzt (PR 2). Oberfläche gebaut und auf Positionen und Chart reduziert. Multi-Timeframe ergänzt.
- **2027-01-01** Auftrag in der alten Sitzung: Oberfläche per Pull Request mergen. Der Lauf wurde dort abgebrochen; die ungesicherten Korrekturen (Binance nur Spot, Fehler je Coin, kein Doppelstart, eigene Python-Umgebung) sind hier übernommen und getestet.
- **2027-01-01** Neue Sitzung, Auftrag: hier weitermachen und jeden relevanten Prompt in dieser Notiz festhalten. Breiter Test gebaut, Standard auf „nur Full“ 4h umgestellt, Kontogrenze ergänzt, Bot und Backtest laufen jetzt in derselben Reihenfolge.
- **2027-01-01** `start.bat` mit Windows-Python unter Wine geprüft (nicht auf echtem Windows) und robuster gemacht: ohne Python kommt eine klare Meldung, der erste und der zweite Start klappen. Täglichen Lauf über GitHub samt Statusseite gebaut und komplett nachgespielt: erster Lauf, Wiederholung und elf Tage Pause ergeben bis auf Cents dasselbe Konto.
- **2027-01-01** Freigabe erhalten: Stand nach `main` übernommen (PR 3). Damit ist der tägliche Lauf auf GitHub eingeschaltet, und neue Sitzungen kennen diese Notiz.
- **2027-01-01** Auftrag: Bot erklären, mit Hilfsagenten und Vergleichsmaßstäben gründlich testen und so gut wie möglich machen („bestes Tool auf dem Markt“). Zwischenstand: Rechenkern durch einen unabhängigen Nachbau bestätigt (283 von 283 Trades gleich). Trendfolge aus einer Veröffentlichung als Vergleich gebaut (`ixbot/trend.py`), das Prüfprogramm zeigt jetzt auch Trendfolge und einfaches Halten. Prüfung auf 391 nie benutzten Coins steht noch aus.
