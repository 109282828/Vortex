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
    ("analytics.kpi",
     "from core.analytics import analytics; "
     "k = analytics.kpi(manager=None); "
     "assert 'trades' in k and 'errors' in k"),
    ("agent.plan",
     "from core.agent import agent; "
     "assert agent._plan('опубликуй видео')[0]['tool'] == 'tiktok_analyze'"),
    ("web_bridge.reexport",
     "from ui.web_bridge import WebBridge; assert WebBridge"),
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
