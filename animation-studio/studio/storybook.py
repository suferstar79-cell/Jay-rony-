"""HTML 그림책에서 페이지별 제목, 지문, 삽화를 꺼낸다."""
import base64
import re
from html.parser import HTMLParser


class _Pages(HTMLParser):
    def __init__(self):
        super().__init__()
        self.pages, self.tag = [], None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "section":
            self.pages.append({"id": f"{len(self.pages) + 1:02d}", "title": "", "narration": "", "image": None})
        elif tag == "img" and self.pages:
            self.pages[-1]["image"] = a.get("src")
            self.pages[-1]["title"] = a.get("alt", "")
        self.tag = tag if tag in ("h2", "p") else None

    def handle_endtag(self, tag):
        self.tag = None

    def handle_data(self, data):
        if self.pages and self.tag == "p":
            self.pages[-1]["narration"] += data


def read(path):
    parser = _Pages()
    parser.feed(open(path, encoding="utf-8").read())
    for p in parser.pages:
        m = re.match(r"data:image/(\w+);base64,(.*)", p["image"] or "", re.S)
        p["image"] = (m[1], base64.b64decode(m[2])) if m else None
    return parser.pages
