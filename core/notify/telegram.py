from __future__ import annotations
import json, time, threading
from pathlib import Path
from typing import Optional
import requests
from core.logger import get_logger
from config.store import app_dir

log = get_logger("vortex.notify")

API_BASE = "https://api.telegram.org/bot{token}/sendMessage"


class TelegramNotifier:
    """Отправка сообщений в Telegram + отчёты смотрителя."""

    def __init__(self, token: str = "", chat_id: str = "",
                 enabled: bool = True):
        self.token = (token or "").strip()
        self.chat_id = str(chat_id or "").strip()
        self.enabled = bool(enabled and self.token and self.chat_id)
        self._lock = threading.Lock()
        self._last_alert: dict[str, float] = {}
        self._last_report: float = 0.0
        self.data_dir = app_dir() / "data"

    def configure(self, cfg: dict) -> None:
        tg = (cfg or {}).get("telegram") or {}
        self.token = str(tg.get("bot_token") or "").strip()
        self.chat_id = str(tg.get("chat_id") or "").strip()
        self.enabled = bool(tg.get("enabled", True) and self.token and self.chat_id)

    def send(self, text: str, parse_mode: str = "HTML") -> bool:
        if not self.enabled:
            return False
        if not text:
            return False
        try:
            url = API_BASE.format(token=self.token)
            r = requests.post(
                url,
                json={"chat_id": self.chat_id, "text": text,
                      "parse_mode": parse_mode,
                      "disable_web_page_preview": True},
                timeout=15)
            if r.status_code != 200:
                log.warning("telegram HTTP %s: %s", r.status_code, r.text[:200])
                return False
            return True
        except Exception as e:
            log.warning("telegram send: %s", e)
            return False

    def send_async(self, text: str) -> None:
        threading.Thread(target=self.send, args=(text,), daemon=True).start()

    # ---------- алерты ----------

    def alert(self, kind: str, text: str, cooldown_s: float = 60.0) -> None:
        now = time.time()
        with self._lock:
            last = self._last_alert.get(kind, 0.0)
            if now - last < cooldown_s:
                return
            self._last_alert[kind] = now
        self.send_async(f"⚠️ <b>ALERT · {kind}</b>\n{text}")

    # ---------- номера ботов ----------

    def _bot_numbers(self) -> dict[str, str]:
        """Читает номера из account-файлов, если есть."""
        result: dict[str, str] = {}
        try:
            for f in self.data_dir.glob("tiktok_*.json"):
                try:
                    st = json.loads(f.read_text("utf-8"))
                    bid = "tiktok:" + f.stem.replace("tiktok_", "")
                    num = st.get("number")
                    if num:
                        result[bid] = str(num)
                except Exception:
                    continue
            for f in self.data_dir.glob("trading_*.json"):
                try:
                    st = json.loads(f.read_text("utf-8"))
                    bid = "trading:" + f.stem.replace("trading_", "")
                    num = st.get("number")
                    if num:
                        result[bid] = str(num)
                except Exception:
                    continue
        except Exception:
            pass
        return result

    def _bot_label(self, bot_id: str, numbers: dict[str, str]) -> str:
        num = numbers.get(bot_id)
        if num:
            return f"[{num}]"
        kind = "T" if bot_id.startswith("tiktok:") else "B"
        short = bot_id.split(":", 1)[-1][-4:]
        return f"[{kind}{short}]"

    # ---------- отчёт смотрителя ----------

    def watcher_report(self, manager=None) -> str:
        now = time.strftime("%H:%M:%S")
        numbers = self._bot_numbers()
        alive = 0
        total = 0
        bots = []
        try:
            if manager is not None:
                bots = manager.list_bots()
                total = len(bots)
                alive = sum(1 for b in bots if b.get("alive"))
        except Exception:
            pass

        lines: list[str] = []
        lines.append(f"📊 <b>Vortex Watch</b> · {now}")
        lines.append(f"Боты: <b>{alive}/{total}</b> активны")

        # Trading PnL и кто в плюсе/минусе
        try:
            from core.analytics import analytics
            pnl = analytics.trading_pnl(force=True)
            lines.append(
                f"BinoDex PnL: день <b>{pnl.get('daily_pnl', 0):+.2f}</b> · "
                f"всего <b>{pnl.get('total_pnl', 0):+.2f}</b> · "
                f"винрейт <b>{int(pnl.get('winrate', 0) * 100)}%</b>")
            lines.append(
                f"Баланс: {pnl.get('balance', 0):.2f} · "
                f"сделок: {pnl.get('trades_total', 0)}")
        except Exception as e:
            log.warning("watcher pnl: %s", e)

        # по каждому боту (номера + состояние)
        rows = []
        for b in bots:
            bid = b.get("bot_id", "")
            label = self._bot_label(bid, numbers)
            state = "🟢" if b.get("alive") else "🔴"
            kind = b.get("kind", "")
            detail = ""
            try:
                f = self.data_dir / (
                    f"trading_{bid.split(':', 1)[-1]}.json" if kind == "trading"
                    else f"tiktok_{bid.split(':', 1)[-1]}.json")
                if f.exists():
                    st = json.loads(f.read_text("utf-8"))
                    if kind == "trading":
                        pnl = float(st.get("daily_pnl", 0.0) or 0.0)
                        streak = int(st.get("loss_streak", 0) or 0)
                        detail = f" {pnl:+.2f}$" + (f" · лузстрик {streak}" if streak else "")
                    else:
                        posts = int(st.get("posted_today", 0) or 0)
                        detail = f" постов: {posts}"
            except Exception:
                pass
            rows.append((state, label, kind, detail))

        if rows:
            lines.append("")
            for state, label, kind, detail in rows[:40]:
                lines.append(f"{state} <b>{label}</b> {kind}{detail}")

        # Ошибки/капчи
        try:
            from core.analytics import analytics
            kpi = analytics.kpi(manager=manager, force=True)
            lines.append("")
            lines.append(
                f"Капч: {kpi.get('captcha_wins', 0)} · "
                f"ошибок: {kpi.get('errors', 0)} · "
                f"видео: {kpi.get('videos', 0)}")
        except Exception:
            pass

        return "\n".join(lines)

    def report_if_due(self, manager=None, force: bool = False) -> bool:
        now = time.time()
        if not force and now - self._last_report < 600:
            return False
        self._last_report = now
        text = self.watcher_report(manager)
        self.send_async(text)
        return True


_notifier: Optional[TelegramNotifier] = None


def get_notifier() -> TelegramNotifier:
    global _notifier
    if _notifier is None:
        _notifier = TelegramNotifier()
    return _notifier
