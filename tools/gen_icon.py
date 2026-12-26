from PIL import Image, ImageDraw, ImageFilter
import math, os

SIZES = [16, 32, 48, 64, 128, 256]
BASE = 256
OUT = "VortexBots.ico"

def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))

def make_frame(size=BASE):
    img = Image.new("RGBA", (size, size), (6, 4, 12, 255))
    d = ImageDraw.Draw(img)
    cx = cy = size // 2
    r_max = size * 0.46
    # radial gradient glow
    for r in range(int(r_max), 0, -1):
        t = r / r_max
        c = lerp((255, 40, 190), (120, 40, 255), t)
        alpha = int(70 * (1 - t))
        d.ellipse([cx - r, cy - r, cx + r, cy + r],
                  outline=(*c, alpha), width=1)
    # spiral arms
    turns = 3.2
    steps = 720
    for arm in range(2):
        pts = []
        for i in range(steps):
            t = i / steps
            ang = t * turns * 2 * math.pi + arm * math.pi
            rad = t * r_max * 0.92
            x = cx + rad * math.cos(ang)
            y = cy + rad * math.sin(ang)
            pts.append((x, y))
        for i in range(len(pts) - 1):
            t = i / len(pts)
            c = lerp((255, 60, 200), (150, 80, 255), t)
            w = max(1, int((1 - t) * size * 0.035))
            d.line([pts[i], pts[i + 1]], fill=(*c, 255), width=w)
    # core dot
    core = size * 0.07
    d.ellipse([cx - core, cy - core, cx + core, cy + core],
              fill=(255, 220, 250, 255))
    glow = img.filter(ImageFilter.GaussianBlur(size * 0.02))
    out = Image.alpha_composite(glow, img)
    return out

def main():
    base = make_frame(BASE)
    imgs = []
    for s in SIZES:
        imgs.append(base.resize((s, s), Image.LANCZOS))
    imgs[-1].save(OUT, format="ICO",
                  sizes=[(s, s) for s in SIZES])
    print("wrote", OUT)

if __name__ == "__main__":
    main()
