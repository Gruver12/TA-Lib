"""IXStrategy als eindeutige Regeln.

Das Original-"R"-Signal ist ein geschlossenes TradingView-Skript. Hier wird es so
nachgebaut, wie es das Guidebook (Kap. 12) beschreibt:

  Long:  Schluss > EMA1600, SuperTrend bullisch, Kurs kam nah an SuperTrend zurueck,
         Trigger (Bounce-Kerze / Hull-Dreh)  ->  Einstieg zur naechsten Kerze.
  Short: gespiegelt.

Einstiegsarten:
  full  - erster Retrace, nachdem der Kurs EMA800 UND EMA1600 gekreuzt hat
  swing - Retrace in/nah an der EMA800-1600-Zone
  late  - alles weiter weg: kleiner, schneller TP, harter Exit bei SuperTrend-Flip
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import indicators as ind
from .config import Config

KINDS = {0: "", 1: "full", 2: "swing", 3: "late"}


def compute_features(df: pd.DataFrame, cfg: Config,
                     daily: pd.DataFrame | None = None) -> pd.DataFrame:
    f = df[["open", "high", "low", "close"]].astype(float).copy()
    c = f["close"]
    f["ema_trail"] = ind.ema(c, cfg.ema_trail)
    e1, e2 = ind.ema(c, cfg.ema_major1), ind.ema(c, cfg.ema_major2)
    f["ema_m1"], f["ema_m2"] = e1, e2
    f["major_hi"], f["major_lo"] = np.maximum(e1, e2), np.minimum(e1, e2)
    f["atr"] = ind.atr(f, cfg.atr_period)
    f["st_line"], f["st_dir"] = ind.supertrend(f, cfg.st_period, cfg.st_mult)
    f["hma"] = ind.hma(c, cfg.hull_len)
    f["range_pct"] = ind.range_pct(f, cfg.range_len)
    f["mf"] = ind.money_flow(f, cfg.mf_len)
    if cfg.use_daily_filter:
        f["daily_dir"] = ind.daily_direction(f, cfg.st_period, cfg.st_mult, daily)
    else:
        f["daily_dir"] = 0
    # Multi-Timeframe: alle Zusatz-Zeitrahmen muessen in Handelsrichtung zeigen.
    # mtf_dir = +1 (alle bullisch), -1 (alle baerisch), sonst 0 (uneinig -> kein Trade)
    rules = [r.strip() for r in cfg.mtf.split(",") if r.strip()]
    if rules:
        dirs = np.column_stack([ind.htf_direction(f, r, cfg.st_period, cfg.st_mult) for r in rules])
        f["mtf_dir"] = np.where((dirs > 0).all(axis=1), 1, np.where((dirs < 0).all(axis=1), -1, 0))
    else:
        f["mtf_dir"] = 2  # 2 = Filter aus
    # "nah an SuperTrend": Kerze kam im laufenden Trend bis auf pullback_atr an die Linie
    pb = cfg.pullback_atr * f["atr"]
    near_l = (f["st_dir"] == 1) & (f["low"] <= f["st_line"] + pb)
    near_s = (f["st_dir"] == -1) & (f["high"] >= f["st_line"] - pb)
    f["touch_l"] = near_l.rolling(cfg.pullback_lookback).max().fillna(0).astype(bool)
    f["touch_s"] = near_s.rolling(cfg.pullback_lookback).max().fillna(0).astype(bool)
    return add_signals(f, cfg)


def min_bars(cfg: Config) -> int:
    """Vorlauf in Kerzen: Erst danach kann ueberhaupt ein Signal entstehen."""
    return max(cfg.ema_major2, cfg.hull_len + 10, cfg.range_len // 4) + 2


def add_signals(f: pd.DataFrame, cfg: Config) -> pd.DataFrame:
    n = len(f)
    c, atr_ = f["close"].to_numpy(), f["atr"].to_numpy()
    st, sd = f["st_line"].to_numpy(), f["st_dir"].to_numpy()
    hm, e2 = f["hma"].to_numpy(), f["ema_m2"].to_numpy()
    mhi, mlo = f["major_hi"].to_numpy(), f["major_lo"].to_numpy()
    rp, mf, dd = f["range_pct"].to_numpy(), f["mf"].to_numpy(), f["daily_dir"].to_numpy()
    mt = f["mtf_dir"].to_numpy()
    tl, ts = f["touch_l"].to_numpy(), f["touch_s"].to_numpy()
    h, l = f["high"].to_numpy(), f["low"].to_numpy()
    use_hull = cfg.trigger in ("hull", "either")
    use_bounce = cfg.trigger in ("bounce", "either")

    sig = np.zeros(n, dtype=int)
    kind = np.zeros(n, dtype=int)
    stop = np.full(n, np.nan)

    warm = min_bars(cfg)
    side = 0                 # +1 ueber beiden Majors, -1 unter beiden
    first_long = first_short = False
    buf = cfg.stop_buffer_atr
    ok = {1: True, 2: cfg.trade_swing, 3: cfg.trade_late}

    for i in range(2, n):
        if np.isnan(mhi[i]) or np.isnan(atr_[i]):
            continue
        if c[i] > mhi[i] and side != 1:
            side, first_long = 1, True
        elif c[i] < mlo[i] and side != -1:
            side, first_short = -1, True
        if i < warm or np.isnan(hm[i - 2]) or np.isnan(rp[i]) or np.isnan(mf[i - 1]):
            continue
        a = atr_[i]
        if a <= 0:
            continue
        # Trigger: Hull-Farbwechsel und/oder Bounce-Kerze (Schluss ueber Vorkerzen-Hoch)
        trig_up = ((use_hull and hm[i] > hm[i - 1] and hm[i - 1] <= hm[i - 2])
                   or (use_bounce and c[i] > h[i - 1] and c[i - 1] <= h[i - 2]))
        trig_dn = ((use_hull and hm[i] < hm[i - 1] and hm[i - 1] >= hm[i - 2])
                   or (use_bounce and c[i] < l[i - 1] and c[i - 1] >= l[i - 2]))

        if (cfg.allow_long and trig_up and c[i] > e2[i] and sd[i] == 1
                and dd[i] >= 0 and mt[i] in (1, 2)
                and tl[i]
                and c[i] - st[i] <= cfg.max_entry_dist_atr * a
                and rp[i] <= cfg.range_max
                and (not cfg.use_moneyflow or mf[i] > 0 or mf[i] > mf[i - 1])):
            near = c[i] <= mhi[i] + cfg.swing_atr * a
            if first_long and side == 1 and c[i] <= mhi[i] + 2 * cfg.swing_atr * a:
                k = 1
            elif near:
                k = 2
            else:
                k = 3
            if side == 1:
                first_long = False
            s = st[i] - buf * a if k == 3 else min(st[i], mlo[i]) - buf * a
            s = min(s, c[i] - cfg.min_stop_atr * a)
            if ok[k] and 0 < c[i] - s <= cfg.max_stop_atr * a:
                sig[i], kind[i], stop[i] = 1, k, s

        elif (cfg.allow_short and trig_dn and c[i] < e2[i] and sd[i] == -1
                and dd[i] <= 0 and mt[i] in (-1, 2)
                and ts[i]
                and st[i] - c[i] <= cfg.max_entry_dist_atr * a
                and rp[i] >= 100 - cfg.range_max
                and (not cfg.use_moneyflow or mf[i] < 0 or mf[i] < mf[i - 1])):
            near = c[i] >= mlo[i] - cfg.swing_atr * a
            if first_short and side == -1 and c[i] >= mlo[i] - 2 * cfg.swing_atr * a:
                k = 1
            elif near:
                k = 2
            else:
                k = 3
            if side == -1:
                first_short = False
            s = st[i] + buf * a if k == 3 else max(st[i], mhi[i]) + buf * a
            s = max(s, c[i] + cfg.min_stop_atr * a)
            if ok[k] and 0 < s - c[i] <= cfg.max_stop_atr * a:
                sig[i], kind[i], stop[i] = -1, k, s

    f["sig"], f["kind"], f["sig_stop"] = sig, kind, stop
    return f
