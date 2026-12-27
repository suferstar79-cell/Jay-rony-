# 그림책 애니메이션 제작 도구

그림책 제작 ZIP과 장면별 영상 클립으로 자막·배경음악·효과음이 들어간 1080p MP4를 만든다.
작품 원본과 결과물은 `work/`에만 두며 저장소에 올리지 않는다.

```bash
./setup.sh
python3 -m studio ingest work/작품 작품.zip   # 압축 해제, 원본 읽기 전용, 해시 기록
python3 -m studio plan   work/작품 --pilot    # 자막 시간표와 문제점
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

## 아직 자동화하지 않은 것

- 제작 ZIP의 storyboard를 `project.json`으로 바꾸는 일
- 이미지→영상 생성 요청과 다운로드 (유료이므로 승인 후 실행)
- 캐릭터 모양·원소 기호 검수 (비교표를 보고 사람이 판단)
