"""Make a 1280x720 guide card for Jellyfin: your background image, a red LIVE pill, a title and a subtitle.

    pip install pillow
    python3 banner.py background.jpg card.png --title "Live Stream" --subtitle "Tonight: speedruns" \
        --font MyFont.ttf [--pill-font DejaVuSans-Bold.ttf]

Put card.png in JELLYFIN_GUIDE_DIR and set IMAGE_PATH to its path as Jellyfin sees it. It shows from the next go-live.
Use a background image you have the rights to.
"""
import argparse

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1280, 720


def load_font(path, size, weight=None):
    if not path:
        try:
            return ImageFont.load_default(size)
        except TypeError:  # Pillow < 10.1
            return ImageFont.load_default()
    f = ImageFont.truetype(path, size)
    if weight:
        try:  # variable fonts only
            f.set_variation_by_name(weight)
        except (OSError, ValueError, AttributeError):
            pass
    return f


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("background")
    ap.add_argument("out")
    ap.add_argument("--title", default="Live Stream")
    ap.add_argument("--subtitle", default="")
    ap.add_argument("--font", help="TTF/OTF for title and subtitle (default: Pillow's built-in font)")
    ap.add_argument("--pill-font", help="TTF/OTF for the LIVE pill (default: --font)")
    ap.add_argument("--subtitle-color", default="#9ecbff")
    a = ap.parse_args()

    img = Image.open(a.background).convert("RGB").resize((W, H), Image.LANCZOS)
    # darken the bottom half so the text stays legible
    grad = Image.new("L", (1, H), 0)
    for y in range(H):
        t = max(0, (y - H * 0.50) / (H * 0.50))
        grad.putpixel((0, y), int(235 * t ** 1.4))
    img = Image.composite(Image.new("RGB", (W, H), (6, 10, 6)), img, grad.resize((W, H)))
    d = ImageDraw.Draw(img)

    def shadow_text(xy, text, f, fill, blur=6):
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(layer).text((xy[0] + 3, xy[1] + 4), text, font=f, fill=(0, 0, 0, 230))
        blurred = layer.filter(ImageFilter.GaussianBlur(blur))
        img.paste(blurred, (0, 0), blurred)
        ImageDraw.Draw(img).text(xy, text, font=f, fill=fill)

    x0 = 56
    title = load_font(a.font, 118, b"Black")
    sub = load_font(a.font, 40, b"Bold")
    pill_f = load_font(a.pill_font or a.font, 34, b"Bold")
    pw, ph, py = 158, 56, 438
    d.rounded_rectangle([x0, py, x0 + pw, py + ph], radius=28, fill=(220, 38, 38))
    d.ellipse([x0 + 22, py + 18, x0 + 42, py + 38], fill="white")
    d.text((x0 + 54, py + 9), "LIVE", font=pill_f, fill="white")
    shadow_text((x0 - 4, 500), a.title, title, (255, 255, 255))
    if a.subtitle:
        shadow_text((x0, 640), a.subtitle, sub, a.subtitle_color)
    img.save(a.out)


if __name__ == "__main__":
    main()
