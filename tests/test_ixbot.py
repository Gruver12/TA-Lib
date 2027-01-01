from multiprocessing import Pool

import numpy as np
import pandas as pd

from ixbot.backtest import run_backtest, run_portfolio
from ixbot.config import Config
from ixbot.engine import Account, Engine
from ixbot.strategy import compute_features

ALL_KINDS = dict(trade_swing=True, trade_late=True)  # mehr Signale als mit den Standardregeln


def synth(n=12000, seed=1):
    rng = np.random.default_rng(seed)
    drift = 0.00015 * np.sin(np.arange(n) / 1500)
    c = 100 * np.exp(np.cumsum(drift + rng.normal(0, 0.003, n)))
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) * (1 + rng.uniform(0, 0.002, n))
    l = np.minimum(o, c) * (1 - rng.uniform(0, 0.002, n))
    idx = pd.date_range("2024-01-01", periods=n, freq="15min", tz="UTC")
    return pd.DataFrame({"open": o, "high": h, "low": l, "close": c, "volume": 1.0}, index=idx)


def test_no_lookahead():
    """Signale auf gekuerzten Daten muessen mit denen auf vollen Daten uebereinstimmen."""
    df, cfg = synth(), Config(**ALL_KINDS)
    full = compute_features(df, cfg)
    part = compute_features(df.iloc[:9000], cfg)
    assert (full["sig"].iloc[:9000] == part["sig"]).all()
    assert full["sig"].abs().sum() > 0


def test_signal_rules():
    f = compute_features(synth(), Config(**ALL_KINDS))
    longs, shorts = f[f["sig"] == 1], f[f["sig"] == -1]
    assert (longs["close"] > longs["ema_m2"]).all() and (longs["st_dir"] == 1).all()
    assert (longs["sig_stop"] < longs["close"]).all()
    assert (shorts["close"] < shorts["ema_m2"]).all() and (shorts["st_dir"] == -1).all()
    assert (shorts["sig_stop"] > shorts["close"]).all()


def test_standard_trades_only_full_entries():
    trades, _ = run_backtest(synth(), Config())
    assert set(trades["kind"]) == {"full"}


def test_backtest_accounting():
    df = synth()
    trades, curve = run_backtest(df, Config(**ALL_KINDS), equity=10_000)
    assert len(trades) > 0
    assert abs(10_000 + trades["pnl"].sum() - trades["equity"].iloc[-1]) < 1e-6
    # Stop-Verlust nie groesser als ~1R plus Kosten/Gaps
    assert trades.loc[trades["reason"] == "stop", "r"].min() > -1.6


def test_engine_stop_and_tp():
    cfg = Config(fee_pct=0, slippage_pct=0)
    base = {"atr": 1.0, "st_line": 95.0, "st_dir": 1, "ema_trail": 90.0,
            "major_hi": 92.0, "major_lo": 90.0, "sig": 0, "kind": 0, "sig_stop": np.nan}
    acc = Account(10_000)
    e = Engine(cfg, acc, "X")
    e.on_bar(0, {**base, "open": 100, "high": 101, "low": 99, "close": 100,
                 "sig": 1, "kind": 2, "sig_stop": 98.0})
    e.fill_pending(1, 100.0)
    assert e.pos and e.pos.qty == 50 and e.pos.tp == 108.0  # 1 % von 10k / 2 Risiko
    e.on_bar(1, {**base, "open": 100, "high": 109, "low": 99.5, "close": 108})
    assert e.pos is None and abs(acc.equity - 10_400) < 1e-9  # +4R
    e.on_bar(2, {**base, "open": 100, "high": 101, "low": 99, "close": 100,
                 "sig": 1, "kind": 2, "sig_stop": 98.0})
    e.fill_pending(3, 100.0)
    e.on_bar(3, {**base, "open": 100, "high": 100.5, "low": 97, "close": 97.5})
    assert e.pos is None and abs(acc.trades[-1]["r"] + 1.0) < 1e-9  # -1R


def test_account_risk_limit():
    """Alle Coins zusammen duerfen nur max_open_risk_pct riskieren."""
    acc = Account(10_000)
    cfg = Config(fee_pct=0, slippage_pct=0, max_open_risk_pct=2.0)
    a, b, c, d = (Engine(cfg, acc, s) for s in "ABCD")

    def enter(e, stop=95.0):
        e.pending = {"side": 1, "kind": "full", "stop": stop}
        return e.fill_pending(1, 100.0)

    enter(a), enter(b)
    assert abs(acc.open_risk() - 200) < 1e-9
    assert "Risikogrenze" in enter(c) and c.pos is None and c.pending is None
    a.pos.stop = 101.0  # Stop im Gewinn: dieser Trade riskiert nichts mehr
    enter(c)
    assert c.pos and abs(acc.open_risk() - 200) < 1e-9
    # Hebelgrenze: enger Stop wuerde 10-fachen Hebel brauchen, zusammen sind 3 erlaubt
    b.pos = None
    assert "Risikogrenze" in enter(d, stop=99.9) and acc.exposure() <= 30_000


