from __future__ import annotations
import asyncio, math, random, hashlib, json
from dataclasses import dataclass, field

@dataclass
class Profile:
    seed: str
    user_agent: str = ""
    viewport: dict = field(default_factory=dict)
    screen: dict = field(default_factory=dict)
    locale: str = "ru-RU"
    timezone: str = "Europe/Moscow"
    webgl_vendor: str = "Google Inc. (Intel)"
    webgl_renderer: str = \
        "ANGLE (Intel, Intel(R) UHD Graphics 620)"
    hardware_concurrency: int = 8
    device_memory: int = 8
    platform: str = "Win32"

_UAS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/127.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
]
_VIEWPORTS = [(1366, 768), (1440, 900), (1536, 864),
              (1600, 900), (1920, 1080)]
_VENDORS = [
    ("Google Inc. (Intel)",
     "ANGLE (Intel, Intel(R) UHD Graphics 620)"),
    ("Google Inc. (NVIDIA)",
     "ANGLE (NVIDIA, NVIDIA GeForce GTX 1660 "
     "Direct3D11 vs_5_0 ps_5_0)"),
    ("Google Inc. (AMD)",
     "ANGLE (AMD, AMD Radeon RX 580 "
     "Direct3D11 vs_5_0 ps_5_0)"),
]


def _rng(seed: str) -> random.Random:
    return random.Random(hashlib.sha256(seed.encode()).digest())


def make_profile(seed: str) -> Profile:
    r = _rng(seed)
    vw, vh = r.choice(_VIEWPORTS)
    vendor, renderer = r.choice(_VENDORS)
    return Profile(
        seed=seed,
        user_agent=r.choice(_UAS),
        viewport={"width": vw, "height": vh},
        screen={"width": vw + r.randint(0, 40),
                "height": vh + r.randint(0, 40)},
        locale=r.choice(["ru-RU", "en-US", "en-GB"]),
        timezone=r.choice(["Europe/Moscow", "Europe/Kyiv",
                           "Europe/Berlin", "Asia/Almaty"]),
        webgl_vendor=vendor,
        webgl_renderer=renderer,
        hardware_concurrency=r.choice([4, 8, 12, 16]),
        device_memory=r.choice([4, 8, 16]),
        platform="Win32",
    )


def gauss_pause(lo_ms: int = 2000, hi_ms: int = 45000,
                mean_ratio: float = 0.35) -> float:
    lo, hi = lo_ms / 1000.0, hi_ms / 1000.0
    mu = lo + (hi - lo) * mean_ratio
    sigma = (hi - lo) * 0.18
    v = random.gauss(mu, sigma)
    return max(lo, min(hi, v))


def human_delay(base: float = 0.12,
                jitter: float = 0.08) -> float:
    return max(0.02, random.gauss(base, jitter))


def bezier_points(p0, p1, p2, p3, steps: int):
    pts = []
    for i in range(steps + 1):
        t = i / steps
        mt = 1 - t
        x = ((mt**3)*p0[0] + 3*(mt**2)*t*p1[0] +
             3*mt*(t**2)*p2[0] + (t**3)*p3[0])
        y = ((mt**3)*p0[1] + 3*(mt**2)*t*p1[1] +
             3*mt*(t**2)*p2[1] + (t**3)*p3[1])
        pts.append((x, y))
    return pts


def human_move_path(start, end, steps_range=(18, 42)):
    steps = random.randint(*steps_range)
    dx, dy = end[0] - start[0], end[1] - start[1]
    perp = (-dy, dx)
    n = math.hypot(*perp) or 1.0
    perp = (perp[0] / n, perp[1] / n)
    bias1 = random.uniform(0.15, 0.45) * random.choice([-1, 1])
    bias2 = random.uniform(0.15, 0.45) * random.choice([-1, 1])
    span = math.hypot(dx, dy)
    c1 = (start[0] + dx * 0.33 + perp[0] * span * bias1,
          start[1] + dy * 0.33 + perp[1] * span * bias1)
    c2 = (start[0] + dx * 0.66 + perp[0] * span * bias2,
          start[1] + dy * 0.66 + perp[1] * span * bias2)
    return bezier_points(start, c1, c2, end, steps)


async def human_move(page, x: int, y: int, start=None):
    if start is None:
        start = (random.randint(50, 200),
                 random.randint(50, 200))
    path = human_move_path(start, (x, y))
    for px, py in path:
        await page.mouse.move(px, py)
        await asyncio.sleep(random.uniform(0.004, 0.018))


