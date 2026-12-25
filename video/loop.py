"""Make a short silent loop from saved frames. python video/loop.py FRAMES_FOLDER OUTPUT.webp"""
import sys
from pathlib import Path

from PIL import Image

START, STOP, STEP = 720, 1370, 4            # from "Three weeks earlier" to "75 of 100"
frames = [Image.open(Path(sys.argv[1]) / f"{n:05d}.jpg").convert("RGB").resize((960, 540), Image.LANCZOS) for n in range(START, STOP, STEP)]
frames[0].save(sys.argv[2], save_all=True, append_images=frames[1:], duration=[67] * (len(frames) - 1) + [1200], loop=0, quality=72, method=3)
print(f"Saved {len(frames)} frames to {sys.argv[2]}")
