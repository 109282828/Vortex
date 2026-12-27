from __future__ import annotations
import asyncio, json, random, re, time
from pathlib import Path
from typing import Optional
from core.logger import get_logger
from core.browser import BotBrowser
from core.recovery import heal
from core.captcha import CaptchaSolver
from core.selectors import SelectorRegistry
from core.selector_sync import SelectorSync, default_bundles
from core.tiktok import schedule as sched
from core.llm import LLM
from core.planner import planner
from core.learner import learner
from core.strategist import strategist
from core.curiosity import curiosity
from core.humanizer import humanizer
from core.mind import mind
from core.dream import dream
from ui.pages.screen_page import bus as frame_bus

log = get_logger("vortex.tiktok")


class TikTokBot:
    def __init__(self, account_id: str, cfg: dict,
                 browser: BotBrowser, state_dir: Path,
                 ask_code=None,
                 selectors: Optional[SelectorRegistry] = None):
        self.account_id = account_id
        self.cfg = cfg
        self.browser = browser
        self.state_dir = state_dir
        self.selectors = selectors or SelectorRegistry(state_dir)
        self.sel_sync = SelectorSync(state_dir, self.selectors)
        self.state_file = state_dir / f"tiktok_{account_id}.json"
        self.state = self._load_state()
        self._stop = False
        self._gen = None
        self._where = f"tiktok:{account_id}"
        self._captcha: Optional[CaptchaSolver] = None
        self._ask_code = ask_code
        self._llm = LLM(cfg.get("llm") or {})
        self._human = humanizer
        self._mind = mind
        self._current_series: list[str] = []
        self._series_index: int = 0
        self._mind.set_goal(self._where, "tt_action",
                            "успешные действия", target=50,
                            deadline_s=24 * 3600)

    # ---------- topics ----------

    def _base_topics(self) -> list[str]:
        cfg_topics = self.cfg.get("topics") or []
        auto = (not cfg_topics) or any(
            str(t).lower() == "auto" for t in cfg_topics)
        if not auto:
            return [str(t) for t in cfg_topics]
        topics: list[str] = []
        try:
            trends = self.state.get("trends") or []
            for t in trends[-20:]:
                title = (t.get("title") or "").strip()
                if title:
                    topics.append(title[:40])
        except Exception:
            pass
        if not topics and self._llm.available():
            try:
                tags = self._llm.hashtags(
                    "лёгкий заработок, привычки, мотивация")
                if tags:
                    topics = [t.lstrip("#") for t in tags
                              if t.lstrip("#")]
            except Exception:
                pass
        if not topics:
            topics = ["lifestyle", "money", "fitness",
                      "motivation", "habits"]
        return topics[:8]

    def _topic_scores(self, topics: list[str]) -> dict[str, float]:
        scores: dict[str, float] = {}
        try:
            rows = self._mind.mem.recent_events(
                bot=self._where, kind="publish", limit=300)
            agg: dict[str, list[float]] = {}
            for r in rows:
                topic = (r.get("meta") or {}).get("topic")
                if topic:
                    agg.setdefault(topic, []).append(
                        float(r.get("score") or 0.0))
            for t, vals in agg.items():
                scores[t] = sum(vals) / max(1, len(vals))
        except Exception:
            pass
        return scores

    def _pick_topic_ab(self) -> Optional[str]:
        base = self._base_topics()
        if not base:
            return None
        scores = self._topic_scores(base)
        if not scores:
            return random.choice(base)
        ranked = sorted(base, key=lambda t: scores.get(t, 0.0),
                        reverse=True)
        r = random.random()
        if r < 0.70:
            return ranked[0]
        if r < 0.90 and len(ranked) > 1:
            return random.choice(ranked[1:3])
        return random.choice(base)

    def _topics(self) -> list[str]:
        base = self._base_topics()
        if not base:
            return []
        scores = self._topic_scores(base)
        if scores:
            ranked = sorted(base, key=lambda t: scores.get(t, 0.0),
                            reverse=True)
            return ranked
        try:
            best = strategist.tiktok_topic(self._where, base)
            if best and best in base:
                if curiosity.maybe_explore():
                    return random.sample(
                        base, k=min(3, len(base)))
                return [best] + [t for t in base if t != best]
        except Exception:
            pass
        return base

    def _series_topic(self) -> Optional[str]:
        """Серийность: если есть активная серия — тянем из неё,
        иначе стартуем новую серию из 3 видео."""
        if self._current_series and self._series_index < len(self._current_series):
            topic = self._current_series[self._series_index]
            self._series_index += 1
            return topic
        topic = self._pick_topic_ab()
        if not topic:
            return None
        self._current_series = [topic] * random.randint(2, 3)
        self._series_index = 1
        return topic

    # ---------- state ----------

    def _load_state(self) -> dict:
        if self.state_file.exists():
            try:
                return json.loads(
                    self.state_file.read_text("utf-8"))
            except Exception:
                pass
        return {"entered_at": time.time(), "warmed": False,
                "posted_today": 0, "posted_date": "",
                "trends": [], "lessons": [], "last_pub_ts": 0,
                "dream_date": ""}

    def _save_state(self) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(
            self.state, ensure_ascii=False, indent=2), "utf-8")
        tmp.replace(self.state_file)

    def stop(self) -> None:
        self._stop = True

    def _make_captcha(self) -> CaptchaSolver:
        return CaptchaSolver(self.browser, self.state_dir,
                             ask_code=self._ask_code,
                             bot_id=self._where)

    def _preload_selectors(self, domain: str) -> None:
        bundles = default_bundles().get(domain, {})
        keys = list(bundles.keys())
        if keys:
            self.sel_sync.preload(domain, keys, bundles)

    # ---------- run ----------

    async def run(self) -> None:
        await self.browser.start()
        await self._attach_stream()
        self._captcha = self._make_captcha()
        self._preload_selectors("tiktok")
        self._human.start_session()
        log.info("[%s] tiktok bot up", self.account_id)
        try:
            while not self._stop:
                try:
                    await self._recover()
                    await self._guard_captcha()
                    p = self._human.rest_if_needed()
                    if p:
                        await self._sleep(p)
                    decision = planner.tiktok_decision(
                        self._where, self.state, self.cfg)
                    if decision == "wait":
                        await self._sleep(30)
                        continue
                    if decision == "warmup":
                        await self._warmup_step()
                        continue
                    if decision == "explore":
                        await self._explore_step()
                        continue
                    await self._tick()
                except Exception as e:
                    await self._handle_error(e)
        finally:
            self._human.end_session()
            await self.browser.close()

    async def _guard_captcha(self) -> None:
        if self._captcha is None:
            return
        ok = await self._captcha.ensure_clear()
        if not ok:
            log.warning("[%s] captcha still blocking",
                        self.account_id)
            heal.learn(self._where, "captcha_block", "wait_auto")
            await asyncio.sleep(self._human.pause(5, 15))

    async def _recover(self) -> None:
        hint = heal.suggest(self._where)
        if hint == "reload_page":
            try:
                await self.browser.page.reload(
                    wait_until="domcontentloaded", timeout=30000)
                await asyncio.sleep(self._human.pause(2, 4))
            except Exception:
                pass
        elif hint == "reattach_stream":
            await self._attach_stream()

    async def _handle_error(self, e: Exception) -> None:
        err = f"{type(e).__name__}: {e}"
        log.error("[%s] tick error: %s", self.account_id, err)
        self.state["lessons"].append(
            {"ts": time.time(), "err": err[:200]})
        self.state["lessons"] = self.state["lessons"][-50:]
        self._save_state()
        msg = str(e).lower()
        if "target closed" in msg or "context" in msg:
            heal.learn(self._where, err, "rebuild_context")
            try:
                await self.browser.close()
                await self.browser.start()
                await self._attach_stream()
                self._captcha = self._make_captcha()
            except Exception as e2:
                log.error("[%s] rebuild failed: %s",
                          self.account_id, e2)
        elif "timeout" in msg:
            heal.learn(self._where, err, "longer_backoff")
        else:
            heal.learn(self._where, err, "reload_page")
        await asyncio.sleep(self._human.pause(5, 20))

    async def _attach_stream(self) -> None:
        async def on_frame(b64: str) -> None:
            frame_bus.frame.emit(
                f"tiktok:{self.account_id}", b64)
        try:
            await self.browser.attach_screencast(on_frame)
        except Exception as e:
            log.warning("[%s] screencast failed: %s",
                        self.account_id, e)

    async def _tick(self) -> None:
        if sched.in_sleep_window():
            await self._nightly()
            await self._sleep(300)
            return
        if not self.state["warmed"]:
            if time.time() - self.state["entered_at"] < 24 * 3600:
                await self._warmup_step()
                return
            self.state["warmed"] = True
            self._save_state()
        mode, _ = sched.current_block()
        if mode in ("rest", "sleep"):
            await self._sleep(300)
            return
        if mode == "mixed":
            mode = sched.mixed_submode()
        active_min, rest_min = sched.session_plan()
        await self._activity_session(mode, active_min)
        await self._sleep(rest_min * 60)

    async def _nightly(self) -> None:
        today = sched.now_msk().strftime("%Y-%m-%d")
        if self.state.get("dream_date") == today:
            return
        self.state["dream_date"] = today
        self._save_state()
        try:
            dream.run(self._where, ["tt_action", "publish"])
        except Exception as e:
            log.warning("dream: %s", e)

    async def _sleep(self, seconds: float) -> None:
        end = time.time() + seconds
        while time.time() < end and not self._stop:
            await asyncio.sleep(min(5, end - time.time()))

    async def _warmup_step(self) -> None:
        page = self.browser.page
        topics = self._topics()
        if not topics:
            return
        topic = random.choice(topics)
        await self._open_search(topic)
        for _ in range(random.randint(3, 7)):
            await self._guard_captcha()
            await self._watch_video(random.uniform(4, 18))
            action = self._mind.choose(
                self._where, "tt_action",
                ["like", "comment", "follow", "scroll"])
            if await self._human.maybe_distract(page):
                pass
            if action == "like":
                await self._like_current()
            elif action == "comment":
                await self._comment_current(topic)
            elif action == "follow":
                await self._follow_current()
            else:
                await self._human.scroll(page, prob=0.9)
            learner.action(self._where, "tt_action", action,
                           "ok", 1.0)
            await asyncio.sleep(self._human.pause(1.5, 9.0))

    async def _explore_step(self) -> None:
        topics = self._topics()
        if not topics:
            await self._sleep(30)
            return
        topic = random.choice(topics)
        log.info("[%s] explore topic=%s",
                 self.account_id, topic)
        await self._open_search(topic)
        for _ in range(random.randint(2, 5)):
            await self._guard_captcha()
            await self._watch_video(random.uniform(3, 10))
            if random.random() < 0.4:
                await self._like_current()
            await self._human.scroll(self.browser.page, prob=0.6)
            await asyncio.sleep(self._human.pause(1.0, 6.0))

    async def _activity_session(self, mode: str,
                                active_min: int) -> None:
        end = time.time() + active_min * 60
        while time.time() < end and not self._stop:
            p = self._human.rest_if_needed()
            if p:
                await self._sleep(p)
                continue
            decision = planner.tiktok_decision(
                self._where, self.state, self.cfg)
            if decision == "wait":
                await self._sleep(15)
                continue
            if decision == "explore":
                await self._explore_step()
                continue
            if mode == "search":
                topics = self._topics()
                if topics:
                    await self._search_round(
                        random.choice(topics))
            elif mode == "recs":
                await self._recs_round()
            elif mode == "analyze":
                await self._analyze_trends()
            else:
                await self._recs_round()

    async def _search_round(self, topic: str) -> None:
        page = self.browser.page
        await self._open_search(topic)
        for _ in range(random.randint(4, 9)):
            await self._guard_captcha()
            await self._watch_video(random.uniform(3, 15))
            if random.random() < 0.45:
                await self._like_current()
                learner.action(self._where, "tt_action",
                               "like", "ok", 1.0)
            await self._human.scroll(page, prob=0.7)
            await asyncio.sleep(self._human.pause(1.2, 8.0))

    async def _recs_round(self) -> None:
        page = self.browser.page
        if "tiktok.com" not in (page.url or ""):
            await self._goto_feed()
        for _ in range(random.randint(6, 14)):
            await self._guard_captcha()
            await self._watch_video(random.uniform(3, 16))
            if random.random() < 0.35:
                await self._like_current()
                learner.action(self._where, "tt_action",
                               "like", "ok", 1.0)
            if random.random() < 0.06:
                topics = self._topics()
                if topics:
                    await self._comment_current(random.choice(topics))
                    learner.action(self._where, "tt_action",
                                   "comment", "ok", 1.0)
            await self._human.scroll(page, prob=0.85)
            await asyncio.sleep(self._human.pause(1.0, 7.0))
            await self._maybe_publish()

    async def _analyze_trends(self) -> None:
        page = self.browser.page
        topics = self._topics()
        if not topics:
            await self._sleep(30)
            return
        topic = random.choice(topics)
        await self._open_search(topic)
        collected = []
        for _ in range(random.randint(5, 10)):
            await self._guard_captcha()
            meta = await self._read_video_meta()
            if meta:
                collected.append(meta)
            await self._human.scroll(page, prob=0.9)
            await asyncio.sleep(self._human.pause(0.9, 4.0))
        for m in collected:
            if m not in self.state["trends"]:
                self.state["trends"].append(m)
        self.state["trends"] = self.state["trends"][-200:]
        self._save_state()
        learner.action(self._where, "tt_action", "analyze",
                       "ok", 1.0)
        log.info("[%s] trends analyzed: %d",
                 self.account_id, len(collected))

    async def _read_video_meta(self) -> Optional[dict]:
        try:
            return await self.browser.page.evaluate("""() => {
                const v = document.querySelector('video');
                if (!v) return null;
                const t = document.querySelector(
                    'h3, [data-e2e="video-desc"]');
                return {duration: v.duration || 0,
                        src: (v.currentSrc || '').slice(0, 80),
                        title: t ? t.innerText.slice(0, 120) : ''};
            }""") or None
        except Exception:
            return None

    async def _maybe_publish(self) -> None:
        today = sched.now_msk().strftime("%Y-%m-%d")
        if self.state["posted_date"] != today:
            self.state["posted_date"] = today
            self.state["posted_today"] = 0
            self._save_state()
        if not sched.should_publish_now(
                self.state["posted_today"], self.cfg,
                bot=self._where):
            return
        if self._gen is None:
            log.warning("[%s] no generator", self.account_id)
            return
        topic = self._series_topic()
        if not topic:
            return
        video_path = await self._gen.generate(
            account_id=self.account_id, topic=topic,
            trends=self.state["trends"])
        if not video_path:
            return
        ok = await self._upload_video(video_path, topic)
        learner.publish(self._where, topic, ok,
                        score=1.0 if ok else 0.0,
                        meta={"video": str(video_path)})
        if ok:
            self.state["posted_today"] += 1
            self.state["last_pub_ts"] = time.time()
            self._save_state()
            log.info("[%s] published (%d today) topic=%s",
                     self.account_id,
                     self.state["posted_today"], topic)

    async def _upload_video(self, video_path: Path,
                            topic: str) -> bool:
        page = self.browser.page
        try:
            await page.goto(
                "https://www.tiktok.com/tiktokstudio/upload",
                wait_until="domcontentloaded", timeout=45000)
            await asyncio.sleep(self._human.pause(2.5, 5.0))
            await self._guard_captcha()
            await self.sel_sync.ensure_domain(
                page, "tiktok",
                ["upload_input", "caption_input", "post_btn"])
            file_input = await self.selectors.find(
                page, "tiktok", "upload_input", timeout=15000)
            if not file_input:
                file_input = await page.wait_for_selector(
                    'input[type="file"]', timeout=15000)
            await file_input.set_input_files(str(video_path))
            await asyncio.sleep(self._human.pause(4, 8))
            await self._guard_captcha()
            desc = await self.selectors.find(
                page, "tiktok", "caption_input", timeout=4000)
            if not desc:
                desc = await page.query_selector(
                    'div[contenteditable="true"]')
            if desc:
                await desc.click()
                await self._human.type_text(
                    page, self._make_caption(topic))
            await asyncio.sleep(self._human.pause(1.5, 3.5))
            btn = await self.selectors.find(
                page, "tiktok", "post_btn", timeout=4000)
            if not btn:
                btn = await page.query_selector(
                    'button:has-text("Post")')
            if btn:
                box = await btn.bounding_box()
                if box:
                    await self._human.click(
                        page,
                        box["x"] + box["width"] / 2,
                        box["y"] + box["height"] / 2)
                else:
                    await btn.click()
            await asyncio.sleep(self._human.pause(5, 10))
            return True
        except Exception as e:
            heal.learn(self._where, str(e), "reload_page")
            log.error("[%s] upload failed: %s",
                      self.account_id, e)
            return False

    def _make_caption(self, topic: str) -> str:
        hooks = ["POV:", "wait for it", "это работает",
                 "попробуй", "секрет", "как это делают"]
        h = random.choice(hooks)
        topics = self._topics() or [topic]
        best_topics = sorted(
            topics,
            key=lambda t: self._topic_scores(topics).get(t, 0.0),
            reverse=True)[:3]
        sample = random.sample(
            best_topics if best_topics else topics,
            k=min(3, len(best_topics) if best_topics else len(topics)))
        tags = " ".join(f"#{t}" for t in sample)
        return f"{h} {topic} {tags}"

    async def _open_search(self, topic: str) -> None:
        page = self.browser.page
        try:
            await page.goto("https://www.tiktok.com",
                            wait_until="domcontentloaded",
                            timeout=45000)
            await asyncio.sleep(self._human.pause(1.5, 3.5))
            await self._guard_captcha()
            await self.sel_sync.ensure_domain(
                page, "tiktok", ["search_input"])
            inp = await self.selectors.find(
                page, "tiktok", "search_input", timeout=10000)
            if not inp:
                inp = await page.wait_for_selector(
                    'input[type="search"], input[name="q"]',
                    timeout=10000)
            await inp.click()
            await self._human.type_text(page, topic)
            await asyncio.sleep(self._human.pause(0.2, 0.5))
            await page.keyboard.press("Enter")
            await asyncio.sleep(self._human.pause(2.5, 5.5))
            await self._guard_captcha()
        except Exception as e:
            log.warning("[%s] search failed: %s",
                        self.account_id, e)

    async def _goto_feed(self) -> None:
        page = self.browser.page
        try:
            await page.goto("https://www.tiktok.com/foryou",
                            wait_until="domcontentloaded",
                            timeout=45000)
            await asyncio.sleep(self._human.pause(2, 4))
            await self._guard_captcha()
        except Exception as e:
            log.warning("[%s] feed failed: %s",
                        self.account_id, e)

    async def _watch_video(self, seconds: float) -> None:
        end = time.time() + seconds
        while time.time() < end and not self._stop:
            await self._human.move_mouse(
                self.browser.page,
                random.randint(200, 800),
                random.randint(200, 600))
            await asyncio.sleep(self._human.pause(0.3, 1.2))

    async def _like_current(self) -> None:
        page = self.browser.page
        try:
            await self.sel_sync.ensure_domain(
                page, "tiktok", ["like_btn"])
            btn = await self.selectors.find(
                page, "tiktok", "like_btn", timeout=4000)
            if btn:
                box = await btn.bounding_box()
                if box:
                    await self._human.click(
                        page,
                        box["x"] + box["width"] / 2,
                        box["y"] + box["height"] / 2)
        except Exception:
            pass

    async def _comment_current(self, topic: str) -> None:
        page = self.browser.page
        texts = ["это топ", "сохранил", "работает",
                 "надо попробовать", "огонь", "база"]
        try:
            await self.sel_sync.ensure_domain(
                page, "tiktok", ["comment_btn",
                                 "comment_input"])
            btn = await self.selectors.find(
                page, "tiktok", "comment_btn", timeout=4000)
            if btn:
                box = await btn.bounding_box()
                if box:
                    await self._human.click(
                        page,
                        box["x"] + box["width"] / 2,
                        box["y"] + box["height"] / 2)
                    await asyncio.sleep(
                        self._human.pause(1.5, 3.0))
                    inp = await self.selectors.find(
                        page, "tiktok", "comment_input",
                        timeout=3000)
                    if inp:
                        await inp.click()
                        await self._human.type_text(
                            page, random.choice(texts))
                        await page.keyboard.press("Enter")
                        await asyncio.sleep(
                            self._human.pause(1.0, 2.5))
        except Exception:
            pass

    async def _follow_current(self) -> None:
        page = self.browser.page
        try:
            await self.sel_sync.ensure_domain(
                page, "tiktok", ["follow_btn"])
            btn = await self.selectors.find(
                page, "tiktok", "follow_btn", timeout=4000)
            if btn:
                box = await btn.bounding_box()
                if box:
                    await self._human.click(
                        page,
                        box["x"] + box["width"] / 2,
                        box["y"] + box["height"] / 2)
        except Exception:
            pass