async def human_click(page, x: int, y: int,
                      miss_prob: float = 0.03):
    if random.random() < miss_prob:
        off_x = x + random.randint(18, 45) * \
            random.choice([-1, 1])
        off_y = y + random.randint(12, 38) * \
            random.choice([-1, 1])
        await human_move(page, off_x, off_y)
        await asyncio.sleep(gauss_pause(300, 1500, 0.5))
    await human_move(page, x, y)
    await asyncio.sleep(human_delay(0.06, 0.04))
    await page.mouse.down()
    await asyncio.sleep(random.uniform(0.04, 0.12))
    await page.mouse.up()
    await asyncio.sleep(human_delay(0.09, 0.05))


async def human_scroll(page, amount: int = None,
                       prob: float = 0.18):
    if random.random() > prob:
        return
    delta = amount or random.randint(120, 640) * \
        random.choice([1, 1, -1])
    chunks = max(2, abs(delta) //
                 random.randint(40, 90))
    for _ in range(chunks):
        await page.mouse.wheel(
            0, delta // chunks + random.randint(-8, 8))
        await asyncio.sleep(random.uniform(0.03, 0.09))


async def human_type(page, text: str,
                     lo: float = 0.04,
                     hi: float = 0.14):
    for ch in text:
        await page.keyboard.type(ch)
        await asyncio.sleep(random.uniform(lo, hi))
        if random.random() < 0.04:
            await asyncio.sleep(random.uniform(0.25, 0.9))


STEALTH_JS = r"""
(() => {
  const P = %PROFILE%;
  const noise = (seed) => {
    let s = 0;
    for (const c of seed) s = (s * 31 + c.charCodeAt(0)) >>> 0;
    return () => {
      s = (s * 1664525 + 1013904223) >>> 0;
      return s / 4294967296;
    };
  };
  const rnd = noise(P.seed);

  Object.defineProperty(Navigator.prototype, 'webdriver',
    { get: () => undefined, configurable: true });
  Object.defineProperty(Navigator.prototype, 'platform',
    { get: () => P.platform, configurable: true });
  Object.defineProperty(Navigator.prototype,
    'hardwareConcurrency',
    { get: () => P.hardware_concurrency,
      configurable: true });
  Object.defineProperty(Navigator.prototype, 'deviceMemory',
    { get: () => P.device_memory, configurable: true });
  Object.defineProperty(Navigator.prototype, 'languages',
    { get: () => [P.locale, P.locale.split('-')[0]],
      configurable: true });

  const plugins = [
    {name: 'PDF Viewer', filename: 'internal-pdf-viewer'},
    {name: 'Chrome PDF Viewer',
     filename: 'internal-pdf-viewer'},
    {name: 'Chromium PDF Viewer',
     filename: 'internal-pdf-viewer'},
  ];
  Object.defineProperty(Navigator.prototype, 'plugins',
    { get: () => plugins, configurable: true });

  const origToData = HTMLCanvasElement.prototype.toDataURL;
  HTMLCanvasElement.prototype.toDataURL = function(...a) {
    const ctx = this.getContext('2d');
    if (ctx) {
      try {
        const img = ctx.getImageData(0, 0,
                                     this.width, this.height);
        for (let i = 0; i < img.data.length; i += 4) {
          if (rnd() < 0.02) {
            img.data[i] = Math.min(255, img.data[i] + 1);
          }
        }
        ctx.putImageData(img, 0, 0);
      } catch (e) {}
    }
    return origToData.apply(this, a);
  };

  const origGetParam =
    WebGLRenderingContext.prototype.getParameter;
  WebGLRenderingContext.prototype.getParameter =
    function(p) {
      if (p === 37445) return P.webgl_vendor;
      if (p === 37446) return P.webgl_renderer;
      return origGetParam.apply(this, [p]);
    };
  const origGetParam2 =
    WebGL2RenderingContext.prototype.getParameter;
  WebGL2RenderingContext.prototype.getParameter =
    function(p) {
      if (p === 37445) return P.webgl_vendor;
      if (p === 37446) return P.webgl_renderer;
      return origGetParam2.apply(this, [p]);
    };

  const OrigAC = window.AudioContext ||
                 window.webkitAudioContext;
  if (OrigAC) {
    const origComp =
      OrigAC.prototype.createDynamicsCompressor;
    OrigAC.prototype.createDynamicsCompressor =
      function() {
        const c = origComp.call(this);
        const origVal = Object.getOwnPropertyDescriptor(
          AudioParam.prototype, 'value').get;
        Object.defineProperty(c, 'threshold',
          { get: () => ({
              value: origVal.call(c) +
                     (rnd() - 0.5) * 1e-4 }) });
        return c;
      };
  }
})();
"""


def stealth_script(profile: Profile) -> str:
    js_profile = json.dumps({
        "seed": profile.seed,
        "platform": profile.platform,
        "hardware_concurrency":
            profile.hardware_concurrency,
        "device_memory": profile.device_memory,
        "locale": profile.locale,
        "webgl_vendor": profile.webgl_vendor,
        "webgl_renderer": profile.webgl_renderer,
    })
    return STEALTH_JS.replace("%PROFILE%", js_profile)
