# The video

"You are not early", 51 seconds. It starts as an ad for a hot stock and turns into the reason not to buy it.
[Watch it on YouTube](https://youtu.be/NADfKf5Ycu8). Code draws every frame and makes every sound, so there is nothing to license.

The line, the counts and the share of losing runs are read from `web/demo/ratings.json`, the same numbers the page
shows. The stock DEMOA, the five trades and the people in the chat are made up. The page's screens are real
captures of the demo.

- `cues.js`: when things happen. The picture and the sound both use it.
- `film.js`: the scenes. `draw.js`: the pen, the person and other drawing helpers.
- `sound.py`: the music and effects.
- `capture.py`: retakes the page's screens after the page changes.
- `render.mjs`: saves the frames with headless Chrome. `sheet.py`: puts frames side by side to check them.
- `loop.py`: a short silent loop for a README.

You need Node 24, Chrome, FFmpeg, and Python with NumPy, SciPy and Pillow. The lettering comes from the page's
own packages, so install those first. From this folder:

```powershell
npm --prefix ../web ci
node render.mjs FRAMES --workers 8
python sound.py film.wav
ffmpeg -framerate 60 -i FRAMES/%05d.jpg -i film.wav -af "loudnorm=I=-15:TP=-1.5:LRA=14" -c:v libx264 -crf 19 -pix_fmt yuv420p -vf "scale=in_range=pc:out_range=tv:out_color_matrix=bt709" -colorspace bt709 -color_primaries bt709 -color_trc bt709 -c:a aac -b:a 192k -ar 48000 -movflags +faststart -shortest ../exports/you-are-not-early.mp4
python loop.py FRAMES ../docs/video-loop.webp
```

To check a few moments only, name them in seconds: `node render.mjs FRAMES --at 7.2,18,44`.
