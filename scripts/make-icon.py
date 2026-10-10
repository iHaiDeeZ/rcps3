# Builds sce_sys/icon0.png (512x512, the PS4 app icon) for rpcs3: a dark blue field with soft
# waves of light and the app's name. Drawn at 2x and scaled down for smooth edges.
# Needs Pillow (Windows python on this machine).
import math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

here = Path(__file__).resolve().parent.parent / "sce_sys"
S = 1024
icon = Image.new("RGB", (S, S))
draw = ImageDraw.Draw(icon)


def mix(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


# background: deep blue, lighter towards the middle band
for y in range(S):
    t = abs(y - S * 0.55) / (S * 0.55)
    draw.line((0, y, S, y), fill=mix((24, 46, 110), (4, 8, 26), min(1.0, t) ** 0.8))

# waves of light across the middle
waves = Image.new("L", (S, S), 0)
wd = ImageDraw.Draw(waves)
for k, (amp, phase, width, level) in enumerate([(70, 0.0, 10, 200), (55, 1.3, 6, 150), (90, 2.4, 4, 110), (40, 3.6, 3, 90)]):
    pts = [(x, S * 0.55 + amp * math.sin(x / S * 2 * math.pi * 1.2 + phase)) for x in range(-20, S + 21, 8)]
    wd.line(pts, fill=level, width=width, joint="curve")
glow = waves.filter(ImageFilter.GaussianBlur(14))
icon.paste((170, 210, 255), (0, 0), glow)
icon.paste((235, 245, 255), (0, 0), waves)

# the name
font = None
for name in ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"):
    try:
        font = ImageFont.truetype(name, 210)
        break
    except OSError:
        pass
font = font or ImageFont.load_default()
text = "rpcs3"
box = draw.textbbox((0, 0), text, font=font)
tx = (S - (box[2] - box[0])) // 2 - box[0]
ty = int(S * 0.18) - box[1]
shadow = Image.new("L", (S, S), 0)
ImageDraw.Draw(shadow).text((tx + 6, ty + 10), text, font=font, fill=180)
icon.paste((0, 0, 0), (0, 0), shadow.filter(ImageFilter.GaussianBlur(10)))
draw.text((tx, ty), text, font=font, fill=(240, 246, 255))

here.mkdir(exist_ok=True)
icon.resize((512, 512), Image.LANCZOS).save(here / "icon0.png")
print(here / "icon0.png")
