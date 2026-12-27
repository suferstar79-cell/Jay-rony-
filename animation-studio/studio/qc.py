"""결과 영상의 사양과 실제 움직임을 재고, 원본과 비교할 표를 만든다.

캐릭터 모양과 원소 기호의 정확성은 자동 판정하지 않는다. 비교표를 사람이 확인한다.
"""
import re
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image

from .assemble import FPS, H, W, load, probe


def check_spec(path, expected):
    info = probe(path)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    a = next((s for s in info["streams"] if s["codec_type"] == "audio"), {})
    checks = {
        "해상도": (v["width"], v["height"]) == (W, H),
        "30fps": v["r_frame_rate"] == f"{FPS}/1",
        "H.264": v["codec_name"] == "h264",
        "AAC": a.get("codec_name") == "aac",
        "길이": abs(float(info["format"]["duration"]) - expected) < .15,
    }
    return checks


def loudness(path):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(path), "-af", "ebur128=peak=true", "-vn", "-f", "null", "-"],
                       capture_output=True, text=True).stderr
    tail = r[r.rfind("Summary:"):]
    return float(re.search(r"I:\s+(-?[\d.]+)", tail)[1]), float(re.search(r"Peak:\s+(-?[\d.]+)", tail)[1])


def frame(path, at, w=640, h=360):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{at:.3f}", "-i", str(path), "-frames:v", "1", "-vf",
                          f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(h, w, 3)


def local_motion(clip, dur):
    """전역 이동(팬)을 뺀 뒤에도 남는 화면 변화. 0에 가까우면 정지 화면이다."""
    a, b = (frame(clip, dur * p, 320, 180).mean(2) for p in (.35, .55))
    f = np.fft.fft2(a - a.mean()) * np.conj(np.fft.fft2(b - b.mean()))
    peak = np.unravel_index(np.argmax(np.fft.ifft2(f / (np.abs(f) + 1e-9)).real), a.shape)
    return float(np.abs(a - np.roll(b, peak, (0, 1))).mean())


def sheet(work, only=None):
    """장면마다 [원본 | 첫 | 중간 | 마지막] 프레임을 한 줄로 배치한다."""
    work = Path(work)
    cfg, scenes = load(work, only)
    canvas = Image.new("RGB", (640 * 4, 360 * len(scenes)))
    motion = {}
    for row, s in enumerate(scenes):
        clip, d = work / "output" / "clips" / f"scene_{s['id']}.mp4", s["duration"]
        if s.get("image"):
            im = Image.open(work / "source" / s["image"]).convert("RGB")
            im.thumbnail((640, 360))
            canvas.paste(im, ((640 - im.width) // 2, row * 360 + (360 - im.height) // 2))
        for col, at in enumerate((0, d / 2, d - .2), 1):
            canvas.paste(Image.fromarray(frame(clip, at)), (640 * col, row * 360))
        motion[s["id"]] = local_motion(clip, d)
    path = work / "output" / "comparison.jpg"
    canvas.save(path, quality=88)
    return path, motion
