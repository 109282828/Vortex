from __future__ import annotations
import json, os, re, requests
from typing import Optional
from core.logger import get_logger

log = get_logger("vortex.llm")

SYSTEM_PROMPT = (
    "Ты — генератор коротких сценариев для TikTok-видео на русском. "
    "Отвечай строго JSON без пояснений."
)


class LLM:
    def __init__(self, cfg: Optional[dict] = None):
        cfg = cfg or {}
        self.ollama_url = (cfg.get("ollama_url") or "http://localhost:11434").rstrip("/")
        self.model = cfg.get("model") or ""
        self.provider = None
        self._detect()

    def _detect(self):
        try:
            r = requests.get(self.ollama_url + "/api/tags", timeout=2)
            if r.status_code == 200:
                models = [m.get("name") for m in (r.json().get("models") or [])]
                if models:
                    if self.model and self.model in models:
                        self.provider = ("ollama", self.ollama_url, self.model)
                    else:
                        for want in ("llama3.1", "llama3", "mistral", "qwen2.5", "phi3"):
                            for m in models:
                                if m.startswith(want):
                                    self.provider = ("ollama", self.ollama_url, m)
                                    break
                            if self.provider:
                                break
                        if not self.provider:
                            self.provider = ("ollama", self.ollama_url, models[0])
                    log.info("[LLM] provider: ollama · %s", self.provider[2])
                    return
        except Exception:
            pass
        api_key = os.getenv("OPENAI_API_KEY")
        base = os.getenv("OPENAI_BASE_URL") or "https://api.openai.com/v1"
        model = os.getenv("OPENAI_MODEL") or "gpt-4o-mini"
        if api_key:
            self.provider = ("openai", base, model, api_key)
            log.info("[LLM] provider: openai · %s", model)
        else:
            log.info("[LLM] provider: none (LLM недоступен)")

    def available(self) -> bool:
        return self.provider is not None

    def ask(self, prompt: str, timeout: int = 60) -> Optional[str]:
        if not self.provider:
            return None
        try:
            if self.provider[0] == "ollama":
                _, url, model = self.provider
                r = requests.post(url + "/api/chat", json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": prompt},
                    ],
                    "stream": False,
                }, timeout=timeout)
                if r.status_code != 200:
                    log.warning("[LLM] ollama HTTP %s", r.status_code)
                    return None
                data = r.json()
                return (data.get("message") or {}).get("content", "").strip()
            else:
                _, base, model, key = self.provider
                r = requests.post(base.rstrip("/") + "/chat/completions", headers={
                    "Authorization": f"Bearer {key}",
                    "Content-Type": "application/json",
                }, json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": prompt},
                    ],
                }, timeout=timeout)
                if r.status_code != 200:
                    log.warning("[LLM] openai HTTP %s", r.status_code)
                    return None
                data = r.json()
                return ((data.get("choices") or [{}])[0].get("message") or {}).get("content", "").strip()
        except Exception as e:
            log.warning("[LLM] ask failed: %s", e)
            return None

    def _parse_json(self, text: str) -> Optional[dict]:
        if not text:
            return None
        try:
            s = text.find("{")
            e = text.rfind("}")
            if s == -1 or e == -1:
                return None
            return json.loads(text[s:e+1])
        except Exception:
            return None

    def scenes(self, topic: str, duration: int = 15) -> Optional[list[dict]]:
        prompt = (
            f"Сгенерируй сценарий для TikTok-видео на тему: '{topic}'. "
            f"Длительность ~{duration} секунд. "
            f"Верни JSON: {{\"scenes\":[{{\"t\":0,\"text\":\"...\"}},{{\"t\":3,\"text\":\"...\"}},"
            f"{{\"t\":7,\"text\":\"...\"}},{{\"t\":11,\"text\":\"...\"}}]}}. "
            f"Тексты — 2–4 слова, цепляющие, на русском."
        )
        resp = self.ask(prompt)
        parsed = self._parse_json(resp or "")
        if parsed and isinstance(parsed.get("scenes"), list) and parsed["scenes"]:
            return parsed["scenes"]
        return None

    def hashtags(self, topic: str) -> Optional[list[str]]:
        prompt = (
            f"Дай 5 релевантных хэштегов для TikTok на тему '{topic}', "
            f"на русском, через пробел: #тег1 #тег2 #тег3 #тег4 #тег5"
        )
        resp = self.ask(prompt)
        if not resp:
            return None
        tags = [t for t in resp.split() if t.startswith("#")][:7]
        return tags or None
