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


def test_delisted_coin_is_sold_at_its_last_price():
    """Sonst bliebe die Position fuer immer offen und wuerde Risiko blockieren."""
    a, b = synth(seed=1), synth(seed=2)
    trades, _, _ = run_portfolio({"A": a, "B": b}, Config())
    t = trades[trades["symbol"] == "A"].iloc[0]  # A verschwindet mitten in seinem ersten Trade
    entry, exit_ = (a.index.get_loc(pd.Timestamp(x)) for x in (t["entry_time"], t["exit_time"]))
    end = (entry + exit_) // 2
    trades, _, n_open = run_portfolio({"A": a.iloc[:end + 1], "B": b}, Config())
    last = trades[trades["symbol"] == "A"].iloc[-1]
    assert last["reason"] == "delisted" and last["exit_time"] == str(a.index[end])
    assert abs(last["exit"] / a["close"].iloc[end] - 1) < 0.001
    assert n_open.max() <= 2 and n_open[a.index[end] + pd.Timedelta("15min"):].max() <= 1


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
        curve = pd.read_csv(tmp_path / f"{name}_equity.csv")
        assert pd.to_datetime(curve["time"]).tolist() == list(idx[201:560])
        assert np.allclose(curve["equity"], expected_curve.iloc[:-1], atol=0.006)
        return pd.read_csv(tmp_path / f"{name}.csv"), bot.acc.equity

    expected, expected_curve, _ = run_portfolio(frames, cfg, start=idx[200])
    steady, eq1 = run("dauerlauf", range(201, 560))
    breaks, eq2 = run("pausen", [201, 202, 290, 291, 450, 559])
    assert len(expected) >= 20 and expected["symbol"].nunique() == 4
    cols = ["symbol", "side", "kind", "entry_time", "exit_time", "reason"]
    for got in (steady, breaks):
        done = expected[pd.to_datetime(expected["exit_time"]) <= idx[558]]
        assert got[cols].astype(str).equals(done[cols].astype(str).reset_index(drop=True))
        assert np.allclose(got["pnl"], done["pnl"])
    assert abs(eq1 - eq2) < 1e-6


def test_bitcoin_comparison_on_a_live_exchange():
    """Massstab der Oberflaeche: am Tag vor dem Kontostart gekauft, nie verkauft."""
    from ixbot.paper import hold_btc

    ex = FakeExchange(synth(8000, seed=3))
    day = ex.df["close"].resample("1D").last()
    since = day.index[20] + pd.Timedelta("10h")
    ex.now = since + pd.Timedelta("1h")  # am ersten Tag gibt es erst den Startpunkt
    assert hold_btc(ex, since, 10_000.0) == [[f"{day.index[20]:%Y-%m-%dT%H:%M:%SZ}", 9993.0]]
    ex.now = day.index[60] + pd.Timedelta("5h")
    got = hold_btc(ex, since, 10_000.0)
    assert len(got) == 41 and got[-1][0] == f"{day.index[60]:%Y-%m-%dT%H:%M:%SZ}"
    assert abs(got[-1][1] - 9993.0 * day.iloc[59] / day.iloc[19]) < 0.01


