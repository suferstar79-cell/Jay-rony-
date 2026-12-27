"""한글 지문을 최대 2줄 자막으로 나누고, 읽기 속도에 맞춰 SRT/ASS를 만든다."""
import re

MAX_LINE = 20          # 한 줄 글자 수(공백 포함)
CHARS_PER_SEC = 5.0    # 7세 읽기 속도 가정(공백 제외)
MIN_SEC = 1.8
GAP = 0.1
LEAD = 0.4             # 장면 시작 후 첫 자막까지
TAIL = 0.4

ASS_HEAD = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Story,NanumSquareRound,78,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,8,2,2,120,120,44,1
Style: StoryTop,NanumSquareRound,78,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,8,2,8,120,120,44,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def _wrap(words):
    """단어를 한 줄 MAX_LINE 이하로 묶는다."""
    lines, cur = [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > MAX_LINE:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    return lines + ([cur] if cur else [])


def _balance(text):
    """두 줄이 필요하면 길이가 가장 비슷해지는 곳에서 나눈다."""
    if len(text) <= MAX_LINE:
        return text
    words = text.split()
    options = [(" ".join(words[:i]), " ".join(words[i:])) for i in range(1, len(words))]
    options = [o for o in options if max(map(len, o)) <= MAX_LINE]
    return "\n".join(min(options, key=lambda o: abs(len(o[0]) - len(o[1])))) if options else "\n".join(_wrap(words))


def split(text):
    cues = []
    for sentence in re.findall(r"[^.!?…]+[.!?…]*[\"'”’)]*", " ".join(text.split())):
        lines = _wrap(sentence.split())
        for i in range(0, len(lines), 2):
            cues.append(_balance(" ".join(lines[i:i + 2])))
    return [c for c in cues if c.strip()]


def read_time(cue):
    return max(MIN_SEC, len(re.sub(r"\s", "", cue)) / CHARS_PER_SEC)


def needed(cues):
    return LEAD + sum(map(read_time, cues)) + GAP * max(0, len(cues) - 1) + TAIL if cues else 0.0


def schedule(cues, start, duration):
    """장면 안에 자막 배치. 여유 시간은 읽기 시간에 비례해 나눈다."""
    if not cues:
        return []
    if needed(cues) > duration + 1e-6:
        raise ValueError(f"자막에 {needed(cues):.1f}초가 필요하지만 장면은 {duration:.1f}초입니다")
    times = [read_time(c) for c in cues]
    scale = (duration - LEAD - TAIL - GAP * (len(cues) - 1)) / sum(times)
    out, t = [], start + LEAD
    for cue, sec in zip(cues, times):
        out.append((t, t + sec * scale, cue))
        t += sec * scale + GAP
    return out


def _stamp(t, sep, digits):
    unit = 10 ** digits
    n = round(t * unit)
    s, frac = divmod(n, unit)
    hours = f"{s // 3600:02d}" if digits == 3 else str(s // 3600)
    return f"{hours}:{s // 60 % 60:02d}:{s % 60:02d}{sep}{frac:0{digits}d}"


def write(events, srt_path, ass_path):
    """events: (시작, 끝, 글, 위치) 목록. 위치는 bottom 또는 top."""
    srt = [f"{i}\n{_stamp(a, ',', 3)} --> {_stamp(b, ',', 3)}\n{text}\n"
           for i, (a, b, text, _) in enumerate(events, 1)]
    srt_path.write_text("\n".join(srt), encoding="utf-8")
    rows = []
    for a, b, text, pos in events:
        safe = text.replace("{", "(").replace("}", ")").replace("\n", r"\N")
        style = "StoryTop" if pos == "top" else "Story"
        rows.append(f"Dialogue: 0,{_stamp(a, '.', 2)},{_stamp(b, '.', 2)},{style},,0,0,0,,{{\\fad(120,120)}}{safe}")
    ass_path.write_text(ASS_HEAD + "\n".join(rows) + "\n", encoding="utf-8")
