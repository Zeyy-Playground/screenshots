"""Transcode the two source clips into web-ready MP4 files.

Usage: python tools/build_videos.py [--source _source] [--only 1|2]

The second clip gets opaque replacement labels drawn over the player and friend
names on every frame where they are visible. Labels are rendered as small
supersampled RGBA sprites and composited on raw 1920x864 frames before encoding,
so no blur, ghosting or partial-name frames survive. It is trimmed to start at
0:14 before encoding.

Outputs:
  assets/video/01-gamespace-launcher.mp4
  assets/video/02-game-lobby.mp4
  assets/posters/01-gamespace-launcher.webp
  assets/posters/02-game-lobby.webp
  tools/video-report.json
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FONT_PATH = ROOT / "tools" / "fonts" / "Roboto-Medium.ttf"

W, H, FPS = 1920, 864, 30
FILL = (59, 42, 31, 255)
BORDER = (94, 70, 50, 255)
INK = (250, 240, 226, 255)

SOURCES = {
    1: {
        "file": "video_2026-12-25_14-05-13 (2).mp4",
        "slug": "01-gamespace-launcher",
        "poster_time": 2.2,
    },
    2: {
        "file": "video_2026-12-25_14-37-42.mp4",
        "slug": "02-game-lobby",
        "trim_start": 14.0,
        "poster_time": 0.2,
    },
}

# Greeting pill: measured ink extents of the name line per frame, plus the
# settled position and the fade-out slide. Frames are 30 fps indices.
GREETING_LR = {
    188: (873, 1199),
    189: (845, 1170),
    190: (823, 1147),
    191: (804, 1128),
    192: (788, 1112),
    193: (774, 1098),
    194: (764, 1088),
    195: (756, 1080),
    196: (749, 1074),
    197: (744, 1068),
    198: (742, 1065),
    245: (746, 1071),
    246: (764, 1087),
    247: (787, 1104),
    248: (813, 1134),
}
GREETING_SETTLED = (742, 1065)

# Panel A (right-hand friends list, bright), frames 617-655.
PANEL_A_START, PANEL_A_END = 617, 655

# Panel B (shifted friends list) while bright, frames 656-664.
PANEL_B_BRIGHT_START = 656
# Panel B dim, revealed as the quick-settings card fades out.
PANEL_B_DIM_START, PANEL_B_DIM_END = 1107, 1337

# Popup name: compact while the card is solid, full once the card expands.
POPUP_COMPACT_START, POPUP_COMPACT_END = 745, 1106
POPUP_FULL_START, POPUP_FULL_END = 1107, 1337

# The trailing "B." of the second friend name stays visible in the narrow strip
# between the quick-settings card edge and the recorder toolbar after the row
# label stops. The strip is a smooth vertical gradient, so each patched column
# is rebuilt by interpolating between the clean rows above and below the glyph.
# Bright panel layout: frames 665-788. Popup layout: frames 789-1106.
TAIL_STRIP_X = (1797, 1813)  # half-open, matches pixels 1797..1812
TAIL_PATCHES = (
    # (first frame, last frame, patch top, patch bottom, sample top, sample bottom)
    (665, 788, 383, 402, 381, 403),
    (789, 1106, 282, 298, 280, 299),
)


def find_ffmpeg(explicit: str | None) -> str:
    if explicit:
        return explicit
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:  # pragma: no cover - environment specific
        raise SystemExit("ffmpeg was not found. Pass --ffmpeg or install imageio-ffmpeg.") from exc


class TagFactory:
    """Cache supersampled rounded labels so each geometry is rasterised once."""

    def __init__(self, font_path: Path) -> None:
        self.font_path = str(font_path)
        self.fonts: dict[int, ImageFont.FreeTypeFont] = {}
        self.cache: dict[tuple, Image.Image] = {}

    def font(self, size: int) -> ImageFont.FreeTypeFont:
        if size not in self.fonts:
            self.fonts[size] = ImageFont.truetype(self.font_path, size)
        return self.fonts[size]

    def make(self, text: str, width: int, height: int, radius: int, size: int) -> Image.Image:
        key = (text, width, height, radius, size)
        if key in self.cache:
            return self.cache[key]
        ss = 4
        big = Image.new("RGBA", (width * ss, height * ss), (0, 0, 0, 0))
        draw = ImageDraw.Draw(big)
        draw.rounded_rectangle(
            (0, 0, width * ss - 1, height * ss - 1),
            radius=radius * ss,
            fill=FILL,
            outline=BORDER,
            width=ss,
        )
        font = self.font(size * ss)
        bbox = draw.textbbox((0, 0), text, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        tx = (width * ss - tw) // 2 - bbox[0]
        ty = (height * ss - th) // 2 - bbox[1]
        draw.text((tx, ty), text, font=font, fill=INK)
        sprite = big.resize((width, height), Image.Resampling.LANCZOS)
        self.cache[key] = sprite
        return sprite


def greeting_box(k: int) -> tuple[int, int, int, int] | None:
    if k == 187:
        return (896, 63, 1209, 108)
    if 188 <= k <= 198:
        left, right = GREETING_LR[k]
        return (left - 13, 64, right + 13, 108)
    if 199 <= k <= 244:
        left, right = GREETING_SETTLED
        return (left - 13, 64, right + 13, 108)
    if k in GREETING_LR:
        left, right = GREETING_LR[k]
        return (left - 13, 64, right + 13, 108)
    return None


def static_rules() -> list[dict]:
    """Boxes are (x0, y0, x1, y1) in 1920x864 output pixels."""
    return [
        # Top-left player name, bright and dim lobby. The recorder clock covers
        # the name completely from frame 1302 onward.
        {"text": "Player", "box": (160, 15, 240, 53), "size": 26, "radius": 11, "start": 393, "end": 1301},
        # Panel A: four friend rows.
        {"text": "Player 1", "box": (1674, 139, 1762, 171), "size": 20, "radius": 10, "start": PANEL_A_START, "end": PANEL_A_END},
        {"text": "Player 2", "box": (1674, 242, 1826, 272), "size": 20, "radius": 10, "start": PANEL_A_START, "end": PANEL_A_END},
        {"text": "Player 3", "box": (1673, 341, 1775, 379), "size": 20, "radius": 10, "start": PANEL_A_START, "end": PANEL_A_END},
        {"text": "Player 4", "box": (1673, 443, 1765, 475), "size": 20, "radius": 10, "start": PANEL_A_START, "end": PANEL_A_END},
        # Panel B bright: three friend rows.
        {"text": "Player 1", "box": (1673, 274, 1762, 307), "size": 20, "radius": 10, "start": PANEL_B_BRIGHT_START, "end": 663},
        {"text": "Player 2", "box": (1673, 376, 1819, 408), "size": 20, "radius": 10, "start": PANEL_B_BRIGHT_START, "end": 664},
        {"text": "Player 3", "box": (1673, 476, 1775, 514), "size": 20, "radius": 10, "start": PANEL_B_BRIGHT_START, "end": 664},
        # Panel B dim: three friend rows with a clipped top row.
        {"text": "Player 2", "box": (1673, 273, 1830, 306), "size": 20, "radius": 10, "start": PANEL_B_DIM_START, "end": PANEL_B_DIM_END},
        {"text": "Player 3", "box": (1673, 376, 1775, 412), "size": 20, "radius": 10, "start": PANEL_B_DIM_START, "end": PANEL_B_DIM_END},
        {"text": "Player 4", "box": (1673, 477, 1765, 509), "size": 20, "radius": 10, "start": PANEL_B_DIM_START, "end": PANEL_B_DIM_END},
        # Popup name: compact and full.
        {"text": "Player 2", "box": (958, 297, 1062, 335), "size": 24, "radius": 12, "start": POPUP_COMPACT_START, "end": POPUP_COMPACT_END},
        {"text": "Player 2", "box": (958, 297, 1172, 335), "size": 28, "radius": 12, "start": POPUP_FULL_START, "end": POPUP_FULL_END},
    ]


def build_timeline(offset_frames: int = 0, total_frames: int = 1338) -> list[list[tuple[str, tuple[int, int, int, int], int, int]]]:
    """Return per-frame overlay ops for the trimmed output: (text, box, radius, font_size)."""
    rules = static_rules()
    timeline: list[list[tuple[str, tuple[int, int, int, int], int, int]]] = []
    for k in range(offset_frames, total_frames):
        ops: list[tuple[str, tuple[int, int, int, int], int, int]] = []
        for rule in rules:
            if rule["start"] <= k <= rule["end"]:
                ops.append((rule["text"], rule["box"], rule["radius"], rule["size"]))
        gbox = greeting_box(k)
        if gbox is not None:
            ops.append(("Hey there, Player", gbox, 14, 34))
        timeline.append(ops)
    return timeline


def apply_ops(frame: Image.Image, ops: list, factory: TagFactory) -> None:
    for text, (x0, y0, x1, y1), radius, size in ops:
        sprite = factory.make(text, x1 - x0, y1 - y0, radius, size)
        frame.paste(sprite, (x0, y0), sprite)


def patch_tail(arr: np.ndarray, k: int) -> None:
    x0, x1 = TAIL_STRIP_X
    for start, end, y0, y1, sy0, sy1 in TAIL_PATCHES:
        if not start <= k <= end:
            continue
        top = arr[sy0, x0:x1].astype(np.float32)
        bottom = arr[sy1, x0:x1].astype(np.float32)
        for y in range(y0, y1):
            t = (y - sy0) / (sy1 - sy0)
            arr[y, x0:x1] = np.rint(top * (1.0 - t) + bottom * t).astype(np.uint8)


def transcode(
    clip: int,
    src: Path,
    dst: Path,
    ffmpeg: str,
    timeline: list[list] | None,
    factory: TagFactory | None,
    total_frames: int | None,
    trim_start: float = 0.0,
    offset_frames: int = 0,
) -> int:
    video_filter = f"fps={FPS},scale={W}:{H}:flags=lanczos"
    if offset_frames:
        video_filter += f",trim=start_frame={offset_frames},setpts=PTS-STARTPTS"
    decode_cmd = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(src),
        "-vf",
        video_filter,
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-",
    ]
    encode_cmd = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{W}x{H}",
        "-r",
        str(FPS),
        "-i",
        "-",
        "-i",
        str(src),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0?",
    ]
    if trim_start:
        encode_cmd += ["-af", f"atrim=start={trim_start},asetpts=PTS-STARTPTS"]
    encode_cmd += [
        "-c:v",
        "libx264",
        "-preset",
        "slow",
        "-crf",
        "20",
        "-profile:v",
        "high",
        "-level",
        "4.1",
        "-pix_fmt",
        "yuv420p",
        "-g",
        "60",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        "-ac",
        "2",
        "-map_metadata",
        "-1",
        "-movflags",
        "+faststart",
        str(dst),
    ]
    frame_bytes = W * H * 3
    log_path = dst.with_suffix(".ffmpeg.log")
    with tempfile.TemporaryFile() as err:
        dec = subprocess.Popen(decode_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        enc = subprocess.Popen(encode_cmd, stdin=subprocess.PIPE, stderr=err)
        assert dec.stdout is not None and enc.stdin is not None
        count = 0
        try:
            while True:
                raw = dec.stdout.read(frame_bytes)
                if len(raw) < frame_bytes:
                    break
                k = count
                if timeline is not None and factory is not None and k < len(timeline):
                    arr = np.frombuffer(raw, dtype=np.uint8).reshape(H, W, 3).copy()
                    patch_tail(arr, k + offset_frames)
                    frame = Image.fromarray(arr, "RGB")
                    apply_ops(frame, timeline[k], factory)
                    enc.stdin.write(frame.tobytes())
                else:
                    enc.stdin.write(raw)
                count += 1
                if count % 150 == 0:
                    print(f"  clip {clip}: {count} frames", flush=True)
        finally:
            enc.stdin.close()
            dec.stdout.close()
            dec_err = dec.stderr.read().decode("utf-8", "replace") if dec.stderr else ""
            dec.wait()
            enc_rc = enc.wait()
            err.seek(0)
            enc_err = err.read().decode("utf-8", "replace")
        if dec.returncode != 0:
            raise SystemExit(f"decode failed for clip {clip}: {dec_err}")
        if enc_rc != 0:
            raise SystemExit(f"encode failed for clip {clip}: {enc_err}")
    if log_path.exists():
        log_path.unlink()
    print(f"  clip {clip}: wrote {count} frames -> {dst.name}", flush=True)
    if total_frames is not None and count != total_frames:
        print(f"  warning: expected {total_frames} frames, decoded {count}", flush=True)
    return count


def probe(path: Path, ffmpeg: str) -> dict:
    """Read stream facts with the bundled ffmpeg and container tags with mutagen."""
    import re

    from mutagen.mp4 import MP4

    banner = subprocess.run([ffmpeg, "-hide_banner", "-i", str(path)], capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    m = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?), start: [^,]+, bitrate: (\d+) kb/s", banner)
    if not m:
        raise SystemExit(f"Could not read duration for {path}")
    duration = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    bit_rate = int(m.group(4)) * 1000
    vm = re.search(r"Stream #0:\d+[^\n]*Video: (\w+) \(([^)]+)\)[^\n]*?, (\w+)\([^)]*\)[^\n]*?, (\d+)x(\d+)[^\n]*?(\d+(?:\.\d+)?) fps", banner)
    if not vm:
        raise SystemExit(f"Could not read video stream for {path}")
    codec, profile, pix_fmt, width, height, fps = vm.group(1), vm.group(2), vm.group(3), int(vm.group(4)), int(vm.group(5)), float(vm.group(6))
    am = re.search(r"Stream #0:\d+[^\n]*Audio: (\w+)[^\n]*?, (\d+) Hz, ([^,]+)", banner)
    audio = {"codec": am.group(1), "channels": am.group(3).strip(), "sample_rate": int(am.group(2))} if am else None
    count_log = subprocess.run([ffmpeg, "-hide_banner", "-i", str(path), "-map", "0:v:0", "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    frames = [int(n) for n in re.findall(r"frame=\s*(\d+)", count_log)]
    if not frames:
        raise SystemExit(f"Could not count frames for {path}")
    mp4 = MP4(path)
    tags = dict(mp4.tags) if mp4.tags else {}
    return {
        "codec": codec,
        "profile": profile,
        "width": width,
        "height": height,
        "pix_fmt": pix_fmt,
        "fps": f"{fps:g}",
        "frames": frames[-1],
        "video_duration": frames[-1] / fps if fps else duration,
        "duration": duration,
        "bytes": path.stat().st_size,
        "bit_rate": bit_rate,
        "tags": tags,
        "audio": audio,
    }


def make_poster(video: Path, dst: Path, second: float, ffmpeg: str) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / "poster.png"
        subprocess.run(
            [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-ss", str(second), "-i", str(video), "-frames:v", "1", "-vf", "scale=1280:-2:flags=lanczos", str(png)],
            check=True,
        )
        with Image.open(png) as raw:
            img = raw.convert("RGB")
        img.save(dst, "WEBP", quality=86, method=6)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", default=str(ROOT / "_source"))
    parser.add_argument("--ffmpeg", default=None)
    parser.add_argument("--only", type=int, choices=(1, 2), default=None)
    parser.add_argument("--skip-encode", action="store_true")
    args = parser.parse_args()

    ffmpeg = find_ffmpeg(args.ffmpeg)
    source = Path(args.source)
    video_dir = ROOT / "assets" / "video"
    poster_dir = ROOT / "assets" / "posters"
    video_dir.mkdir(parents=True, exist_ok=True)
    poster_dir.mkdir(parents=True, exist_ok=True)

    factory = TagFactory(FONT_PATH)
    timelines = {
        2: build_timeline(offset_frames=round(float(SOURCES[2].get("trim_start", 0.0)) * FPS)),
    }
    report_path = ROOT / "tools" / "video-report.json"
    previous = {}
    if report_path.exists():
        for item in json.loads(report_path.read_text(encoding="utf-8")):
            previous[item["slug"]] = item

    report = []
    for clip in (1, 2):
        info = SOURCES[clip]
        src = source / info["file"]
        if not src.exists():
            raise SystemExit(f"Missing source clip: {src}")
        dst = video_dir / f"{info['slug']}.mp4"
        poster = poster_dir / f"{info['slug']}.webp"
        if args.only is None or args.only == clip:
            if not args.skip_encode:
                trim_start = float(info.get("trim_start", 0.0))
                offset_frames = round(trim_start * FPS)
                frames = 1338 - offset_frames if clip == 2 else None
                print(f"clip {clip}: decoding and encoding {src.name}", flush=True)
                transcode(
                    clip,
                    src,
                    dst,
                    ffmpeg,
                    timelines[2] if clip == 2 else None,
                    factory,
                    frames,
                    trim_start=trim_start,
                    offset_frames=offset_frames,
                )
                make_poster(dst, poster, info["poster_time"], ffmpeg)
            meta = probe(dst, ffmpeg)
            entry = {
                "clip": clip,
                "slug": info["slug"],
                "source": src.name,
                "source_bytes": src.stat().st_size,
                "video": f"assets/video/{info['slug']}.mp4",
                "poster": f"assets/posters/{info['slug']}.webp",
                "poster_time": info["poster_time"],
                "poster_bytes": poster.stat().st_size if poster.exists() else None,
                "transcode": meta,
            }
            previous[info["slug"]] = entry
            print(f"  {dst.name}: {meta['width']}x{meta['height']} {meta['fps']} fps, {meta['frames']} frames, {meta['duration']:.3f}s, {meta['bytes'] / 1_000_000:.2f} MB, audio={meta['audio']}", flush=True)
        report.append(previous[info["slug"]])
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