def test_portfolio_with_one_coin_equals_backtest():
    df, cfg = synth(), Config(**ALL_KINDS)
    trades, curve = run_backtest(df, cfg, symbol="X")
    trades2, curve2, n_open = run_portfolio({"X": df}, cfg)
    assert trades.equals(trades2) and np.allclose(curve, curve2)
    assert n_open.max() == 1


class FakeExchange:
    """Spielt historische Kerzen wie eine Live-Boerse ab (fuer den Paper-Loop)."""
    rateLimit = 0

    def __init__(self, df):
        self.df, self.now = df, df.index[0]

    def parse_timeframe(self, tf):
        return {"15m": 900, "1d": 86400}[tf]

    def milliseconds(self):
        return int(self.now.value // 10**6)

    def fetch_ohlcv(self, symbol, tf, since=None, limit=1000):
        d = self.df[self.df.index <= self.now]
        if tf == "1d":
            d = d.resample("1D").agg({"open": "first", "high": "max", "low": "min",
                                      "close": "last", "volume": "sum"}).dropna()
        d = d[d.index.as_unit("ms").astype("int64") >= since].iloc[:limit]
        return [[int(t.value // 10**6), *r] for t, r in zip(d.index, d.to_numpy().tolist())]


def _replay(tmp_path, name, restart_at=None):
    from ixbot.paper import PaperBot

    df = synth(4000, seed=3)
    cfg = Config(ema_major1=100, ema_major2=200, range_len=400, ema_trail=50, **ALL_KINDS)
    ex = FakeExchange(df)
    mk = lambda: PaperBot(ex, ["X/USDT"], "15m", cfg, 10_000.0,
                          str(tmp_path / f"{name}.json"), str(tmp_path / f"{name}.csv"))
    bot = mk()
    for i in range(1500, 4000):
        if i == restart_at:
            bot = mk()  # Neustart: Zustand kommt aus der Datei
        ex.now = df.index[i] + pd.Timedelta(seconds=5)
        bot.step()
    return bot.acc.equity, pd.read_csv(tmp_path / f"{name}.csv")


def test_paper_loop_replay_and_restart(tmp_path):
    with Pool(2) as pool:  # zwei lange, voneinander unabhaengige Laeufe
        (equity, trades), (equity2, trades2) = pool.starmap(
            _replay, [(tmp_path, "a"), (tmp_path, "b", 2700)])
    assert len(trades) >= 3
    # Eine offene Position hat das Konto noch nicht veraendert
    assert abs(10_000 + trades["pnl"].sum() - equity) < 1e-6
    assert len(trades2) == len(trades)
    assert abs(equity2 - equity) < 1e-6


def test_dashboard_api(tmp_path):
    import json
    import threading
    import urllib.error
    import urllib.request

    from ixbot.dashboard import Controller, is_running, serve

    ctl = Controller("binance", ["BTC/USDT"], "1h", "standard", 10_000.0,
                     str(tmp_path / "s.json"), str(tmp_path / "t.csv"),
                     exchange_factory=lambda name: (_ for _ in ()).throw(RuntimeError("kein Netz")))
    srv = serve(ctl, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        st = json.load(urllib.request.urlopen(base + "/api/status"))
        assert st["equity"] == 10_000 and not st["running"] and st["trades"] == []
        assert b"ixbot" in urllib.request.urlopen(base + "/").read()
        assert is_running(srv.server_address[1])  # ein zweiter Start erkennt den laufenden Bot

        def post(path, body, headers):
            req = urllib.request.Request(base + path, data=json.dumps(body).encode(), headers=headers)
            try:
                return urllib.request.urlopen(req).status
            except urllib.error.HTTPError as exc:
                return exc.code

        assert post("/api/start", {}, {}) == 403  # ohne eigenen Header abgelehnt
        bad = {"symbols": ["kaputt"], "timeframe": "1h", "preset": "standard"}
        assert post("/api/start", bad, {"X-IXBot": "1"}) == 400
        assert post("/api/start", {}, {"X-IXBot": "1"}) == 200
        import time
        for _ in range(50):
            if ctl.error:
                break
            time.sleep(0.1)
        st = json.load(urllib.request.urlopen(base + "/api/status"))
        assert "kein Netz" in st["error"] and st["running"]  # versucht es weiter
        ctl.stop()
        ctl.thread.join(5)
        assert not ctl.running
    finally:
        srv.shutdown()
        srv.server_close()
    assert not is_running(srv.server_address[1])


def test_paper_bot_equals_portfolio_even_after_downtime(tmp_path):
    """Mehrere Coins auf einem Konto: gleiches Ergebnis im Backtest, im Dauerlauf und wenn der
    Rechner zwischendurch aus war."""
    from ixbot.paper import PaperBot

    frames = {s: synth(560, seed=k) for k, s in enumerate(["A/USDT", "B/USDT", "C/USDT", "D/USDT"])}
    idx = frames["A/USDT"].index
    cfg = Config(ema_major1=20, ema_major2=40, range_len=80, ema_trail=20, hull_len=10, mf_len=10,
                 trigger="either", range_max=100, max_entry_dist_atr=9, pullback_atr=3,
                 use_moneyflow=False, use_daily_filter=False, max_open_risk_pct=1.5, **ALL_KINDS)

    class Market(FakeExchange):
        def fetch_ohlcv(self, symbol, tf, since=None, limit=1000):
            self.df = frames[symbol]
            return super().fetch_ohlcv(symbol, tf, since, limit)

    def run(name, stops):
        ex = Market(frames["A/USDT"])
        for i in stops:  # jedes Mal ein Neustart aus den Dateien
            ex.now = idx[i] + pd.Timedelta(seconds=5)
            bot = PaperBot(ex, list(frames), "15m", cfg, 10_000.0,
                           str(tmp_path / f"{name}.json"), str(tmp_path / f"{name}.csv"))
            bot.bars = 1000  # ganze Historie, damit die Indikatoren exakt gleich sind
            assert bot.step() == {}
        return pd.read_csv(tmp_path / f"{name}.csv"), bot.acc.equity

    expected, _, _ = run_portfolio(frames, cfg, start=idx[200])
    steady, eq1 = run("dauerlauf", range(201, 560))
    breaks, eq2 = run("pausen", [201, 202, 290, 291, 450, 559])
    assert len(expected) >= 20 and expected["symbol"].nunique() == 4
    cols = ["symbol", "side", "kind", "entry_time", "exit_time", "reason"]
    for got in (steady, breaks):
        done = expected[pd.to_datetime(expected["exit_time"]) <= idx[558]]
        assert got[cols].astype(str).equals(done[cols].astype(str).reset_index(drop=True))
        assert np.allclose(got["pnl"], done["pnl"])
    assert abs(eq1 - eq2) < 1e-6


def _bot(tmp_path, ex, symbols, cfg):
    from ixbot.paper import PaperBot

    return PaperBot(ex, symbols, "15m", cfg, 10_000.0,
                    str(tmp_path / "s.json"), str(tmp_path / "t.csv"))


def test_one_failing_coin_does_not_stop_the_others(tmp_path):
    class OneBadCoin(FakeExchange):
        bad = True

        def fetch_ohlcv(self, symbol, tf, since=None, limit=1000):
            if self.bad and symbol == "BAD/USDT":
                raise RuntimeError("kein solcher Markt")
            return super().fetch_ohlcv(symbol, tf, since, limit)

    ex = OneBadCoin(synth(2100, seed=3))
    cfg = Config(ema_major1=100, ema_major2=200, range_len=400, ema_trail=50)
    bot = _bot(tmp_path, ex, ["A/USDT", "BAD/USDT", "C/USDT"], cfg)
    ex.now = ex.df.index[2000] + pd.Timedelta(seconds=5)
    assert list(bot.step()) == ["BAD/USDT"]
    assert set(bot.last_bar) == {"A/USDT", "C/USDT"}
    assert len(pd.read_csv(tmp_path / "s_equity.csv")) == 1  # Kurve laeuft trotzdem weiter
    ex.bad, ex.now = False, ex.df.index[2001] + pd.Timedelta(seconds=5)
    assert bot.step() == {}
    assert len(set(bot.last_bar.values())) == 1  # alle wieder auf demselben Stand


def test_too_short_history_is_reported(tmp_path):
    """Manche Boersen liefern nur wenige Kerzen; das darf nicht still zu null Trades fuehren."""
    ex = FakeExchange(synth(720))
    ex.now = ex.df.index[-1]
    failed = _bot(tmp_path, ex, ["X/USDT"], Config()).step()
    assert "nur 720 Kerzen" in failed["X/USDT"]


def test_dashboard_retries_soon_when_exchange_is_down(tmp_path):
    import time

    from ixbot.dashboard import Controller

    class Down(FakeExchange):
        def parse_timeframe(self, tf):
            return 14_400

        def fetch_ohlcv(self, *args, **kwargs):
            raise RuntimeError("kein Netz")

    ctl = Controller("binance", ["A/USDT", "B/USDT"], "4h", "standard", 10_000.0,
                     str(tmp_path / "s.json"), str(tmp_path / "t.csv"),
                     exchange_factory=lambda name: Down(synth(10)))
    ctl.start()
    for _ in range(50):
        if ctl.next_check:
            break
        time.sleep(0.1)
    assert ctl.error.startswith("2 von 2 Coins ausgelassen (alle)")
    assert 0 < ctl.next_check - ctl.last_check <= 60
    ctl.stop()
    ctl.thread.join(5)
    assert not ctl.running


def test_binance_loads_spot_markets_only():
    """Gesperrte Futures-Adressen duerfen den Spot-Abruf nicht verhindern."""
    from ixbot import data

    assert data.make_exchange("binance").options["fetchMarkets"]["types"] == ["spot"]
