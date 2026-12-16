"""Generate refined minimalist multi-resolution DeskLLM branding icons for Tauri v2."""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[1]
ICONS_DIR = REPO_ROOT / "frontend" / "src-tauri" / "icons"


def render_deskllm_icon(size: int = 1024) -> Image.Image:
    """Render a restrained, native macOS-inspired graphite squircle with a crisp geometric D mark."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pad = int(size * 0.06)
    radius = int(size * 0.22)

    # Refined matte graphite squircle with subtle neutral edge highlight
    draw.rounded_rectangle(
        [pad, pad, size - pad, size - pad],
        radius=radius,
        fill=(28, 28, 33, 255),
        outline=(72, 72, 82, 255),
        width=max(4, int(size * 0.018)),
    )

    # Subtle inner recessed surface for depth (monochrome, zero neon)
    inner_pad = int(size * 0.14)
    draw.rounded_rectangle(
        [inner_pad, inner_pad, size - inner_pad, size - inner_pad],
        radius=int(size * 0.16),
        fill=(38, 38, 44, 255),
        outline=(60, 60, 68, 255),
        width=max(2, int(size * 0.008)),
    )

    # Crisp soft-white geometric 'D' monogram
    stroke = max(10, int(size * 0.068))
    left = int(size * 0.30)
    top = int(size * 0.27)
    bottom = int(size * 0.73)
    right = int(size * 0.70)
    fg = (244, 244, 245, 255)

    # Vertical stem of D
    draw.rounded_rectangle([left, top, left + stroke, bottom], radius=stroke // 3, fill=fg)
    # Horizontal top & bottom bars connecting to semicircle
    mid_x = int(size * 0.48)
    draw.rectangle([left, top, mid_x, top + stroke], fill=fg)
    draw.rectangle([left, bottom - stroke, mid_x, bottom], fill=fg)

    # Outer & inner arcs forming the bowl of D
    arc_box = [int(size * 0.24), top, right, bottom]
    draw.arc(arc_box, start=-90, end=90, fill=fg, width=stroke)

    # Minimal restrained status dot in bottom-right corner of inner monogram
    dot_r = max(6, int(size * 0.044))
    dx, dy = int(size * 0.71), int(size * 0.69)
    draw.ellipse([dx - dot_r, dy - dot_r, dx + dot_r, dy + dot_r], fill=(228, 228, 231, 255))

    return img


def main() -> int:
    ICONS_DIR.mkdir(parents=True, exist_ok=True)
    master = render_deskllm_icon(1024)

    png_targets = {
        "32x32.png": 32,
        "128x128.png": 128,
        "128x128@2x.png": 256,
        "icon.png": 512,
    }
    for filename, px in png_targets.items():
        resized = master.resize((px, px), Image.Resampling.LANCZOS)
        resized.save(ICONS_DIR / filename, format="PNG")

    ico_sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    master.save(ICONS_DIR / "icon.ico", format="ICO", sizes=ico_sizes)

    print(f"Generated DeskLLM native icons in: {ICONS_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