def _bot(tmp_path, ex, symbols, cfg, name="konto", start=None, timeframe="15m"):
    from ixbot.paper import PaperBot

    return PaperBot(ex, symbols, timeframe, cfg, 10_000.0,
                    str(tmp_path / f"{name}.json"), str(tmp_path / f"{name}.csv"), start)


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
    assert len(pd.read_csv(tmp_path / "konto_equity.csv")) == 1  # Kurve laeuft trotzdem weiter
    bot.last_bar["BAD/USDT"] = int(ex.df.index[1990].value // 10**6)  # lief bis vor 9 Kerzen mit
    ex.bad, ex.now = False, ex.df.index[2001] + pd.Timedelta(seconds=5)
    assert bot.step() == {}
    assert len(set(bot.last_bar.values())) == 1  # alle wieder auf demselben Stand
    assert len(pd.read_csv(tmp_path / "konto_equity.csv")) == 2  # keine alten Punkte hinten angehaengt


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


def _fake_archive(monkeypatch, frames):
    """Binance-Archiv ohne Netz: Monatsdateien bis zum vorletzten Monat, danach Tagesdateien.

    Gibt ein dict zurueck; "ende" ist der letzte schon veroeffentlichte Tag.
    """
    from ixbot import data

    frames = {s: df.tz_localize(None) for s, df in frames.items()}
    until = {"ende": max(df.index[-1] for df in frames.values()).normalize()}

    def load(symbol, timeframe, stamp):
        p = pd.Period(stamp)
        if p.end_time.normalize() > until["ende"] or (len(stamp) == 7 and
                                                      p >= until["ende"].to_period("M") - 1):
            return None
        df = frames[symbol]
        df = df[(df.index >= p.start_time) & (df.index <= p.end_time)]
        if timeframe == "1d":
            df = df.resample("1D").agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
        return None if df.empty else df.assign(timestamp=df.index.as_unit("ms").astype("int64"))

    monkeypatch.setattr(data, "_archive_file", load)
    # "jetzt" ist der Morgen nach dem letzten veroeffentlichten Tag
    monkeypatch.setattr(data.Archive, "milliseconds",
                        lambda self: int((until["ende"] + pd.Timedelta("29h")).value // 10**6))
    return until


def _four_hours(n, seed):
    """Zufallskurse auf 4h, die wie das Archiv gestern um 20 Uhr enden."""
    df = synth(n, seed)
    last = pd.Timestamp.now(tz="UTC").normalize() - pd.Timedelta("4h")
    df.index = pd.date_range(end=last, periods=n, freq="4h")
    return df


def test_archive_joins_months_and_days(monkeypatch):
    from ixbot import data

    df = _four_hours(2000, seed=1)
    _fake_archive(monkeypatch, {"XUSDT": df})
    got = data.fetch_ohlcv(data.make_exchange("archiv"), "X/USDT", "4h", 1000)
    pd.testing.assert_frame_equal(got, df.iloc[-1002:], check_names=False, check_freq=False,
                                  check_index_type=False)

    hole = (df.index[-1] - pd.Timedelta("3D")).normalize()  # ein Tag fehlt noch: davor aufhoeren
    _fake_archive(monkeypatch, {"XUSDT": df[df.index.normalize() != hole]})
    got = data.fetch_ohlcv(data.make_exchange("archiv"), "X/USDT", "4h", 1000)
    assert got.index[-1] == hole - pd.Timedelta("4h")


def test_daily_report_equals_one_long_run(tmp_path, monkeypatch):
    """Jeden Tag einmal kurz laufen ergibt dasselbe Konto wie ein Lauf ueber die ganze Zeit."""
    import xml.etree.ElementTree as ET

    from ixbot import data, report

    frames = {s.replace("/", ""): _four_hours(4300, seed=k) for k, s in enumerate(report.DEFAULT_SYMBOLS)}
    until = _fake_archive(monkeypatch, frames)
    end = until["ende"]
    start = f"{end - pd.Timedelta('150D'):%Y-%m-%d}"
    for back in (150, 119, 118, 0):
        until["ende"] = end - pd.Timedelta(days=back)
        daily = report.run(data.make_exchange("archiv"), str(tmp_path / "taeglich"), start)
    once = report.run(data.make_exchange("archiv"), str(tmp_path / "einmal"), start)

    # Das Kursfenster wandert mit, deshalb duerfen sich die Betraege um Cents unterscheiden
    def what(st):
        return ([(t["symbol"], t["side"], t["entry_time"], t["exit_time"], t["reason"]) for t in st["trades"]],
                [(p["symbol"], p["side"], p["entry_time"]) for p in st["positions"]])

    assert what(daily) == what(once) and len(once["trades"]) >= 5 and once["positions"]
    (t1, y1), (t2, y2) = zip(*daily["curve"]), zip(*once["curve"])
    assert t1 == t2 and len(set(t2)) == len(t2) and np.allclose(y1, y2, rtol=1e-3)

    total = once["equity"] + once["open_pnl"]
    text = (tmp_path / "einmal" / "README.md").read_text(encoding="utf-8")
    assert f"Stand {end:%d.%m.%Y}" in text and f"**{report.de(total)}**" in text
    btc = frames["BTCUSDT"]["close"]  # Massstab: am ersten Tag gekauft und nie verkauft
    hold = 10_000 * 0.9993 * btc.iloc[-1] / btc[btc.index < pd.Timestamp(start, tz="UTC")].iloc[-1]
    assert f"Bitcoin halten | {report.de(hold)} |" in text
    for p in once["positions"]:
        assert f"| {p['symbol'].split('/')[0]} | {p['side'].capitalize()} | {report.de(p['open_pnl'], sign=True)} |" in text
    svg = ET.parse(tmp_path / "einmal" / "kurve.svg").getroot()
    words = [t.text for t in svg.iter("{http://www.w3.org/2000/svg}text")]
    assert report.de(total, 0) in words and "Bitcoin halten" in words and f"{end:%d.%m.%Y}" in words


def _archive_bot(tmp_path, monkeypatch, name, end=None):
    """Paper-Bot mit drei Coins auf einem nachgestellten Archiv, Konto seit 200 Tagen."""
    from ixbot import data

    cfg = Config(ema_major1=100, ema_major2=200, range_len=400, ema_trail=50, **ALL_KINDS)
    frames = {s + "USDT": _four_hours(3000, seed=k) for k, s in enumerate("ABC", 1)}
    until = _fake_archive(monkeypatch, frames)
    start = f"{until['ende'] - pd.Timedelta('200D'):%Y-%m-%d}"
    until["ende"] = end or until["ende"]
    make = lambda symbols=("A/USDT", "B/USDT", "C/USDT"), cfg=cfg: _bot(tmp_path, data.make_exchange("archiv"),
                                                                       list(symbols), cfg, name, start, "4h")
    return make, frames, until


def test_vanished_coin_is_reported_and_sold(tmp_path, monkeypatch):
    """EOS 2025: umbenannt, das alte Kuerzel liefert nichts mehr. Die Position darf nicht einfrieren."""
    make, frames, until = _archive_bot(tmp_path, monkeypatch, "probe")
    make().step()
    t = pd.read_csv(tmp_path / "probe.csv", parse_dates=["entry_time", "exit_time"])
    t["evening"] = t["entry_time"].dt.normalize() + pd.Timedelta("20h")
    sym, last = t[t["exit_time"] > t["evening"]].iloc[0][["symbol", "evening"]]  # danach ist Schluss

    until["ende"] = last.tz_localize(None).normalize()
    make = _archive_bot(tmp_path, monkeypatch, "weg", until["ende"])[0]
    bot = make()
    assert bot.step() == {}
    pos, key = bot.engines[sym].pos, sym.replace("/", "")
    now = _fake_archive(monkeypatch, {**frames, key: frames[key][:last]})
    seen = []
    for later in (1, 2, 5, 13, 15, 16):
        now["ende"] = last.tz_localize(None).normalize() + pd.Timedelta(days=later)
        bot = make()
        seen.append((later, sym in bot.step(), bot.engines[sym].pos is not None))
    assert seen == [(1, False, True), (2, False, True), (5, True, True), (13, True, True),
                    (15, True, False), (16, True, False)]  # (Tage, gemeldet, Position offen)
    t = pd.read_csv(tmp_path / "weg.csv").query("symbol == @sym")
    assert (t["reason"] == "delisted").sum() == 1 and t["entry"].iloc[-1] == pos.entry
    assert abs(t["exit"].iloc[-1] / frames[key]["close"][last] - 1) < 0.001


def test_removed_coin_leaves_a_trade_record(tmp_path, monkeypatch):
    """Wird ein Coin aus der Liste genommen, darf seine Position nicht spurlos verschwinden."""
    make, frames, until = _archive_bot(tmp_path, monkeypatch, "raus")
    bot = make()
    bot.step()
    sym = next(s for s, e in bot.engines.items() if e.pos)
    worth = bot.acc.equity + bot.open_pnl()
    rest = make([s for s in bot.symbols if s != sym])
    rest.step()
    assert abs(rest.acc.equity + rest.open_pnl() - worth) < 20  # nur Gebuehr und Slippage fehlen
    assert pd.read_csv(tmp_path / "raus.csv").iloc[-1][["symbol", "reason"]].tolist() == [sym, "delisted"]
    assert len(rest.acc.positions()) == len(bot.acc.positions()) - 1


def test_account_keeps_the_rules_it_started_with(tmp_path, monkeypatch):
    make, _, until = _archive_bot(tmp_path, monkeypatch, "regeln")
    end, until["ende"] = until["ende"], until["ende"] - pd.Timedelta("60D")
    first = make()
    first.step()
    until["ende"] = end
    later = make(cfg=Config(risk_pct=3.0))  # im Programm hat sich inzwischen der Standard geaendert
    assert later.cfg == first.cfg and later.engines["A/USDT"].cfg.risk_pct == 1.0


def test_crash_while_writing_leaves_no_duplicates(tmp_path, monkeypatch):
    make, _, until = _archive_bot(tmp_path, monkeypatch, "absturz")
    end = until["ende"]
    for back in (120, 80, 40, 0):
        until["ende"] = end - pd.Timedelta(days=back)
        bot = make()
        with monkeypatch.context() as m:  # Strom weg, bevor der Zustand gespeichert ist
            m.setattr(type(bot), "_save", lambda self: (_ for _ in ()).throw(OSError("Strom weg")))
            try:
                bot.step()
            except OSError:
                pass
        bot = make()
        bot.step()
    trades, curve = (pd.read_csv(tmp_path / f) for f in ("absturz.csv", "absturz_equity.csv"))
    assert len(trades) >= 5 and not trades.duplicated(["symbol", "entry_time"]).any()
    assert curve["time"].is_unique and abs(trades["equity"].iloc[-1] - bot.acc.equity) < 1e-6


def test_german_numbers():
    from ixbot.report import de

    assert de(1234.5) == "1.234,50" and de(-0.256, 1, True) == "\u22120,3" and de(7, 0, True) == "+7"


def _days(n=900, coins=4, seed=5):
    """Tageskurse und Umsaetze von Zufallscoins."""
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2022-01-01", periods=n, freq="1D", tz="UTC")
    close = pd.DataFrame(100 * np.exp(rng.normal(0.001, 0.04, (n, coins)).cumsum(axis=0)),
                         index=idx, columns=list("ABCD")[:coins])
    return close, pd.DataFrame(1e7, index=idx, columns=close.columns)


START = pd.Timestamp("2023-02-01", tz="UTC")


def test_trend_has_no_lookahead():
    from ixbot.trend import simulate

    close, turnover = _days()
    full, _ = simulate(close, turnover, START)
    part, _ = simulate(close.iloc[:600], turnover.iloc[:600], START)
    assert full.index[0] == START - pd.Timedelta("1D") and full.std() > 0
    assert np.allclose(full[:len(part)], part, rtol=1e-12)


def test_trend_buys_strength_and_sells_weakness():
    from ixbot.trend import simulate

    idx = pd.date_range("2022-01-01", periods=700, freq="1D", tz="UTC")
    wiggle = 1 + 0.01 * (-1.0) ** np.arange(700)  # sonst waere die Schwankung null
    close = pd.DataFrame({"UP": np.geomspace(1, 20, 700) * wiggle, "DOWN": np.geomspace(20, 1, 700) * wiggle}, index=idx)
    turnover = close * 0 + 1e7
    curve, pos = simulate(close, turnover, START)
    assert [p["symbol"] for p in pos] == ["UP"] and pos[0]["open_pnl"] > 0
    assert curve.iloc[-1] > curve.iloc[0]
    close.iloc[-60:, 0] = close.iloc[-61, 0] * np.geomspace(0.98, 0.1, 60)  # Absturz: alles verkauft
    curve, pos = simulate(close, turnover, START)
    assert pos == [] and curve.iloc[-1] == curve.iloc[-20] > 0


def test_trend_never_uses_leverage_and_survives_delisting():
    from ixbot.config import TrendConfig
    from ixbot.trend import simulate

    close, turnover = _days()
    greedy = TrendConfig(vol_target_pct=5000, max_size=50, slots=1)
    for end in range(450, 900, 50):
        curve, pos = simulate(close.iloc[:end], turnover.iloc[:end], START, cfg=greedy)
        assert sum(p["value"] for p in pos) <= curve.iloc[-1] * 1.002  # etwas Spielraum fuer die Gebuehr
    everyone = TrendConfig(slots=4)
    close.iloc[700:, 0] = np.nan  # Coin A wird ausgelistet
    curve, pos = simulate(close, turnover, START, cfg=everyone)
    assert curve.notna().all() and "A" not in [p["symbol"] for p in pos]


def test_trend_trades_only_liquid_established_coins():
    from ixbot.config import TrendConfig
    from ixbot.trend import members

    close, turnover = _days()
    close.iloc[:400, 1] = np.nan      # B ist erst seit Februar 2023 gelistet
    turnover["C"] = 1e5               # C wird kaum gehandelt
    turnover.loc["2023-06", "D"] = 5e7  # D hat nur im Juni mehr Umsatz als A
    m = members(close, turnover, TrendConfig(slots=1))
    assert not m["B"][:"2024-02"].any() and not m["C"].any()
    assert m.loc["2023-06", "A"].all() and not m.loc["2023-06", "D"].any()  # Juni zaehlt erst im Juli
    assert m.loc["2023-07", "D"].all() and not m.loc["2023-07", "A"].any()
    assert m.sum(axis=1).max() == 1


def test_shuffled_candles_keep_everything_but_the_order():
    """Mischtest: gleiche Kerzen, gleicher Endkurs, und Coins bewegen sich weiter gemeinsam."""
    from ixbot.research import shuffle

    a = _four_hours(3000, 1)
    b = np.exp(0.7 * np.log(a) + 0.3 * np.log(_four_hours(3000, 2)))  # laeuft meist mit a
    b["high"], b["low"] = b.max(axis=1), b.min(axis=1)
    move = lambda d: np.log(d["close"] / d["open"])
    for df in (a, b, b.iloc[900:]):
        got = shuffle(df, 7)
        assert got.equals(shuffle(df, 7)) and not np.allclose(got["close"], df["close"])
        assert np.allclose(got["close"].iloc[[0, -1]], df["close"].iloc[[0, -1]])
        assert np.allclose(np.sort(move(got)), np.sort(move(df)))  # jede Kerze genau einmal
        assert (got["high"] >= got[["open", "close"]].max(axis=1) * (1 - 1e-9)).all()
        assert (got["low"] <= got[["open", "close"]].min(axis=1) * (1 + 1e-9)).all()
    together = lambda x, y: move(x).corr(move(y))
    assert abs(together(shuffle(a, 7), shuffle(b, 7)) - together(a, b)) < 0.01
    assert together(shuffle(a, 7), shuffle(b.iloc[900:], 7)) > 0.5 * together(a, b)  # juengerer Coin


def test_reissued_coin_counts_as_a_new_one():
    """LUNA 2022: dasselbe Kuerzel, nach einer Pause der 20.000-fache Kurs. Kein Gewinn."""
    from ixbot import data

    df = synth(600)
    assert len(data.segments(df)) == 1
    new = df.iloc[300:] * 20_000
    new.index += pd.Timedelta("18D")
    old, fresh = data.segments(pd.concat([df.iloc[:300], new]))
    assert len(old) == len(fresh) == 300 and fresh.index[0] == new.index[0]
