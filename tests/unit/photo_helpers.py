import io
import random

from PIL import Image, ImageDraw


def scene(seed: int, size=(640, 480)) -> Image.Image:
    """A textured synthetic picture: background gradient plus random shapes."""
    rng = random.Random(seed)
    img = Image.new("RGB", size)
    px = img.load()
    fx, fy = rng.choice([(1, 0), (0, 1), (-1, 1), (1, 1)])
    base = [rng.randrange(256) for _ in range(3)]
    for y in range(size[1]):
        for x in range(size[0]):
            t = (fx * x / size[0] + fy * y / size[1]) * 120
            px[x, y] = tuple(int(b + t) % 256 for b in base)
    draw = ImageDraw.Draw(img)
    for _ in range(40):
        x0, y0 = rng.randrange(size[0]), rng.randrange(size[1])
        box = [x0, y0, x0 + rng.randrange(20, 160), y0 + rng.randrange(20, 160)]
        color = tuple(rng.randrange(256) for _ in range(3))
        (draw.ellipse if rng.random() < 0.5 else draw.rectangle)(box, fill=color)
    return img


def jpeg(img: Image.Image, quality=90, scale=1.0) -> bytes:
    if scale != 1.0:
        img = img.resize((int(img.width * scale), int(img.height * scale)))
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=quality)
    return out.getvalue()


def edited(img: Image.Image) -> Image.Image:
    copy = img.copy()
    ImageDraw.Draw(copy).rectangle([260, 180, 380, 300], fill=(250, 250, 250))
    return copy
