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
> - Python-Bot für 20 Krypto-Coins auf 1h-Kerzen, handelt nur mit Spielgeld (Start 10.000).
> - Regeln sind ein eigener Nachbau der „IXStrategy“ aus dem Guidebook.
> - Oberfläche im Browser zeigt Kontostand, Chart und offene Positionen.
> - **Noch kein Vorteil nachgewiesen, der echtes Geld rechtfertigt.**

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
| Zeitrahmen | 1h | 15m ist nach Kosten negativ |
| Regeln | v1 (Long und Short) ist Standard, v2 (nur Long) als Voreinstellung | v2 lebt von wenigen Ausnahme-Trades |
| Coins | feste Liste aus 20 statt Screener | einfacher, gut prüfbar |
| Multi-Timeframe | eingebaut (`mtf`), aber aus | brachte im Test nichts |
| Original-Indikatoren | nicht verfügbar, eigener Nachbau | geschlossene TradingView-Skripte |
| Kursvideos (ca. 4 h) | noch nicht ausgewertet | dafür braucht es Transkripte oder Untertitel als Text |

## Ergebnisse

20 Coins, 36 Monate (Dez 2023 – Nov 2026), 0,05 % Gebühr + 0,02 % Slippage je Seite. R = riskierter Betrag je Trade.

| Version | Zeitraum | Trades | Ø je Trade | Ø ohne die 2 besten | Coins im Plus | Sharpe |
|---|---|---|---|---|---|---|
| v1 | erste 24 Monate | 1097 | −0,07 R | −0,11 R | 6/20 | −0,42 |
| v1 | letzte 12 Monate | 535 | +0,12 R | +0,07 R | 16/20 | +1,22 |
| v2 | erste 24 Monate | 159 | +1,05 R | −0,08 R | 6/20 | +0,81 |
| v2 | letzte 12 Monate | 63 | +0,22 R | −0,35 R | 8/20 | +0,31 |

- Permutationstest (150 Läufe): v1 p = 0,046, v2 p = 0,033. Nicht korrigiert für rund 70 verglichene Varianten, also eher zu optimistisch.
- Alle 20 Coins auf **einem** Konto mit 1 % Risiko je Trade (v1, 36 Monate): −8,4 %, größter Rückgang −60,7 %, bis zu 16 Positionen gleichzeitig.

## Schon getestet, ohne Nutzen

Auf 1h in den ersten 24 Monaten, Vergleichswert v1 = −0,067 R je Trade:

- Filter weglassen: ohne Tagesfilter −0,038 (aber tiefere Rückgänge), ohne MoneyFlow −0,063, ohne Range-Filter −0,127
- Einstieg: ohne Late-Entries +0,001, Abstand 1,5 ATR −0,121, 3 ATR −0,061
- SuperTrend: Faktor 2 −0,008, Faktor 4 −0,065, Periode 20 −0,096
- Nur Long +0,013, nur Short −0,139, ohne Absichern +0,046
- Multi-Timeframe: 4h −0,055, 2h+4h −0,067, 12h −0,059

## Nächste Schritte

- [ ] Risikogrenze fürs ganze Konto (viele Coins gleichzeitig offen)
- [ ] Echter Blindtest auf Kursen vor Dez 2023, die noch niemand angesehen hat
- [ ] 4h-Kerzen und einfacher Trendfilter (Kurs über EMA1600 und Tages-SuperTrend bullisch) als Alternative prüfen
- [ ] Bot auf dem eigenen Rechner laufen lassen; aus der Cloud sperrt Binance die Live-Kurse (Fehler 451)

## Technik

- Code in `ixbot/`, alle Stellschrauben in `ixbot/config.py`, Regeln im `README.md`.
- Start: `start.bat` (Windows) oder `./start.sh`, dann `http://127.0.0.1:8765`.
- Regeln vergleichen: `python -m ixbot.research`, Tests: `python -m pytest tests -q`.
- Historische Kurse: Archiv `data.binance.vision`, aus der Cloud erreichbar.
- Das Repo ist öffentlich: hier keine persönlichen Daten und keinen Kurstext im Wortlaut eintragen.

## Verlauf

- **2026-12-31** Bot nach dem Guidebook gebaut (PR 1). TradingView verworfen. Regeln auf 20 Coins geprüft, v2 und Permutationstest ergänzt (PR 2). Oberfläche gebaut und auf Positionen und Chart reduziert. Multi-Timeframe ergänzt.
- **2027-01-01** Auftrag in der alten Sitzung: Oberfläche per Pull Request mergen.
- **2027-01-01** Neue Sitzung: hier weitermachen und ab jetzt jeden relevanten Prompt in dieser Notiz festhalten.
