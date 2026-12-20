"""Pixel G logosundan glossa.ico ve kurulum sihirbazı görsellerini üretir (Pillow yeterli)."""
from pathlib import Path

from PIL import Image, ImageDraw

G = [(0, 1), (0, 2), (0, 3), (1, 0), (2, 0), (2, 2), (2, 3), (3, 0), (3, 4), (4, 1), (4, 2), (4, 3)]
ACCENT = (2, 4)
BG, FG, BLUE = (22, 22, 26, 255), (255, 255, 255, 255), (47, 140, 255, 255)
HERE = Path(__file__).parent


def logo(size: int) -> Image.Image:
    big = size >= 40
    scale = 4 if big else 1                      # büyükleri yumuşat, küçükleri piksel piksel çiz
    S = size * scale
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, S - 1, S - 1], radius=int(S * (0.23 if big else 0.18)), fill=BG)
    if big:
        cell = S * 0.56 / 5
        gap = cell * 0.14
    else:
        cell = max(2, int(size * 0.72 / 5))
        gap = 0
    grid = cell * 5
    ox = oy = round((S - grid) / 2)
    for r, c in G + [ACCENT]:
        x, y = ox + c * cell + gap / 2, oy + r * cell + gap / 2
        box = [round(x), round(y), round(x + cell - gap) - 1, round(y + cell - gap) - 1]
        col = BLUE if (r, c) == ACCENT else FG
        if big:
            d.rounded_rectangle(box, radius=int(cell * 0.18), fill=col)
        else:
            d.rectangle(box, fill=col)
    return im.resize((size, size), Image.LANCZOS) if big else im


def main():
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    imgs = [logo(s) for s in sizes]
    imgs[-1].save(HERE / "glossa.ico", sizes=[(s, s) for s in sizes], append_images=imgs[:-1])
    # Inno Setup sihirbaz görselleri: büyük (sol şerit) ve küçük (sağ üst)
    wide = Image.new("RGB", (410, 797), (16, 16, 20))
    wide.paste(logo(220), (95, 250), logo(220))
    d = ImageDraw.Draw(wide)
    d.rectangle([0, 790, 410, 797], fill=BLUE[:3])
    wide.save(HERE / "sihirbaz.bmp")
    small = Image.new("RGB", (138, 140), (255, 255, 255))
    small.paste(logo(110), (14, 15), logo(110))
    small.save(HERE / "sihirbaz_kucuk.bmp")


if __name__ == "__main__":
    main()
