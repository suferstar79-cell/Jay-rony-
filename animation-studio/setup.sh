#!/usr/bin/env bash
# ffmpeg, 한글 글꼴, 파이썬 패키지 설치 (Debian/Ubuntu)
set -euo pipefail
apt-get update -qq
apt-get install -y -qq fonts-nanum ffmpeg
python3 -m pip install -q --break-system-packages -r "$(dirname "$0")/requirements.txt"
