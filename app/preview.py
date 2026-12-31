"""The preview: one waveform for every microphone of a recording, to click and to scrub through. It only reads and plays. It sits at the bottom of the main window, or in a window of its own (User, 27 Dec 2026)."""
import os, threading, time, tkinter as tk
import sort_omf, ui, video, work
from tkinter import filedialog
from tracks import _order
from ui import Back, Button, Card, Glass, Switch, Text, px
N, BIT, WAIT, RATE = 1200, .12, 120, work.RATE          # points per waveform, seconds of sound for each step while scrubbing, milliseconds before it starts to read (while the user scrolls through the scenes it reads nothing)


class Waves(Glass):
    def __init__(self, master, paint, after): super().__init__(master, h=px(120)); self.dress, self.painted = paint, after; tk.Canvas.configure(self, takefocus=1)


class Screen(Glass):
    """The picture of the video, as big as it fits, on black"""
    def __init__(self, master): super().__init__(master, 1, 1, words=''); self.still = None; self.spot = self.create_image(0, 0)
    def dress(self, img): w, h = img.size; ui.box(img, 0, 0, w, h, px(8), (0, 0, 0), .55); self.own['words'] and ui.write(img, w // 2, h // 2, self.own['words'], 12.5, 500, ui.MUTED, 'mm', room=w - px(16))
    def painted(self): self.coords(self.spot, self.winfo_width() // 2, self.winfo_height() // 2); self.tag_raise(self.spot)
    def show(self, img, words=''):
        if img is None: self.still = None; self.itemconfigure(self.spot, image='')
        elif self.still and (self.still.width(), self.still.height()) == img.size: self.still.paste(img)
        else: self.still = ui.ImageTk.PhotoImage(img, master=self); self.itemconfigure(self.spot, image=self.still)
        self.configure(words=words)


class Preview:
    def __init__(self, app, dock):
        self.app = app; self.job = app.job; self.dock = dock; self.group = None; self.load = 0; self.playing = None; self.led = False; self.dragging = False; self.last = 0; self.px = px; self.frame = self.win = None; self.seen = None; self.full = tk.BooleanVar(app.root, False)
        self.build(app.memory.apart); self.timer = app.root.after(30, self.tick)

    def build(self, apart):
        """apart: in a window of its own"""
        root = self.app.root; self.win = tk.Toplevel(root, bg=ui.hexa(ui.BASE)) if apart else None; back = self.dock
        if apart: self.win.title('Preview'); self.win.transient(root); self.win.protocol('WM_DELETE_WINDOW', self.swap); self.win.minsize(px(720), px(280)); ui.dark(self.win); back = Back(self.win); back.pack(fill='both', expand=True)
        f = self.frame = Card(back, light=ui.BLUE); f.pack(fill='both', expand=True, padx=px(14) if apart else 0, pady=px(14) if apart else 0)
        top = self.top_row = Glass(f); top.pack(fill='x', padx=px(16), pady=(px(11), px(4))); self.button = Button(top, 'Play', self.toggle, main=True, icons={'Play': 'play', 'Stop': 'stop'}); self.button.pack(side='left')
        self.still = None; self.apart = Button(top, 'Back into the main window' if apart else 'Pop-up', self.swap, icon='back' if apart else 'pop', small=True); self.apart.pack(side='right')
        Switch(top, 'Show quiet mics bigger', self.full, self.draw, left=True, size=12.5).pack(side='right', padx=px(18)); self.name = Text(top, size=15, weight=600, fill=True); self.time = Text(top, size=12.5, color=ui.MUTED); self.time.pack(side='right', padx=px(6)); self.name.pack(side='left', padx=px(13), fill='x', expand=True)
        self.build_video(f, top)
        Text(f, 'Click: play from there.   Drag: scrub.   Space: play or stop.   ↑ ↓ other mic', size=12, color=ui.MUTED).pack(side='bottom', anchor='w', padx=px(18), pady=(px(1), px(7)))
        c = self.canvas = Waves(f, self.paint, self.needle); c.pack(fill='both', expand=True, padx=px(12))
        c.bind('<ButtonPress-1>', self.press); c.bind('<B1-Motion>', self.drag); c.bind('<ButtonRelease-1>', self.release)
        for key, g in (('<space>', self.toggle), ('<Up>', lambda: self.other(-1)), ('<Down>', lambda: self.other(1)), *((('<Escape>', self.swap),) if apart else ())): (self.win or c).bind(key, lambda e, g=g: (g(), 'break')[1])

    # the video (User, 30 Dec 2026)
    def build_video(self, f, top):
        """The picture at the right side of the waves, only when there is a video"""
        self.pane = p = Glass(f); p.pack_propagate(False); self.seen = None; low = Glass(p); low.pack(side='bottom', fill='x', pady=(px(5), px(8))); self.screen = Screen(p); self.screen.pack(fill='both', expand=True); self.screen.bind('<Configure>', lambda e: self.see(), add='+')
        self.other_video = Button(low, 'Other…', self.pick_video, small=True); self.other_video.pack(side='right'); self.steps = []
        for text, by, icon in (('+1 s', None, None), ('later', -1, 'right'), ('sooner', 1, 'left'), ('-1 s', None, None)):          # "right" shows the next picture at the same place, so the video starts one frame sooner
            b = Button(low, text.replace('-', '−'), lambda text=text, by=by: self.shift(by or (-1 if text[0] == '+' else 1) * round(self.app.film.fps)), icons=icon and {text: icon}, small=True); self.steps.append(b)
        self.says = Text(low, size=12, color=ui.MUTED, wrap=True); self.says.pack(side='left', fill='x', expand=True)
        self.add_video = Button(top, 'Video…', self.pick_video, small=True); f.bind('<Configure>', lambda e: self.room(e.width, e.height), add='+')

    def room(self, w, h):
        """The picture keeps the height, the waves get at least 55 % of the width"""
        self.pane.ask(w=round(min((h - px(100)) * 16 / 9, .45 * w)))

    def shift(self, frames): self.app.quiet(); self.app.film.move(frames)
    def pick_video(self):
        film = self.app.film
        if not film: return
        self.app.quiet(); near = film.path or video.folder_of(self.job.source); p = filedialog.askopenfilename(parent=self.win or self.app.root, title='Choose the video', filetypes=[('Video', ' '.join('*' + k for k in video.KINDS)), ('All files', '*.*')], initialdir=os.path.dirname(near) if film.path else near)
        if p: self.app.choose_video(os.path.normpath(p))

    def watch(self):
        """Shows what the video thread has made since the last time"""
        film = self.app.film; look = film and (film, film.state, film.text, film.note, film.path); shown = film and film.shown
        if look != self.seen:
            self.seen = look; there = bool(film and film.path)
            if there != bool(self.pane.winfo_manager()):
                if there: self.pane.pack(side='right', fill='y', padx=(0, px(16)), after=self.top_row); self.add_video.pack_forget(); self.draw()
                else: self.pane.pack_forget()
                self.app.share()
            if film and not there and film.state != 'looking': self.add_video.pack(side='right', padx=(0, px(8)), after=self.apart)
            if there:
                self.says.configure(text='. '.join(filter(None, (film.text, film.note))), color=ui.ON if film.state == 'sure' and '. But' not in film.text else ui.AMBER if film.state in ('check', 'lost', 'fault') else ui.MUTED)
                for b in self.steps: b.pack_forget()
                many = film.state in ('check', 'hand', 'lost')
                if many or film.state == 'sure':
                    for b in self.steps if many else self.steps[1:3]: b.pack(side='right', padx=(0, px(5)))
                self.screen.show(None, 'Looking for the start…' if film.state == 'looking' else '') if film.start is None else None
                self.see()
        if film and film.path and shown and shown is not self.still: self.still = shown; self.screen.show(*shown[1:])

    def see(self):
        """Tells the video thread which picture belongs to the red line"""
        film = self.app.film; s = self.screen
        if film and film.path and self.group and s.winfo_width() > 9: film.want(self.at + (RATE // 50 if self.playing else 0), (s.winfo_width(), s.winfo_height()))         # the picture needs a moment to appear

    def swap(self):
        """From the main window to its own window, or back. Everything that is shown stays."""
        self.app.quiet(); self.unbuild(); self.app.memory.apart = apart = not self.app.memory.apart; self.build(apart); self.app.dock_shown()
        if apart: self.app.place_window(self.win)
        if self.group: self.title(); self.draw()

    def unbuild(self):
        if self.win: self.app.place = self.win.geometry()
        self.frame.destroy(); self.win and self.win.destroy(); self.frame = self.win = None

    # what is shown
    def open(self, group, clip=None):
        """clip: the clicked one; its microphone is chosen and its time is marked"""
        if group is self.group and clip == self.clip: return
        new = group is not self.group; self.clip = clip; tracks = sorted({c.track for c in group['clips']}, key=_order)
        if new or clip and clip.track != self.track or clip and not clip.start <= self.at < clip.end: self.app.quiet()
        if new:
            self.group = group; self.tracks = tracks; self.start, self.end = group['start'], group['end']; self.waves = {}; self.sounds = {}; self.gain = None; self.load += 1
            self.app.root.after(WAIT, self.begin, self.load, group, tracks)
        kept = [t for t in tracks if any(c.track == t and c not in self.job.left_out for c in group['clips'])]
        if clip: self.track, self.at = clip.track, clip.start
        elif new: self.track, self.at = (kept or tracks)[0], self.start
        self.mics = {t: group['mics'][t] + 1 for t in kept} if work.what(group) == 'recorder' else {}
        self.title(); self.draw()

    def title(self): self.name.configure(text='%s      scene %d' % (self.group['rec'], self.group['scene']))
    def begin(self, load, *a):
        if load == self.load and self.alive(): threading.Thread(target=self.read, args=(load, *a), daemon=True).start()

    def read(self, load, group, tracks):
        """Beside the window: all waveforms, one microphone after the other"""
        try:
            for t in tracks:
                if load != self.load: return
                self.app.q.put(('wave', (self, load, t, work.peaks(work.mic_values(self.job, group, t), N))))
        except Exception as e: self.app.q.put(('wave', (self, load, None, e)))

    def got(self, load, track, wave):
        if load != self.load or not self.alive(): return
        if track is None: self.name.configure(text='The audio of this recording could not be read: %s' % (work.explain(wave) or wave)); return
        self.waves[track] = wave
        if len(self.waves) == len(self.tracks): self.gain = work.gain_for(max(self.top(t) for t in self.tracks))
        self.draw()

    def top(self, t): return max(max(abs(a), abs(b)) for a, b in self.waves[t])
    def alive(self): return self.frame is not None and bool(self.frame.winfo_exists())

    # drawing
    def area(self):
        """-> left end, width, height of one microphone"""
        left = px(172); w = max(self.canvas.winfo_width(), px(400)); return left, w - left - px(14), max(px(8), self.canvas.winfo_height() / max(1, len(self.tracks)))
    def x(self, at): left, w, _ = self.area(); return left + (at - self.start) * w / (self.end - self.start)
    def draw(self): self.group and self.canvas.later()

    def paint(self, img):
        """One waveform under the other. Each bar holds the loudest place of its time, so a short sound is never lost."""
        if not self.group: return
        left, w, h = self.area(); loud = max((self.top(t) for t in self.waves), default=0); to = self.app.goes; mark = lambda n: self.app.boom_mark(work.series(self.group['rec']), n).replace('   ', '  '); step = max(2, px(3)); wide = max(1, px(2)); n = int(w // step); d = ui.ImageDraw.Draw(img)
        for i, t in enumerate(self.tracks):
            y = round(i * h); H = round(h) - min(px(4), round(h / 6)); on = t == self.track; mid = y + H // 2; clips = [k for k in self.group['clips'] if k.track == t]
            if on: ui.box(img, 0, y, img.width, H, px(12), ui.ON, .07)
            for k in clips: a = round(self.x(k.start)); ui.box(img, a, y + px(2), max(1, round(self.x(k.end)) - a), H - 2 * px(2), px(8), ui.WHITE, .03, .5 if k == self.clip else 0, ui.ON)
            goes = ', '.join(sorted({to[k] for k in clips})); label = 'Mic %d%s' % (self.mics[t], mark(self.mics[t] - 1)) if t in self.mics else t
            sub = '%s → %s' % (t, goes) if goes != sort_omf.LEFT_OUT else t + (', no signal, left out' if all(k[:3] in self.job.flat for k in clips) else ', left out'); ink = ui.ON if on else ui.WHITE; room = left - px(20)
            if H >= px(34): ui.write(img, px(13), mid - px(8), label, 13.5, 600, ink, room=room); ui.write(img, px(13), mid + px(9), sub, 12, 500, ui.MUTED, room=room)
            else: z = max(8, min(13, H / ui.S * .75)); a = ui.write(img, px(13), mid, label, z, 600, ink, room=room) + px(10); room - a > px(24) and ui.write(img, px(13) + a, mid, sub if goes == sort_omf.LEFT_OUT else '→ ' + goes, z, 500, ui.MUTED, room=room - a)          # many mics or a small window: one line
            if t not in self.waves: ui.write(img, left + px(10), mid, 'reading…', 12.5, 500, ui.MUTED); continue
            top = self.top(t) if self.full.get() else loud; z = (H / 2 - px(3)) / top if top else 0; W = self.waves[t]; color = ui.ON if on else ui.WAVE
            for j in range(n):
                part = W[j * N // n:max(j * N // n + 1, (j + 1) * N // n)]; u, v = mid - max(p[1] for p in part) * z, mid - min(p[0] for p in part) * z; x = left + j * step; d.rectangle((x, min(u, mid - 1), x + wide - 1, max(v, mid)), fill=color)

    def needle(self):
        """The red line, with a soft light"""
        if not self.group: return
        self.see(); c = self.canvas; x = round(self.x(self.at)); h = max(4, round(self.area()[2] * len(self.tracks)) - px(4)); s = (self.at - self.start) / RATE
        if getattr(c, 'light', (0,))[0] != h:
            w = px(26); m = ui.Image.new('L', (w, h)); g = ui.Image.linear_gradient('L').rotate(90).resize((w // 2, h)); m.paste(g, (0, 0)); m.paste(ui.ImageOps.mirror(g), (w - w // 2, 0)); m = m.point(lambda v: round((v / 255) ** 3 * 90)); img = ui.Image.new('RGBA', (w, h), ui.NEEDLE); img.putalpha(m); c.light = h, ui.ImageTk.PhotoImage(img, master=c); c.delete('needle', 'light')
        if not c.find_withtag('needle'): r = px(4); c.create_image(x, 0, image=c.light[1], anchor='n', tags='light'); c.create_line(x, 0, x, h, fill=ui.hexa(ui.NEEDLE), width=max(1, px(2)), tags='needle'); c.create_oval(x - r, -r, x + r, r, fill=ui.hexa(ui.NEEDLE), outline='', tags='light')
        d = x - c.coords('needle')[0]; c.move('needle', d, 0); c.move('light', d, 0); self.time.configure(text='%s    %.1f of %.1f s' % (sort_omf.tc(self.at, self.job.start, self.job.fps), s, (self.end - self.start) / RATE))

    # sound
    def play(self, seconds=None):
        if self.gain is None or self.at >= self.end: return
        t = self.track
        if t not in self.sounds: self.sounds[t] = work.sound(work.mic_values(self.job, self.group, t), self.gain)
        a = self.at - self.start; d = self.sounds[t][2 * a:2 * (a + int(seconds * RATE)) if seconds else None]; self.app.sing(d)
        if not seconds: self.playing = (time.perf_counter(), self.at, self.end); self.button.configure(text='Stop')

    def follow(self, group, track, start, stop):
        """The main window plays this piece: the red line moves along (User, 27 Dec 2026)"""
        if group is not self.group or track not in self.tracks: return
        new = track != self.track; self.track, self.at = track, start; self.playing = (time.perf_counter(), start, stop); self.led = True; self.button.configure(text='Stop'); self.draw() if new else self.needle()

    def safe(self, *a): self.app.guard(lambda: self.play(*a), lambda x: None)
    def halt(self):
        """The sound stopped, here or in the main window"""
        if self.playing: self.at = self.now(); self.playing = None; self.led = False; self.button.configure(text='Play')
    def now(self): return min(self.playing[2], self.playing[1] + int((time.perf_counter() - self.playing[0]) * RATE))

    def toggle(self):
        if self.playing: return self.app.quiet()
        if self.at >= self.end - RATE // 25: self.at = self.start
        self.safe()

    def other(self, d):
        i = self.tracks.index(self.track) + d
        if not 0 <= i < len(self.tracks): return
        again = self.playing; self.app.quiet(); self.track = self.tracks[i]; self.draw(); self.app.picked(self.group, self.track)
        if again: self.safe()

    def tick(self):
        if self.playing:
            self.at = self.now()
            if self.at >= self.playing[2]: self.app.quiet()
            self.needle()
        self.watch(); self.timer = self.app.root.after(15 if self.playing and self.app.film else 30, self.tick)

    # mouse
    def point(self, e):
        left, w, h = self.area(); self.at = self.start + int(min(max((e.x - left) / w, 0), .9999) * (self.end - self.start)); i = min(max(int(e.y // h), 0), len(self.tracks) - 1)
        if not self.dragging and self.tracks[i] != self.track: self.track = self.tracks[i]; self.draw(); self.app.picked(self.group, self.track)          # while dragging the microphone stays the same
        self.needle()
    def press(self, e): self.canvas.focus_set(); self.app.quiet(); self.dragging = False; self.point(e); self.from_ = e.x
    def drag(self, e):
        if not self.dragging and abs(e.x - self.from_) < self.px(3): return
        self.dragging = True; self.point(e)
        if time.perf_counter() - self.last > .08: self.last = time.perf_counter(); self.safe(BIT)
    def release(self, e):
        if not self.dragging: self.safe()
        self.dragging = False

    def close(self):
        if not self.frame: return
        self.app.quiet(); self.load += 1; self.app.root.after_cancel(self.timer); self.unbuild(); self.app.preview = None
