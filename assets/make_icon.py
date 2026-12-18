"""Generate assets/icon.ico (a generic terminal-prompt glyph). Build-time only; needs Pillow."""

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).with_name("icon.ico")
SIZE = 256


def draw() -> Image.Image:
    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((8, 8, SIZE - 8, SIZE - 8), radius=52, fill=(217, 119, 87, 255))
    d.rounded_rectangle((36, 52, SIZE - 36, SIZE - 52), radius=22, fill=(22, 23, 29, 255))
    w = 16
    # ">" chevron
    d.line([(70, 96), (112, 128), (70, 160)], fill=(255, 255, 255, 255), width=w, joint="curve")
    # "_" cursor
    d.rounded_rectangle((126, 152, 186, 166), radius=6, fill=(217, 119, 87, 255))
    return img


if __name__ == "__main__":
    draw().save(OUT, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print(f"wrote {OUT}")
