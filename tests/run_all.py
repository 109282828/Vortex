from __future__ import annotations
import sys, traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CHECKS = [
    ("stealth.profile",
     "from core.stealth import make_profile; "
     "assert make_profile('x').user_agent"),
    ("stealth.script",
     "from core.stealth import make_profile, stealth_script; "
     "assert 'x' in stealth_script(make_profile('x'))"),
    ("recovery.retry",
     "from core.recovery import Retry; "
     "@Retry(where='t', tries=1, base=0.001)\n"
     "def f(): return 1\nassert f() == 1"),
    ("engines.pick",
     "from core.browser_selector import pick_engine; "
     "assert pick_engine('a')"),
    ("schedule.block",
     "from core.tiktok import schedule as s; "
     "assert s.current_block()[0]"),
    ("schedule.best_hours",
     "from core.tiktok import schedule as s; "
     "assert isinstance(s.best_hours_from_stats('x'), list)"),
    ("voice.mode",
     "from core.voice import get_voice; "
     "assert get_voice().mode"),
    ("selectors.reg",
     "from core.selectors import SelectorRegistry; "
     "from pathlib import Path; import tempfile; "
     "d = Path(tempfile.mkdtemp()); "
     "assert SelectorRegistry(d).list_for('tiktok','like_btn')"),
    ("mind.choose",
     "from core.mind import Mind; from core.memory import Memory; "
     "import tempfile; from pathlib import Path; "
     "m = Mind(Memory(Path(tempfile.mkdtemp()) / 'm.sqlite')); "
     "assert m.choose('b','trade',['buy','sell']) in ('buy','sell')"),
    ("mind.context",
     "from core.mind import Mind; from core.memory import Memory; "
     "import tempfile; from pathlib import Path; "
     "m = Mind(Memory(Path(tempfile.mkdtemp()) / 'm.sqlite')); "
     "h = m.hypothesis('b','trade','buy', hour=12, vol_bucket='mid'); "
     "assert 'pnl_sum' in h"),
    ("analytics.kpi",
     "from core.analytics import analytics; "
     "k = analytics.kpi(manager=None, force=True); "
     "assert 'trades' in k and 'pnl_daily' in k"),
    ("analytics.pnl",
     "from core.analytics import analytics; "
     "p = analytics.trading_pnl(force=True); "
     "assert 'winrate' in p and 'daily_pnl' in p"),
    ("analyst.decay",
     "from core.analyst import Analyst; from core.memory import Memory; "
     "import tempfile; from pathlib import Path; "
     "a = Analyst(Memory(Path(tempfile.mkdtemp()) / 'm.sqlite')); "
     "assert isinstance(a.action_scores('b','trade'), dict)"),
    ("agent.plan",
     "from core.agent import agent; "
     "assert agent._plan('опубликуй видео')[0]['tool'] == 'tiktok_analyze'"),
    ("telegram.notifier",
     "from core.notify.telegram import TelegramNotifier; "
     "n = TelegramNotifier(enabled=False); "
     "assert n.send('x') is False"),
    ("security.guard",
     "from core.security import guard; "
     "assert guard.is_dangerous('switch to real') is True"),
    ("runtime.keeper",
     "from core.runtime_keeper import get_keeper; "
     "k = get_keeper(); k.heartbeat(); assert k is not None"),
    ("web_bridge.reexport",
     "from ui.web_bridge import WebBridge; assert WebBridge"),
    ("config.merge",
     "from config import store as s; "
     "d = s._merge_defaults({'trading': {'pair': 'USD/JPY OTC'}}); "
     "assert 'expiry_short' in d['trading'] and 'telegram' in d"),
]

def main() -> int:
    failed = 0
    for name, code in CHECKS:
        try:
            ns = {}
            exec(code, ns)
            print(f"  OK   {name}")
        except Exception as e:
            failed += 1
            print(f"  FAIL {name}: {e}")
            traceback.print_exc(limit=2)
    print(f"\n{len(CHECKS) - failed}/{len(CHECKS)} passed")
    return 1 if failed else 0

if __name__ == "__main__":
    sys.exit(main())
