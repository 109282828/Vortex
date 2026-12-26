from __future__ import annotations
import csv, json, time
from pathlib import Path
from typing import Optional
from core.logger import get_logger
from core.memory import get_memory
from config.store import app_dir

log = get_logger("vortex.analytics")


class Analytics:
    def __init__(self, mem=None, data_dir: Optional[Path] = None):
        self.mem = mem or get_memory()
        self.data_dir = data_dir or (app_dir() / "data")

    def kpi(self, manager=None) -> dict:
        bots = []
        alive = 0
        try:
            if manager is not None:
                bots = manager.list_bots()
                alive = sum(1 for b in bots if b.get("alive"))
        except Exception:
            pass

        videos = 0
        try:
            vdir = self.data_dir / "videos"
            if vdir.exists():
                videos = sum(1 for p in vdir.rglob("*.mp4")
                             if p.is_file())
        except Exception:
            pass

        posts_today = 0
        try:
            today = time.strftime("%Y-%m-%d")
            for f in self.data_dir.glob("tiktok_*.json"):
                try:
                    st = json.loads(f.read_text("utf-8"))
                    if st.get("posted_date") == today:
                        posts_today += int(
                            st.get("posted_today", 0))
                except Exception:
                    continue
        except Exception:
            pass

        captcha_wins = 0
        try:
            cf = self.data_dir / "captcha_memory.json"
            if cf.exists():
                data = json.loads(cf.read_text("utf-8"))
                for strats in data.get("by_type", {}).values():
                    for st in strats.values():
                        captcha_wins += int(st.get("wins", 0))
        except Exception:
            pass

        trades = self._count(kind="trade")
        errors = self._count(outcome="fail")

        return {
            "alive": alive,
            "total": len(bots),
            "videos": videos,
            "posts_today": posts_today,
            "captcha_wins": captcha_wins,
            "trades": trades,
            "errors": errors,
        }

    def _count(self, kind: Optional[str] = None,
               outcome: Optional[str] = None) -> int:
        try:
            rows = self.mem.recent_events(kind=kind, limit=5000)
            if outcome:
                rows = [r for r in rows
                        if r.get("outcome") == outcome]
            return len(rows)
        except Exception:
            return 0

    def module_status(self) -> list[dict]:
        out = []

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
        now = time.time()
        start = now - days * 86400
        buckets: dict[str, dict] = {}
        for i in range(days):
            day = time.strftime(
                "%m.%d", time.localtime(start + i * 86400))
            buckets[day] = {"events": 0, "trades": 0,
                            "posts": 0, "errors": 0}
        try:
            rows = self.mem.recent_events(limit=5000)
        except Exception:
            rows = []
        for r in rows:
            ts = r.get("ts") or 0
            if ts < start:
                continue
            day = time.strftime("%m.%d", time.localtime(ts))
            if day not in buckets:
                continue
            buckets[day]["events"] += 1
            if r.get("kind") == "trade":
                buckets[day]["trades"] += 1
            if r.get("kind") == "publish":
                buckets[day]["posts"] += 1
            if r.get("outcome") == "fail":
                buckets[day]["errors"] += 1
        labels = list(buckets.keys())
        return {
            "labels": labels,
            "events": [buckets[d]["events"] for d in labels],
            "trades": [buckets[d]["trades"] for d in labels],
            "posts": [buckets[d]["posts"] for d in labels],
            "errors": [buckets[d]["errors"] for d in labels],
        }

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
        with out_path.open("w", newline="",
                           encoding="utf-8") as f:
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


analytics = Analytics()
