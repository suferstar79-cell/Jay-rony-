"""원본 삽화 한 장을 부위별로 움직여 장면 클립을 만든다. 로컬 CPU만 쓰며 비용이 없다.

그림을 새로 그리지 않고 원본 픽셀을 옮기므로 캐릭터 모양과 원소 기호가 유지된다.
좌표는 모두 원본 그림 기준 0~1 비율이다. 설정 형식은 README의 rig 항목을 본다.
"""
import subprocess

import cv2
import numpy as np

W, H, FPS = 1920, 1080, 30


def _ease(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def fit(image, margin=(20, 26, 60), scale=1):
    """자르지 않고 1920x1080 안에 맞춘다. 남는 곳은 단색(RGB). (캔버스, 그림 영역)

    margin이 "edge"면 그림 가장자리 색을 써서 단색 배경 그림이 끊김 없이 이어진다.
    """
    h, w = image.shape[:2]
    k = min(W / w, H / h) * scale
    nw, nh = round(w * k), round(h * k)
    small = cv2.resize(image, (nw, nh), interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)
    x, y = (W - nw) // 2, (H - nh) // 2
    if margin == "edge":
        color = np.median(np.concatenate([small[:, :12].reshape(-1, 3), small[:, -12:].reshape(-1, 3)]), axis=0)
        ramp = np.minimum(1, np.minimum(np.arange(nw), np.arange(nw)[::-1]) / 60)[None, :, None]
        if scale < 1:
            ramp = ramp * np.minimum(1, np.minimum(np.arange(nh), np.arange(nh)[::-1]) / 20)[:, None, None]
        small = (small * ramp + color * (1 - ramp)).astype(np.uint8)
    else:
        color = margin[::-1]
    canvas = np.empty((H, W, 3), np.uint8)
    canvas[:] = np.array(color, np.uint8)
    canvas[y:y + nh, x:x + nw] = small
    return canvas, (x, y, nw, nh)


def _bbox(mask, pad):
    ys, xs = np.where(mask > .003)
    if not len(xs):
        raise ValueError("부위 모양이 화면 밖에 있습니다")
    return max(0, xs.min() - pad), max(0, ys.min() - pad), min(W, xs.max() + pad), min(H, ys.max() + pad)


class Scene:
    def __init__(self, image, rig, duration):
        self.base, self.box = fit(image, rig.get("margin", (20, 26, 60)), rig.get("scale", 1))
        self.rig, self.dur = rig, duration
        self.gx, self.gy = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32))
        self.parts = [self._part(p) for p in rig.get("parts", [])]
        self.waves = [(w, m, _bbox(m, 2)) for w in rig.get("waves", []) for m in [self._area(w, .03)]]
        self.flows = []
        for f in rig.get("flows", []):
            m = self._area(f, .02)
            self.flows.append((f, m, _bbox(m, 2)))
        self.spins = [(s, self._mask(s["shape"], s.get("feather", .015))) for s in rig.get("spins", [])]
        rng = np.random.default_rng(rig.get("seed", 1))
        self.fx = [(f, self._particles(f, rng)) for f in rig.get("fx", [])]
        solid = np.maximum.reduce([p["mask"] for p in self.parts]) if self.parts else np.zeros((H, W), np.float32)
        self.clear = 1 - np.clip(solid * 1.3, 0, 1)
        # 오려낸 부위가 떠난 자리는 주변 배경으로 메운다
        cut = [p for p in self.parts if p["cutout"]]
        self.plate = self.base
        if cut:
            hole = (np.maximum.reduce([p["mask"] for p in cut]) > .02).astype(np.uint8)
            halo = max(p["cfg"].get("halo", 13) for p in cut)      # 부위 둘레의 빛 번짐까지 지울 폭
            hole = cv2.dilate(hole, np.ones((halo, halo), np.uint8))
            unknown = hole.copy()                    # 근처의 선이 번져 들어오지 않게 참고에서 뺀다
            for p in cut:
                if "ignore" in p["cfg"]:
                    unknown |= self._mask(p["cfg"]["ignore"], 0).astype(np.uint8)
            s = cv2.inpaint(cv2.resize(self.base, (W // 2, H // 2)), cv2.resize(unknown, (W // 2, H // 2)), 6, cv2.INPAINT_TELEA)
            s = cv2.GaussianBlur(s, (0, 0), 3)
            fill, m = cv2.resize(s, (W, H)), cv2.GaussianBlur(hole.astype(np.float32), (0, 0), 2)[..., None]
            self.plate = (self.base * (1 - m) + fill * m).astype(np.uint8)

    def px(self, x, y):
        bx, by, bw, bh = self.box
        return bx + x * bw, by + y * bh

    def _mask(self, shape, feather):
        """shape: [cx, cy, rx, ry, 각도] 타원(각도 생략 가능), [[x, y], ...] 다각형, 또는 {"union": [모양, ...]}."""
        m = np.zeros((H, W), np.float32)
        for one in shape["union"] if isinstance(shape, dict) else [shape]:
            if isinstance(one[0], (int, float)):
                c = tuple(round(v) for v in self.px(one[0], one[1]))
                cv2.ellipse(m, c, (round(one[2] * self.box[2]), round(one[3] * self.box[3])),
                            one[4] if len(one) > 4 else 0, 0, 360, 1, -1)
            else:
                cv2.fillPoly(m, [np.array([self.px(*p) for p in one], np.int32)], 1)
        return cv2.GaussianBlur(m, (0, 0), feather * self.box[3]) if feather else m

    def _area(self, cfg, feather):
        """배경 움직임 영역. avoid_parts면 캐릭터가 같이 일그러지지 않게 뺀다."""
        m = self._mask(cfg["shape"], cfg.get("feather", feather))
        if cfg.get("avoid_parts") and self.parts:
            solid = np.maximum.reduce([p["mask"] for p in self.parts])
            m = m * (1 - np.clip(cv2.dilate(solid, np.ones((25, 25), np.uint8)) * 1.6, 0, 1))
        return m

    def _segment(self, p):
        """대략 그린 모양을 실제 외곽선에 맞춘다."""
        rough = self._mask(p["shape"], 0).astype(np.uint8)
        if p.get("refine", True):
            k = np.ones((15, 15), np.uint8)
            gc = np.full((H, W), cv2.GC_BGD, np.uint8)
            gc[cv2.dilate(rough, k) > 0] = cv2.GC_PR_BGD
            gc[rough > 0] = cv2.GC_PR_FGD
            gc[cv2.erode(rough, k) > 0] = cv2.GC_FGD
            cv2.setRNGSeed(1)
            cv2.grabCut(self.base, gc, None, np.zeros((1, 65)), np.zeros((1, 65)), 4, cv2.GC_INIT_WITH_MASK)
            found = ((gc == cv2.GC_FGD) | (gc == cv2.GC_PR_FGD)).astype(np.uint8)
            found = cv2.morphologyEx(found, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
            cs, _ = cv2.findContours(found, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            rough = np.zeros_like(rough)
            cv2.drawContours(rough, [c for c in cs if cv2.contourArea(c) > 150], -1, 1, -1)
        return cv2.GaussianBlur(rough.astype(np.float32), (0, 0), 1.2)

    def _part(self, p):
        cutout = p.get("cutout", False)
        mask = self._segment(p) if cutout else self._mask(p["shape"], p.get("feather", .04))
        eyes = []
        for e in p.get("eyes", []):
            # 눈을 지운 얼굴을 미리 만들어 두고 눈꺼풀로 쓴다
            cx, cy, rx, ry, *angle = e["shape"]
            hole = self._mask([cx, cy, rx * 1.12, ry * 1.12, *angle], 0).astype(np.uint8)
            x0, y0, x1, y1 = _bbox(hole, 24)
            skin, inside = self.base[y0:y1, x0:x1], hole[y0:y1, x0:x1] > 0
            tone = np.median(skin[~inside], axis=0)  # 눈썹, 외곽선, 옆 물건의 색은 눈꺼풀로 번지지 않게 뺀다
            odd = np.abs(skin.astype(int) - tone).max(2) > 48
            odd = cv2.dilate(odd.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
            lid = cv2.inpaint(skin, (inside | odd).astype(np.uint8), 5, cv2.INPAINT_TELEA)
            if "lid" in e:                          # 눈 옆에 다른 물건이 있으면 피부색을 직접 고른다
                u, v = (round(c) for c in self.px(*e["lid"]))
                lid[:] = np.median(self.base[v - 4:v + 5, u - 4:u + 5].reshape(-1, 3), axis=0)
            lid = np.where(hole[y0:y1, x0:x1, None] > 0, cv2.GaussianBlur(lid, (0, 0), 5), self.base[y0:y1, x0:x1])
            eyes.append((e, hole[y0:y1, x0:x1].astype(np.float32), lid, (x0, y0, x1, y1)))
        out = {"cfg": p, "cutout": cutout, "mask": mask, "eyes": eyes, "pivot": self.px(*p["pivot"]),
               "inner": [self._part(q) for q in p.get("inner", [])]}
        out["bbox"] = _bbox(mask, 60)
        return out

    def pose(self, p, t):
        """시간 t의 이동, 회전, 크기. 움직임은 여러 개를 더해 쓴다."""
        dx = dy = rot = 0.0
        sx = sy = 1.0
        for m in p["cfg"].get("motions", []):
            kind, amp = m["kind"], m.get("amp", .01)
            period = m.get("period", 2.0)
            a, b = m.get("start", 0), m.get("end", self.dur)
            env = _ease((t - a) / .3) * _ease((b - t) / .3) if ("start" in m or "end" in m) else 1
            s = np.sin(2 * np.pi * (t / period + m.get("phase", 0))) * env
            if kind == "breathe":
                sy += amp * s
                sx -= amp * .6 * s
            elif kind == "sway":
                rot += np.degrees(amp) * s
            elif kind == "float":
                dy += amp * H * s
                dx += amp * .5 * H * np.cos(2 * np.pi * (t / period / 2 + m.get("phase", 0))) * env
            elif kind == "slide":                   # 좌우로 피하기
                dx += amp * H * s
            elif kind == "flip" and a <= t <= b:     # 뛰어올라 한 바퀴
                u = (t - a) / (b - a)
                rot += 360 * _ease(u)
                dy -= amp * H * 4 * u * (1 - u)
            elif kind == "talk":                    # 입을 불규칙하게 벌렸다 다문다
                sy += amp * env * (.6 * np.sin(2 * np.pi * 2.7 * t) + .4 * np.sin(2 * np.pi * 4.3 * t + 1))
            elif kind == "shake":
                dx += amp * H * np.sin(2 * np.pi * 9 * t) * env
            elif kind == "hop" and a <= t <= b:
                u = ((t - a) % period) / period     # 웅크림, 도약, 착지
                air = np.clip((u - .2) / .6, 0, 1)
                dy -= amp * H * 4 * air * (1 - air)
                crouch = _ease(u / .1) * _ease((.2 - u) / .1) + _ease((u - .8) / .08) * _ease((1 - u) / .12)
                stretch = np.sin(np.pi * air) * .05
                squash = m.get("squash", .10)
                sy += stretch * squash * 10 - squash * crouch
                sx += squash * .8 * crouch - stretch * .5
            elif kind == "move":                    # to만큼 이동 (그림 비율)
                k = _ease((t - a) / max(b - a, .01))
                dx += m["to"][0] * self.box[2] * k
                dy += m["to"][1] * self.box[3] * k
        return dx, dy, rot, sx, sy

    def _matrix(self, p, t):
        dx, dy, rot, sx, sy = self.pose(p, t)
        c, s = np.cos(np.radians(rot)), np.sin(np.radians(rot))
        px, py = p["pivot"]
        A = np.array([[c * sx, -s * sy], [s * sx, c * sy]])
        return np.column_stack([A, np.array([px + dx, py + dy]) - A @ np.array([px, py])])

    def _blink(self, img, p, t):
        for e, mask, lid, (x0, y0, x1, y1) in p["eyes"]:
            u = (t + e.get("phase", 0)) % e.get("every", 3.1)
            shut = float(_ease(u / .07) * _ease((.22 - u) / .08)) if u < .22 else 0
            if shut <= .02:
                continue
            cx, cy = self.px(*e["shape"][:2])
            rx, ry = e["shape"][2] * self.box[2], e["shape"][3] * self.box[3]
            m = mask * (self.gy[y0:y1, x0:x1] < cy - 1.15 * ry + 2.3 * ry * shut)
            m = cv2.GaussianBlur(m, (0, 0), 1.2)[..., None]
            roi = (img[y0:y1, x0:x1] * (1 - m) + lid * m).astype(np.uint8)
            y = cy - ry * .7 + ry * 1.0 * shut       # 내려오는 속눈썹 선
            cv2.ellipse(roi, (round(cx - x0), round(y - y0)), (round(rx * .85), max(1, round(ry * .3))), 0, 15, 165, (35, 22, 22),
                        max(3, round(ry * .13)), cv2.LINE_AA)
            img[y0:y1, x0:x1] = roi
        return img

    def _chain(self, inner, mx, my, t):
        """부모를 따라 움직인 좌표 위에 입, 손, 풍선 같은 작은 부위의 움직임을 얹는다."""
        for p in inner:
            w = cv2.remap(p["mask"], mx, my, cv2.INTER_LINEAR)
            inv = cv2.invertAffineTransform(self._matrix(p, t)).astype(np.float32)
            dx = inv[0, 0] * mx + inv[0, 1] * my + inv[0, 2] - mx
            dy = inv[1, 0] * mx + inv[1, 1] * my + inv[1, 2] - my
            mx, my = self._chain(p["inner"], mx + w * dx, my + w * dy, t)
        return mx, my

    def _background(self, img, t):
        """물, 연기처럼 흐르는 곳과 소용돌이처럼 도는 곳."""
        for f, m, (x0, y0, x1, y1) in self.flows:
            s = (slice(y0, y1), slice(x0, x1))
            vx, vy = f["dir"][0] * self.box[2], f["dir"][1] * self.box[3]
            u = t / f.get("period", 2.0) % 1
            shots = []
            for v in (u, (u + .5) % 1):
                k = m[s] * (v - .5)
                bx, by, bw, bh = self.box
                shots.append(cv2.remap(img, np.clip(self.gx[s] - k * vx, bx, bx + bw - 1),
                                       np.clip(self.gy[s] - k * vy, by, by + bh - 1), cv2.INTER_LINEAR))
            k = abs(2 * u - 1)
            img[s] = cv2.addWeighted(shots[1], k, shots[0], 1 - k, 0)
        for c, m in self.spins:
            center = self.px(*c["center"])
            M = cv2.getRotationMatrix2D(center, 360 * t / c.get("period", 10), 1)
            x0, y0, x1, y1 = _bbox(m, 2)
            M[:, 2] -= (x0, y0)
            turned = cv2.warpAffine(self.plate, M, (int(x1 - x0), int(y1 - y0)), flags=cv2.INTER_CUBIC)
            a = m[y0:y1, x0:x1, None]
            img[y0:y1, x0:x1] = (img[y0:y1, x0:x1] * (1 - a) + turned * a).astype(np.uint8)
        return img

    def _paste(self, img, p, t):
        """오려낸 부위를 자세에 맞춰 붙인다."""
        M = self._matrix(p, t)
        x0, y0, x1, y1 = p["bbox"]
        c = np.array([[x0, y0, 1], [x1, y0, 1], [x0, y1, 1], [x1, y1, 1]]) @ M.T
        x0, y0 = np.maximum(np.floor(c.min(0)).astype(int), 0)
        x1, y1 = np.minimum(np.ceil(c.max(0)).astype(int), (W, H))
        if x1 <= x0 or y1 <= y0:
            return img
        gx, gy = self.gx[y0:y1, x0:x1], self.gy[y0:y1, x0:x1]
        inv = cv2.invertAffineTransform(M).astype(np.float32)
        mx, my = self._chain(p["inner"], inv[0, 0] * gx + inv[0, 1] * gy + inv[0, 2], inv[1, 0] * gx + inv[1, 1] * gy + inv[1, 2], t)
        face = self._blink(self.base.copy(), p, t) if p["eyes"] else self.base
        layer = cv2.remap(face, mx, my, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        a = cv2.remap(p["mask"], mx, my, cv2.INTER_LINEAR)[..., None]
        img[y0:y1, x0:x1] = (img[y0:y1, x0:x1] * (1 - a) + layer * a).astype(np.uint8)
        return img

    @staticmethod
    def _particles(f, rng):
        return rng.random((f.get("count", 30), 6))

    def _draw_fx(self, img, f, seeds, t):
        a, b = f.get("start", 0), f.get("end", self.dur)
        env = float(_ease((t - a) / .4) * _ease((b - t) / .4)) if ("start" in f or "end" in f) else 1.0
        if env <= 0:
            return img
        x0, y0, x1, y1 = f.get("area", [0, 0, 1, 1])
        color = np.array(f.get("color", [255, 255, 255])[::-1], np.float32)
        kind, size = f["kind"], f.get("size", .008) * H
        layer = np.zeros((H // 2, W // 2), np.float32)

        def at(x, y):
            u, v = self.px(x0 + x * (x1 - x0), y0 + y * (y1 - y0))
            return u / 2, v / 2

        if kind == "glow":
            u, v = at(.5, .5)
            r = f.get("size", .1) * H / 2
            pulse = .6 + .4 * np.sin(2 * np.pi * t / f.get("period", 1.5))
            layer = np.exp(-((self.gx[::2, ::2] / 2 - u) ** 2 + (self.gy[::2, ::2] / 2 - v) ** 2) / (2 * r * r)).astype(np.float32) * pulse
        elif kind == "dim":                         # 화면 전체를 한 색으로 물들인다(어둠이 걷히는 장면)
            layer[:] = 1
        elif kind == "bolt":
            rng = np.random.default_rng(int(t * 12))
            if rng.random() < .75:
                y, step = np.zeros(2), .5            # 가운데를 거듭 꺾어 만든 번개
                while len(y) < 33:
                    mid = (y[:-1] + y[1:]) / 2 + rng.uniform(-1, 1, len(y) - 1) * step
                    y, step = np.insert(y, np.arange(1, len(y)), mid), step * .55
                pts = np.array([at(i / 32, .5 + v / 2) for i, v in enumerate(y)])
                line = [np.int32(pts * 8)]
                cv2.polylines(layer, line, False, 1, max(1, round(size / 3)), cv2.LINE_AA, 3)
                layer = np.maximum(layer, cv2.GaussianBlur(layer, (0, 0), 6) * 1.6)
        else:
            for r in seeds:
                life = (t / (f.get("period", 3) * (.7 + .6 * r[2])) + r[3]) % 1
                fade = np.sin(np.pi * life)
                x, y, s = r[0], r[1], size / 2 * (.5 + r[4])
                if kind in ("rise", "bubble"):
                    y, x = 1 - life, x + .02 * np.sin(6 * life + 9 * r[5])
                elif kind == "fall":
                    y, x = life, x + .06 * np.sin(5 * life + 9 * r[5])
                u, v = at(x, y)
                c = (round(u * 8), round(v * 8))
                if kind == "twinkle":
                    L = s * 2.2 * fade              # 끝이 뾰족한 네 갈래 별
                    star = [(u + d[0] * L, v + d[1] * L) for d in ((0, -1), (.16, -.16), (1, 0), (.16, .16), (0, 1), (-.16, .16), (-1, 0), (-.16, -.16))]
                    cv2.fillPoly(layer, [np.int32(np.array(star) * 8)], float(fade), cv2.LINE_AA, 3)
                elif kind == "bubble":
                    cv2.circle(layer, c, round(s * 8), float(fade) * .15, -1, cv2.LINE_AA, 3)
                    cv2.circle(layer, c, round(s * 8), float(fade) * .8, 1, cv2.LINE_AA, 3)
                    cv2.circle(layer, (round((u - s * .4) * 8), round((v - s * .4) * 8)), round(s * 1.4), float(fade), -1, cv2.LINE_AA, 3)
                elif kind == "fall":                # 빙글 도는 꽃잎
                    petal = (round(s * 9), max(1, round(s * 5 * (.35 + .65 * abs(np.sin(7 * life + 6 * r[5]))))))
                    cv2.ellipse(layer, c, petal, 360 * (r[5] + life), 0, 360, float(fade), -1, cv2.LINE_AA, 3)
                else:
                    cv2.circle(layer, c, round(s * 8), float(fade), -1, cv2.LINE_AA, 3)
        if kind == "twinkle":
            layer = np.minimum(1, layer * 1.6)
        alpha = np.clip(cv2.resize(layer, (W, H)) * env * f.get("opacity", .9), 0, 1)
        if f.get("avoid_parts", kind in ("fall", "rise", "twinkle", "bubble")):
            alpha = alpha * self.clear
        x, y, w, h = self.box      # 여백에는 그리지 않는다
        view, a = img[y:y + h, x:x + w], alpha[y:y + h, x:x + w]
        hit = a > .002             # 빛나는 점만 골라 계산한다
        old, m = view[hit].astype(np.float32), a[hit][:, None]
        view[hit] = (old * (1 - m) + color * m if kind in ("fall", "dim") else old + color * m * (1 - old / 255)).astype(np.uint8)
        return img

    def frame(self, t):
        mx, my = self.gx.copy(), self.gy.copy()
        for w, m, box in self.waves:
            amp, L, sp = w.get("amp", .004) * H, w.get("length", .15) * H, w.get("period", 2.5)
            ph = 2 * np.pi * t / sp
            x0, y0, x1, y1 = box
            s = (slice(y0, y1), slice(x0, x1))
            mx[s] += m[s] * (amp * np.sin(2 * np.pi * self.gy[y0:y1, :1] / L + ph))
            my[s] += m[s] * (amp * .6 * np.sin(2 * np.pi * self.gx[:1, x0:x1] / (L * 1.3) + ph * .8))
        src = self._background(self.plate.copy(), t)
        for p in self.parts:
            if p["cutout"]:
                continue
            src = self._blink(src, p, t)
            inv = cv2.invertAffineTransform(self._matrix(p, t)).astype(np.float32)
            x0, y0, x1, y1 = p["bbox"]
            s = (slice(y0, y1), slice(x0, x1))
            gx, gy = self.gx[s], self.gy[s]
            mx[s] += p["mask"][s] * (inv[0, 0] * gx + inv[0, 1] * gy + inv[0, 2] - gx)
            my[s] += p["mask"][s] * (inv[1, 0] * gx + inv[1, 1] * gy + inv[1, 2] - gy)
        for p in self.parts:
            if not p["cutout"] and p["inner"]:
                x0, y0, x1, y1 = p["bbox"]
                s = (slice(y0, y1), slice(x0, x1))
                mx[s], my[s] = self._chain(p["inner"], mx[s], my[s], t)
        x, y, w, h = self.box      # 여백의 검은색이 그림 안으로 끌려오지 않게 한다
        np.clip(mx, x, x + w - 1, out=mx)
        np.clip(my, y, y + h - 1, out=my)
        img = cv2.remap(src, mx, my, cv2.INTER_CUBIC)
        if w < W or h < H:
            outside = np.full((H, W), self.rig.get("margin") != "edge")
            outside[y:y + h, x:x + w] = False
            img[outside] = self.base[0, 0] if x or y else 0
        for f, seeds in self.fx:
            if f.get("behind"):
                img = self._draw_fx(img, f, seeds, t)
        for p in self.parts:
            if p["cutout"]:
                img = self._paste(img, p, t)
        for f, seeds in self.fx:
            if not f.get("behind"):
                img = self._draw_fx(img, f, seeds, t)
        return self._camera(img, t)

    def _camera(self, img, t):
        c = self.rig.get("camera")
        if not c:
            return img
        k = _ease(t / self.dur)
        z = c.get("from", 1.0) + (c.get("to", 1.0) - c.get("from", 1.0)) * k
        if z <= 1:
            return img
        fx, fy = self.px(*c.get("focus", [.5, .5]))
        M = np.float32([[z, 0, fx * (1 - z)], [0, z, fy * (1 - z)]])
        return cv2.warpAffine(img, M, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)

    def overlay(self):
        """부위 위치 확인용 그림: 격자, 마스크 윤곽, 회전축, 눈."""
        img = self.base.copy()
        for i in range(1, 10):
            for p, q in (((i / 10, 0), (i / 10, 1)), ((0, i / 10), (1, i / 10))):
                a, b = (tuple(round(v) for v in self.px(*z)) for z in (p, q))
                cv2.line(img, a, b, (255, 255, 255), 1)
                cv2.putText(img, f".{i}", (a[0] + 3, a[1] + 22), 0, .7, (0, 0, 255), 2)
        def outline(m, color):
            cs, _ = cv2.findContours((m > .5).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            cv2.drawContours(img, cs, -1, color, 2)

        def show(p, color):
            outline(p["mask"], color)
            for e in p["eyes"]:
                outline(self._mask(e[0]["shape"], 0), (255, 0, 255))
            cv2.circle(img, tuple(round(v) for v in p["pivot"]), 6, (0, 0, 255), -1)
            for q in p["inner"]:
                show(q, (0, 200, 255))

        for p in self.parts:
            show(p, (0, 255, 0))
        for m in [w[1] for w in self.waves] + [f[1] for f in self.flows] + [s[1] for s in self.spins]:
            outline(m, (255, 255, 0))
        return img


def load_image(path):
    img = cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise SystemExit(f"그림을 읽을 수 없습니다: {path}")
    return img


def render(image_path, rig, duration, out):
    cv2.setNumThreads(1)      # 장면을 동시에 여러 개 돌리므로 하나당 코어 하나
    scene = Scene(load_image(image_path), rig, duration)
    p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS),
                          "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-pix_fmt", "yuv420p", str(out)],
                         stdin=subprocess.PIPE)
    for i in range(round(duration * FPS)):
        p.stdin.write(scene.frame(i / FPS).tobytes())
    p.stdin.close()
    if p.wait():
        raise RuntimeError("클립 저장 실패")
