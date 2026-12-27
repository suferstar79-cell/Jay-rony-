import argparse
import json
import os
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from multiprocessing import get_context
from pathlib import Path

from . import animate, assemble, fetch, ingest, qc


def main():
    p = argparse.ArgumentParser(prog="studio")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("ingest", "verify", "plan", "animate", "build", "qc", "cost", "fetch"):
        s = sub.add_parser(name)
        s.add_argument("work")
        if name == "ingest":
            s.add_argument("zip")
        if name in ("plan", "animate", "build", "qc"):
            s.add_argument("--pilot", action="store_true", help="project.json의 pilot 장면만")
        if name == "animate":
            s.add_argument("--scene", action="append", help="이 장면만 (여러 번 쓸 수 있음)")
            s.add_argument("--check", action="store_true", help="렌더링 대신 부위 위치 확인 그림만 저장")
        if name == "fetch":
            s.add_argument("file_id")
            s.add_argument("filename")
            s.add_argument("--size", type=int, help="Drive가 알려준 바이트 수")
        if name == "cost":
            s.add_argument("--add", nargs=4, metavar=("장면", "모델", "크레딧", "메모"))
    a = p.parse_args()
    work = Path(a.work)

    if a.cmd == "ingest":
        print(f"{len(ingest.ingest(a.zip, work))}개 파일 인수, 원본 읽기 전용 처리")
    elif a.cmd == "fetch":
        print(*fetch.fetch(a.file_id, work / "download" / Path(a.filename).name, a.size))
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
        if a.cmd == "animate":
            todo = [s for s in scenes if s.get("rig") and (not a.scene or s["id"] in a.scene)]
            if not todo:
                raise SystemExit("rig 설정이 있는 장면이 없습니다")
            clips = work / "output" / "clips"
            clips.mkdir(parents=True, exist_ok=True)
            jobs = []
            for s in todo:
                src = work / "source" / s["image"]
                if a.check:
                    out = clips / f"check_{s['id']}.jpg"
                    img = animate.Scene(animate.load_image(src), s["rig"], s["duration"]).overlay()
                    animate.cv2.imwrite(str(out), img)
                    print(out)
                else:
                    jobs.append((src, s["rig"], s["duration"], clips / f"scene_{s['id']}.mp4"))
            if jobs:
                with ProcessPoolExecutor(max_workers=os.cpu_count() or 1, mp_context=get_context("spawn")) as ex:
                    for f, j in [(ex.submit(animate.render, *j), j) for j in jobs]:
                        f.result()
                        print(j[3])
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


if __name__ == "__main__":
    main()
