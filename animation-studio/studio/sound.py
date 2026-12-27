"""배경음악과 효과음을 코드로 직접 합성한다. 외부 음원과 유료 API를 쓰지 않는다."""
import wave

import numpy as np

SR = 48000
RNG = np.random.default_rng(7)

# 분위기: (BPM, 화음 진행(MIDI), 멜로디 음계, 음색 밝기, 타악 세기)
MOODS = {
    "adventure": (116, [[60, 64, 67], [65, 69, 72], [67, 71, 74], [60, 64, 67]], [72, 74, 76, 79, 81], .6, .5),
    "mystery":   (84,  [[57, 60, 64], [53, 57, 60], [55, 59, 62], [52, 55, 59]], [69, 72, 74, 76, 79], .3, .12),
    "tension":   (104, [[50, 53, 57], [50, 54, 57], [48, 51, 55], [45, 49, 52]], [62, 65, 68, 69, 74], .35, .55),
    "power":     (132, [[57, 60, 64], [53, 57, 60], [60, 64, 67], [55, 59, 62]], [69, 72, 76, 79, 81], .8, .8),
    "festival":  (124, [[60, 64, 67], [57, 60, 64], [65, 69, 72], [67, 71, 74]], [72, 76, 79, 81, 84], .7, .6),
    "playful":   (108, [[65, 69, 72], [62, 65, 69], [67, 70, 74], [60, 64, 67]], [72, 74, 77, 79, 81], .5, .35),
    "wonder":    (88,  [[65, 69, 72], [67, 71, 74], [64, 67, 71], [57, 60, 64]], [72, 76, 79, 83, 84], .4, .15),
    "ending":    (92,  [[60, 64, 67], [55, 59, 62], [57, 60, 64], [53, 57, 60]], [72, 74, 76, 79, 84], .45, .2),
}


def _t(sec):
    return np.arange(int(sec * SR)) / SR


def _hz(m):
    return 440 * 2 ** ((m - 69) / 12)


def _band(x, lo, hi):
    f = np.fft.rfft(x)
    freq = np.fft.rfftfreq(len(x), 1 / SR)
    f *= 1 / (1 + (lo / np.maximum(freq, 1)) ** 4) / (1 + (freq / hi) ** 4)
    return np.fft.irfft(f, len(x))


def _noise(sec, lo, hi):
    x = _band(RNG.standard_normal(int(sec * SR)), lo, hi)
    return x / (np.abs(x).max() + 1e-9)


def _add(buf, x, at):
    i = int(at * SR)
    x = x[:max(0, len(buf) - i)]
    buf[i:i + len(x)] += x


def _pluck(midi, sec, bright):
    t, f = _t(sec), _hz(midi)
    x = sum(bright ** k / (k + 1) * np.sin(2 * np.pi * f * (k + 1) * t) * np.exp(-t * (3 + 2 * k)) for k in range(5))
    return x * np.minimum(1, t / .004) * np.minimum(1, (sec - t) / .05)


def _pad(midi, sec):
    t, f = _t(sec), _hz(midi)
    x = sum(np.sin(2 * np.pi * f * d * t + p) for d, p in ((1, 0), (1.004, 1), (.996, 2)))
    return x / 3 * np.minimum(1, t / .4) * np.minimum(1, (sec - t) / .4)


def music(mood, sec):
    bpm, chords, scale, bright, drum = MOODS[mood]
    rng = np.random.default_rng(sorted(MOODS).index(mood) + 11)
    beat = 60 / bpm
    buf = np.zeros(int((sec + 4 * beat) * SR))
    motif = rng.integers(0, len(scale), 8)
    rest = rng.random(8) < .25
    bar = 0
    while bar * 4 * beat < sec:
        t0, chord = bar * 4 * beat, chords[bar % 4]
        for n in chord:
            _add(buf, .10 * _pad(n, 4 * beat + .3), t0)
        for b in (0, 2):
            _add(buf, .30 * _pluck(chord[0] - 12, 2 * beat, .4), t0 + b * beat)
        for e in range(8):
            _add(buf, .10 * _pluck(chord[e % 3] + 12, beat, bright), t0 + e * beat / 2)
            if not rest[e] and bar % 4 != 3 or e in (0, 4):
                step = int(motif[e] + (bar % 2) * (e % 3)) % len(scale)
                _add(buf, .20 * _pluck(scale[step], 1.5 * beat, bright), t0 + e * beat / 2)
        for b in range(4):
            t = _t(.18)
            _add(buf, drum * .35 * np.sin(2 * np.pi * (55 * t + 6 * (1 - np.exp(-t * 30)))) * np.exp(-t * 22), t0 + b * beat)
            _add(buf, drum * .06 * _noise(.06, 5000, 14000) * np.exp(-_t(.06) * 60), t0 + (b + .5) * beat)
        bar += 1
    out = buf[:int(sec * SR)]
    return out / (np.abs(out).max() + 1e-9) * .5


