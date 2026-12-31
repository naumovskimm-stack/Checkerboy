"""The icon and the pictures of the start screen, drawn at build time (build.py). python pictures.py <folder> puts them all in a folder to look at."""
import io, os, sys
from PIL import Image, ImageChops, ImageDraw, ImageFilter
import ui

SIZES = 16, 20, 24, 32, 40, 48, 64, 96, 128, 256; SCALES = 100, 125, 150, 175, 200; WIDE, HIGH, EDGE = 720, 460, 40           # the start screen in points: EDGE is room for its shadow
LINES = (0, 7 / 16), (6 / 16, 1), (0, 9 / 16)               # the three clips of the logo: from, to


def ramp(w, h, top, bottom): g = Image.linear_gradient('L').resize((w, h)); return Image.merge('RGB', [g.point(lambda v, a=a, b=b: round(a + (b - a) * v / 255)) for a, b in zip(top, bottom)])


def disc(n, shine=True):
    """The lime disc of the logo, a little lighter at the top"""
    k = 4 if n < 200 else 2; N = n * k; m = Image.new('L', (N, N)); ImageDraw.Draw(m).ellipse((0, 0, N - 1, N - 1), fill=255); img = ramp(N, N, (202, 240, 162), (142, 200, 94))
    if shine:       # a thin light edge at the top, and a soft light inside
        s = Image.new('L', (N, N)); ImageDraw.Draw(s).ellipse((-.1 * N, -.62 * N, 1.1 * N, .46 * N), fill=52); img.paste((255, 255, 255), (0, 0), s.filter(ImageFilter.GaussianBlur(.07 * N)))
        e = max(1, round(.013 * N)); i = Image.new('L', (N, N)); ImageDraw.Draw(i).ellipse((0, e, N - 1, N - 1 + e), fill=255); img.paste((255, 255, 255), (0, 0), ImageChops.subtract(m, i).point(lambda v: v * 6 // 10))
    img.putalpha(m); return img.resize((n, n), Image.LANCZOS)


def mark(n):
    """One picture of the icon. In the small sizes the lines lie on whole pixels, so they are sharp"""
    img = disc(n, n >= 48); t = max(2, round(.088 * n)); step = max(t + 2, round(.172 * n)) if n < 48 else round(.172 * n); w = .58 * n; x0, y0 = (n - w) / 2, round((n - t - 2 * step) / 2); k = 8; m = Image.new('L', (n * k, n * k)); d = ImageDraw.Draw(m)
    for i, (a, b) in enumerate(LINES): d.rounded_rectangle((round(x0 + a * w) * k, (y0 + i * step) * k, round(x0 + b * w) * k - 1, (y0 + i * step + t) * k - 1), t * k // 2 if n >= 32 else k // 2, fill=255)
    m = m.resize((n, n), Image.BOX); img.paste(ui.INK, (0, 0), ImageChops.multiply(m, img.getchannel('A'))) if n >= 48 else img.paste(ui.INK + (255,), (0, 0), m); return img


def icon(path): l = [mark(n) for n in SIZES]; l[-1].save(path, format='ICO', sizes=[(n, n) for n in SIZES], append_images=l[:-1], bitmap_format='bmp')


def splash(scale):
    """-> {name: picture} for a screen with this many percent"""
    ui.S = s = scale / 100; ui.font.cache_clear(); ui.wide.cache_clear(); p = lambda v: round(v * s); W, H, e = p(WIDE), p(HIGH), p(EDGE); w, h, r = W - 2 * e, H - 2 * e, p(26)
    g = ramp(w, h, (31, 35, 38), (16, 18, 21)); ui.glow(g, .5 * w, .3 * h, .62 * w, .8 * h, (58, 74, 52), (0, .8), (.45, .32), (1, 0)); ui.glow(g, w, h, .6 * w, .8 * h, (40, 54, 84), (0, .65), (1, 0)); ui.glow(g, 0, h, .45 * w, .6 * h, (28, 66, 62), (0, .4), (1, 0)); ui.box(g, 0, 0, w, h, r, ui.WHITE, 0, .13)
    back = Image.new('RGBA', (W, H)); dark = Image.new('L', (W, H)); dark.paste(ui.mask(w, h, r), (e, e + p(9))); back.putalpha(dark.filter(ImageFilter.GaussianBlur(p(13))).point(lambda v: round(v * .55))); back.paste(g, (e, e), ui.mask(w, h, r)); a = back.getchannel('A'); a.paste(255, (e, e, e + w, e + h), ui.mask(w, h, r)); back.putalpha(a)
    n = p(300); light = Image.new('RGBA', (n, n), ui.ON + (0,)); light.putalpha(ui._halo(n, n, ((0, .5), (.33, .34), (.6, .1), (1, 0))))
    t = Image.new('RGBA', (p(420), p(64)), (255, 255, 255, 0)); m = Image.new('L', t.size); ImageDraw.Draw(m).text((t.width / 2, t.height / 2), 'Checkerboy', font=ui.font(42, 600), fill=255, anchor='mm'); t.putalpha(m)
    return {'back': back, 'light': light, 'disc': disc(p(104)), 'title': t}


def splash_files(folder):
    """-> the paths, named like back_150.png"""
    l = []
    for s in SCALES:
        for n, i in splash(s).items(): l.append(os.path.join(folder, '%s_%d.png' % (n, s))); i.save(l[-1], optimize=True)
    return l


def setup_files(folder):
    """The pictures of the installer: back_150.png behind every page, side_150.png on the first and the last page, small_150.png in the corner. The sizes are those of Inno Setup"""
    for s, (w, h), (a, b), c in ((100, (596, 432), (202, 386), 58), (125, (796, 576), (269, 515), 77), (150, (994, 720), (336, 643), 97), (175, (1193, 864), (403, 772), 116), (200, (1272, 922), (430, 824), 124), (250, (1630, 1148), (534, 1022), 159)):
        g = ramp(w, h, (31, 35, 38), (16, 18, 21)); ui.glow(g, w, h, .6 * w, .8 * h, (40, 54, 84), (0, .55), (1, 0)); ui.glow(g, 0, h, .45 * w, .6 * h, (28, 66, 62), (0, .35), (1, 0)); g.save(os.path.join(folder, 'back_%d.png' % s))
        i = Image.new('RGBA', (a, b), (0, 0, 0, 0)); n = round(.98 * a); light = Image.new('RGBA', (n, n), ui.ON + (0,)); light.putalpha(ui._halo(n, n, ((0, .5), (.33, .34), (.6, .1), (1, 0)))); i.alpha_composite(light, ((a - n) // 2, round(.36 * b) - n // 2))
        d = round(.44 * a); i.alpha_composite(mark(d), ((a - d) // 2, round(.36 * b) - d // 2)); q = ImageDraw.Draw(i); u = b * .036; left = .14 * a; wide = .72 * a          # below it the clips, scene by scene in turns on two pairs of tracks
        for x, l, row, col in ((0, .3, 0, (183, 226, 143)), (.02, .26, 1, (183, 226, 143)), (.33, .33, 2, (111, 143, 232)), (.33, .3, 3, (111, 143, 232)), (.69, .31, 0, (47, 195, 168)), (.7, .28, 1, (47, 195, 168))): q.rounded_rectangle((left + x * wide, .66 * b + row * u * 1.35, left + (x + l) * wide, .66 * b + row * u * 1.35 + u), u * .28, fill=col + (215,))
        i.save(os.path.join(folder, 'side_%d.png' % s)); k = Image.new('RGBA', (c, c), (0, 0, 0, 0)); n = round(.7 * c); k.alpha_composite(mark(n), ((c - n) // 2, (c - n) // 2)); k.save(os.path.join(folder, 'small_%d.png' % s))


if __name__ == '__main__':
    os.makedirs(sys.argv[1], exist_ok=True); icon(os.path.join(sys.argv[1], 'checkerboy.ico')); print(sum(map(os.path.getsize, splash_files(sys.argv[1]))) // 1000, 'kB')
    o = Image.new('RGB', (1000, 600), (32, 34, 38)); o.paste((240, 242, 245), (0, 300, 1000, 600))
    for y in (0, 300):
        x = 20
        for n in SIZES: i = Image.open(os.path.join(sys.argv[1], 'checkerboy.ico')); i.size = n, n; i.load(); o.paste(i, (x, y + 20), i.convert('RGBA')); x += n + 20
        x = 20
        for n in (16, 24, 32): i = Image.open(os.path.join(sys.argv[1], 'checkerboy.ico')); i.size = n, n; i.load(); i = i.convert('RGBA').resize((n * 4, n * 4), Image.NEAREST); o.paste(i, (x, y + 160), i); x += n * 4 + 20
    o.save(os.path.join(sys.argv[1], 'icon look.png'))
