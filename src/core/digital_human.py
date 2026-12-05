"""Local digital-human avatar based on a portrait photo + lip animation."""

from __future__ import annotations

import math
import os
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance

MOUTH_CLOSED = "closed"
MOUTH_HALF = "half"
MOUTH_OPEN = "open"
EYES_OPEN = "open"
EYES_CLOSED = "closed"

AVATAR_WIDTH = 280
AVATAR_HEIGHT = 420

_MOUTH_X = 0.5
_MOUTH_Y = 0.4
_MOUTH_W = 0.038

_LEFT_EYE = (0.405, 0.318)
_RIGHT_EYE = (0.595, 0.318)
_EYE_W = 0.065
_EYE_H = 0.016

VOICE_AVATAR = {
    "fi-FI-NooraNeural": "portrait",
    "fi-FI-HarriNeural": "portrait",
}


def _app_root() -> Path:
    """Project root, or PyInstaller extract dir when frozen."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent


def style_for_voice(voice_id: str) -> str:
    return VOICE_AVATAR.get(voice_id, "portrait")


def portrait_path() -> Path | None:
    candidates = [
        _app_root() / "assets" / "digital_human_portrait.png",
        Path(__file__).resolve().parent.parent / "assets" / "digital_human_portrait.png",
    ]
    for path in candidates:
        if path.is_file():
            return path
    return None


def _fit_cover(img: Image.Image, width: int, height: int) -> Image.Image:
    """Scale and center-crop to fill the target box."""
    src_w, src_h = img.size
    scale = max(width / src_w, height / src_h)
    new_w = max(1, int(round(src_w * scale)))
    new_h = max(1, int(round(src_h * scale)))
    resized = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
    left = (new_w - width) // 2
    top = (new_h - height) // 2
    return resized.crop((left, top, left + width, top + height))


def _load_base(width: int, height: int) -> Image.Image:
    path = portrait_path()
    if path is None:
        img = Image.new("RGB", (width, height), (210, 220, 230))
        draw = ImageDraw.Draw(img)
        draw.text((width // 4, height // 2), "No portrait", fill=(80, 80, 80))
        return img
    raw = Image.open(path).convert("RGB")
    return _fit_cover(raw, width, height)


def _draw_mouth(overlay: Image.Image, mouth: str, width: int, height: int) -> None:
    draw = ImageDraw.Draw(overlay, "RGBA")
    cx = int(width * _MOUTH_X)
    cy = int(height * _MOUTH_Y)
    mw = max(5, int(width * _MOUTH_W))
    if mouth != MOUTH_CLOSED:
        cover_h = max(3, mw // 3)
        draw.ellipse(
            [cx - mw, cy - cover_h // 2, cx + mw, cy + cover_h],
            fill=(236, 198, 182, 185),
        )
    lips = (162, 92, 100, 210)
    inner = (48, 28, 32, 220)
    if mouth == MOUTH_OPEN:
        oh = max(3, int(mw * 0.45))
        draw.ellipse([cx - mw, cy - oh // 3, cx + mw, cy + oh], fill=lips)
        draw.ellipse(
            [
                cx - int(mw * 0.7),
                cy - oh // 8,
                cx + int(mw * 0.7),
                cy + int(oh * 0.75),
            ],
            fill=inner,
        )
        draw.ellipse(
            [
                cx - int(mw * 0.5),
                cy - oh // 10,
                cx + int(mw * 0.5),
                cy + oh // 4,
            ],
            fill=(248, 242, 236, 170),
        )
        return
    if mouth == MOUTH_HALF:
        oh = max(2, int(mw * 0.28))
        draw.ellipse([cx - mw, cy - 1, cx + mw, cy + oh], fill=lips)
        draw.ellipse(
            [
                cx - int(mw * 0.65),
                cy + 1,
                cx + int(mw * 0.65),
                cy + int(oh * 0.8),
            ],
            fill=inner,
        )


def _draw_blink(overlay: Image.Image, width: int, height: int) -> None:
    draw = ImageDraw.Draw(overlay, "RGBA")
    ew = max(6, int(width * _EYE_W))
    eh = max(2, int(height * _EYE_H))
    lid = (55, 40, 35, 200)
    for ex_n, ey_n in (_LEFT_EYE, _RIGHT_EYE):
        ex = int(width * ex_n)
        ey = int(height * ey_n)
        draw.ellipse([ex - ew, ey - eh, ex + ew, ey + eh + 2], fill=(230, 195, 180, 180))
        draw.arc([ex - ew, ey - 2, ex + ew, ey + eh + 4], 10, 170, fill=lid, width=2)


def render_avatar_frame(
    style_key: str = "portrait",
    mouth: str = MOUTH_CLOSED,
    eyes: str = EYES_OPEN,
    size=None,
    width=None,
    height=None,
) -> Image.Image:
    del style_key
    w = width or (size if size else AVATAR_WIDTH)
    h = height or (size if size else AVATAR_HEIGHT)
    if size and not width and not height:
        w = h = size
    base = _load_base(w, h).convert("RGBA")
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    if mouth != MOUTH_CLOSED:
        _draw_mouth(overlay, mouth, w, h)
    if eyes == EYES_CLOSED:
        _draw_blink(overlay, w, h)
    composed = Image.alpha_composite(base, overlay)
    if mouth == MOUTH_OPEN:
        rgb = composed.convert("RGB")
        rgb = ImageEnhance.Brightness(rgb).enhance(1.02)
        return rgb
    return composed.convert("RGB")


class AvatarLibrary:
    """Cache rendered frames."""

    def __init__(self, width: int = AVATAR_WIDTH, height: int = AVATAR_HEIGHT) -> None:
        self.width = width
        self.height = height
        self._cache = {}
        self._base_mtime = None
        path = portrait_path()
        if path is not None:
            self._base_mtime = path.stat().st_mtime

    def get(
        self,
        style_key: str = "portrait",
        mouth: str = MOUTH_CLOSED,
        eyes: str = EYES_OPEN,
    ) -> Image.Image:
        key = (style_key, mouth, eyes, self.width, self.height, self._base_mtime)
        if key not in self._cache:
            self._cache[key] = render_avatar_frame(
                style_key, mouth, eyes, width=self.width, height=self.height
            )
        return self._cache[key]

    def speaking_sequence(self, style_key: str = "portrait") -> list[Image.Image]:
        return [
            self.get(style_key, MOUTH_CLOSED),
            self.get(style_key, MOUTH_HALF),
            self.get(style_key, MOUTH_OPEN),
            self.get(style_key, MOUTH_HALF),
        ]

    def export_frame_paths(
        self, style_key: str = "portrait", directory: str | None = None
    ) -> list[str]:
        out_dir = directory or tempfile.mkdtemp(prefix="dh_frames_")
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        paths: list[str] = []
        for i, frame in enumerate(self.speaking_sequence(style_key)):
            path = os.path.join(out_dir, f"frame_{i:02d}.png")
            frame.save(path, "PNG")
            paths.append(path)
        return paths


class DigitalHumanAnimator:
    """Drive mouth/blink animation; refresh from the UI thread."""

    def __init__(self, library: AvatarLibrary | None = None) -> None:
        self.library = library or AvatarLibrary()
        self.style_key = "portrait"
        self.display_name = "数字人"
        self._speaking = False
        self._enabled = True
        self._mouth_idx = 0
        self._last_mouth_ts = 0.0
        self._last_blink_ts = time.monotonic()
        self._blink_until = 0.0
        self._mouth_interval = 0.12
        self._speak_pattern = [
            MOUTH_CLOSED,
            MOUTH_HALF,
            MOUTH_OPEN,
            MOUTH_HALF,
            MOUTH_OPEN,
            MOUTH_HALF,
        ]

    @property
    def enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, value: bool) -> None:
        self._enabled = bool(value)

    def set_style(self, style_key: str) -> None:
        self.style_key = style_key or "portrait"

    def set_voice(self, voice_id: str) -> None:
        self.set_style(style_for_voice(voice_id))

    @property
    def is_speaking(self) -> bool:
        return self._speaking

    def start_speaking(self) -> None:
        self._speaking = True
        self._mouth_idx = 0
        self._last_mouth_ts = time.monotonic()

    def stop_speaking(self) -> None:
        self._speaking = False
        self._mouth_idx = 0

    def current_frame(self) -> Image.Image:
        now = time.monotonic()
        eyes = EYES_OPEN
        if now < self._blink_until:
            eyes = EYES_CLOSED
        elif now - self._last_blink_ts > 3.2 + math.sin(now) * 0.6:
            self._last_blink_ts = now
            self._blink_until = now + 0.12
        if not self._enabled:
            return self.library.get(self.style_key, MOUTH_CLOSED, EYES_OPEN)
        mouth = MOUTH_CLOSED
        if self._speaking:
            if now - self._last_mouth_ts >= self._mouth_interval:
                self._mouth_idx = (self._mouth_idx + 1) % len(self._speak_pattern)
                self._last_mouth_ts = now
                self._mouth_interval = 0.09 + (self._mouth_idx % 3) * 0.03
            mouth = self._speak_pattern[self._mouth_idx]
        return self.library.get(self.style_key, mouth, eyes)
