"""Build web-ready gallery images from the staged originals in _source.

Usage: python tools/build_media.py [--source _source]

The source folder is never modified. Outputs:
  assets/images/<slug>.webp   full screenshot, long edge 2560 px max
  assets/thumbs/<slug>.webp   432 x 912 centre-cropped thumbnail (9:19)
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent

SLUGS = [
    "01-app-drawer",
    "02-home-screen",
    "03-refresh-rate",
    "04-sidebar",
    "05-boot-animation",
    "06-android-version",
    "07-lock-screen-settings",
    "08-quick-settings",
    "09-lock-screen",
    "10-spoofing",
    "11-system",
    "12-system-account",
    "13-status-bar-clock",
    "14-google-about",
    "15-special-features",
    "16-status-bar-icons",
    "17-gestures",
    "18-backup-settings",
    "19-camera",
    "20-camera-live-view",
    "21-play-integrity",
    "22-camera-settings",
    "23-lock-screen-idle",
    "24-settings",
    "25-quick-settings-media",
    "26-now-playing",
    "27-sidebar-pinned",
    "28-quick-settings-media-compact",
    "29-app-volume",
    "30-sound-vibration",
    "31-security-privacy",
    "32-search",
    "33-kernel-manager",
    "34-quick-settings-data",
    "35-now-playing-settings",
    "36-now-playing-idle",
    "37-quick-settings-network",
    "38-home-settings",
    "39-service-settings",
    "40-at-a-glance",
]

THUMB_W, THUMB_H = 432, 912
FULL_MAX_EDGE = 2560


def find_font(medium: bool) -> str:
    local = ROOT / "tools" / "fonts" / ("Roboto-Medium.ttf" if medium else "Roboto-Regular.ttf")
    candidates = [local, Path(r"C:\Windows\Fonts") / local.name]
    for path in candidates:
        if path.exists():
            return str(path)
    raise FileNotFoundError("Roboto font is required to draw the replacement labels")


def draw_ink_text(
    img: Image.Image,
    text: str,
    font_path: str,
    size: int,
    left: int,
    top: int,
    color: tuple[int, int, int],
) -> None:
    """Draw text so its visible ink starts exactly at (left, top)."""
    font = ImageFont.truetype(font_path, size)
    probe = Image.new("L", (8, 8))
    bbox = ImageDraw.Draw(probe).textbbox((0, 0), text, font=font)
    x = left - bbox[0]
    y = top - bbox[1]
    ImageDraw.Draw(img).text((x, y), text, font=font, fill=color)


def redact(img: Image.Image, index: int, regular_font: str, medium_font: str) -> None:
    px = img.load()
    if index in (8, 25):
        # SSID in Quick settings: rebuild the dark surface from a clean strip on
        # the same rows, then write a neutral network label.
        for y in range(205, 253):
            strip = [px[x, y] for x in range(515, 560)]
            fill = tuple(sorted(c[i] for c in strip)[len(strip) // 2] for i in range(3))
            for x in range(240, 511):
                px[x, y] = fill
        draw_ink_text(img, "Connected", regular_font, 36, 252, 213, (226, 228, 239))
    elif index == 12:
        # Account banner: flat surface, so a solid fill matches exactly.
        ImageDraw.Draw(img).rectangle((236, 642, 780, 704), fill=(41, 44, 53))
        draw_ink_text(img, "Signed in as Player", regular_font, 42, 245, 654, (167, 169, 180))
    elif index == 18:
        # Backup card header: remove the green avatar and hand-drawn name, then
        # redraw the divider strip from the untouched right-hand side.
        draw = ImageDraw.Draw(img)
        draw.rectangle((232, 780, 880, 979), fill=(12, 13, 17))
        for y in range(980, 997):
            strip = [px[x, y] for x in range(900, 1081)]
            fill = tuple(sorted(c[i] for c in strip)[len(strip) // 2] for i in range(3))
            draw.line((232, y, 880, y), fill=fill)
        draw_ink_text(img, "Player", medium_font, 46, 245, 818, (231, 232, 235))
        draw_ink_text(img, "player@example.com", regular_font, 34, 245, 889, (160, 164, 171))
    elif index == 21:
        # Play Integrity dialog: hide the residual test id behind a neutral value.
        ImageDraw.Draw(img).rectangle((100, 1534, 1020, 1700), fill=(18, 18, 18))
        draw_ink_text(img, "Redacted", regular_font, 36, 139, 1550, (182, 184, 183))


def fit_long_edge(img: Image.Image, max_edge: int) -> Image.Image:
    """Downscale the full screenshot when its longest side exceeds max_edge."""
    w, h = img.size
    if max(w, h) <= max_edge:
        return img
    scale = max_edge / max(w, h)
    size = (max(1, round(w * scale)), max(1, round(h * scale)))
    return img.resize(size, Image.Resampling.LANCZOS)


def make_thumb(img: Image.Image) -> Image.Image:
    w, h = img.size
    target = THUMB_W / THUMB_H
    if w / h > target:
        crop_w = round(h * target)
        left = (w - crop_w) // 2
        box = (left, 0, left + crop_w, h)
    else:
        crop_h = round(w / target)
        # Bias the crop slightly upward so status bars and headings stay visible.
        top = round((h - crop_h) * 0.35)
        box = (0, top, w, top + crop_h)
    return img.crop(box).resize((THUMB_W, THUMB_H), Image.Resampling.LANCZOS)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", default=str(ROOT / "_source"))
    args = parser.parse_args()

    source = Path(args.source)
    files = sorted(p for p in source.iterdir() if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png"})
    if len(files) != len(SLUGS):
        raise SystemExit(f"Expected {len(SLUGS)} image files, found {len(files)} in {source}")

    full_dir = ROOT / "assets" / "images"
    thumb_dir = ROOT / "assets" / "thumbs"
    full_dir.mkdir(parents=True, exist_ok=True)
    thumb_dir.mkdir(parents=True, exist_ok=True)

    regular_font = find_font(False)
    medium_font = find_font(True)
    # Image 08 and 25 share the same SSID label; images are 1-based below.
    report = []
    for index, (path, slug) in enumerate(zip(files, SLUGS), start=1):
        with Image.open(path) as raw:
            img = raw.convert("RGB")
        redact(img, index, regular_font, medium_font)
        img = fit_long_edge(img, FULL_MAX_EDGE)
        full_path = full_dir / f"{slug}.webp"
        img.save(full_path, "WEBP", quality=90, method=6)
        thumb = make_thumb(img)
        thumb_path = thumb_dir / f"{slug}.webp"
        thumb.save(thumb_path, "WEBP", quality=84, method=6)
        report.append(
            {
                "index": index,
                "slug": slug,
                "source": path.name,
                "width": img.width,
                "height": img.height,
                "full_bytes": full_path.stat().st_size,
                "thumb_bytes": thumb_path.stat().st_size,
            }
        )
        print(f"{index:02d} {slug:42s} {img.width}x{img.height} full={full_path.stat().st_size // 1024}KB thumb={thumb_path.stat().st_size // 1024}KB")

    (ROOT / "tools" / "image-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
