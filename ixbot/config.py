"""Alle Stellschrauben der Strategie an einem Ort."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields


@dataclass
class Config:
    # --- Indikatoren (Guidebook Kap. 5/6) ---
    ema_fast: int = 20
    ema_mid: int = 50
    ema_trail: int = 200
    ema_major1: int = 800
    ema_major2: int = 1600          # Makro-Regime: Long darueber, Short darunter
    st_period: int = 10             # SuperTrend ATR-Periode
    st_mult: float = 3.0            # SuperTrend Multiplikator
    atr_period: int = 14
    hull_len: int = 55              # Hull Wave: Farbwechsel = Trigger
    range_len: int = 2000           # "Range"-Dashboard: Lage in der 2000-Kerzen-Spanne
    mf_len: int = 60                # MoneyFlow-Ersatz (IXCipher ist nicht offen)

    # --- Einstieg (Kap. 12) ---
    allow_long: bool = True
    allow_short: bool = True
    trigger: str = "bounce"         # "bounce", "hull" oder "either"
    pullback_lookback: int = 6      # Kerzen, in denen SuperTrend beruehrt worden sein muss
    pullback_atr: float = 0.75      # "nah an SuperTrend": Abstand in ATR
    max_entry_dist_atr: float = 2.0 # Schlusskurs max. so weit vom SuperTrend entfernt
    range_max: float = 85.0         # Long nur wenn Range <= 85 % (Short: >= 15 %)
    use_daily_filter: bool = True   # "Nie gegen den Daily-Dot handeln"
    mtf: str = ""                   # zusaetzliche Trend-Zeitrahmen, z. B. "4h" oder "2h,4h"
    use_moneyflow: bool = True      # MoneyFlow muss stuetzen (>0 oder drehend)
    swing_atr: float = 3.0          # Naehe zu EMA800/1600 fuer "Swing Retrace"
    # Standard handelt nur "full" (erster Retrace nach dem Trendwechsel), siehe README
    trade_swing: bool = False       # Swing-Retraces nahe EMA800/1600 handeln
    trade_late: bool = False        # Late-Trend-Entries handeln (kleiner, harter ST-Exit)

    # --- Risiko & Management (Kap. 4/12) ---
    risk_pct: float = 1.0           # % des Kontos, die pro Trade riskiert werden
    late_size_factor: float = 0.5   # Late-Entries: halbe Groesse
    max_open_risk_pct: float = 5.0  # alle Coins zusammen: hoechstens so viel % des Kontos im Risiko
    max_leverage: float = 3.0       # alle Coins zusammen: Obergrenze Positionswert / Konto
    stop_buffer_atr: float = 0.25   # Stop etwas hinter SuperTrend / EMA
    min_stop_atr: float = 1.0       # Stop mindestens so weit weg (sonst fressen Gebuehren das R)
    max_stop_atr: float = 8.0       # Setups mit absurd weitem Stop auslassen
    tp_r_late: float = 2.0          # Take-Profit in R (0 = nur trailen)
    tp_r_swing: float = 4.0
    tp_r_full: float = 0.0          # Full-Swing laufen lassen
    be_trigger_r: float = 1.5       # "+30 %-Regel" bei -20 % Stop = 1,5 R
    be_lock_r: float = 0.25         # Stop dann auf Einstieg + 0,25 R ("+5 %")

    # --- Kosten ---
    fee_pct: float = 0.05           # Gebuehr pro Seite in %
    slippage_pct: float = 0.02      # Slippage bei Market-Fills in %

    @classmethod
    def load(cls, path: str | None) -> "Config":
        if not path:
            return cls()
        with open(path) as fh:
            raw = json.load(fh)
        known = {f.name for f in fields(cls)}
        unknown = set(raw) - known
        if unknown:
            raise ValueError(f"Unbekannte Config-Schluessel: {sorted(unknown)}")
        return cls(**raw)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def restore(cls, saved: dict) -> "Config":
        """Gespeicherte Regeln eines Kontos; inzwischen entfernte Schluessel werden uebergangen."""
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in saved.items() if k in known})


@dataclass(frozen=True)
class TrendConfig:
    """Trendfolge (ixbot/trend.py). Werte aus der Veroeffentlichung, bewusst nicht angepasst."""
    windows: tuple = (5, 10, 20, 30, 60, 90, 150, 250, 360)  # Tage
    slots: int = 20                 # so viele Coins, jeder bekommt hoechstens 1/20 des Kontos
    vol_target_pct: float = 25.0    # angestrebte Jahresschwankung je Platz
    vol_days: int = 90              # Schwankung aus so vielen Tagen schaetzen
    max_size: float = 2.0           # Obergrenze fuer ruhige Coins (Vielfaches des Platzes)
    rebalance: float = 0.2          # wegen Schwankung erst ab 20 % Abweichung umschichten
    min_days: int = 365             # so lange muss ein Coin schon gelistet sein
    min_turnover: float = 2e6       # mittlerer Tagesumsatz der letzten 30 Tage in USDT
    cost_pct: float = 0.10          # Gebuehr und Slippage je Seite in %
