from __future__ import annotations
import csv, json, time
from pathlib import Path
from typing import Optional
from core.logger import get_logger
from core.memory import get_memory
from config.store import app_dir

log = get_logger("vortex.analytics")

KPI_TTL = 5.0
MODULES_TTL = 10.0
PNL_TTL = 5.0


class Analytics:
    def __init__(self, mem=None, data_dir: Optional[Path] = None):
        self.mem = mem or get_memory()
        self.data_dir = data_dir or (app_dir() / "data")
        self._kpi_cache: tuple[float, dict] | None = None
        self._modules_cache: tuple[float, list] | None = None
        self._pnl_cache: tuple[float, dict] | None = None

    def _videos_count(self) -> int:
        try:
            vdir = self.data_dir / "videos"
            if not vdir.exists():
                return 0
            return sum(1 for p in vdir.rglob("*.mp4") if p.is_file())
        except Exception:
            return 0

    def _posts_today(self) -> int:
        try:
            today = time.strftime("%Y-%m-%d")
            posts = 0
            for f in self.data_dir.glob("tiktok_*.json"):
                try:
                    st = json.loads(f.read_text("utf-8"))
                    if st.get("posted_date") == today:
                        posts += int(st.get("posted_today", 0))
                except Exception:
                    continue
            return posts
        except Exception:
            return 0

    def _captcha_wins(self) -> int:
        try:
            cf = self.data_dir / "captcha_memory.json"
            if not cf.exists():
                return 0
            data = json.loads(cf.read_text("utf-8"))
            total = 0
            for strats in data.get("by_type", {}).values():
                for st in strats.values():
                    total += int(st.get("wins", 0))
            return total
        except Exception:
            return 0

    def trading_pnl(self, force: bool = False) -> dict:
        now = time.time()
        if not force and self._pnl_cache:
            ts, val = self._pnl_cache
            if now - ts < PNL_TTL:
                return val

        today = time.strftime("%Y-%m-%d")
        daily = 0.0
        total = 0.0
        trades_today = 0
        trades_total = 0
        wins = 0
        losses = 0
        balance = 0.0
        accounts = 0

        try:
            for f in self.data_dir.glob("trading_*.json"):
                try:
                    st = json.loads(f.read_text("utf-8"))
                except Exception:
                    continue
                accounts += 1
                if st.get("daily_date") == today:
                    daily += float(st.get("daily_pnl", 0.0) or 0.0)
                    trades_today += int(st.get("daily_trades", 0) or 0)
                total += float(st.get("daily_pnl", 0.0) or 0.0)
                balance += float(st.get("balance", 0.0) or 0.0)
                for t in st.get("trades", []) or []:
                    if "ok" in t:
                        trades_total += 1
                        if t.get("ok"):
                            wins += 1
                        else:
                            losses += 1
        except Exception as e:
            log.warning("trading_pnl: %s", e)

        winrate = (wins / trades_total) if trades_total else 0.0
        data = {
            "daily_pnl": round(daily, 2),
            "total_pnl": round(total, 2),
            "trades_today": trades_today,
            "trades_total": trades_total,
            "wins": wins,
            "losses": losses,
            "winrate": round(winrate, 3),
            "balance": round(balance, 2),
            "accounts": accounts,
        }
        self._pnl_cache = (now, data)
        return data

    def kpi(self, manager=None, force: bool = False) -> dict:
        now = time.time()
        if not force and self._kpi_cache:
            ts, val = self._kpi_cache
            if now - ts < KPI_TTL:
                return val

        bots = []
        alive = 0
        try:
            if manager is not None:
                bots = manager.list_bots()
                alive = sum(1 for b in bots if b.get("alive"))
        except Exception:
            pass

        pnl = self.trading_pnl(force=force)
        data = {
            "alive": alive,
            "total": len(bots),
            "videos": self._videos_count(),
            "posts_today": self._posts_today(),
            "captcha_wins": self._captcha_wins(),
            "trades": self.mem.count_events(kind="trade"),
            "errors": self.mem.count_events(outcome="fail"),
            "pnl_daily": pnl.get("daily_pnl", 0.0),
            "pnl_total": pnl.get("total_pnl", 0.0),
            "winrate": pnl.get("winrate", 0.0),
            "balance": pnl.get("balance", 0.0),
        }
        self._kpi_cache = (now, data)
        return data

    def module_status(self, force: bool = False) -> list[dict]:
        now = time.time()
        if not force and self._modules_cache:
            ts, val = self._modules_cache
            if now - ts < MODULES_TTL:
                return val

        out: list[dict] = []

        def probe(name: str, fn):
            t0 = time.time()
            try:
                ok, detail = fn()
                out.append({
                    "name": name, "ok": bool(ok),
                    "detail": detail,
                    "ms": round((time.time() - t0) * 1000),
                })
            except Exception as e:
                out.append({
                    "name": name, "ok": False,
                    "detail": f"error: {e}",
                    "ms": round((time.time() - t0) * 1000),
                })

        probe("Vortex Agent", self._probe_agent)
        probe("Browser", self._probe_browser)
        probe("TikTok Manager", self._probe_tiktok)
        probe("BinoDex", self._probe_trading)
        probe("Humanizer", self._probe_humanizer)
        probe("Mind", self._probe_mind)
        probe("Analytics", self._probe_analytics)

        self._modules_cache = (now, out)
        return out

    def _probe_agent(self):
        try:
            from core.agent import agent  # noqa
            return True, "ready"
        except Exception as e:
            return False, str(e)

    def _probe_browser(self):
        try:
            import playwright  # noqa
            return True, "playwright ok"
        except Exception as e:
            return False, str(e)

    def _probe_tiktok(self):
        try:
            import moviepy  # noqa
            return True, "ready"
        except Exception as e:
            return False, str(e)

    def _probe_trading(self):
        try:
            import playwright  # noqa
            return True, "ready"
        except Exception as e:
            return False, str(e)

    def _probe_humanizer(self):
        try:
            from core.humanizer import humanizer  # noqa
            return True, "ready"
        except Exception as e:
            return False, str(e)

    def _probe_mind(self):
        try:
            from core.mind import mind  # noqa
            return True, "ready"
        except Exception as e:
            return False, str(e)

    def _probe_analytics(self):
        return True, "ready"

    def timeseries(self, days: int = 7) -> dict:
        days = max(1, min(int(days), 90))
        try:
            return self.mem.day_series(days)
        except Exception as e:
            log.warning("timeseries: %s", e)
            return {"labels": [], "events": [], "trades": [],
                    "posts": [], "errors": []}

    def recent_actions(self, limit: int = 20) -> list[dict]:
        out = []
        try:
            rows = self.mem.recent_events(limit=limit)
        except Exception:
            rows = []
        for r in rows:
            out.append({
                "ts": r.get("ts"),
                "kind": r.get("kind"),
                "action": r.get("action"),
                "outcome": r.get("outcome"),
                "bot": r.get("bot"),
            })
        return out

    def export_csv(self, out_path: Path) -> Path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        rows = self.mem.recent_events(limit=10000)
        with out_path.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["ts", "bot", "kind", "action",
                        "outcome", "score", "meta"])
            for r in rows:
                w.writerow([
                    r.get("ts"), r.get("bot"),
                    r.get("kind"), r.get("action"),
                    r.get("outcome"), r.get("score"),
                    json.dumps(r.get("meta") or {},
                               ensure_ascii=False),
                ])
        return out_path

    def analyst_best_topic(self, bot: str) -> Optional[str]:
        try:
            from core.analyst import analyst
            return analyst.best_topic(bot)
        except Exception:
            return None


analytics = Analytics()
