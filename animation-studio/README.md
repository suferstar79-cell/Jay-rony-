# 그림책 애니메이션 제작 도구

그림책 제작 ZIP의 삽화를 로컬에서 부위별로 움직이고, 자막·배경음악·효과음을 넣어 1080p MP4를 만든다. 유료 API를 쓰지 않는다.
작품 원본과 결과물은 `work/`에만 두며 저장소에 올리지 않는다.

```bash
./setup.sh
python3 -m studio fetch  work/작품 <Drive 파일 ID> 작품.zip --size <바이트>  # 10MB 초과 파일, 승인 후
python3 -m studio ingest work/작품 work/작품/download/작품.zip   # 압축 해제, 원본 읽기 전용, 해시 기록
python3 -m studio plan   work/작품 --pilot    # 자막 시간표와 문제점
python3 -m studio animate work/작품 --pilot --check  # 부위 위치 확인 그림
python3 -m studio animate work/작품 --pilot   # 장면 클립 렌더링
python3 -m studio build  work/작품 --pilot    # output/pilot.mp4 (--pilot을 빼면 전체)
python3 -m studio qc     work/작품 --pilot    # 사양, 음량, 움직임, 원본 비교표
python3 -m studio cost   work/작품 --add 03 모델 24 메모
python3 -m studio verify work/작품            # 원본이 그대로인지 확인
```

## 작품별 설정: `work/작품/project.json`

```json
{"name": "my_story", "transition": 0.4, "pilot": ["01"],
 "scenes": [{"id": "01", "image": "images/01.png", "duration": 9, "mood": "adventure",
             "narration": "원문 지문", "caption_position": "bottom",
             "sfx": [{"type": "jump", "at": 1.0, "gain": 1.0}]}]}
```

- `captions`(문자열 목록)를 쓰면 `narration` 자동 분할을 대신한다. 줄바꿈은 `\n`.
- `mood`와 `sfx.type` 목록은 `studio/sound.py`의 `MOODS`, `SFX`에 있다.
- 장면 클립은 `output/clips/scene_<id>.mp4`에 둔다. 클립이 장면보다 짧거나 자막 읽을 시간이 모자라면 결합을 멈춘다.

## 움직임 설정: 장면의 `rig`

좌표는 원본 그림 기준 0~1 비율이다. 원본 픽셀을 옮기기만 하므로 캐릭터와 원소 기호를 새로 그리지 않는다.

```json
{"camera": {"from": 1.0, "to": 1.05, "focus": [0.5, 0.5]},
 "parts": [{"shape": [0.3, 0.6, 0.1, 0.2], "pivot": [0.3, 0.8], "cutout": true,
            "eyes": [{"shape": [0.28, 0.5, 0.02, 0.04]}],
            "motions": [{"kind": "hop", "amp": 0.1, "period": 1.1, "start": 1, "end": 3}]}],
 "waves": [{"shape": [[0, 0.7], [1, 0.7], [1, 1], [0, 1]], "amp": 0.003}],
 "fx": [{"kind": "twinkle", "area": [0.5, 0.4, 0.9, 0.9], "color": [255, 250, 180]}]}
```

- `shape`: 타원 `[cx, cy, rx, ry, 각도]`(각도 생략 가능), 다각형 `[[x, y], ...]`, 합집합 `{"union": [모양, ...]}`
- `cutout: true`는 부위를 오려 크게 움직인다. 빠지면 주변과 이어진 채 작게 움직인다.
- `motions`: `breathe` `sway` `float` `shake` `hop` `move` `talk`
- `inner`: 부위 안의 작은 부위(입, 손, 풍선). 부모를 따라가며 따로 움직인다.
- `flows`: 물·연기처럼 한 방향으로 흐르는 곳. `dir`은 한 주기의 이동량, `period`는 초.
- `spins`: 소용돌이처럼 도는 원. `center`와 `period`(음수면 반대 방향).
- `fx`: `rise` `bubble` `fall` `twinkle` `glow` `bolt`

## 한계

- 몸을 돌리거나 새 자세를 취하는 동작처럼 원본에 없는 면은 만들지 못한다.
- 크게 움직인 자리의 배경은 주변 색으로 메우므로 복잡한 배경에서는 흔적이 보일 수 있다.
- 부위 좌표(`rig`)는 장면마다 그림을 보고 정해야 한다.
- 캐릭터 모양과 원소 기호는 비교표를 보고 사람이 최종 확인한다.

## 추가 설정

- 그림책 HTML이 있으면 `studio.storybook.read(경로)`로 페이지별 제목, 지문, 삽화를 꺼낸다.
- `rig.margin`: 여백 색 `[R, G, B]`. `"edge"`면 단색 배경 그림이 화면 끝까지 이어진다. `rig.scale`은 이때 그림을 줄여 움직일 공간을 만든다.
- `eyes[].lid`: 눈꺼풀 색을 가져올 좌표. 눈 옆에 눈썹이나 외곽선이 붙어 얼룩이 생길 때 쓴다.
- `motions`: `slide`(좌우로 피하기), `flip`(뛰어올라 한 바퀴). `hop`의 `squash`는 웅크리는 정도.
- `halo`, `ignore`: 오려낸 자리를 메울 때 함께 지울 빛 번짐 폭과 참고하지 않을 영역.
- `fx`의 `dim`: 화면 전체를 한 색으로 물들인다. 어둠이 걷히는 장면에 쓴다.
- `caption_position`: `"top"`이면 자막을 위에 둔다. 아래쪽 원소 기호를 가릴 때 쓴다.
