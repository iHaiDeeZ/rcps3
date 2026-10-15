import cairosvg, io
from PIL import Image, ImageDraw
import sys; D = sys.argv[1] if len(sys.argv) > 1 else 'build/logo/'  # folder with rpcs3.svg (from the RPCS3 tree: rpcs3/rpcs3.svg); icon0.png is written there
png = cairosvg.svg2png(url=D + 'rpcs3.svg', output_width=400, output_height=400)
logo = Image.open(io.BytesIO(png)).convert('RGBA')
# PS4 icon: 512x512 opaque; the logo centred on a dark field (RPCS3's own colours stay as they are)
icon = Image.new('RGBA', (512, 512), (18, 20, 28, 255))
bb = logo.getbbox()
logo = logo.crop(bb)
scale = 400 / max(logo.size)
logo = logo.resize((round(logo.width * scale), round(logo.height * scale)), Image.LANCZOS)
icon.alpha_composite(logo, ((512 - logo.width) // 2, (512 - logo.height) // 2))
icon.convert('RGB').save(D + 'icon0.png')
print('icon', logo.size)
