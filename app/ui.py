"""The look of Checkerboy (user chose the style of WireLess, 27 Dec 2026): dark glass cards on a soft glow, lime buttons, Inter as letter.
Every part paints one picture of itself over the picture of its parent, so round corners and glows have no edges. Uses tkinter and Pillow only, no client data."""
import ctypes, functools, math, os, re, time, tkinter as tk
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps, ImageTk

HERE = os.path.dirname(os.path.abspath(__file__)); INTER = os.path.join(HERE, 'InterVariable.woff2'); FONTS = os.path.join(os.environ.get('WINDIR', r'C:\Windows'), 'Fonts')
WHITE, MUTED, FAINT, ON, INK = (255, 255, 255), (169, 171, 176), (98, 101, 107), (183, 226, 143), (21, 32, 13)
BASE, GLASS, RAISED, FIELD = (19, 21, 24), (20, 22, 25), (29, 31, 35), (13, 15, 17)
BLUE, TEAL, RED, AMBER, VIOLET, SLATE = (111, 143, 232), (47, 195, 168), (232, 98, 106), (240, 190, 90), (172, 140, 235), (154, 166, 188)
NEEDLE, WAVE = (255, 107, 111), (107, 122, 148); PILLS = {'good': (ON, .15, ON), 'wait': (AMBER, .15, (244, 210, 138)), 'plain': (WHITE, .08, WHITE)}
S = 1.0         # 1.5 on a screen with 150 %
hexa = lambda c: '#%02x%02x%02x' % tuple(c)
px = lambda n: round(n * S)


def start(root):
    global S
    S = root.winfo_fpixels('1i') / 96; root.configure(bg=hexa(BASE))


