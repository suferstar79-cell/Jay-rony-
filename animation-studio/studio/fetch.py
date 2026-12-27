"""10MB가 넘는 Drive 파일을 로컬로 내려받는다. 사용자가 승인한 파일에만 실행한다.

접근 권한은 바꾸지 않는다. 비공개 파일이면 내려받지 못하고 이유를 알린다.
"""
import subprocess
from pathlib import Path

from .ingest import sha256

URL = "https://drive.usercontent.google.com/download"


def fetch(file_id, out, size=None):
    out = Path(out)
    if out.exists():
        raise SystemExit(f"{out} 가 이미 있습니다. 덮어쓰지 않습니다.")
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_name(out.name + ".part")
    r = subprocess.run(["curl", "-sSfL", "--retry", "3", "-G", URL, "--data-urlencode", f"id={file_id}",
                        "-d", "export=download", "-d", "confirm=t", "-o", str(part)], capture_output=True, text=True)
    if r.returncode:
        part.unlink(missing_ok=True)
        raise SystemExit(f"다운로드 실패(권한 또는 네트워크): {r.stderr.strip()}")
    with part.open("rb") as f:
        head = f.read(512).lstrip().lower()
    if head.startswith((b"<!doctype html", b"<html")):
        part.unlink()
        raise SystemExit("파일 대신 로그인/안내 페이지가 왔습니다. 이 파일은 비공개라 직접 받을 수 없습니다.")
    if size and part.stat().st_size != size:
        got = part.stat().st_size
        part.unlink()
        raise SystemExit(f"크기 불일치: {got} != {size}")
    part.rename(out)
    return out.stat().st_size, sha256(out)
