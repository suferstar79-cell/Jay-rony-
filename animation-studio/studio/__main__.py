import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from . import assemble, ingest, qc


def main():
    p = argparse.ArgumentParser(prog="studio")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("ingest", "verify", "plan", "build", "qc", "cost"):
        s = sub.add_parser(name)
        s.add_argument("work")
        if name == "ingest":
            s.add_argument("zip")
        if name in ("plan", "build", "qc"):
            s.add_argument("--pilot", action="store_true", help="project.json의 pilot 장면만")
        if name == "cost":
            s.add_argument("--add", nargs=4, metavar=("장면", "모델", "크레딧", "메모"))
    a = p.parse_args()
    work = Path(a.work)

    if a.cmd == "ingest":
        print(f"{len(ingest.ingest(a.zip, work))}개 파일 인수, 원본 읽기 전용 처리")
    elif a.cmd == "verify":
        bad = ingest.verify(work)
        print("변경된 원본:", bad if bad else "없음")
        raise SystemExit(bool(bad))
    elif a.cmd == "cost":
        ledger = work / "costs.jsonl"
        if a.add:
            row = dict(zip(("scene", "model", "credits", "note"), a.add), at=datetime.now(timezone.utc).isoformat())
            row["credits"] = float(row["credits"])
            with ledger.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        rows = [json.loads(x) for x in ledger.read_text(encoding="utf-8").splitlines()] if ledger.exists() else []
        print(f"{len(rows)}건, 합계 {sum(r['credits'] for r in rows):g} 크레딧")
    else:
        cfg, _ = assemble.load(work)
        only = cfg["pilot"] if a.pilot else None
        name = "pilot" if a.pilot else cfg["name"]
        _, scenes = assemble.load(work, only)
        total, events, problems = assemble.plan(cfg, scenes)
        if a.cmd == "plan":
            for x, y, c, _ in events:
                print(f"{x:7.2f} {y:7.2f}  {c!r}")
            print(f"총 {total:.1f}초", *problems, sep="\n- ")
            raise SystemExit(bool(problems))
        if a.cmd == "build":
            print(*assemble.build(work, name, only))
        if a.cmd == "qc":
            target = work / "output" / f"{name}.mp4"
            spec = qc.check_spec(target, total)
            sheet, motion = qc.sheet(work, only)
            print("사양:", spec)
            print("음량(LUFS, 최대 dBTP):", qc.loudness(target))
            print("장면별 움직임:", {k: round(v, 2) for k, v in motion.items()})
            print("비교표:", sheet)
            raise SystemExit(not all(spec.values()))


main()
