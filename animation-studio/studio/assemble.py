"""장면 클립 + 음향 + 자막을 1920x1080 30fps H.264/AAC MP4로 결합한다."""
import json
import subprocess
from pathlib import Path

from . import sound, subtitles

W, H, FPS = 1920, 1080, 30


def run(cmd):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr[-2500:])
    return r


def probe(path):
    return json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", path]).stdout)


def load(work, only=None):
    cfg = json.loads((Path(work) / "project.json").read_text(encoding="utf-8"))
    scenes = [s for s in cfg["scenes"] if only is None or s["id"] in only]
    missing = set(only or []) - {s["id"] for s in scenes}
    if missing or not scenes:
        raise SystemExit(f"장면을 찾을 수 없습니다: {sorted(missing) or '전체'}")
    return cfg, scenes


def plan(cfg, scenes):
    """전환 겹침을 뺀 실제 시작 시각과 자막 이벤트를 계산한다."""
    tr, t, events, problems = cfg.get("transition", .4), 0.0, [], []
    for i, s in enumerate(scenes):
        s["start"] = t
        cues = s.get("captions")
        if cues is None:
            cues = subtitles.split(s.get("narration", ""))
        for c in cues:
            if len(c.split("\n")) > 2:
                problems.append(f"장면 {s['id']}: 세 줄 이상 자막 - {c!r}")
        # 전환 구간에는 자막을 두지 않아 앞뒤 장면 자막이 겹치지 않는다
        head = tr if i else 0
        tail = tr if i < len(scenes) - 1 else 0
        try:
            for a, b, c in subtitles.schedule(cues, t + head, s["duration"] - head - tail):
                events.append((a, b, c, s.get("caption_position", "bottom")))
        except ValueError as e:
            problems.append(f"장면 {s['id']}: {e} (권장 {subtitles.needed(cues) + head + tail:.1f}초 이상)")
        t += s["duration"] - tail
    return t, events, problems


def build(work, name, only=None):
    work = Path(work).resolve()
    cfg, scenes = load(work, only)
    total, events, problems = plan(cfg, scenes)
    out = work / "output"
    for d in ("clips", "audio", "subtitles"):
        (out / d).mkdir(parents=True, exist_ok=True)
    for s in scenes:
        clip = out / "clips" / f"scene_{s['id']}.mp4"
        if not clip.exists():
            problems.append(f"장면 {s['id']}: 클립 없음 {clip}")
        elif float(probe(clip)["format"]["duration"]) < s["duration"] - .15:
            problems.append(f"장면 {s['id']}: 클립이 목표 {s['duration']}초보다 짧음 (정지 화면으로 때우지 않습니다)")
    if problems:
        raise SystemExit("결합 중단:\n- " + "\n- ".join(problems))

    srt, ass = out / "subtitles" / f"{name}.srt", out / "subtitles" / f"{name}.ass"
    subtitles.write(events, srt, ass)
    wav = out / "audio" / f"{name}.wav"
    sound.save(wav, sound.mix(scenes, total))

    tr, cmd, graph = cfg.get("transition", .4), ["ffmpeg", "-y", "-v", "error"], []
    for i, s in enumerate(scenes):
        cmd += ["-i", out / "clips" / f"scene_{s['id']}.mp4"]
        # 비율 유지 + 단색 여백. 잘라내거나 흐린 확대본을 겹치지 않는다
        graph.append(f"[{i}:v]scale={W}:{H}:force_original_aspect_ratio=decrease:flags=lanczos,"
                     f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=0x141a3c,setsar=1,fps={FPS},format=yuv420p,"
                     f"tpad=stop_mode=clone:stop_duration=0.2,trim=duration={s['duration']},setpts=PTS-STARTPTS,settb=AVTB[v{i}]")
    last = "v0"
    for i in range(1, len(scenes)):
        graph.append(f"[{last}][v{i}]xfade=transition={scenes[i].get('transition', 'fade')}:"
                     f"duration={tr}:offset={scenes[i]['start']:.4f}[x{i}]")
        last = f"x{i}"
    # 자막 경로의 특수문자 문제를 피하려고 상대 경로로 실행한다
    graph.append(f"[{last}]ass={name}.ass[vout]")
    graph.append(f"[{len(scenes)}:a]loudnorm=I=-18:TP=-2:LRA=9,aresample=48000[aout]")
    target = out / f"{name}.mp4"
    cmd += ["-i", wav, "-filter_complex", ";".join(graph), "-map", "[vout]", "-map", "[aout]",
            "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p", "-r", FPS,
            "-c:a", "aac", "-b:a", "192k", "-t", f"{total:.4f}", "-movflags", "+faststart", target]
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, cwd=ass.parent)
    if r.returncode:
        raise RuntimeError(r.stderr[-2500:])
    return target, total