# drawing
@functools.lru_cache(400)
def mask(w, h, r, a=1.0):
    """A round box, soft at the edge. a: how strong"""
    r = max(0, min(r, w // 2, h // 2)); m = Image.new('L', (w, h), 255)
    if r:
        big = Image.new('L', (r * 16, r * 16)); ImageDraw.Draw(big).ellipse((0, 0, r * 16 - 1, r * 16 - 1), fill=255); c = big.resize((2 * r, 2 * r), Image.LANCZOS)
        for x, y, u, v in ((0, 0, 0, 0), (w - r, 0, r, 0), (0, h - r, 0, r), (w - r, h - r, r, r)): m.paste(c.crop((u, v, u + r, v + r)), (x, y))
    return m if a == 1 else m.point(lambda v: round(v * a))


@functools.lru_cache(200)
def ring(w, h, r, a):
    t = max(1, round(S)); inner = Image.new('L', (w, h)); inner.paste(mask(max(1, w - 2 * t), max(1, h - 2 * t), max(0, r - t)), (t, t)); m = ImageChops.subtract(mask(w, h, r), inner); return m.point(lambda v: round(v * a))


def box(img, x, y, w, h, r, color, a=1.0, edge=0.0, line=WHITE):
    if w < 1 or h < 1: return
    if a: img.paste(color, (x, y, x + w, y + h), mask(w, h, r, a))
    if edge: img.paste(line, (x, y, x + w, y + h), ring(w, h, r, edge))


@functools.lru_cache(10)
def _dashes(w, h, r):
    m = Image.new('L', (w, h)); d = ImageDraw.Draw(m); a = b = px(9); t = max(1, round(1.4 * S))
    for n, along in ((w - 2 * r, lambda x, l: ((x, 0, x + l, t - 1), (x, h - t, x + l, h - 1))), (h - 2 * r, lambda y, l: ((0, y, t - 1, y + l), (w - t, y, w - 1, y + l)))):
        k = max(1, round((n + b) / (a + b)))
        for i in range(k): x = r + round(i * (n + b) / k); [d.rectangle(q, fill=255) for q in along(x, a)]
    c = ring(w, h, r, 1); [m.paste(c.crop(q), q[:2]) for q in ((0, 0, r, r), (w - r, 0, w, r), (0, h - r, r, h), (w - r, h - r, w, h))]; return m
def dashes(img, x, y, w, h, r, color, a):
    """A broken line around a place for files"""
    if w > 4 * r and h > 4 * r: img.paste(color, (x, y, x + w, y + h), _dashes(w, h, r).point(lambda v: round(v * a)))


@functools.lru_cache(100)
def _halo(w, h, stops):
    def at(v):
        d = v / 180.3         # 255 is in the corner
        for (p, a), (q, b) in zip(stops, stops[1:]):
            if d <= q: return round(255 * (a + (b - a) * (d - p) / (q - p)))
        return 0
    return Image.radial_gradient('L').point(at).resize((w, h), Image.BICUBIC)


def glow(img, cx, cy, rx, ry, color, *stops):
    """A soft light. stops: (distance 0 to 1, strength)"""
    w, h = max(2, round(2 * rx)), max(2, round(2 * ry)); x, y = round(cx - rx), round(cy - ry); m = _halo(w, h, stops); a, b, c, d = max(0, x), max(0, y), min(img.width, x + w), min(img.height, y + h)
    if a < c and b < d: img.paste(color, (a, b, c, d), m.crop((a - x, b - y, c - x, d - y)))


def backdrop(w, h):
    img = Image.linear_gradient('L').resize((w, h)); img = Image.merge('RGB', [img.point(lambda v, a=a, b=b: round(a + (b - a) * v / 255)) for a, b in ((21, 17), (24, 19), (27, 22))])
    glow(img, -.02 * w, .55 * h, .55 * w, .85 * h, (46, 50, 51), (0, 1), (.4, .6), (1, 0)); glow(img, w, .92 * h, .45 * w, .6 * h, (34, 42, 58), (0, .55), (1, 0)); return img


@functools.lru_cache(60)
def font(size, weight=500):
    f = ImageFont.truetype(INTER, max(6, round(size * S)), layout_engine=ImageFont.Layout.BASIC); f.set_variation_by_axes([min(32, max(14, size)), weight] if len(f.get_variation_axes()) == 2 else [weight]); return f
@functools.lru_cache(20)
def other(size):
    """For letters that Inter does not have, for example Japanese"""
    for n in ('msyh.ttc', 'YuGothM.ttc', 'segoeui.ttf'):
        if os.path.exists(p := os.path.join(FONTS, n)): return ImageFont.truetype(p, max(6, round(size * S)))
    return font(size)
def letter(text, size, weight): return other(size) if text and max(text) > '\u2e7f' else font(size, weight)
@functools.lru_cache(5000)
def wide(text, size, weight=500): return round(letter(text, size, weight).getlength(text))


@functools.lru_cache(5000)
def fit(text, room, size, weight=500, middle=False):
    if wide(text, size, weight) <= room: return text
    a, b = 0, len(text)
    cut = lambda n: (text[:n // 2] + '…' + text[len(text) - (n - n // 2):] if middle else text[:n].rstrip() + '…') if n else '…'
    while a < b:
        m = (a + b + 1) // 2; f = letter(text, size, weight); a, b = (m, b) if f.getlength(cut(m)) <= room else (a, m - 1)
    return cut(a)


def wrap(text, room, size, weight=500):
    """-> lines. A word that is too long for one line, for example a path, is cut"""
    out = []
    for part in text.split('\n'):
        now = ''
        for word in part.split(' '):
            t = now + ' ' + word if now else word
            if now and wide(t, size, weight) > room: out.append(now); t = word
            while len(t) > 1 and wide(t, size, weight) > room:
                n = max(1, len(fit(t, room, size, weight)) - 1); out.append(t[:n]); t = t[n:]
            now = t
        out.append(now)
    return out


def write(img, x, y, text, size=14, weight=500, color=WHITE, anchor='lm', room=None, middle=False):
    """-> width"""
    text = str(text).replace('\n', ' '); text = fit(text, max(0, room), size, weight, middle) if room is not None else text
    ImageDraw.Draw(img).text((x, y), text, font=letter(text, size, weight), fill=color, anchor=anchor); return wide(text, size, weight)


def pill(img, right, cy, text, kind='plain', room=None):
    """Its right end is at right. -> its width"""
    color, a, ink = PILLS[kind]; text = fit(text, room - px(22), 12, 600) if room else text; w = wide(text, 12, 600) + px(22); h = px(23); box(img, right - w, cy - h // 2, w, h, h // 2, color, a); write(img, right - w + px(11), cy, text, 12, 600, ink); return w


ICONS = {     # on 24 x 24, like the ones in the mockup: lines, then (closed shapes)
    'files': [(14, 3, 6, 3, 6, 21, 18, 21, 18, 7, 14, 3), (14, 3, 14, 7, 18, 7)], 'scenes': [(4, 5, 20, 5, 20, 19, 4, 19, 4, 5), (9, 5, 9, 19), (15, 5, 15, 19)], 'clips': [(4, 7, 20, 7), (4, 12, 20, 12), (4, 17, 14, 17)],
    'boom': [(9, 6, 9.4, 4.5, 10.5, 3.4, 12, 3, 13.5, 3.4, 14.6, 4.5, 15, 6, 15, 11, 14.6, 12.5, 13.5, 13.6, 12, 14, 10.5, 13.6, 9.4, 12.5, 9, 11, 9, 6), (5, 11, 5.6, 13.8, 7.1, 16, 9.3, 17.5, 12, 18, 14.7, 17.5, 16.9, 16, 18.4, 13.8, 19, 11), (12, 18, 12, 21)],
    'left': [(15, 5, 8, 12, 15, 19)], 'right': [(9, 5, 16, 12, 9, 19)], 'pop': [(14, 4, 20, 4, 20, 10), (20, 4, 11, 13), (18, 14, 18, 20, 4, 20, 4, 6, 10, 6)], 'back': [(20, 11, 13, 11, 13, 4), (13, 11, 20, 4), (18, 14, 18, 20, 4, 20, 4, 6, 10, 6)],
    'template': [(4, 4, 20, 4, 20, 20, 4, 20, 4, 4), (4, 9.5, 20, 9.5), (4, 15, 20, 15), (9, 4, 9, 20)], 'cross': [(6, 6, 18, 18), (18, 6, 6, 18)], 'check': [(5, 12.5, 10, 17.5, 19, 7)], 'logo': [(4, 7, 11, 7), (10, 12, 20, 12), (4, 17, 13, 17)]}


@functools.lru_cache(100)
def icon(name, size, thick=1.8):
    k = max(4, 512 // max(1, size)) if size < 128 else 4; n = size * k; m = Image.new('L', (n, n)); d = ImageDraw.Draw(m); f = n / 24; w = thick * f
    if name == 'play': d.polygon([(8.2 * f, 5 * f), (19 * f, 12 * f), (8.2 * f, 19 * f)], fill=255); l, w = [(8.2, 5, 19, 12, 8.2, 19, 8.2, 5)], 1.8 * f
    elif name == 'stop': d.rounded_rectangle((6.5 * f, 6.5 * f, 17.5 * f, 17.5 * f), 2 * f, fill=255); l = []
    else: l = ICONS[name]
    for q in l:
        P = [(q[i] * f, q[i + 1] * f) for i in range(0, len(q), 2)]
        for a, b in zip(P, P[1:]): d.line((a, b), fill=255, width=round(w))
        for x, y in P: d.ellipse((x - w / 2, y - w / 2, x + w / 2, y + w / 2), fill=255)
    return m.resize((size, size), Image.LANCZOS)


def draw_icon(img, name, cx, cy, size, color, thick=1.8): x, y = round(cx - size / 2), round(cy - size / 2); img.paste(color, (x, y, x + size, y + size), icon(name, size, thick))
def tile(img, cx, cy, d, color, text='', name=None, light=False):
    if light: glow(img, cx, cy, d * 1.15, d * 1.15, color, (0, .4), (.45, .36), (1, 0)); box(img, cx - d // 2 - px(5), cy - d // 2 - px(5), d + 2 * px(5), d + 2 * px(5), d, color, .16)
    box(img, cx - d // 2, cy - d // 2, d, d, d, color)
    if name: draw_icon(img, name, cx, cy, round(d * .6), INK, 2)
    else: write(img, cx, cy, text, 12.5, 700, (14, 17, 20), 'mm')
def logo(img, cx, cy, d):
    glow(img, cx, cy, d * 1.9, d * 1.9, ON, (0, .4), (.3, .28), (.6, .1), (1, 0)); r = d + px(16); box(img, cx - r // 2, cy - r // 2, r, r, r, ON, .14); box(img, cx - d // 2, cy - d // 2, d, d, d, ON); draw_icon(img, 'logo', cx, cy, round(d * .62), INK, 2.6)


# parts of a window
class Glass(tk.Canvas):
    """A part without a look of its own: it shows what lies behind it. dress(img) paints on it."""
    def __init__(self, master, w=1, h=1, **own):
        super().__init__(master, width=w, height=h, highlightthickness=0, bd=0, bg=hexa(BASE), takefocus=0); self.own = own; self.picture = self.photo = self._next = None; self._item = self.create_image(0, 0, anchor='nw')
        self.bind('<Configure>', lambda e: self.later(), add='+')
    def configure(self, cnf=None, **k):
        k = {**(cnf or {}), **k}; own = {n: k.pop(n) for n in list(k) if n in self.own}; new = {n for n, v in own.items() if self.own[n] != v}
        if new: self.own.update(own); self.changed(new); self.later()
        if k: return super().configure(**k)
    config = configure
    def cget(self, n): return self.own[n] if n in self.own else super().cget(n)
    __getitem__ = cget
    def tell(self, what): self.winfo_id(); self.event_generate(what, when='tail')         # winfo_id: a part that was never shown exists now too, so it is heard
    def changed(self, names): pass
    def ask(self, w=None, h=None): super().configure(**{n: v for n, v in (('width', w), ('height', h)) if v is not None})
    def later(self):
        if self._next is None: self._next = self.after_idle(self.paint)
    def under(self):
        w, h = self.winfo_width(), self.winfo_height(); p = self.master.picture if isinstance(self.master, Glass) else None
        if p is None: return Image.new('RGB', (w, h), BASE)
        x, y = self.winfo_x(), self.winfo_y(); return p.crop((x, y, x + w, y + h))
    def paint(self):
        if self._next is not None: self.after_cancel(self._next); self._next = None
        if self.winfo_width() < 3 or self.winfo_height() < 3: return
        img = self.under(); self.dress(img); self.picture = img; self.photo = ImageTk.PhotoImage(img, master=self); self.itemconfigure(self._item, image=self.photo); self.painted()
        for c in self.winfo_children():
            if isinstance(c, Glass) and c.winfo_manager(): c.paint()
    def dress(self, img): pass
    def painted(self): pass
    def destroy(self):
        if self._next is not None: self.after_cancel(self._next); self._next = None
        super().destroy()


class Back(Glass):
    """The whole window, with the soft lights"""
    def under(self): return backdrop(self.winfo_width(), self.winfo_height())


class Card(Glass):
    def __init__(self, master, light=None, **k): super().__init__(master, **k); self.light = light
    def dress(self, img):
        w, h = img.size; r = px(18); under = img.copy(); img.paste(GLASS, (0, 0, w, h))
        if self.light: glow(img, 0, h, .75 * w, .95 * h, self.light, (0, .13), (1, 0))
        m = mask(w, h, r); img.paste(Image.composite(img, under, m)); box(img, 0, 0, w, h, r, GLASS, 0, .08)


class Text(Glass):
    """One line, or more lines with wrap. fill: it takes the width it gets, and long text ends with …"""
    def __init__(self, master, text='', size=14, weight=500, color=WHITE, wrap=False, fill=False, middle=False, anchor='w', width=40):
        super().__init__(master, text=text, color=color, weight=weight); self.size, self.wrap, self.fill, self.middle, self.anchor = size, wrap, fill or wrap, middle, anchor; self.line = round(size * S * 1.5); self.width = px(width); self.changed({'text'}); wrap and self.ask(h=self.line)
    def changed(self, names): self.ask(self.width if self.fill else wide(self.own['text'], self.size, self.own['weight']) + 2, None if self.wrap else self.line)
    def dress(self, img):
        w, h = img.size; a = dict(size=self.size, weight=self.own['weight'], color=self.own['color'])
        if self.wrap:
            l = wrap(self.own['text'], w, self.size, self.own['weight']); need = max(1, len(l)) * self.line
            if need != self.winfo_reqheight(): self.ask(None, need)
            for i, t in enumerate(l): write(img, 0, round((i + .5) * self.line), t, **a)
        else: x, k = {'w': (0, 'lm'), 'e': (w, 'rm'), 'center': (w // 2, 'mm')}[self.anchor]; write(img, x, h // 2, self.own['text'], anchor=k, room=w if self.fill else None, middle=self.middle, **a)


class Press(Glass):
    """Something to click. Works with the keyboard too."""
    def __init__(self, master, command=None, **own):
        super().__init__(master, command=command, state='normal', **own); self.over = self.down = self.keys = False; self.bind('<Enter>', lambda e: self.mark(over=True)); self.bind('<Leave>', lambda e: self.mark(over=False, down=False)); self.bind('<ButtonPress-1>', self.press); self.bind('<ButtonRelease-1>', self.release)
        self.bind('<FocusIn>', lambda e: self.mark(keys=True)); self.bind('<FocusOut>', lambda e: self.mark(keys=False)); self.changed({'state'})
        for k in ('<space>', '<Return>'): self.bind(k, lambda e: (self.invoke(), 'break')[1])
    def changed(self, names):
        if 'state' in names: on = self.own['state'] == 'normal'; super(Glass, self).configure(cursor='hand2' if on else '', takefocus=int(on)); self.over = self.over and on
    def mark(self, **k):
        for n, v in k.items(): setattr(self, n, v and self.own['state'] == 'normal')
        self.later()
    def press(self, e): self.at = e.x, e.y; self.mark(down=True)
    def release(self, e):
        if self.down and 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height(): self.at = e.x, e.y; self.mark(down=False); self.invoke()
        else: self.mark(down=False)
    def invoke(self):
        if self.own['state'] == 'normal' and self.own['command']: return self.own['command']()


class Button(Press):
    """main: lime. icons: {text: icon}, then it is round and shows only the icon"""
    def __init__(self, master, text='', command=None, main=False, icons=None, icon=None, small=False):
        self.main, self.icons, self.icon, self.small = main, icons, icon, small; super().__init__(master, command, text=text)
        self.changed({'text'})
    def changed(self, names):
        super().changed(names)
        if 'text' in names: h = px(30 if self.small else 34 if self.icons else 38); self.ask(h if self.icons else wide(self.own['text'], 13.5, 700 if self.main else 500) + px(28 if self.small else 36) + (px(21) if self.icon else 0), h)
    def dress(self, img):
        w, h = img.size; on = self.own['state'] == 'normal'; ink = (INK if self.main else WHITE) if on else FAINT; color = RAISED if not self.main or not on else ON
        if on and self.over: color = tuple(round(c + (255 - c) * (.25 if self.main else .09)) for c in color)
        if on and self.down: color = tuple(round(c * .85) for c in color)
        box(img, 0, 0, w, h, h // 2, color, 1 if on else .6, 0 if self.main and on else .12 if on else .06)
        if self.keys: box(img, 0, 0, w, h, h // 2, ON, 0, .9, WHITE if self.main else ON)
        if self.icons: return draw_icon(img, self.icons[self.own['text']], w / 2, h / 2, px(16), ink, 2)
        x = (w - wide(self.own['text'], 13.5, 700 if self.main else 500)) // 2
        if self.icon: draw_icon(img, self.icon, x - px(2), h / 2, px(15), ink); x += px(11)
        write(img, x, h // 2, self.own['text'], 13.5, 700 if self.main else 500, ink)


class Nav(Press):
    def __init__(self, master, text, icon, command): self.icon = icon; super().__init__(master, command, text=text, count='', now=False); self.ask(px(218), px(38))
    def dress(self, img):
        w, h = img.size; now, on = self.own['now'], self.own['state'] == 'normal'; c = ON if now else FAINT if not on else WHITE if self.over else MUTED
        if now or self.over or self.keys: box(img, 0, 0, w, h, h // 2, ON if now else WHITE, .13 if now else .05, .6 if self.keys else 0, ON)
        draw_icon(img, self.icon, px(22), h / 2, px(17), c); write(img, px(41), h // 2, self.own['text'], 14.5, 600 if now else 500, c); write(img, w - px(14), h // 2, self.own['count'], 12, 600, c, 'rm')


class Switch(Press):
    """variable: a BooleanVar"""
    def __init__(self, master, text, variable, command=None, left=False, size=14):
        self.variable, self.left, self.size = variable, left, size; super().__init__(master, command, text=text); self.trace = variable.trace_add('write', lambda *a: self.later()); self.ask(px(56) + wide(text, size, 500 if left else 600) + 2, px(27))
    def invoke(self):
        if self.own['state'] == 'normal': self.variable.set(not self.variable.get()); return self.own['command'] and self.own['command']()
    def dress(self, img):
        w, h = img.size; yes, on = bool(self.variable.get()), self.own['state'] == 'normal'; t = px(46); x = w - t if self.left else 0; y = (h - px(27)) // 2; b = px(27)
        box(img, x, y, t, b, b // 2, ON if yes else (65, 69, 77), 1 if on else .4, .8 if self.keys else 0); k = px(21); g = (b - k) // 2; box(img, x + (t - k - g if yes else g), y + g, k, k, k, (27, 29, 33) if yes else WHITE, 1 if on else .5)
        write(img, 0 if self.left else px(56), h // 2, self.own['text'], self.size, 500 if self.left else 600, FAINT if not on else MUTED if self.left else WHITE)
    def destroy(self): self.variable.trace_remove('write', self.trace); super().destroy()


class Choice(Press):
    """A few answers beside each other, one is chosen (value '': none yet). Tells <<Chosen>>"""
    def __init__(self, master, values, value=None): super().__init__(master, None, values=tuple(values), value=values[0] if value is None else value); self.bind('<Left>', lambda e: self.step(-1)); self.bind('<Right>', lambda e: self.step(1)); self.bind('<Motion>', lambda e: (setattr(self, 'at', (e.x, e.y)), self.later())); self.at = (-1, 0); self.changed({'values'})
    def changed(self, names):
        super().changed(names)
        if 'values' in names: self.ask(sum(self.sizes()) + 2 * px(3), px(36))
    def sizes(self): return [wide(v, 13, 600) + px(28) for v in self.own['values']]
    def get(self): return self.own['value']
    def set(self, v): self.configure(value=v)
    def pick(self, v):
        if v != self.own['value']: self.set(v); self.event_generate('<<Chosen>>')
    def step(self, d): v = self.own['values']; i = (v.index(self.own['value']) if self.own['value'] in v else -1) + d; self.own['state'] == 'normal' and 0 <= i < len(self.own['values']) and self.pick(self.own['values'][i]); return 'break'
    def hit(self):
        x = px(3)
        for v, w in zip(self.own['values'], self.sizes()):
            if x <= self.at[0] < x + w: return v
            x += w
    def invoke(self): v = self.hit(); self.own['state'] == 'normal' and v and self.pick(v)
    def dress(self, img):
        w, h = img.size; on = self.own['state'] == 'normal'; box(img, 0, 0, w, h, h // 2, FIELD, 1, .6 if self.keys else .08, ON if self.keys else WHITE); x = px(3); y = px(3); over = self.over and self.hit()
        for v, b in zip(self.own['values'], self.sizes()):
            now = v == self.own['value']
            if now: box(img, x, y, b, h - 2 * y, h // 2 - y, ON, .15 if on else .06)
            write(img, x + b // 2, h // 2, v, 13, 600, FAINT if not on else ON if now else WHITE if v == over else MUTED, 'mm'); x += b


class Field(Glass):
    """A few digits"""
    def __init__(self, master, variable, width=62, digits=5):
        super().__init__(master, px(width), px(36), state='normal'); self.keys = False; ok = self.register(lambda t: t == '' or t.isascii() and t.isdigit() and len(t) <= digits); c = hexa(FIELD)
        self.entry = tk.Entry(self, textvariable=variable, justify='center', bd=0, highlightthickness=0, bg=c, fg='white', disabledbackground=c, disabledforeground=hexa(FAINT), insertbackground=hexa(ON), selectbackground=hexa(ON), selectforeground=hexa(INK), font=('Segoe UI Variable Text Semibold', -px(14)), validate='key', validatecommand=(ok, '%P'))
        self.entry.place(x=px(12), y=px(6), relwidth=1, width=-px(24), height=px(24))
        for e, on in (('<FocusIn>', True), ('<FocusOut>', False)): self.entry.bind(e, lambda e, on=on: (setattr(self, 'keys', on), on and self.entry.select_range(0, 'end'), self.later()))
    def changed(self, names): self.entry.configure(state=self.own['state'])
    def dress(self, img): w, h = img.size; box(img, 0, 0, w, h, h // 2, FIELD, 1, .7 if self.keys else .12, ON if self.keys else WHITE)


# parts that move (User, 30 Dec 2026: "i want the loading bars ... to be fancier and smoother")
class Clock:
    """One clock for everything that moves, so all parts move together. It stops when nothing moves"""
    def __init__(self, root): self.root, self.live, self.timer, self.last = root, [], None, 0
    def add(self, part):
        if part not in self.live: self.live.append(part)
        if self.timer is None: self.last = time.perf_counter(); self.timer = self.root.after(1, self.tick)
    def tick(self):
        now = time.perf_counter(); gone = min(.1, now - self.last); self.last = now
        for p in list(self.live):
            if not p.move(gone): self.live.remove(p)
            p.frame()
        self.timer = self.root.after(max(1, round(15 - 1000 * (time.perf_counter() - now))), self.tick) if self.live else None


class Moving(Glass):
    """move(seconds) goes on by that time, and says if there is more to come. What is not on the screen does not move.
    A new picture costs one call to the window only: while a file is read, every call has to wait for its turn"""
    def __init__(self, master, w, h, **own): super().__init__(master, w, h, **own); self.ground = None; self.seen = False; self.bind('<Map>', lambda e: self.shows(True)); self.bind('<Unmap>', lambda e: self.shows(False))
    def clock(self): r = self._root(); r.clock_ = getattr(r, 'clock_', None) or Clock(r); return r.clock_
    def shows(self, yes): self.seen = yes; self.clock().add(self) if yes else self.rest()
    def rest(self): l = self.clock().live; self in l and l.remove(self)
    def changed(self, names): self.clock().add(self) if self.seen else self.at_once()
    def paint(self):
        if self._next is not None: self.after_cancel(self._next); self._next = None
        if self.winfo_width() >= 3 and self.winfo_height() >= 3: self.ground = self.under(); self.frame()
    def frame(self):
        if self.ground is None: return
        img = self.picture = self.ground.copy(); self.dress(img)
        if self.photo and (self.photo.width(), self.photo.height()) == img.size: self.photo.paste(img)
        else: self.photo = ImageTk.PhotoImage(img, master=self); self.itemconfigure(self._item, image=self.photo)
    def at_once(self): pass
    def move(self, gone): return False
    def destroy(self): self.rest(); super().destroy()


def near(a, b, gone, slow):
    """a comes closer to b, first fast, then slowly"""
    a += (b - a) * (1 - math.exp(-gone / slow)); return b if abs(b - a) < .0004 else a


@functools.lru_cache(8)
def _colors(tip):
    """From teal to lime. tip: and light at the front"""
    m = Image.new('RGB', (256, 1)); stops = (0, (38, 150, 138)), (.55, (116, 212, 156)), (.93, ON), (1, (228, 250, 204) if tip else ON)
    for i in range(256):
        v = i / 255; (p, a), (q, b) = next(x for x in zip(stops, stops[1:]) if v <= x[1][0]); k = (v - p) / (q - p); m.putpixel((i, 0), tuple(round(x + (y - x) * k) for x, y in zip(a, b)))
    return m
@functools.lru_cache(20)
def _band(w, h, tail):
    """A soft light, as a mask. tail: like a comet, else the same on both sides"""
    m = Image.new('L', (w, 1)); [m.putpixel((x, 0), round(255 * ((v / .9) ** 1.7 if v < .9 else (1 - v) / .1) if tail else 255 * math.sin(math.pi * v) ** 2)) for x in range(w) for v in ((x + .5) / w,)]; return m.resize((w, h))
@functools.lru_cache(20)
def _soft(w, h, r, g):
    """The light around a round bar: g more on every side"""
    m = Image.new('L', (w + 2 * g, h + 2 * g)); m.paste(mask(w, h, r), (g, g)); return m.filter(ImageFilter.GaussianBlur(g / 2.4))
@functools.lru_cache(20)
def _gloss(w, h): return ImageOps.flip(Image.linear_gradient('L')).point(lambda v: max(0, round((v - 110) * .45))).resize((w, h))
def _until(m, n, end):
    """The mask of a bar, but only n long, with its own end. n can lie between two pixels, so slow bars do not jump"""
    def cut(k): out = Image.new('L', m.size); out.paste(m.crop((0, 0, max(0, k - end), m.height)), (0, 0)); out.paste(m.crop((m.width - end, 0, m.width, m.height)), (k - end, 0)); return out
    k = int(n); return cut(k) if n - k < .03 or k >= m.width else Image.blend(cut(k), cut(k + 1), n - k)
def _weak(m, a): return m if a >= .995 else m.point([round(v * max(0, a)) for v in range(256)])


class Loading(Moving):
    """mode 'determinate' with value 0 to 100, or 'indeterminate': then only a light runs through it. It glides to the value and never shows more than that. follow(0 to 1) hears what it shows"""
    def __init__(self, master, w=60, h=24, thick=8, follow=None):
        self.shown = self.free = self.flash = self.calm = self.time = self.heard = self.at = 0.0; self.pace = .22; self.thick, self.follow = thick, follow; super().__init__(master, px(w), px(h), mode='determinate', value=0)
    def goal(self): return 0.0 if self.own['mode'] != 'determinate' else min(1.0, max(0.0, self.own['value'] / 100))
    def at_once(self): self.shown = self.goal(); self.free = float(self.own['mode'] != 'determinate'); self.flash = 0.0; self.calm = float(self.shown == 1)
    def move(self, gone):
        runs = self.own['mode'] != 'determinate'; goal = self.goal(); was = self.shown; self.time += gone; self.free = near(self.free, float(runs), gone, .16)
        if goal != self.at: self.pace = min(1.0, max(.22, .6 * (self.time - self.heard))); self.at, self.heard = goal, self.time          # news that comes seldom: it glides slowly, so it does not run and stop
        if runs: self.shown = 0.0 if self.free > .97 else self.shown          # what it showed fades out first
        else: self.shown = near(self.shown, goal, gone, .11 if goal == 1 else self.pace) if goal > self.shown else goal
        if self.shown == 1 != was: self.flash = 1.0
        self.flash = max(0.0, self.flash - gone / .7); self.calm = near(self.calm, float(self.shown == 1), gone, .5) if self.shown == 1 else 0.0
        if self.follow and self.shown != was: self.follow(self.shown)
        return runs or self.free > 0 or 0 < goal < 1 or self.shown != goal or self.flash > 0 or 0 < self.calm < 1
    def dress(self, img):
        w, h = img.size; t = px(self.thick); g = min((h - t) // 2, px(12)); y = (h - t) // 2; W = w - 2 * g; r = t // 2
        if W < 4 * t: return
        whole = mask(W, t, r); place = g, y, g + W, y + t; box(img, g, y, W, t, r, WHITE, .085); live = 1 - self.calm
        if self.shown > 0:
            n = t + (W - t) * self.shown; a = min(1, self.shown * W / t) * (1 - self.free); k = min(W, math.ceil(n)); bar = _weak(_until(whole, n, r), a)
            img.paste(ON, (0, y - g, w, y + t + g), _weak(_until(_soft(W, t, r, g), n + 2 * g, 2 * g), a * min(1, n / (2 * g)) * (.13 + .2 * live + .35 * self.flash ** 2)))
            if live > .02: glow(img, g + n - r, y + t / 2, t * 1.9, g + r, (214, 250, 180), (0, .5 * round(8 * a * live) / 8), (1, 0))
            color = Image.new('RGB', (W, t)); color.paste(_colors(True).resize((k, t), Image.BILINEAR), (0, 0)); img.paste(color, place, bar); img.paste(WHITE, place, ImageChops.multiply(_gloss(W, t), bar))
            if self.flash: img.paste(WHITE, place, _weak(bar, .6 * self.flash ** 2))
            p = self.time % 2.1 / 1.5          # a light that runs over it, then a short rest
            if p < 1 and live > .02 and self.shown < 1: b = px(110); m = Image.new('L', (W, t)); m.paste(_band(b, t, False), (round(-b + (n + b) * (p * p * (3 - 2 * p) + p) / 2), 0)); img.paste(WHITE, place, _weak(ImageChops.multiply(m, bar), .62))
        if self.free > 0:
            c = max(2 * t, round(W * .42)); p = self.time % 1.7 / 1.7; x = round(-c + (W + c * 1.1) * (p * p * (3 - 2 * p) + p) / 2); m = Image.new('L', (W, t)); m.paste(_band(c, t, True), (x, 0)); m = _weak(ImageChops.multiply(m, whole), self.free); color = Image.new('RGB', (W, t), ON); color.paste(_colors(True).resize((c, t), Image.BILINEAR), (x, 0))
            if 0 < (f := x + .9 * c) < W: glow(img, g + f - r, y + t / 2, t * 3.2, g + r, ON, (0, .5 * round(8 * self.free * min(1, (W - f) / (4 * t), f / (4 * t))) / 8), (1, 0))
            img.paste(color, place, m)


@functools.lru_cache(100)
def _turn(d, i):
    """A ring that gets thicker to the front, as a mask; i: 0 to 89, how far it has turned"""
    n = 4 * d; m = Image.new('L', (n, n)); p = ImageDraw.Draw(m); t = round(n * .085); [p.arc((0, 0, n - 1, n - 1), a, a + 6, fill=round(255 * a / 290), width=t) for a in range(0, 290, 5)]; b = 290 * math.pi / 180; x, y = (n / 2 + (n - t) / 2 * f(b) for f in (math.cos, math.sin)); p.ellipse((x - t / 2, y - t / 2, x + t / 2, y + t / 2), fill=255)
    return m.rotate(-4 * i, Image.BICUBIC).resize((d, d), Image.LANCZOS)


class Dot(Moving):
    """The number of a step. state 'wait', 'now' (a ring turns around it) or 'done' (a tick pops up)"""
    def __init__(self, master, text): self.text = text; self.time = self.pop = self.near = 0.0; super().__init__(master, px(38), px(38), state='wait')
    def at_once(self): self.pop = float(self.own['state'] == 'done'); self.near = float(self.own['state'] == 'now')
    def move(self, gone):
        s = self.own['state']; self.time += gone; self.near = near(self.near, float(s == 'now'), gone, .12); self.pop = min(1.0, self.pop + gone / .45) if s == 'done' else 0.0; return s == 'now' or self.near > 0 or s == 'done' and self.pop < 1
    def dress(self, img):
        w, h = img.size; d = px(26); x, y = (w - d) // 2, (h - d) // 2; c = (w // 2, h // 2); lit = round(8 * self.near) / 8
        if self.pop < 1:
            box(img, x, y, d, d, d, WHITE, .055, .1)
            if lit: glow(img, *c, w / 2, h / 2, ON, (0, .3 * lit), (1, 0)); img.paste(ON, (x, y, x + d, y + d), _weak(_turn(d, int(self.time * 72) % 90), lit))
            write(img, *c, self.text, 12, 650, ON if self.near > .5 else MUTED, 'mm')
        if self.pop:
            p = self.pop - 1; k = round(d * max(.1, 1 + 2.7 * p ** 3 + 1.7 * p ** 2)); glow(img, *c, w / 2, h / 2, ON, (0, .7 * round(8 * (1 - self.pop)) / 8 + .12), (1, 0)); box(img, c[0] - k // 2, c[1] - k // 2, k, k, k, ON); draw_icon(img, 'check', *c, max(4, round(k * .62)), INK, 2.8)


class Bar(Glass):
    """A thin scroll bar for a Rows"""
    def __init__(self, master, view, flat=False):
        super().__init__(master, px(10), px(10)); self.view, self.flat, self.a, self.b, self.grab, self.over = view, flat, 0, 1, None, False; view.scrolled = self.set
        self.bind('<ButtonPress-1>', self.press); self.bind('<B1-Motion>', self.drag); self.bind('<ButtonRelease-1>', lambda e: (setattr(self, 'grab', None), self.later())); self.bind('<MouseWheel>', view.wheel)
        for e, on in (('<Enter>', True), ('<Leave>', False)): self.bind(e, lambda e, on=on: (setattr(self, 'over', on), self.later()))
    def set(self, a, b):
        if (a, b) != (self.a, self.b): self.a, self.b = a, b; self.later()
    def size(self):
        """-> length, start and length of the thumb"""
        n = max(1, self.winfo_width() if self.flat else self.winfo_height()); t = max(px(36), round((self.b - self.a) * n)); return n, round(self.a * (n - t) / max(1e-9, 1 - self.b + self.a)), t
    def spot(self, e): return e.x if self.flat else e.y
    def press(self, e):
        if self.b - self.a >= 1: return
        n, x, t = self.size(); s = self.spot(e); self.grab = s - x if x <= s < x + t else t // 2; self.drag(e)
    def drag(self, e):
        if self.grab is not None: n, _, t = self.size(); self.view.yview_moveto(min(max((self.spot(e) - self.grab) / max(1, n - t), 0), 1) * (1 - self.b + self.a))
    def dress(self, img):
        w, h = img.size; full = self.b - self.a >= 1; t = px(5); n, x, k = self.size(); c, a = (ON, 1) if self.flat else (WHITE, .4 if self.over or self.grab is not None else .2)
        if self.flat: box(img, 0, (h - t) // 2, w, t, t // 2, WHITE, .09); full or box(img, x, (h - t) // 2, k, t, t // 2, c, a)
        elif not full: box(img, (w - t) // 2, x, t, k, t // 2, c, a)


class Rows(Glass):
    """A list where one row is chosen. The same calls as a ttk.Treeview, so the rest of the program does not care. draw(img, x, y, w, h, row, chosen, over): paints one row. flat: from left to right."""
    def __init__(self, master, draw, pitch, gap=3, flat=False, w=100, h=100):
        super().__init__(master, px(w), px(h)); tk.Canvas.configure(self, takefocus=1); self.draw, self.pitch, self.gap, self.flat, self.head = draw, px(pitch), px(gap), flat, 0; self.rows = {}; self.order = []; self.chosen = self.now = self.over = None; self.off = 0; self.keys = False; self.scrolled = lambda a, b: None; self.show = None; self.words = ''          # words: shown when there is no row
        self.bind('<ButtonPress-1>', self.press); self.bind('<MouseWheel>', self.wheel); self.bind('<Motion>', lambda e: self.hover(self.identify_row(e.x if flat else e.y))); self.bind('<Leave>', lambda e: self.hover(''))
        for e, on in (('<FocusIn>', True), ('<FocusOut>', False)): self.bind(e, lambda e, on=on: (setattr(self, 'keys', on), self.later()))
        for k, d in (('<Up>', -1), ('<Down>', 1), ('<Prior>', -8), ('<Next>', 8), ('<Home>', -10 ** 6), ('<End>', 10 ** 6)): self.bind(k, lambda e, d=d: self.step(d))
        self.bind('<Configure>', lambda e: self.moved(), add='+')
    # rows
    def insert(self, parent, at, iid, values=(), tags=()): self.rows[iid] = [tuple(values), tags]; self.order.append(iid); self.moved()
    def delete(self, *l):
        gone = set(l)
        if gone: self.order = [i for i in self.order if i not in gone]; self.rows = {i: r for i, r in self.rows.items() if i not in gone}; self.chosen = None if self.chosen in gone else self.chosen; self.now = None if self.now in gone else self.now; self.off = self.off if self.order else 0; self.moved()
    def get_children(self): return tuple(self.order)
    def item(self, iid, what=None, values=None):
        if values is not None: self.rows[iid][0] = tuple(values); self.later()
        return self.rows[iid][0]
    def selection(self): return (self.chosen,) if self.chosen is not None else ()
    def selection_set(self, iid):
        iid = iid[0] if isinstance(iid, tuple) else iid
        if iid not in self.rows: raise tk.TclError('no row ' + str(iid))
        self.chosen = iid; self.later(); self.see(iid); self.tell('<<TreeviewSelect>>')
    def focus(self, iid=None):
        if iid is None: return self.now or ''
        self.now = iid
    # place
    def room(self): return max(1, (self.winfo_width() if self.flat else self.winfo_height()) - self.head)
    def total(self): return max(1, len(self.order) * self.pitch - self.gap)
    def scroll(self, off): self.off = max(0, min(round(off), self.total() - self.room())); self.scrolled(*self.yview()); self.later()
    def moved(self):
        if self.show is not None and self.room() > 1: iid, self.show = self.show, None; self.see(iid)
        self.scroll(self.off)
    def yview(self): return self.off / self.total(), min(1, (self.off + self.room()) / self.total())
    def yview_moveto(self, f): self.scroll(f * self.total())
    def see(self, iid):
        if self.room() < 2 * self.pitch and not self.flat or self.room() < 5: self.show = iid
        if iid not in self.rows: return
        a = self.order.index(iid) * self.pitch; b = a + self.pitch - self.gap; r = self.room()
        self.scroll(a - (r - self.pitch) // 2 if self.flat else a if a < self.off else b - r if b > self.off + r else self.off)
    def identify_row(self, at): i = (at - self.head + self.off) // self.pitch; return self.order[i] if at >= self.head and 0 <= i < len(self.order) else ''
    # mouse and keys
    def hover(self, iid):
        if iid != self.over: self.over = iid; self.later()
    def press(self, e):
        self.focus_set(); iid = self.identify_row(e.x if self.flat else e.y)
        if iid != '': self.focus(iid); self.selection_set(iid)
    def wheel(self, e): self.scroll(self.off - e.delta / 120 * self.pitch * (2 if self.flat else 1)); return 'break'
    def step(self, d):
        if self.order: i = min(max((self.order.index(self.chosen) if self.chosen is not None else -1) + d, 0), len(self.order) - 1); i = self.order[i]; self.focus(i); i != self.chosen and self.selection_set(i)
        return 'break'
    def dress(self, img):
        W, H = img.size; room = self.room(); n = self.pitch - self.gap; part = img.crop((0, self.head, W, H)) if self.head else img
        for i in range(self.off // self.pitch, min(len(self.order), (self.off + room) // self.pitch + 1)):
            iid = self.order[i]; a = i * self.pitch - self.off; self.draw(part, *((a, 0, n, H) if self.flat else (0, a, W, n)), self.rows[iid], iid == self.chosen, iid == self.over, iid)
        if self.head: img.paste(part, (0, self.head)); self.heading(img)
        if self.words and not self.order: l = wrap(self.words, W - px(40), 14); [write(img, W // 2, (H + self.head) // 2 + round((i - (len(l) - 1) / 2) * px(21)), t, 14, 500, MUTED, 'mm') for i, t in enumerate(l)]
    def heading(self, img): pass


class Table(Rows):
    """columns: (name, width, grows)"""
    def __init__(self, master, columns): self.columns = columns; super().__init__(master, self.line, 32, 2, h=120); self.head = px(30)
    def places(self, w):
        fix = sum(px(c[1]) for c in self.columns); more = max(0, w - fix) / max(1, sum(c[1] for c in self.columns if c[2])); x = 0
        for name, b, grow in self.columns: b = px(b) + round(more * b if grow else 0); yield name, x + px(12), b - px(20); x += b
    def heading(self, img):
        for name, x, b in self.places(img.width): write(img, x, px(12), name, 12.5, 600, MUTED, room=b)
        box(img, 0, px(26), img.width, 1, 0, WHITE, .08)
    def line(self, img, x0, y, w, h, row, chosen, over, iid):
        if chosen or over: box(img, 0, y, w, h, px(10), ON if chosen else WHITE, .14 if chosen else .04, .35 if chosen and self.keys else 0, ON)
        bold = 'new' in row[1]
        for i, ((_, x, b), v) in enumerate(zip(self.places(w), row[0])): write(img, x, y + h // 2, v, 13, 650 if bold else 450, WHITE if bold or chosen or i < 1 else (205, 207, 211), room=b)


class Pages(Glass):
    """Pages on the same place, one is shown. The same calls as a ttk.Notebook. Tells <<NotebookTabChanged>>"""
    def __init__(self, master): super().__init__(master); self.state = {}; self.now = None; self.rowconfigure(0, weight=1); self.columnconfigure(0, weight=1); self.grid_propagate(False)
    def add(self, page): self.state[str(page)] = 'normal'; page.grid(row=0, column=0, sticky='nsew'); page.grid_remove(); self.now or self.select(page)
    def tab(self, page, what=None, state=None):
        if state: self.state[str(page)] = state
        return self.state[str(page)]
    def select(self, page=None):
        if page is None: return self.now
        if str(page) == self.now or self.state[str(page)] != 'normal': return
        if self.now: self.nametowidget(self.now).grid_remove()
        self.now = str(page); page.grid(); page.later(); self.tell('<<NotebookTabChanged>>')


# Windows
def dark(win):
    """The title bar in the colour of the window"""
    win.update_idletasks(); h = ctypes.c_void_p(int(win.frame(), 16)); f = ctypes.WinDLL('dwmapi').DwmSetWindowAttribute; f.argtypes = ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint; rgb = lambda c: c[0] | c[1] << 8 | c[2] << 16
    for n, v in ((20, 1), (35, rgb((22, 25, 28))), (36, rgb(MUTED)), (34, rgb((48, 51, 56)))): f(h, n, ctypes.byref(ctypes.c_int(v)), 4)          # older Windows says no, and nothing happens


KINDS = {'good': (ON, 'check'), 'info': (BLUE, 'i'), 'wait': (AMBER, '!'), 'error': (RED, 'cross')}
class Message(Glass):
    """What message() shows: a round picture and the title, then the parts. A line that starts with "1. " gets its number in a circle"""
    def __init__(self, master, kind, title, parts, room):
        super().__init__(master); self.kind, self.title, self.ops = kind, title, []; at = px(86); X = px(24); GREY = (205, 207, 211); add = lambda *a: self.ops.append(a)
        for p in parts:
            if p.files:
                for name, sub in p.files:
                    l = wrap(name, room - px(76), 14, 600); s = wrap(sub, room - px(76), 12.5) if sub else []; h = len(l) * px(20) + len(s) * px(18) + px(22); add('box', at, h); add('tile', at + h // 2); y = at + px(11)
                    for t in l: add('text', X + px(58), y + px(10), t, 14, 600, WHITE); y += px(20)
                    for t in s: add('text', X + px(58), y + px(9), t, 12.5, 500, MUTED); y += px(18)
                    at += h + px(8)
                at += px(8)
            if p.head: add('text', X, at + px(10), p.head, 14.5, 650, WHITE); at += px(27)
            for line in p.text.split('\n') if p.text else ():
                n = re.match(r'(\d)\. ', line); x = px(32) if n else 0
                if n: add('number', at + px(11), n[1]); line = line[3:]
                for t in wrap(line, room - x, 13.5): add('text', X + x, at + px(10), t, 13.5, 500, GREY); at += px(21)
                at += px(5) * bool(n)
            if p.names:
                l = wrap(p.names, room - px(28), 14, 600); h = max(len(l) * px(21) + px(20), px(46)); at += px(6); add('box', at, h)
                for i, t in enumerate(l): add('text', X + px(14), at + (h - len(l) * px(21)) // 2 + px(21) * i + px(10), t, 14, 600, ON)
                at += h
            at += px(16)
        self.ask(room + 2 * X, at)
    def dress(self, img):
        X = px(24); w = img.width - 2 * X; c, pic = KINDS[self.kind]; tile(img, X + px(20), px(42), px(34), c, pic, pic if pic in ICONS else None, light=True); write(img, X + px(56), px(42), self.title, 21, 600, room=w - px(56))
        for o, *a in self.ops:
            if o == 'box': box(img, X, a[0], w, a[1], px(13), WHITE, .045, .07)
            elif o == 'tile': tile(img, X + px(29), a[0], px(30), ON, name='files')
            elif o == 'number': box(img, X, a[0] - px(11), px(22), px(22), px(11), ON, .15); write(img, X + px(11), a[0], a[1], 12.5, 700, ON, 'mm')
            else: x, y, t, size, weight, color = a; write(img, x, y, t, size, weight, color)


def flash(win):
    """The button in the taskbar blinks, without a sound"""
    class Info(ctypes.Structure): _fields_ = [('size', ctypes.c_uint), ('win', ctypes.c_void_p), ('how', ctypes.c_uint), ('times', ctypes.c_uint), ('speed', ctypes.c_uint)]
    i = Info(ctypes.sizeof(Info), int(win.frame(), 16), 14, 3, 0); ctypes.windll.user32.FlashWindowEx(ctypes.byref(i))          # 14 = the taskbar, until the window is opened


showing = None          # the message that is open now
def screen(win):
    """The free part of the screen on which the window is, without the taskbar: left, top, right, bottom. A second screen can be lower than the first."""
    u = ctypes.WinDLL('user32'); u.MonitorFromWindow.restype = ctypes.c_void_p; u.MonitorFromWindow.argtypes = ctypes.c_void_p, ctypes.c_uint; u.GetMonitorInfoW.argtypes = ctypes.c_void_p, ctypes.c_void_p; i = (ctypes.c_uint32 * 10)(40)
    return list((ctypes.c_int32 * 4).from_buffer(i, 20)) if u.GetMonitorInfoW(u.MonitorFromWindow(int(win.frame(), 16), 2), i) else [0, 0, win.winfo_screenwidth(), win.winfo_screenheight()]


def message(root, kind, title, parts, buttons=('OK',)):
    """A message in the look of the program, without a sound (User, 30 Dec 2026). It waits for an answer. parts: with .head .text .files .names, see work.Part. -> the text of the button; Enter is the first one, Escape too"""
    global showing
    ours = root.focus_displayof() is not None          # not while the user types in another program: a Space or Enter meant for Pro Tools would close it unread
    old = showing; win = showing = tk.Toplevel(root, bg=hexa(BASE)); win.withdraw(); win.title('Checkerboy'); win.resizable(False, False); viewable = root.winfo_viewable(); viewable and win.transient(root); said = [buttons[0]]
    def end(text=buttons[0]): said[0] = text; win.destroy()
    left, top, right, bottom = screen(root); tall = bottom - top - px(60)
    for room in (520, 700, 900):          # wider when it would be too high for the screen
        back = Back(win); back.pack(fill='both', expand=True); card = Card(back, light=KINDS[kind][0]); card.pack(fill='both', expand=True, padx=px(14), pady=px(14)); body = win.body = Message(card, kind, title, parts, px(room)); body.pack(); low = Glass(card); low.pack(fill='x', padx=px(24), pady=(px(2), px(20))); win.buttons = []
        for i, t in enumerate(buttons): b = Button(low, t, lambda t=t: end(t), main=not i); b.pack(side='right', padx=(px(8), 0)); win.buttons.append(b)
        win.update_idletasks(); w, h = win.winfo_reqwidth(), win.winfo_reqheight()
        if h <= tall or room == 900: break
        back.destroy()
    x, y = (root.winfo_rootx() + (root.winfo_width() - w) // 2, root.winfo_rooty() + (root.winfo_height() - h) // 2) if viewable else ((left + right - w) // 2, (top + bottom - h) // 2)
    win.geometry('%dx%d+%d+%d' % (w, h, max(left, min(x, right - w)), max(top, min(y, bottom - h - px(40))))); win.protocol('WM_DELETE_WINDOW', end); win.bind('<Escape>', lambda e: end())
    win.attributes('-alpha', 0); win.deiconify(); win.update_idletasks(); dark(win); back.paint(); win.attributes('-alpha', 1); win.lift(); win.grab_set(); b = win.buttons[0]; b.focus_force() if ours else (b.focus_set(), flash(root))
    front = root.bind('<FocusIn>', lambda e: win.winfo_exists() and (win.lift(), win.buttons[0].focus_force()), add='+')          # the main window waits: its keys go to the message
    try: root.wait_window(win)
    finally: showing = old; root.winfo_exists() and root.unbind('<FocusIn>', front)
    if root.winfo_exists() and viewable: root.focus_force()
    return said[0]


def sharp_icon(win, path):
    """The icon in exactly the sizes that Windows wants, so it is sharp on every screen"""
    u = ctypes.WinDLL('user32'); u.LoadImageW.restype = ctypes.c_void_p; u.LoadImageW.argtypes = ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_int, ctypes.c_int, ctypes.c_uint; u.SendMessageW.argtypes = ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p
    for big, m in ((0, 49), (1, 11)):         # small icon: SM_CXSMICON, big icon: SM_CXICON
        n = u.GetSystemMetrics(m); i = u.LoadImageW(None, path, 1, n, n, 0x10); i and u.SendMessageW(ctypes.c_void_p(int(win.frame(), 16)), 0x80, big, i)
