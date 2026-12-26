"""تولید آیکون اختصاصی سامانه مدیریت بکاپ (app.ico و app.png) با Pillow — هم‌خانواده با ITServiceLog."""
import os
from PIL import Image, ImageDraw

SIZE = 512
PRIMARY = (37, 99, 235)      # #2563EB
PRIMARY_DK = (29, 78, 216)   # #1D4ED8
SUCCESS = (16, 185, 129)     # #10B981
WHITE = (255, 255, 255)


def rounded_bg(size: int) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for y in range(size):
        t = y / size
        r = int(PRIMARY[0] * (1 - t) + PRIMARY_DK[0] * t)
        g = int(PRIMARY[1] * (1 - t) + PRIMARY_DK[1] * t)
        b = int(PRIMARY[2] * (1 - t) + PRIMARY_DK[2] * t)
        d.line([(0, y), (size, y)], fill=(r, g, b, 255))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [0, 0, size - 1, size - 1], radius=int(size * 0.22), fill=255
    )
    img.putalpha(mask)
    return img


def build(size: int = SIZE) -> Image.Image:
    img = rounded_bg(size)
    d = ImageDraw.Draw(img)
    s = size

    # سه طبقه استوانه دیتابیس / مخزن بکاپ سفید
    x0, x1 = int(s * 0.21), int(s * 0.75)
    layer_h = int(s * 0.13)
    gap = int(s * 0.04)
    start_y = int(s * 0.21)

    for i in range(3):
        y0 = start_y + i * (layer_h + gap)
        y1 = y0 + layer_h
        d.rounded_rectangle([x0, y0, x1, y1], radius=int(s * 0.035), fill=WHITE)
        # چراغ وضعیت و خط لاگ روی هر طبقه مخزن
        dot_r = int(s * 0.022)
        cx = x0 + int(s * 0.07)
        cy = (y0 + y1) // 2
        d.ellipse([cx - dot_r, cy - dot_r, cx + dot_r, cy + dot_r], fill=PRIMARY)
        d.rounded_rectangle(
            [cx + int(s * 0.055), cy - int(s * 0.014), x1 - int(s * 0.07), cy + int(s * 0.014)],
            radius=int(s * 0.008),
            fill=PRIMARY,
        )

    # نشان دایره‌ای سبز تأیید ممیزی (✓) در گوشه پایین-راست
    bcx, bcy = int(s * 0.74), int(s * 0.74)
    br = int(s * 0.16)
    d.ellipse([bcx - br - 6, bcy - br - 6, bcx + br + 6, bcy + br + 6], fill=PRIMARY_DK)
    d.ellipse([bcx - br, bcy - br, bcx + br, bcy + br], fill=SUCCESS)

    # علامت تیک سفید داخل دایره سبز
    p1 = (bcx - int(br * 0.42), bcy + int(br * 0.02))
    p2 = (bcx - int(br * 0.10), bcy + int(br * 0.34))
    p3 = (bcx + int(br * 0.46), bcy - int(br * 0.28))
    d.line([p1, p2, p3], fill=WHITE, width=int(s * 0.038), joint="curve")

    return img


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    img = build(SIZE)
    png = os.path.join(here, "app.png")
    ico = os.path.join(here, "app.ico")
    img.save(png)
    img.save(
        ico,
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print("Generated:", png, ico)


if __name__ == "__main__":
    main()
