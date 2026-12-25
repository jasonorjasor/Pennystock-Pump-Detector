"""Make the video's music and effects from scratch, timed to cues.js. python video/sound.py OUTPUT.wav"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, fftconvolve, lfilter, sosfilt

RATE = 48000
HERE = Path(__file__).parent
CUE = json.loads(subprocess.check_output(["node", "--input-type=module", "-e",
    f"import {{CUES}} from '{(HERE / 'cues.js').as_uri()}'; console.log(JSON.stringify(CUES))"]))
LENGTH, SIZE = CUE["length"], int(RATE * (CUE["length"] + 1))
RNG = np.random.default_rng(5)
MIX, ROOM = np.zeros((SIZE, 2)), np.zeros((SIZE, 2))
TAU = 2 * np.pi


def hz(note):
    return 440 * 2 ** ((note - 69) / 12)


def span(length):
    return np.arange(int(length * RATE)) / RATE


def band(sound, low=None, high=None):
    kind = "band" if low and high else "high" if low else "low"
    return sosfilt(butter(2, [low, high] if kind == "band" else low or high, kind, fs=RATE, output="sos"), sound)


def noise(length):
    return RNG.normal(size=int(length * RATE))


def put(sound, start, level, pan=0.0, room=0.0):
    begin = int(start * RATE)
    sound = sound[: SIZE - begin]
    pan = pan[: len(sound)] if isinstance(pan, np.ndarray) else pan
    angle = (np.asarray(pan) + 1) * np.pi / 4
    both = np.stack([sound * np.cos(angle), sound * np.sin(angle)], axis=1) * level
    MIX[begin: begin + len(sound)] += both
    ROOM[begin: begin + len(sound)] += both * room


# --- instruments ---
def kick(start, level=1.0):
    t = span(0.35)
    put(np.tanh(1.8 * np.sin(TAU * (48 * t + 3.6 * (1 - np.exp(-t * 34)))) * np.exp(-t * 10)), start, 0.5 * level)


def clap(start, level=1.0):
    t = span(0.25)
    put(band(noise(0.25), 1000, 5000) * (np.exp(-t * 30) + np.exp(-np.abs(t - 0.012) * 400)), start, 0.16 * level, room=0.3)


def hat(start, level=1.0, pan=0.3):
    t = span(0.06)
    put(band(noise(0.06), 7500) * np.exp(-t * 80), start, 0.09 * level, pan)


def bass(note, start, length, level=1.0):
    t, f = span(length), hz(note)
    tone = sum(np.sin(TAU * f * k * t) / k * (0.5 + 0.5 * np.exp(-t * 9)) ** k for k in range(1, 10))
    put(np.tanh(tone) * np.clip(t / 0.005, 0, 1) * np.clip((length - t) / 0.03, 0, 1), start, 0.24 * level)


def saws(notes, start, length, level=1.0, bright=0.75):
    """A big detuned chord, the sound of every hype video."""
    t = span(length)
    shape = np.clip(t / 0.005, 0, 1) * np.clip((length - t) / 0.04, 0, 1) * np.exp(-t * 2.5)
    for i, note in enumerate(notes):
        for cents, pan in ((-9, -0.7), (0, 0), (9, 0.7)):
            f = hz(note + cents / 100)
            tone = sum(np.sin(TAU * f * k * t + k * i) / k * bright ** k for k in range(1, 14))
            put(tone * shape, start, 0.045 * level, pan, room=0.15)


def pluck(note, start, level=1.0, pan=0.0, ring=0.992):
    t, size = span(1.2), int(RATE / hz(note))
    burst = np.zeros(len(t))
    burst[:size] = band(RNG.uniform(-1, 1, size), high=3800)
    feed = np.zeros(size + 2)
    feed[0], feed[size], feed[size + 1] = 1, -0.5 * ring, -0.5 * ring
    put(lfilter([1], feed, burst) * np.clip((1.2 - t) / 0.3, 0, 1), start, 0.5 * level, pan, room=0.3)


def mallet(note, start, level=1.0, pan=0.0):
    t, f = span(0.9), hz(note)
    put(np.sin(TAU * f * t + 0.8 * np.exp(-t * 26) * np.sin(TAU * f * 4 * t)) * np.exp(-t * 6) * np.clip(t / 0.002, 0, 1), start, 0.16 * level, pan, room=0.35)


def bell(note, start, level=1.0, pan=0.0):
    t, f = span(2.0), hz(note)
    put(sum(np.sin(TAU * f * r * t) * np.exp(-t * d) * a for r, d, a in ((1, 2.6, 1), (2, 4, .4), (3.01, 6, .2), (4.2, 11, .1))), start, 0.13 * level, pan, room=0.4)


def pad(notes, start, length, level=1.0):
    t = span(length + 0.6)
    shape = np.clip(t / 0.25, 0, 1) * np.clip((length + 0.6 - t) / 0.6, 0, 1)
    for i, note in enumerate(notes):
        for cents, pan in ((-6, -0.8), (6, 0.8)):
            f = hz(note + cents / 100)
            put(sum(np.sin(TAU * f * k * t + i) / k * 0.45 ** k for k in range(1, 7)) * shape, start, 0.05 * level, pan, room=0.4)


# --- effects ---
def boom(start, level=1.0):
    t = span(2.2)
    put(np.tanh(1.6 * np.sin(TAU * (33 * t + 8 * (1 - np.exp(-t * 8)))) * np.exp(-t * 2.4)), start, 0.55 * level)
    put(band(noise(2.2), 80, 1400) * np.exp(-t * 9), start, 0.35 * level, room=0.5)


def swish(start, length=0.45, level=1.0, left=-0.7, right=0.7):
    t = span(length) / length
    put(band(noise(length), 400, 4500) * np.sin(np.pi * t ** 0.8) ** 2, start, 0.2 * level, left + (right - left) * t, room=0.1)


def chirp(start, low, high, length, level=1.0, pan=0.0):
    t = span(length)
    f = low * (high / low) ** (t / length)
    put(np.sin(TAU * np.cumsum(f) / RATE) * np.clip(t / 0.004, 0, 1) * np.clip((length - t) / (length * 0.6), 0, 1), start, 0.22 * level, pan, room=0.12)


def message(start, level=1.0, pan=0.0):
    chirp(start, 620, 1250, 0.09, level, pan)
    chirp(start + 0.07, 930, 1870, 0.1, level * 0.8, pan)


def buzz(start, length=0.4, level=1.0):
    """A phone vibrating on something hard."""
    t = span(length)
    tone = np.sign(np.sin(TAU * 156 * t)) * (0.7 + 0.3 * np.sin(TAU * 27 * t))
    put(band(tone, 110, 1300) * np.clip(t / 0.01, 0, 1) * np.clip((length - t) / 0.03, 0, 1), start, 0.17 * level, 0.1, room=0.1)


def click(start, level=1.0):
    for wait, a in ((0, 1), (0.08, 0.6)):
        t = span(0.03)
        put(band(noise(0.03), 2000, 7500) * np.exp(-t * 240), start + wait, 0.5 * a * level, room=0.1)


def key(start, level=1.0):
    t, p = span(0.07), RNG.uniform(0.85, 1.15)
    put(band(noise(0.07), 1500 * p, 6000 * p) * np.exp(-t * 130) + 0.7 * np.sin(TAU * 185 * p * t) * np.exp(-t * 75), start, 0.2 * level, RNG.uniform(-0.2, 0.2), room=0.15)


def scribble(start, length=0.35, level=1.0):
    """A felt pen: noise that gets louder each time the hand speeds up."""
    t = span(length)
    hand = 0.25 + np.abs(np.sin(TAU * 7.5 * t + RNG.uniform(0, 3))) ** 1.5
    put(band(noise(length), 1800, 6500) * hand * np.clip(t / 0.01, 0, 1) * np.clip((length - t) / 0.03, 0, 1), start, 0.13 * level, 0.15, room=0.08)


def step(start, level=1.0):
    t = span(0.08)
    put(band(noise(0.08), 200, 1500) * np.exp(-t * 80), start, 0.3 * level, RNG.uniform(-0.15, 0.15), room=0.15)


beats = lambda a, b, by=0.5: np.arange(a, b - 1e-6, by)
H, S, Y, T, C, R, E = (CUE[name] for name in ("hype", "sign", "you", "trap", "check", "reply", "end"))

# 1. The tip: everything at once.
CHORDS = [(33, [57, 60, 64, 69]), (29, [57, 60, 65, 69]), (36, [60, 64, 67, 72]), (31, [59, 62, 67, 71])]
for n, start in enumerate(beats(0, H["freeze"])):
    root, chord = CHORDS[int(start // 2) % 4]
    kick(start)
    if n % 2:
        clap(start)
    for off in (0, 0.125, 0.25, 0.375):
        hat(start + off, 1 if off == 0.25 else 0.5)
    bass(root, start + 0.25, 0.22)
    saws(chord, start + (0 if n % 4 != 3 else 0.25), 0.3, 1 + start * 0.05)
for i, start in enumerate(H["says"]):
    message(start, 1, (-0.4, 0.4)[i % 2])
swish(H["button"] - 0.05, 0.35)
boom(H["button"] + 0.1, 0.5)
t = span(1.5) / 1.5
put(band(noise(1.5), 900, 9000) * t ** 2.2, H["freeze"] - 1.5, 0.22, np.sin(t * 9) * 0.4)
chirp(H["freeze"] - 1.5, 220, 880, 1.5, 0.5)

# The record is stopped by hand: the last moment again, slower and slower.
stop, cut = 0.42, int(H["freeze"] * RATE)
MIX[cut:] = 0
ROOM[cut:] = 0
t = span(stop) / stop
back = cut - int(0.3 * RATE) + (np.cumsum(1 - t)).astype(int)
MIX[cut: cut + len(t)] += MIX[np.minimum(back, cut - 1)] * ((1 - t) ** 0.7)[:, None]

# 2. The sign: sheet metal on a post.
boom(S["land"], 1.15)
t = span(1.6)
for f, d, a in ((211, 3, 1), (347, 4, .8), (563, 5, .7), (918, 7, .5), (1493, 10, .4), (2417, 15, .3)):
    put(np.sin(TAU * f * t * (1 + 0.004 * np.sin(TAU * 5 * t))) * np.exp(-t * d), S["land"], 0.12 * a, room=0.4)
swish(S["zoom"], 0.8, 0.8)
swish(S["leave"], 0.7, 1, 0.8, -0.8)

# 3. Where you were standing.
buzz(S["leave"] + 0.45)
scribble(Y["note"], 0.55)
t = span(1.0)
warble = 900 + 500 * np.sin(TAU * 11 * t) + 900 * t
put(np.sin(TAU * np.cumsum(warble) / RATE) * np.clip(t / 0.05, 0, 1) * np.clip((1 - t) / 0.05, 0, 1), Y["rewind"], 0.07, np.sin(t * 20) * 0.6)
put(band(noise(1.0), 1500, 7000) * (0.5 + 0.5 * np.sin(TAU * 22 * t)) * np.clip((1 - t) / 0.05, 0, 1), Y["rewind"], 0.1)
click(Y["back"])
for n, start in enumerate(beats(Y["back"] + 0.25, Y["climb"], 0.25)):
    step(start, 0.8)
    if n % 2:
        pluck((45, 52, 48, 52, 45, 50)[n // 2 % 6], start, 0.75)
scribble(Y["quiet"], 0.8)
for n, start in enumerate(beats(Y["climb"], Y["top"], 0.125)):
    pluck((57, 59, 60, 62, 64, 65, 67, 69, 71, 72, 74, 76)[n], start, 0.45 + n * 0.03, n / 12 - 0.4)
    if n % 2 == 0:
        step(start, 0.8)
scribble(Y["orHere"], 0.35)
for wait in (0, 0.5, 1.0):
    buzz(Y["top"] + wait, 0.38, 1.1)
for n in range(3):
    message(Y["top"] + n * 0.25, 1, 0.5)
scribble(Y["ring"], 0.8, 1.2)
for wait, note in ((0, 88), (0.09, 93), (0.09, 96)):         # the till
    bell(note, Y["buy"] + wait, 0.9, 0.2)
click(Y["buy"], 0.8)
fall = Y["bottom"] - Y["slide"]
t = span(fall)
f = 1150 * (190 / 1150) ** (t / fall) * (1 + 0.012 * np.sin(TAU * 6.5 * t))   # a slide whistle
put(np.sin(TAU * np.cumsum(f) / RATE) * np.clip(t / 0.05, 0, 1) * np.clip((fall - t) / 0.08, 0, 1), Y["slide"], 0.15, t / fall * 0.8 - 0.4, room=0.25)
put(band(noise(fall), 250, 1100) * (0.4 + 0.3 * np.sin(TAU * 9 * t)) * np.clip(t / 0.3, 0, 1), Y["slide"], 0.12)
boom(Y["bottom"], 0.6)
scribble(Y["bottom"] + 0.1, 0.7)
for n, note in enumerate((53, 52, 51)):
    pluck(note, Y["bottom"] + 0.25 + n * 0.25, 0.8)
swish(Y["lower"] - 0.05, 0.3)
boom(Y["lower"] + 0.05, 0.5)

# 4. Win it back: the first music returns, thinner and faster.
chirp(T["button"], 400, 900, 0.14)
click(T["press"])
swish(T["press"], 0.4, 1.1)
for n, start in enumerate(beats(T["press"] + 0.25, T["odds"], 0.125)):
    mallet((69, 72, 76, 81, 76, 72)[n % 6] + (0 if start < T["buys"][2] else 1 if start < T["buys"][4] else 2), start, 0.7, 0.5 * (-1) ** n)
    if n % 4 == 0:
        kick(start, 0.8)
        bass(33, start + 0.25, 0.2, 0.8)
    if n % 4 == 2:
        hat(start)
for start, wins in zip(T["buys"], (0, 1, 0, 0, 0)):
    click(start, 0.9)
    for n, note in enumerate((76, 81, 85, 88) if wins else (64, 60, 57)):
        saws([note], start + 0.14 + n * 0.08, 0.16, 2.2, 0.6)
boom(T["odds"], 1.0)
pad([33, 45, 52], T["odds"], 2.0, 1.2)
chirp(T["odds"] + 0.6, 400, 900, 0.14, 0.6)
click(T["walk"])
swish(T["walk"], 0.5, 1.1)

# 5. The page: warm and steady. C, G, A minor, F.
WARM = [(36, [60, 64, 67, 71]), (31, [59, 62, 67, 71]), (33, [60, 64, 69, 71]), (29, [57, 60, 65, 69])]


def groove(start, stop, level=1.0):
    for n, now in enumerate(beats(start, stop)):
        root, chord = WARM[int((now - start) // 2) % 4]
        if n % 4 == 0:
            pad(chord, now, min(2.0, stop - now), 0.9 * level)
        kick(now, 0.55 * level)
        if n % 2:
            clap(now, 0.4 * level)
        hat(now + 0.25, 0.8 * level)
        bass(root, now, 0.2, 0.7 * level)
        bass(root + (7 if n % 4 == 3 else 0), now + 0.375, 0.1, 0.5 * level)
        for i, off in enumerate((0, 0.25)):
            mallet(chord[(n * 2 + i * 3) % 4] + 12, now + off, 0.55 * level, 0.4 * (-1) ** i)


groove(C["title"], R["start"])
swish(C["page"] - 0.3, 0.5)
for start in C["keys"]:
    key(start, 1.3)
click(C["press"], 1.2)
swish(C["result"], 0.45, 0.9)
for n, note in enumerate((72, 79, 84)):
    bell(note, C["result"] + n * 0.08, 0.8)
scribble(C["under"], 0.32, 1.4)
swish(C["scroll"] + 0.15, 0.5, 0.7)
scribble(C["ring"], 0.38, 1.4)
swish(C["proof"], 0.45)
for n in range(16):
    chirp(C["proof"] + 0.2 + 0.8 * (n / 16) ** 1.6, 1300 + n * 40, 1400 + n * 40, 0.03, 0.35)
bell(84, C["proof"] + 1.0, 0.9)
bell(79, C["proof"] + 1.25, 0.7)

# 6. The reply: almost nothing, so the joke has room.
swish(R["start"] - 0.25, 0.45, 0.8)
message(R["start"], 0.8, -0.4)
for n in range(30):
    if n not in (3, 7, 15, 21, 23, 25):
        key(R["keys"] + n * 1.1 / 34, 0.9)
swish(R["send"], 0.3, 1, -0.2, 0.8)
chirp(R["send"], 500, 1500, 0.12, 0.8, 0.4)
chirp(R["seen"], 1500, 1500, 0.04, 0.5, 0.5)
for n in range(5):
    chirp(R["dots"] + n * 0.2, 340 + 60 * (n % 3), 420 + 60 * (n % 3), 0.07, 0.5, -0.5)
chirp(R["left"], 660, 640, 0.13, 0.7)
chirp(R["left"] + 0.15, 440, 420, 0.22, 0.7)

# 7. The end.
swish(E["start"] - 0.2, 0.45)
groove(E["start"], E["start"] + 3.0, 1.1)
boom(E["start"], 0.5)
for n, note in enumerate((72, 76, 79, 84)):
    bell(note, E["name"] + n * 0.06, 0.7, n * 0.3 - 0.45)
buzz(E["link"] + 0.28, 0.3)
buzz(E["link"] + 0.66, 0.3)
swish(E["link"] + 1.05, 0.4, 1, 0, 0.9)
chirp(E["link"] + 1.1, 500, 1100, 0.3, 0.5, 0.5)
last = E["start"] + 3.0
pad([48, 60, 64, 67, 71], last, 0.8, 1.3)
bass(36, last, 0.9, 0.9)
kick(last, 0.7)
for n, note in enumerate((72, 79, 84, 88)):
    mallet(note, last + n * 0.06, 0.9, n * 0.3 - 0.45)

# --- mix ---
t = span(1.1)
echo = [band(noise(1.1), 250, 7000) * np.exp(-t * 5.5) for _ in range(2)]
ROOM = np.stack([fftconvolve(ROOM[:, i], tail / np.sqrt((tail ** 2).sum()))[:SIZE] for i, tail in enumerate(echo)], axis=1)
mix = sosfilt(butter(2, 30, "high", fs=RATE, output="sos"), MIX + ROOM * 0.9, axis=0)[: LENGTH * RATE]
mix *= np.clip((LENGTH - np.arange(len(mix)) / RATE) / 0.6, 0, 1)[:, None]
mix = np.tanh(mix / np.percentile(np.abs(mix), 99.7) * 0.85)
wavfile.write(sys.argv[1], RATE, (mix * 0.9).astype(np.float32))
loud = [20 * np.log10(np.sqrt((mix[i * RATE: (i + 1) * RATE] ** 2).mean()) + 1e-6) for i in range(LENGTH)]
print("Loudness each second, in dB:", " ".join(f"{i}:{value:.0f}" for i, value in enumerate(loud)))
