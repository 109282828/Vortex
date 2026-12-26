from __future__ import annotations
import json, shutil, subprocess, time, requests
from typing import Optional
from core.logger import get_logger

log = get_logger("vortex.llm")

SYSTEM_PROMPT = (
    "Ты — генератор коротких сценариев для TikTok-видео на русском. "
    "Отвечай строго JSON без пояснений."
)

OLLAMA_URL = "http://localhost:11434"


class LLM:
    def __init__(self, cfg: Optional[dict] = None):
        cfg = cfg or {}
        self.ollama_url = (cfg.get("ollama_url")
                           or OLLAMA_URL).rstrip("/")
        self.model = cfg.get("model") or ""
        self.provider = None
        self._last_check = 0
        self._detect()

    def _detect(self, force: bool = False) -> bool:
        now = time.time()
        if not force and self.provider and now - self._last_check < 30:
            return True
        self._last_check = now
        try:
            r = requests.get(self.ollama_url + "/api/tags", timeout=2)
            if r.status_code == 200:
                models = [m.get("name")
                          for m in (r.json().get("models") or [])
                          if m.get("name")]
                if models:
                    if self.model and self.model in models:
                        self.provider = ("ollama", self.ollama_url,
                                         self.model)
                        log.info("[LLM] provider: ollama · %s",
                                 self.model)
                        return True
                    for want in ("llama3.1", "llama3", "mistral",
                                 "qwen2.5", "phi3"):
                        for m in models:
                            if m.startswith(want):
                                self.provider = ("ollama",
                                                 self.ollama_url, m)
                                log.info("[LLM] provider: ollama · %s", m)
                                return True
                    self.provider = ("ollama", self.ollama_url,
                                     models[0])
                    log.info("[LLM] provider: ollama · %s", models[0])
                    return True
        except Exception:
            pass
        self.provider = None
        return False

    def available(self) -> bool:
        if self.provider is None:
            self._detect()
        return self.provider is not None

    def ensure_installed(self) -> bool:
        if self._detect(force=True):
            return True
        if self._detect(force=True):
            return True
        if shutil.which("winget"):
            log.info("[LLM] Ollama не найдена — ставлю через winget…")
            try:
                subprocess.run(
                    ["winget", "install", "-e", "--id",
                     "Ollama.Ollama",
                     "--accept-package-agreements",
                     "--accept-source-agreements"],
                    capture_output=True, text=True, timeout=600)
            except Exception as e:
                log.warning("[LLM] winget install failed: %s", e)
        else:
            log.warning("[LLM] winget not in PATH — установи Ollama "
                        "вручную с ollama.com")
            return False
        for _ in range(30):
            try:
                r = requests.get(self.ollama_url + "/api/tags",
                                 timeout=2)
                if r.status_code == 200:
                    return self._detect(force=True)
            except Exception:
                pass
            time.sleep(2)
        return False

    def ensure_model(self) -> bool:
        if not self.available():
            return False
        models = []
        try:
            r = requests.get(self.ollama_url + "/api/tags", timeout=2)
            if r.status_code == 200:
                models = [m.get("name")
                          for m in (r.json().get("models") or [])
                          if m.get("name")]
        except Exception:
            pass
        if self.provider and self.provider[2] in models:
            return True
        target = "llama3.1"
        if not shutil.which("ollama"):
            log.warning("[LLM] ollama not in PATH — не могу скачать %s",
                        target)
            return False
        log.info("[LLM] скачиваю модель %s через ollama…", target)
        try:
            subprocess.Popen(
                ["ollama", "run", target],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess,
                                      "CREATE_NO_WINDOW", 0))
        except Exception as e:
            log.warning("[LLM] ollama run failed: %s", e)
            return False
        for _ in range(60):
            time.sleep(5)
            try:
                r = requests.get(self.ollama_url + "/api/tags",
                                 timeout=2)
                if r.status_code == 200:
                    models = [m.get("name")
                              for m in (r.json().get("models") or [])
                              if m.get("name")]
                    if any(m.startswith(target) for m in models):
                        return self._detect(force=True)
            except Exception:
                pass
        return False

    def ask(self, prompt: str, timeout: int = 60) -> Optional[str]:
        if not self.available():
            return None
        try:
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
            return (data.get("message") or {}).get(
                "content", "").strip()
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
            return json.loads(text[s:e + 1])
        except Exception:
            return None

    def scenes(self, topic: str,
               duration: int = 15) -> Optional[list[dict]]:
        prompt = (
            f"Сгенерируй сценарий для TikTok-видео на тему: "
            f"'{topic}'. Длительность ~{duration} секунд. "
            f"Верни JSON: {{\"scenes\":[{{\"t\":0,"
            f"\"text\":\"...\"}},{{\"t\":3,\"text\":\"...\"}},"
            f"{{\"t\":7,\"text\":\"...\"}},{{\"t\":11,"
            f"\"text\":\"...\"}}]}}. "
            f"Тексты — 2–4 слова, цепляющие, на русском."
        )
        resp = self.ask(prompt)
        parsed = self._parse_json(resp or "")
        if parsed and isinstance(parsed.get("scenes"), list) \
                and parsed["scenes"]:
            return parsed["scenes"]
        return None

    def hashtags(self, topic: str) -> Optional[list[str]]:
        prompt = (
            f"Дай 5 релевантных хэштегов для TikTok на тему "
            f"'{topic}', на русском, через пробел: "
            f"#тег1 #тег2 #тег3 #тег4 #тег5"
        )
        resp = self.ask(prompt)
        if not resp:
            return None
        tags = [t for t in resp.split() if t.startswith("#")][:7]
        return tags or None
