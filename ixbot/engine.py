"""Positions- und Kontologik. Backtest und Paper-Trading nutzen exakt diesen Code."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

from .config import Config
from .strategy import KINDS


@dataclass
class Position:
    symbol: str
    side: int
    kind: str
    entry: float
    stop: float
    risk: float          # Preisabstand Einstieg -> Anfangs-Stop
    qty: float
    tp: float            # 0 = kein fester TP
    entry_time: str
    risk_amount: float
    entry_fee: float
    be_done: bool = False


@dataclass
class Account:
    """Ein Konto fuer alle Coins; jede Engine meldet sich hier an."""
    equity: float = 10_000.0
    trades: list = field(default_factory=list)
    engines: list = field(default_factory=list, repr=False)

    def positions(self) -> list[Position]:
        return [e.pos for e in self.engines if e.pos]

    def open_risk(self) -> float:
        """Verlust, wenn jetzt alle Stops greifen. Ein Stop im Gewinn zaehlt als 0."""
        return sum(max(0.0, p.side * (p.entry - p.stop) * p.qty) for p in self.positions())

    def exposure(self) -> float:
        """Summe aller Positionswerte zum Einstiegskurs."""
        return sum(p.entry * p.qty for p in self.positions())


class Engine:
    def __init__(self, cfg: Config, account: Account, symbol: str = ""):
        self.cfg, self.acc, self.symbol = cfg, account, symbol
        self.pos: Position | None = None
        self.pending: dict | None = None
        account.engines.append(self)

    # ---- Zustand speichern/laden (Paper-Trading) ----
    def state(self) -> dict:
        return {"pos": asdict(self.pos) if self.pos else None, "pending": self.pending}

    def restore(self, st: dict) -> None:
        self.pos = Position(**st["pos"]) if st.get("pos") else None
        self.pending = st.get("pending")

    # ---- eine ABGESCHLOSSENE Kerze verarbeiten ----
    def on_bar(self, t, row) -> list[str]:
        """row braucht: open, high, low, close, atr, st_line, st_dir, ema_trail,
        major_hi, major_lo, sig, kind, sig_stop. Gibt Log-Meldungen zurueck."""
        msgs: list[str] = []
        cfg, p = self.cfg, self.pos
        o, h, l, c = row["open"], row["high"], row["low"], row["close"]
        if p:
            s = p.side
            hit_stop = l <= p.stop if s == 1 else h >= p.stop
            hit_tp = p.tp > 0 and (h >= p.tp if s == 1 else l <= p.tp)
            if hit_stop:  # im Zweifel zuerst der Stop (konservativ)
                px = min(o, p.stop) if s == 1 else max(o, p.stop)
                msgs.append(self._close(t, px, "stop", market=True))
            elif hit_tp:
                px = max(o, p.tp) if s == 1 else min(o, p.tp)
                msgs.append(self._close(t, px, "tp", market=False))
            elif p.kind == "late" and row["st_dir"] == -s:
                msgs.append(self._close(t, c, "st_flip", market=True))
            elif p.kind != "late" and (c < row["major_lo"] if s == 1 else c > row["major_hi"]):
                msgs.append(self._close(t, c, "regime_break", market=True))
            else:
                buf = cfg.stop_buffer_atr * row["atr"]
                if not p.be_done and s * (c - p.entry) >= cfg.be_trigger_r * p.risk:
                    p.be_done = True
                    p.stop = self._tighten(p, p.entry + s * cfg.be_lock_r * p.risk, c)
                if p.kind == "late":
                    if row["st_dir"] == s:
                        p.stop = self._tighten(p, row["st_line"] - s * buf, c)
                elif p.be_done:
                    p.stop = self._tighten(p, row["ema_trail"] - s * buf, c)
        if self.pos is None and row["sig"] != 0:
            self.pending = {"side": int(row["sig"]), "kind": KINDS[int(row["kind"])],
                            "stop": float(row["sig_stop"])}
        return msgs

    @staticmethod
    def _tighten(p: Position, new: float, close: float) -> float:
        """Stop nur in Gewinnrichtung nachziehen und nie ueber den Kurs hinaus."""
        if p.side == 1:
            return max(p.stop, new) if new < close else p.stop
        return min(p.stop, new) if new > close else p.stop

    # ---- wartendes Signal zum Eroeffnungskurs der naechsten Kerze fuellen ----
    def fill_pending(self, t, price: float) -> str | None:
        pd_, self.pending = self.pending, None
        if not pd_ or self.pos:
            return None
        cfg, s = self.cfg, pd_["side"]
        px = price * (1 + s * cfg.slippage_pct / 100)
        risk = s * (px - pd_["stop"])
        if risk <= 0 or self.acc.equity <= 0:
            return None
        factor = cfg.late_size_factor if pd_["kind"] == "late" else 1.0
        acc = self.acc
        qty = acc.equity * cfg.risk_pct / 100 * factor / risk
        qty = min(qty, acc.equity * cfg.max_leverage / px)
        # Coins fallen oft gemeinsam, darum zaehlen hier alle offenen Positionen zusammen
        if (acc.open_risk() + qty * risk > acc.equity * cfg.max_open_risk_pct / 100 + 1e-6
                or acc.exposure() + qty * px > acc.equity * cfg.max_leverage + 1e-6):
            return f"{t} {self.symbol} ausgelassen: Risikogrenze des Kontos erreicht"
        tp_r = {"late": cfg.tp_r_late, "swing": cfg.tp_r_swing, "full": cfg.tp_r_full}[pd_["kind"]]
        fee = qty * px * cfg.fee_pct / 100
        self.pos = Position(self.symbol, s, pd_["kind"], px, pd_["stop"], risk, qty,
                            px + s * tp_r * risk if tp_r > 0 else 0.0, str(t),
                            qty * risk, fee)
        side = "LONG" if s == 1 else "SHORT"
        return (f"{t} {self.symbol} OPEN {side} [{pd_['kind']}] @ {px:.6g} "
                f"stop {pd_['stop']:.6g} tp {self.pos.tp:.6g} qty {qty:.6g}")

    def delist(self, t, price: float) -> str | None:
        """Der Coin wird nicht mehr gehandelt: zum letzten bekannten Kurs verkaufen."""
        self.pending = None
        return self._close(t, price, "delisted", market=True) if self.pos else None

    def _close(self, t, price: float, reason: str, market: bool) -> str:
        cfg, p = self.cfg, self.pos
        px = price * (1 - p.side * cfg.slippage_pct / 100) if market else price
        fee = p.qty * px * cfg.fee_pct / 100 + p.entry_fee
        pnl = p.side * (px - p.entry) * p.qty - fee
        self.acc.equity += pnl
        r = pnl / p.risk_amount if p.risk_amount else 0.0
        self.acc.trades.append({
            "symbol": p.symbol, "side": "long" if p.side == 1 else "short", "kind": p.kind,
            "entry_time": p.entry_time, "exit_time": str(t), "entry": p.entry, "exit": px,
            "qty": p.qty, "pnl": pnl, "r": r, "reason": reason, "equity": self.acc.equity,
        })
        self.pos = None
        return (f"{t} {p.symbol} CLOSE {reason} @ {px:.6g} pnl {pnl:+.2f} ({r:+.2f}R) "
                f"equity {self.acc.equity:.2f}")


def process_bar(t, rows: list) -> list[str]:
    """Eine abgeschlossene Kerze fuer alle Coins eines Kontos. rows: [(Engine, Kerze), ...]

    Erst werden ueberall die wartenden Signale zum Eroeffnungskurs gefuellt, dann die
    Schlusskurse ausgewertet. Backtest und Paper-Bot laufen dadurch in derselben Reihenfolge.
    """
    msgs = [e.fill_pending(t, r["open"]) for e, r in rows]
    for e, r in rows:
        msgs += e.on_bar(t, r)
    return [m for m in msgs if m]
