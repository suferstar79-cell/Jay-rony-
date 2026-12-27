"""제작 ZIP을 안전하게 풀고, 원본을 읽기 전용으로 잠근 뒤 목록과 해시를 남긴다."""
import hashlib
import json
import zipfile
from pathlib import Path


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def ingest(zip_path, work):
    source = Path(work) / "source"
    if source.exists():
        raise SystemExit(f"{source} 가 이미 있습니다. 원본을 덮어쓰지 않습니다.")
    root = source.resolve()
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            if not (root / info.filename).resolve().is_relative_to(root):
                raise SystemExit(f"ZIP 경로가 안전하지 않습니다: {info.filename}")
        source.mkdir(parents=True)
        z.extractall(source)
    hashes = {}
    for p in sorted(source.rglob("*")):
        if p.is_file():
            hashes[str(p.relative_to(source))] = sha256(p)
            p.chmod(0o444)
    out = Path(work) / "source_hashes.json"
    out.write_text(json.dumps(hashes, ensure_ascii=False, indent=2), encoding="utf-8")
    return hashes


def verify(work):
    """인수 이후 바뀌거나 사라진 원본 목록. 빈 목록이면 정상."""
    source = Path(work) / "source"
    hashes = json.loads((Path(work) / "source_hashes.json").read_text(encoding="utf-8"))
    return [n for n, h in hashes.items()
            if not (source / n).is_file() or sha256(source / n) != h]
