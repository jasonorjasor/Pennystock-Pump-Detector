"""Put saved frames side by side to look them over. python video/sheet.py FRAMES_FOLDER OUTPUT.jpg [columns]"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw

files, columns = sorted(Path(sys.argv[1]).glob("*.jpg")), int(sys.argv[3]) if len(sys.argv) > 3 else 4
w, h = 1920 // columns, 1080 // columns
sheet = Image.new("RGB", (w * columns, h * -(-len(files) // columns)))
for n, file in enumerate(files):
    small = Image.open(file).resize((w, h), Image.LANCZOS)
    ImageDraw.Draw(small).text((6, h - 14), f"{int(file.stem) / 60:.2f}s", fill="magenta")
    sheet.paste(small, (n % columns * w, n // columns * h))
sheet.save(sys.argv[2], quality=88)
