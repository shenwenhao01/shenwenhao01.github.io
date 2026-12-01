"""Compose the homepage preview from existing MIRROR results.

Requires Pillow and imageio-ffmpeg. Run from any directory with python3.
Only white margins are trimmed; motion timing and captions stay unchanged.
"""

import json
import math
import os
import subprocess
from pathlib import Path

import imageio_ffmpeg
from PIL import Image, ImageChops, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[1]
CONTENT = json.loads((ROOT / "data/content.json").read_text())
SIZE = (960, 600)
FPS = 30
VIDEO = ROOT / "assets/videos/homepage-preview.mp4"
POSTER = ROOT / "assets/posters/homepage-preview.jpg"
FONT_CANDIDATES = [
    os.environ.get("MIRROR_PREVIEW_FONT"),
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]
FONT = next((p for p in FONT_CANDIDATES if p and Path(p).is_file()), None)
if not FONT:
    raise RuntimeError("Set MIRROR_PREVIEW_FONT to a TrueType font path.")


def decode(media):
    reader = imageio_ffmpeg.read_frames(str(ROOT / media["video"]), pix_fmt="rgb24")
    metadata = next(reader)
    frames = [Image.frombytes("RGB", metadata["size"], frame) for frame in reader]
    # Find a common crop across every frame so limbs and the floor remain visible.
    bounds = []
    for frame in frames:
        difference = ImageChops.difference(frame, Image.new("RGB", frame.size, "white"))
        mask = difference.convert("L").point(lambda value: 255 if value > 28 else 0)
        if mask.getbbox():
            bounds.append(mask.getbbox())
    width, height = metadata["size"]
    crop = (
        max(0, min(b[0] for b in bounds) - 22),
        max(0, min(b[1] for b in bounds) - 22),
        min(width, max(b[2] for b in bounds) + 22),
        min(height, max(b[3] for b in bounds) + 22),
    )
    return metadata, frames, crop


def wrap(text, draw, font, width):
    lines = []
    for word in text.split():
        if lines and draw.textlength(lines[-1] + " " + word, font=font) <= width:
            lines[-1] += " " + word
        else:
            lines.append(word)
    return lines


def background(task, caption, label, accent, tint):
    canvas = Image.new("RGB", SIZE, "white")
    draw = ImageDraw.Draw(canvas)
    title_font = ImageFont.truetype(FONT, 42)
    label_font = ImageFont.truetype(FONT, 30)
    caption_font = ImageFont.truetype(FONT, 47)
    title_width = math.ceil(draw.textlength(task, font=title_font))
    draw.rounded_rectangle((28, 18, title_width + 64, 82), radius=16, fill=tint)
    draw.text((46, 29), task, font=title_font, fill=accent)
    draw.rounded_rectangle((22, 434, 938, 578), radius=22, fill=tint)
    draw.text((46, 445), label, font=label_font, fill=accent)
    # Leave the lower-right area clear for the website's playback control.
    lines = wrap(caption, draw, caption_font, 700)
    if len(lines) > 2:
        raise ValueError("Caption exceeds the two-line thumbnail layout.")
    for index, line in enumerate(lines):
        draw.text((46, 481 + 49 * index), line, font=caption_font, fill="#303039")
    return canvas


def main():
    generation = next(s for s in CONTENT["t2m"] if s["id"] == "18")
    understanding = next(s for s in CONTENT["m2t"] if s["id"] == "002217_mesh")
    scenes = [
        (generation["methods"]["ours"], "Text2Motion", generation["prompt"], "Prompt", "#7956a5", "#f1ecf8", 2),
        (understanding["media"], "Motion2Text", understanding["prediction"], "Generated text", "#527fa8", "#edf3fa", 1),
    ]
    VIDEO.parent.mkdir(parents=True, exist_ok=True)
    POSTER.parent.mkdir(parents=True, exist_ok=True)
    writer = imageio_ffmpeg.write_frames(
        str(VIDEO), SIZE, fps=FPS, codec="libx264", pix_fmt_out="yuv420p", macro_block_size=2,
        output_params=["-crf", "20", "-preset", "medium", "-movflags", "+faststart"],
        ffmpeg_log_level="error",
    )
    writer.send(None)
    total = 0
    try:
        for media, task, caption, label, accent, tint, repeats in scenes:
            metadata, frames, crop = decode(media)
            base = background(task, caption, label, accent, tint)
            count = round(len(frames) / metadata["fps"] * FPS)
            for repeat in range(repeats):
                for index in range(count):
                    source = frames[min(len(frames) - 1, int(index * metadata["fps"] / FPS))]
                    motion = source.crop(crop)
                    motion.thumbnail((860, 340), Image.Resampling.LANCZOS)
                    canvas = base.copy()
                    canvas.paste(motion, ((SIZE[0] - motion.width) // 2, 90 + (340 - motion.height) // 2))
                    writer.send(canvas.tobytes())
                    if total == 0:
                        canvas.save(POSTER, quality=92, optimize=True)
                    total += 1
            print(f"{task}: {count * repeats / FPS:.2f}s; {caption}")
    finally:
        writer.close()
    # Confirm the complete preview decodes successfully.
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", str(VIDEO), "-f", "null", "-"], check=True)
    print(f"Saved {VIDEO.relative_to(ROOT)}: {total / FPS:.2f}s, {VIDEO.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