def _sweep(f0, f1, sec):
    t = _t(sec)
    return np.sin(2 * np.pi * np.cumsum(f0 * (f1 / f0) ** (t / sec)) / SR)


def _swell(sec):
    return np.sin(np.pi * _t(sec) / sec) ** 2


def _scatter(sec, count, make):
    buf = np.zeros(int(sec * SR))
    for at in np.sort(RNG.uniform(0, sec * .8, max(1, int(count)))):
        _add(buf, make() * RNG.uniform(.4, 1), at)
    return buf


def _pop():
    return _sweep(300, 900, .07) * np.exp(-_t(.07) * 40)


def _step():
    return _noise(.09, 80, 900) * np.exp(-_t(.09) * 45)


# 효과음: 이름 -> (기본 길이, 합성 함수)
SFX = {
    "whoosh":  (.8, lambda s: _noise(s, 300, 3500) * _swell(s)),
    "wind":    (3., lambda s: _noise(s, 150, 900) * _swell(s) ** .5 * (.7 + .3 * np.sin(2 * np.pi * .6 * _t(s)))),
    "sparkle": (1.5, lambda s: _scatter(s, 9 * s, lambda: _pluck(RNG.choice([84, 88, 91, 96, 100]), .5, .3))),
    "pop":     (.1, lambda s: _pop()),
    "jump":    (.35, lambda s: _sweep(260, 780, s) * _swell(s)),
    "steps":   (2., lambda s: sum((np.pad(_step(), (int(i * .4 * SR), int(s * SR)))[:int(s * SR)]
                                   for i in range(max(1, int(s / .4)))), np.zeros(int(s * SR)))),
    "zap":     (.8, lambda s: _noise(s, 1200, 7000) * (RNG.random(int(s * 60) + 1)[(_t(s) * 60).astype(int)] > .45) * np.exp(-_t(s) * 2)),
    "thunder": (2., lambda s: _noise(s, 30, 220) * np.minimum(1, _t(s) / .05) * np.exp(-_t(s) * 1.8)),
    "bubble":  (2., lambda s: _scatter(s, 8 * s, lambda: _sweep(RNG.uniform(300, 500), RNG.uniform(700, 1200), .09) * _swell(.09))),
    "water":   (3., lambda s: _noise(s, 400, 2500) * _swell(s) ** .5 * (.8 + .2 * np.sin(2 * np.pi * 1.7 * _t(s)))),
    "fire":    (2., lambda s: .5 * _noise(s, 80, 600) * _swell(s) ** .5 + _scatter(s, 14 * s, lambda: _noise(.02, 1500, 8000) * np.exp(-_t(.02) * 200))),
    "engine":  (2., lambda s: np.tanh(2 * np.sin(2 * np.pi * 70 * _t(s) + .8 * np.sin(2 * np.pi * 9 * _t(s)))) * _swell(s) ** .5),
    "magic":   (1.2, lambda s: (_sweep(500, 2000, s) * .3 + _scatter(s, 12, lambda: _pluck(RNG.choice([79, 84, 88, 91]), .5, .4))) * _swell(s) ** .4),
    "ding":    (1., lambda s: _pluck(88, s, .3)),
}


def sfx(kind, sec=None):
    default, fn = SFX[kind]
    x = fn(sec or default)
    return x / (np.abs(x).max() + 1e-9)


def mix(scenes, total, music_gain=.5, sfx_gain=.35, fade=1.0):
    """scenes: start, duration, mood, sfx를 가진 사전 목록. 같은 분위기가 이어지면 음악도 이어진다."""
    buf = np.zeros(int(total * SR))
    runs = []
    for s in scenes:
        if runs and runs[-1][0] == s["mood"]:
            runs[-1][2] = s["start"] + s["duration"]
        else:
            runs.append([s["mood"], s["start"], s["start"] + s["duration"]])
    for i, (mood, a, b) in enumerate(runs):
        b = total if i == len(runs) - 1 else min(total, b + fade)
        x = music(mood, b - a)
        t = np.arange(len(x)) / SR
        out = 2.0 if i == len(runs) - 1 else fade
        _add(buf, music_gain * x * np.minimum(1, t / fade) * np.clip((b - a - t) / out, 0, 1), a)
    for s in scenes:
        for e in s.get("sfx", []):
            if e["at"] >= s["duration"]:
                raise ValueError(f"장면 {s['id']}: 효과음 {e['type']} 시각이 장면 길이를 넘습니다")
            _add(buf, sfx_gain * e.get("gain", 1) * sfx(e["type"], e.get("sec")), s["start"] + e["at"])
    return np.tanh(buf)


def save(path, x):
    pcm = (np.clip(x, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(np.repeat(pcm, 2).tobytes())
