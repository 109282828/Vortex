from __future__ import annotations
import json, time, random
from pathlib import Path
from typing import Optional
from core.logger import get_logger

log = get_logger("vortex.trading.account")

class TradingAccountStore:
    def __init__(self, data_dir: Path):
        self.file = data_dir / "trading_accounts.json"
        self.data_dir = data_dir
        self.accounts: list[dict] = self._load()

    def _load(self) -> list[dict]:
        if self.file.exists():
            try:
                return json.loads(self.file.read_text("utf-8"))
            except Exception:
                pass
        return []

    def _save(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.accounts, ensure_ascii=False,
                                  indent=2), "utf-8")
        tmp.replace(self.file)

    def count(self) -> int:
        return len(self.accounts)

    def add(self, email: str, password: str = "", demo: bool = True) -> dict:
        if len(self.accounts) >= 20:
            raise RuntimeError("limit 20 trading accounts")
        acc = {
            "id": f"tr_{int(time.time())}_{random.randint(1000, 9999)}",
            "email": email,
            "password": password,
            "demo": demo,
            "added_at": time.time(),
            "last_balance": 0.0,
        }
        self.accounts.append(acc)
        self._save()
        log.info("trading account added: %s (demo=%s)", email, demo)
        return acc

    def remove(self, account_id: str) -> None:
        self.accounts = [a for a in self.accounts
                         if a["id"] != account_id]
        self._save()

    def update(self, account_id: str, patch: dict) -> None:
        for a in self.accounts:
            if a["id"] == account_id:
                a.update(patch)
                break
        self._save()

    def get(self, account_id: str) -> Optional[dict]:
        for a in self.accounts:
            if a["id"] == account_id:
                return a
        return None

    def set_demo(self, account_id: str, demo: bool) -> None:
        self.update(account_id, {"demo": demo})
