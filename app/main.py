"""The window of Checkerboy. The work itself is in work.py."""
import ctypes, os, queue, shutil, sys, tempfile, threading, time, traceback
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tkinter as tk
from tkinter import filedialog
import winsound
import drop, work, beside, sort_omf, rates, preview, ui, video      # work first: it knows where the other parts are
from ui import Back, Bar, Button, Card, Choice, Dot, Field, Glass, Loading, Nav, Pages, Rows, Switch, Table, Text, px

HOME = os.path.join(os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'), 'Clip Sorter')      # the first name of the program: the user's choices are saved here
ICO = os.path.join(work.HERE, 'checkerboy.ico')
SHOW = ('Please check', 'Left out', 'Marked by you', 'All clips')
MARKS = {'Dialogue': 'voice', 'SFX': 'effect', 'Foley': 'foley', 'Music': 'music'}          # what the user can say about a clip (30 Dec 2026)
WHOLE, PART = 'Complete recordings', 'With handles'
KINDS = 'OMF', 'AAF'
COLORS = (ui.BLUE, ui.TEAL, ui.RED, ui.AMBER, ui.VIOLET, ui.SLATE)
HELP = (('Choose the OMF or AAF', 'The audio can be inside it (embedded), or in the folder "Audio Files" beside it.'), ('Click "Read and sort"', 'The program finds out what each clip is, and suggests the scenes from the names.'),
        ('Look at the scenes and the booms', 'One choice counts for all takes of a recording.'), ('Save the new file', 'Your original files are never changed.'))
FULL = 450          # ms that the last bar gets to fill up before the page changes
NOTHING = 'Nothing to check. Choose "All clips" to see everything.', 'Nothing was left out.', 'You have not marked any clips.', 'There are no clips in this file.'


class Side(Glass):
    """The left side: the logo, the pages, and what is open now"""
    def __init__(self, master): super().__init__(master, px(250), omf='', template='', word='', kind='plain')
    def dress(self, img):
        w, h = img.size; ui.box(img, 0, 0, w, h, 0, ui.WHITE, .025); ui.box(img, w - 1, 0, 1, h, 0, ui.WHITE, .08); ui.logo(img, px(41), px(42), px(34)); ui.write(img, px(72), px(42), 'Checkerboy', 17, 700)
        x, b, t = px(16), w - 2 * px(16), px(148); y = h - px(24) - t; box = img.crop((x, y, x + b, y + t)); under = box.copy(); box.paste(ui.GLASS, (0, 0, b, t)); ui.glow(box, 0, t, .9 * b, .9 * t, (100, 140, 200), (0, .16), (1, 0)); box.paste(under, (0, 0), ui.ImageChops.invert(ui.mask(b, t, px(18)))); ui.box(box, 0, 0, b, t, px(18), ui.GLASS, 0, .08)
        for i, (name, v) in enumerate((('From the editor', self.own['omf'] or 'No file yet'), ('Template', self.own['template']))): ui.write(box, px(16), px(24) + i * px(47), name, 12, 500, ui.MUTED); ui.write(box, px(16), px(43) + i * px(47), v, 14, 600, room=b - px(30), middle=True)
        word = self.own['word']; k = ui.wide(word, 12, 600) + px(22); ui.pill(box, px(14) + k, px(122), word, self.own['kind']); img.paste(box, (x, y))


class Zone(Card):
    """The big place for the OMF or AAF. A click anywhere on it chooses the file"""
    def dress(self, img): super().dress(img); w, h = img.size; e = px(14); ui.dashes(img, e, e, w - 2 * e, h - 2 * e, px(12), ui.WHITE, .16)


class App:
    def __init__(self, root, home=HOME):
        self.root = root; self.home = home; self.memory = work.Memory(os.path.join(home, 'settings.json')); self.q = queue.Queue(); self.busy = False; self.waiting = []
        self.job = self.keep = None; self.rows = []; self.boom = {}; self.recs = {}; self.sound = self.film = None; self.temp = tempfile.mkdtemp(prefix='checkerboy-'); self.n = 0; self.saved = None; self.preview = None; self.place = None; self.goes = {}; self.loading = False; self.edits = {}; self.ends = 0; self.count_of = {}; self.shown_rec = None; self.low = None; self.second_program = None; self.closed = False
        self.path = {'omf': '', 'template': self.memory.template}          # no markers from Pro Tools any more (User, 30 Dec 2026)
        ui.start(root); self.px = px; root.title('Checkerboy'); root.protocol('WM_DELETE_WINDOW', self.close); self.build()
        root.update_idletasks(); self.hwnd = root.winfo_id(); drop.accept(self.hwnd, lambda paths, y: self.q.put(('drop', (paths, y))), lambda paths: self.q.put(('later', paths))); self.refresh(); self.poll()

    # looks
    def table(self, parent, columns):
        f = Glass(parent); t = Table(f, columns); y = Bar(f, t); t.grid(row=0, column=0, sticky='nsew'); y.grid(row=0, column=1, sticky='ns', padx=(px(4), 0), pady=(px(30), 0)); f.rowconfigure(0, weight=1); f.columnconfigure(0, weight=1); return f, t

    def build(self):
        back = self.back = Back(self.root); back.pack(fill='both', expand=True); back.columnconfigure(1, weight=1); back.rowconfigure(0, weight=1); back.grid_propagate(False)
        side = self.side = Side(back); side.grid(row=0, column=0, sticky='ns'); side.pack_propagate(False); self.nav = {}
        m = self.m = Glass(back); m.grid(row=0, column=1, sticky='nsew', padx=px(30), pady=(px(20), px(12))); m.columnconfigure(0, weight=1); m.rowconfigure(1, weight=1); m.grid_propagate(False)
        head = Glass(m); head.grid(row=0, column=0, sticky='ew', pady=(0, px(12))); self.title = Text(head, size=30, weight=500, fill=True); self.title.pack(fill='x'); self.sub = Text(head, size=14.5, color=ui.MUTED, fill=True); self.sub.pack(fill='x')
        self.tabs = Pages(m); self.tabs.grid(row=1, column=0, sticky='nsew'); self.dock = Glass(m, h=270); self.wanted = None; self.dock.pack_propagate(False)
        self.hint = Card(self.dock); t = Text(self.hint, 'Preview: click a recording or a clip to see all its mics here.', color=ui.MUTED, anchor='center'); t.pack(expand=True)
        self.build_files(); self.build_scenes(); self.build_boom(); self.build_clips(); self.build_save(); self.names = {str(self.file_tab): ('Your files', 'Choose them here, or drop them anywhere on this window'), str(self.scene_tab): ('Scenes', 'A suggestion from the recording names. Only rows with a question mark are doubtful'),
            str(self.boom_tab): ('Choose the boom', 'One choice counts for all takes of a recording'), str(self.clip_tab): ('Clips', 'First you see only the clips with a question. Say what a clip is, and it goes on the right track')}
        for i, (page, text, pic) in enumerate(((self.file_tab, 'Files', 'files'), (self.scene_tab, 'Scenes', 'scenes'), (self.boom_tab, 'Boom', 'boom'), (self.clip_tab, 'Clips', 'clips'))):
            n = self.nav[str(page)] = Nav(side, text, pic, lambda page=page: self.tabs.select(page)); n.pack(padx=px(16), pady=(px(84) if i == 0 else 0, px(6)))
        self.tabs.bind('<<NotebookTabChanged>>', lambda e: self.turned()); self.turned()
        m.bind('<Motion>', lambda e: m.configure(cursor='sb_v_double_arrow' if self.in_gap(e.y) else '')); m.bind('<ButtonPress-1>', lambda e: setattr(self, 'low', e.y_root + self.dock.winfo_height() if self.in_gap(e.y) else None)); m.bind('<B1-Motion>', self.drag_dock); m.bind('<Configure>', lambda e: self.share(), add='+')

    def in_gap(self, y): return self.dock.winfo_manager() == 'grid' and self.tabs.winfo_y() + self.tabs.winfo_height() <= y < self.dock.winfo_y()
    def drag_dock(self, e):
        """The space between the lists and the preview can be dragged"""
        if self.low is not None: self.wanted = self.low - e.y_root; self.share()
    def share(self):
        """The lists always keep enough room, also in a small window. The preview gets the rest, or as much as the user dragged"""
        if self.dock.winfo_manager() != 'grid': return
        rest = sum(w.winfo_reqheight() + sum(p if isinstance(p, tuple) else (p, p)) for w in self.m.grid_slaves() if w not in (self.tabs, self.dock) for p in (w.grid_info()['pady'],)); room = self.m.winfo_height() - rest - px(14)
        h = max(px(170), min(self.wanted or max(px(270), room * (46 if self.film and self.film.path else 34) // 100), room - px(350)))
        if h != self.dock.winfo_reqheight(): self.dock.ask(h=h)

    def turned(self):
        """Another page is shown"""
        now = self.tabs.select()
        for k, n in self.nav.items(): n.configure(now=k == now)
        self.title.configure(text=self.names[now][0]); self.sub.configure(text=self.names[now][1]); self.dock_shown()
        if now == str(self.boom_tab): self.preview_mic()

    def build_files(self):
        f = self.file_tab = Glass(self.tabs); self.tabs.add(f); f.rowconfigure(0, weight=1); f.columnconfigure(0, weight=3, uniform='files'); f.columnconfigure(1, weight=2, uniform='files'); self.show = {}; self.pick = {}        # the first row takes all the room that is left (User, 30 Dec 2026)
        z = self.zone = Zone(f, light=ui.BLUE); z.grid(row=0, column=0, sticky='nsew', padx=(0, px(14))); z.grid_propagate(False); z.columnconfigure(0, weight=1); [z.rowconfigure(r, weight=1) for r in (0, 5)]
        i = self.zone_pic = Glass(z, px(166), px(166)); i.dress = lambda img: ui.tile(img, img.width // 2, img.height // 2, px(70), ui.ON, name='files', light=True); i.grid(row=1, column=0)
        self.zone_name = Text(z, size=20, weight=600, fill=True, middle=True, anchor='center'); self.zone_name.grid(row=2, column=0, sticky='ew', padx=px(36)); self.show['omf'] = Text(z, size=13, color=ui.MUTED, fill=True, middle=True, anchor='center'); self.show['omf'].grid(row=3, column=0, sticky='ew', padx=px(36), pady=(px(2), px(18)))
        self.pick['omf'] = Button(z, 'Choose…', lambda: self.choose('omf')); self.pick['omf'].grid(row=4, column=0, pady=(0, px(6)))
        for w in (z, i, self.zone_name, self.show['omf']): w.bind('<ButtonRelease-1>', lambda e: self.busy or self.choose('omf')); w.configure(cursor='hand2')
        e = self.empty = Card(f); e.columnconfigure(1, weight=1); e.grid(row=0, column=1, sticky='nsew'); e.grid_propagate(False)
        for i, (name, words) in enumerate(HELP):          # the four steps share the height
            e.rowconfigure(i + 1, weight=1); n = Glass(e, px(34), px(34)); n.dress = lambda img, t=str(i + 1): (ui.box(img, 0, 0, *img.size, px(17), ui.ON, .15), ui.write(img, img.width // 2, img.height // 2, t, 14.5, 700, ui.ON, 'mm')); n.grid(row=i + 1, column=0, padx=(px(24), px(16)))
            t = Glass(e); t.grid(row=i + 1, column=1, sticky='ew', padx=(0, px(22))); Text(t, name, size=15, weight=600, fill=True).pack(fill='x'); Text(t, words, size=13, color=ui.MUTED, wrap=True).pack(fill='x')
        for r in (0, 5): e.rowconfigure(r, minsize=px(10))
        c = Card(f); c.grid(row=1, column=0, columnspan=2, sticky='ew', pady=(px(14), 0)); c.columnconfigure(1, weight=1)
        c.rowconfigure(0, minsize=px(74)); i = Glass(c, px(44), px(44)); i.dress = lambda img: ui.tile(img, img.width // 2, img.height // 2, px(34), ui.TEAL, name='template'); i.grid(row=0, column=0, padx=(px(16), px(12)))         # .ptxt, or a text export
        t = Glass(c); t.grid(row=0, column=1, sticky='ew'); Text(t, 'Your template', weight=600, fill=True).pack(fill='x'); self.show['template'] = Text(t, size=13, color=ui.MUTED, fill=True, middle=True); self.show['template'].pack(fill='x')
        self.pick['template'] = Button(c, 'Choose…', lambda: self.choose('template')); self.pick['template'].grid(row=0, column=2, padx=(px(8), px(18)))
        c = Card(f); c.grid(row=2, column=0, columnspan=2, sticky='ew', pady=(px(14), 0)); self.second = tk.BooleanVar(self.root, self.memory.second); c.columnconfigure(1, weight=1)
        self.split_box = Switch(c, 'Second file for extra mics', self.second, self.set_second); self.split_box.grid(row=0, column=0, sticky='w', padx=px(18), pady=px(18)); Text(c, "Mics that don't fit in your template", size=13, color=ui.MUTED, fill=True).grid(row=0, column=1, sticky='ew')
        self.go = Button(c, 'Read and sort', self.start, main=True); self.go.grid(row=0, column=2, padx=px(18))
        s = self.steps = Card(f, light=ui.BLUE); s.columnconfigure(2, weight=1); s.columnconfigure(1, minsize=max(ui.wide(n, 14, 650) for n in work.STEPS) + px(4)); self.step_rows = []; self.percent = None; s.grid(row=0, column=0, columnspan=2, sticky='nsew'); s.grid_propagate(False); s.grid_remove()
        for i, name in enumerate(work.STEPS):          # one loading bar for each step of reading
            a = Text(s, name); b = Loading(s, h=36, thick=11, follow=lambda v, i=i: self.count_up(i, v)); c = Text(s, size=13, color=ui.MUTED, fill=True, width=140); d = Dot(s, str(i + 1)); self.step_rows.append((a, b, c, d)); s.rowconfigure(i + 1, weight=1)
            d.grid(row=i + 1, column=0, padx=(px(18), px(10))); a.grid(row=i + 1, column=1, sticky='w'); b.grid(row=i + 1, column=2, sticky='ew', padx=px(14)); c.grid(row=i + 1, column=3, padx=(0, px(16)))
        for r in (0, len(work.STEPS) + 1): s.rowconfigure(r, minsize=px(14))

    def build_scenes(self):
        f = self.scene_tab = Card(self.tabs); self.tabs.add(f); f.columnconfigure(0, weight=1); f.rowconfigure(0, weight=1)
        a, self.moments = self.table(f, (('Start', 105, False), ('Scene', 140, False), ('Goes to', 90, False), ('Recording', 420, True))); a.grid(row=0, column=0, sticky='nsew', padx=px(12), pady=(px(12), 0))
        low = Glass(f); low.grid(row=1, column=0, sticky='ew', padx=px(16), pady=px(12)); self.split = Button(low, 'New scene starts here', lambda: self.edit_scene(True)); self.split.pack(side='left')
        self.join = Button(low, 'Same scene as before', lambda: self.edit_scene(False)); self.join.pack(side='left', padx=px(8)); Text(low, 'Is one wrong? Choose the row, then click.', size=12.5, color=ui.MUTED).pack(side='left', padx=px(8))
        self.moments.words = 'No dialogue was found, so there are no scenes. All sounds are under "Clips".'; self.moments.bind('<<TreeviewSelect>>', lambda e: self.open_moment()); self.moments.bind('<space>', lambda e: self.toggle(lambda: self.preview and self.preview.toggle()))

    def build_boom(self):
        f = self.boom_tab = Glass(self.tabs); self.tabs.add(f); f.rowconfigure(1, weight=1); f.columnconfigure(0, weight=20, uniform='boom'); f.columnconfigure(1, weight=25, uniform='boom')
        c = Card(f); c.grid(row=0, column=0, columnspan=2, sticky='ew', pady=(0, px(14))); top = Glass(c); top.pack(fill='x', padx=px(16), pady=(px(12), 0))
        self.of_rec = Text(top, 'Scenes', size=15, weight=600); self.of_rec.pack(side='left'); self.where = Text(top, size=12.5, color=ui.MUTED); self.where.pack(side='left', padx=px(10))
        self.next = Button(top, 'Next', lambda: self.move(1), icons={'Next': 'right'}); self.next.pack(side='right'); self.prev = Button(top, 'Previous', lambda: self.move(-1), icons={'Previous': 'left'}); self.prev.pack(side='right', padx=px(8)); Text(top, 'Space plays.  ↑ ↓ other mic.  ← → other scene, hold it to go fast', size=12.5, color=ui.MUTED).pack(side='right', padx=px(6))
        self.takes = Rows(c, self.scene_face, 98, 7, flat=True, h=50); self.takes.pack(fill='x', padx=px(16), pady=(px(10), 0)); Bar(c, self.takes, flat=True).pack(fill='x', padx=px(16), pady=(px(7), px(9)))
        def panel(col, name, face, pad):
            c = Card(f); c.grid(row=1, column=col, sticky='nsew', padx=pad); c.columnconfigure(0, weight=1); c.rowconfigure(1, weight=1); top = Glass(c); top.grid(row=0, column=0, columnspan=2, sticky='ew', padx=(px(18), px(14)), pady=(px(10), px(4))); Text(top, name, size=15, weight=600).pack(side='left', pady=px(4))
            r = Rows(c, face, 53, h=60); r.grid(row=1, column=0, sticky='nsew', padx=(px(12), 0), pady=(0, px(10))); b = Bar(c, r); b.grid(row=1, column=1, sticky='ns', padx=px(3), pady=(0, px(10))); return c, top, r
        _, _, self.rec = panel(0, 'Recordings', self.rec_face, (0, px(7))); c, top, self.mics = panel(1, 'Mics in this take', self.mic_face, (px(7), 0))
        self.stop1 = Button(top, 'Stop', lambda: (self.quiet(), self.to_mics()), icons={'Stop': 'stop'}); self.stop1.pack(side='right'); self.play = Button(top, 'Play', lambda: (self.play_mic(), self.to_mics()), icons={'Play': 'play'}); self.play.pack(side='right', padx=px(8)); Text(top, 'Loudest 5 seconds', size=12.5, color=ui.MUTED).pack(side='right')
        low = Glass(c); low.grid(row=2, column=0, columnspan=2, sticky='ew', padx=px(16), pady=(0, px(13)))
        self.this = Button(low, 'This is the boom', self.set_boom, main=True); self.this.pack(side='left'); self.also = Button(low, 'Second boom', self.second_boom); self.also.pack(side='left', padx=px(8)); self.none = Button(low, 'No boom', lambda: self.set_boom(None)); self.none.pack(side='left')
        self.rec.words = 'No dialogue recordings here, so there is no boom to choose.'; self.rec.bind('<<TreeviewSelect>>', lambda e: self.open_rec()); self.mics.bind('<<TreeviewSelect>>', lambda e: self.other_mic()); self.takes.bind('<<TreeviewSelect>>', lambda e: self.open_take())
        for t in (self.rec, self.takes, self.mics):
            t.bind('<ButtonRelease-1>', lambda e, t=t: t.identify_row(e.x if t.flat else e.y) and self.preview_mic()); t.bind('<space>', lambda e: self.toggle(self.play_mic))
            for key, d in (('<Left>', -1), ('<Right>', 1)): t.bind(key, lambda e, d=d: (self.move(d), 'break')[1])
        self.mics.bind('<Double-1>', lambda e: self.mics.identify_row(e.y) and self.play_mic())

    # how one row looks
    def scene_face(self, img, x, y, w, h, row, chosen, over, iid):
        ui.box(img, x, y, w, h, px(13), ui.ON if chosen else ui.WHITE, .15 if chosen else .08 if over else .045, .55 if chosen else 0, ui.ON); ui.write(img, x + px(11), y + px(17), 'Scene %s' % row[0][0], 14, 600, ui.ON if chosen else ui.WHITE, room=w - px(16)); ui.write(img, x + px(11), y + px(35), row[0][1], 11.5, 500, ui.MUTED, room=w - px(16))

    def face(self, img, y, w, h, row, color, text, title, sub, pills, chosen, over):
        """The round picture, two lines, and words at the right end"""
        if chosen:
            part = img.crop((0, y, w, y + h)); under = part.copy(); part.paste((34, 38, 43), (0, 0, w, h)); ui.glow(part, .08 * w, h, .6 * w, 1.9 * h, color, (0, .25), (1, .04)); part.paste(under, (0, 0), ui.ImageChops.invert(ui.mask(w, h, px(14)))); img.paste(part, (0, y))
        elif over: ui.box(img, 0, y, w, h, px(14), ui.WHITE, .04)
        ui.tile(img, px(30), y + h // 2, px(32), color, text, light=chosen); right = w - px(12)
        for t, kind in pills: right -= ui.pill(img, right, y + h // 2, t, kind, w // 2) + px(8)
        room = right - px(59); ui.write(img, px(59), y + h // 2 - px(9), title, 14, 600, room=room); ui.write(img, px(59), y + h // 2 + px(10), sub, 12.5, 500, ui.MUTED, room=room)

    def rec_face(self, img, x, y, w, h, row, chosen, over, iid):
        name, n, boom = row[0]; k = list(self.recs)[int(iid)]; b = self.booms_of(k); mine = k in self.boom; words = ' + '.join('Mic %d' % (x + 1) for x in b) or 'No boom'; t = len(self.recs[k])
        self.face(img, y, w, h, row, COLORS[int(iid) % len(COLORS)], n.split()[-1], name, '%s mic%s, %d take%s' % (n, 's' * (n != '1'), t, 's' * (t != 1)), [(words if mine else words + ', suggested', 'good' if mine and b else 'wait' if mine else 'plain')], chosen, over)

    def mic_face(self, img, x, y, w, h, row, chosen, over, iid):
        name, track, goes, flat = row[0]; words, _, mark = name.partition('   ● '); mark = mark.split('   ')[0]
        self.face(img, y, w, h, row, ui.ON if chosen else ui.SLATE, words.split()[1], words.split('   ')[0], '%s, no signal, left out' % track if flat else '%s, left out' % track if goes == sort_omf.LEFT_OUT else '%s goes to %s' % (track, goes), [({'boom': 'Boom', 'boom 2': 'Second boom'}[mark], 'good')] if mark else [], chosen, over)

    def build_clips(self):
        f = self.clip_tab = Card(self.tabs); self.tabs.add(f); f.columnconfigure(0, weight=1); f.rowconfigure(1, weight=1)
        top = Glass(f); top.grid(row=0, column=0, sticky='ew', padx=px(14), pady=(px(12), px(8))); self.what = Choice(top, SHOW); self.what.pack(side='left')
        self.count = Text(top, size=13, color=ui.MUTED); self.count.pack(side='left', padx=px(14)); self.stop2 = Button(top, 'Stop', self.quiet, icons={'Stop': 'stop'}); self.stop2.pack(side='right')
        self.playc = Button(top, 'Play', self.play_clip, icons={'Play': 'play'}); self.playc.pack(side='right', padx=px(8))
        a, self.list = self.table(f, (('Start', 105, False), ('Scene', 65, False), ('Clip', 210, True), ('From', 95, False), ('To', 95, False), ('Why', 330, True))); a.grid(row=1, column=0, sticky='nsew', padx=px(12))
        self.why = Text(f, size=13, color=ui.MUTED, wrap=True); self.why.grid(row=2, column=0, sticky='ew', padx=px(24), pady=(px(8), px(10)))
        low = Glass(f); low.grid(row=3, column=0, sticky='ew', padx=px(14), pady=(0, px(12))); Text(low, 'This is', weight=600).pack(side='left', padx=(px(10), px(12))); self.is_a = Choice(low, MARKS, ''); self.is_a.pack(side='left'); self.no_mark = Button(low, 'Let Checkerboy decide', lambda: self.mark(None), small=True); self.no_mark.pack(side='left', padx=px(12))
        self.counts_for = Text(low, size=13, color=ui.MUTED, fill=True); self.counts_for.pack(side='left', fill='x', expand=True); self.is_a.bind('<<Chosen>>', lambda e: self.mark(MARKS[self.is_a.get()]))
        self.what.bind('<<Chosen>>', lambda e: self.fill_clips()); self.list.bind('<<TreeviewSelect>>', lambda e: self.tell()); self.list.bind('<ButtonRelease-1>', lambda e: self.list.identify_row(e.y) and self.tell()); self.list.bind('<Double-1>', lambda e: self.list.identify_row(e.y) and self.play_clip())
        self.list.bind('<space>', lambda e: self.toggle(self.play_clip))

    def build_save(self):
        c = self.save_card = Card(self.m); c.grid(row=3, column=0, sticky='ew', pady=(px(14), 0)); self.inside = tk.BooleanVar(self.root, self.memory.inside)
        self.size_row = Glass(c); self.kind = Choice(self.size_row, KINDS, KINDS[self.memory.aaf]); self.size = Text(self.size_row, size=13, color=ui.MUTED); self.size.pack(side='left'); self.as_aaf = Button(self.size_row, 'Use AAF', lambda: (self.kind.set('AAF'), self.set_kind()), small=True); self.apart = Button(self.size_row, 'Use separate audio files', lambda: (self.inside.set(False), self.set_inside()), small=True); self.used = None, None, None       # first, so that it lies under the others
        self.inside_box = Switch(c, 'Embedded', self.inside, self.set_inside); self.inside_box.pack(side='left', padx=(px(18), px(20)), pady=px(17))
        self.save = Button(c, 'Save sorted file…', self.ask_save, main=True); self.save.pack(side='right', padx=(0, px(14)))
        h = self.handles = Glass(c); self.sort_of = Choice(h, (WHOLE, PART), PART if self.memory.short else WHOLE); self.sort_of.pack(side='left'); self.frames = tk.StringVar(self.root, str(self.memory.frames)); self.field = Field(h, self.frames); self.field.pack(side='left', padx=(px(12), px(8))); self.note = Text(h, size=13, color=ui.MUTED); self.note.pack(side='left')
        self.kind.bind('<<Chosen>>', lambda e: self.set_kind()); self.sort_of.bind('<<Chosen>>', lambda e: self.set_handles()); self.frames.trace_add('write', lambda *a: self.set_handles()); self.field.entry.bind('<Return>', lambda e: self.save.focus_set())
        low = Glass(self.m, h=px(24)); low.grid(row=4, column=0, sticky='ew', pady=(px(10), 0)); low.pack_propagate(False); self.progress = Loading(low, 180); self.status = Text(low, size=12.5, color=ui.MUTED, fill=True); self.status.pack(side='left', fill='x', expand=True)

    def aaf(self): return self.inside.get() and self.kind.get() == 'AAF'         # an AAF always has the audio inside
    def set_kind(self): self.memory.aaf = self.kind.get() == 'AAF'; self.show_size()

    # own handles in frames (User, 27 Dec 2026)
    def handle(self):
        """-> frames before and after each clip, None = complete recordings"""
        if self.sort_of.get() == WHOLE: return None
        if not self.frames.get(): raise work.Problem('Please type the handles in frames, for example 25.')
        return int(self.frames.get())

    def set_handles(self):
        part = self.sort_of.get() == PART; n = self.frames.get(); fps = self.job.fps if self.job else None; old = self.memory.short, self.memory.frames
        if part != old[0]: self.memory.short = part
        if n and int(n) != old[1]: self.memory.frames = int(n)
        self.field.configure(state='normal' if part and not self.busy else 'disabled'); self.note.configure(color=ui.MUTED if part else ui.FAINT, text='frames on each side' + (' = %.1f s' % (int(n) / fps) if n and fps else '')); self.show_size()

    # one embedded OMF never becomes several files; the size is known before saving (User, 27 Dec 2026)
    def show_size(self):
        """How big the embedded file becomes. Too big for an OMF: no saving, and what to do instead (User, 27 Dec 2026: separate audio files, or an embedded AAF)"""
        text = ''; big = False; inside = bool(self.inside.get() and self.job); aaf = self.aaf()
        if inside and (self.sort_of.get() == WHOLE or self.frames.get()):
            if self.used[0] is not self.rows or self.used[1] != aaf: self.used = self.rows, aaf, work.in_use(self.job, self.rows, self.second.get(), aaf)
            use = self.used[2]; l = work.embedded_sizes(self.job, use, self.handle()); big = not aaf and max(l, default=0) > work.LIMIT; two = len(l) > 1
            text = 'About %s' % work.gb(l[0]) + (', and %s for %s' % (work.gb(l[1]), work.in_second(work.new_tracks(self.job, self.rows)[1])[0]) if two else '') if l else ''
            if big: n = work.most_handles(self.job, use); text = 'Too big for one OMF: %s, limit %s.%s' % (work.over(max(l)), work.gb(work.LIMIT), '' if n is None else ' Handles of up to %d frames fit.' % n if n else ' Handles of 0 frames fit.')
        self.size.configure(text=text, color=ui.AMBER if big else ui.MUTED)
        for w in (self.kind, self.as_aaf, self.apart): w.pack_forget()
        if big: self.as_aaf.pack(side='left', padx=(px(14), 0)); self.apart.pack(side='left', padx=(px(8), 0))
        elif inside: self.kind.pack(side='left', padx=(0, px(14)), before=self.size)
        (self.size_row.pack(side='bottom', fill='x', padx=px(18), pady=(0, px(14)), before=self.inside_box) if inside else self.size_row.pack_forget())
        self.save.configure(state='normal' if self.job and not self.busy and not big else 'disabled')
        for w in (self.kind, self.as_aaf, self.apart): w.configure(state='disabled' if self.busy else 'normal')

    # state
    def template_text(self, path):
        """How many tracks the template has, so that the user sees that it was read"""
        if path not in self.count_of:
            try: self.count_of[path] = len(work.tracks_in(path))
            except (work.Problem, OSError): self.count_of[path] = 0
        n = self.count_of[path]; return 'built in, %d tracks' % n if os.path.abspath(path) == os.path.abspath(work.TEMPLATE) else path + ('   (%d tracks)' % n if n else '')

    def set_inside(self): self.memory.inside = self.inside.get(); self.refresh()

    def refresh(self):
        for k, l in self.show.items():
            v = self.path[k]; l.configure(text=self.template_text(v) if k == 'template' else os.path.dirname(v) or 'or click to choose it')
        self.zone_name.configure(text=os.path.basename(self.path['omf']) or 'Drop the OMF or AAF from the editor here')
        on = lambda w, yes: w.configure(state='normal' if yes else 'disabled'); free, job = not self.busy, self.job
        for w in (*self.pick.values(), self.split_box, self.inside_box, self.sort_of): on(w, free)
        drop.allow(self.hwnd, free)
        on(self.go, free and self.path['omf']); on(self.save, free and job); self.handles.pack(side='left') if self.inside.get() else self.handles.pack_forget(); self.set_handles()
        for w in (self.zone, self.empty, self.steps): (w.grid if (w is self.steps) == self.loading else w.grid_remove)()
        (self.save_card.grid if job else self.save_card.grid_remove)()
        if not job: self.tabs.select(self.file_tab)
        for page in (self.scene_tab, self.boom_tab, self.clip_tab): on(self.nav[str(page)], job and self.tabs.tab(page) == 'normal')
        name = lambda p: os.path.basename(p) if os.path.abspath(p) != os.path.abspath(work.TEMPLATE) else 'Built in'
        self.side.configure(omf=self.path['omf'] and name(self.path['omf']), template=name(self.path['template']), word='Reading…' if self.loading else 'Saving…' if self.busy else 'Read and sorted' if job else 'Ready to read' if self.path['omf'] else 'Waiting for files', kind='wait' if self.busy else 'good' if job or self.path['omf'] else 'plain'); self.counts(); job and self.show_mark()

    def counts(self):
        """The numbers beside the pages"""
        ask = sum(r.check and r.scene <= self.job.scenes and r.to != sort_omf.LEFT_OUT for r in self.rows) if self.job else 0
        for page, v in ((self.scene_tab, self.job and self.job.scenes), (self.boom_tab, self.job and len(self.recs)), (self.clip_tab, ask and '%d to check' % ask)): self.nav[str(page)].configure(count=str(v or ''))

    def choose(self, k):
        kinds = {'omf': [('OMF or AAF', '*.omf *.aaf')], 'template': [('Pro Tools template, or a text export of it', '*.ptxt *.ptx *.txt')]}[k]
        near = self.path[k] or self.path['omf']; p = filedialog.askopenfilename(parent=self.root, filetypes=kinds, initialdir=os.path.dirname(near) if near else None)
        if not p: return
        try: k == 'template' and work.tracks_in(p)
        except (work.Problem, OSError) as e: return self.error(work.explain(e))
        self.set_path(k, os.path.normpath(p))

    def set_path(self, k, p):
        self.path[k] = p; self.count_of = {}; self.no_preview(); self.no_video(); self.quiet(); self.job = None; self.say('')
        if k == 'template': self.memory.template = p
        self.refresh()

    def set_second(self):
        self.memory.second = self.second.get()
        if self.job and not self.busy: self.sort(); self.fill_scenes()

    def dropped(self, paths, y=None):
        """Files dropped onto the window, or onto the icon of the program (then without y)"""
        if self.busy or not paths or not self.free(): return
        if self.root.winfo_viewable(): self.root.lift(); self.root.focus_force()
        inside = lambda b: y is not None and 0 <= y + self.root.winfo_rooty() - b.winfo_rooty() < b.winfo_height()
        try: new = work.dropped(paths, next((k for k, b in self.pick.items() if inside(b)), None))
        except Exception as e: return self.error(work.explain(e)) if work.explain(e) else self.failed((e, traceback.format_exc()))
        for k, p in new.items(): self.set_path(k, p)
        self.say('Added: ' + ', '.join(map(os.path.basename, new.values())))

    def free(self): return ui.showing is None and drop.enabled(self.top())          # no message and no file window of our own is open
    def top(self): return int(self.root.frame(), 16)        # the outer window, with the title bar

    def say(self, text): self.status.configure(text=text)

    def fill(self, bar, part):
        """part: 0 to 1, or None = not known, then the bar only moves"""
        bar.configure(mode='indeterminate') if part is None else bar.configure(mode='determinate', value=part * 100)

    def step(self, now, part=None, note=''):
        """The loading bars: all steps before this one are done, the ones after it wait. See work.prepare()"""
        self.percent = None if note or part is None else now
        for i, (name, bar, text, dot) in enumerate(self.step_rows):
            self.fill(bar, 1 if i < now else 0 if i > now else part); dot.configure(state='done' if i < now else 'now' if i == now else 'wait'); name.configure(weight=650 if i == now else 500, color=ui.MUTED if i > now else ui.WHITE)
            text.configure(color=ui.ON if i < now else ui.WHITE if i == now else ui.MUTED, text='Done' if i < now else '' if i > now else note or ('Working…' if part is None else self.in_percent(bar.shown)))
        self.say('Step %d of %d' % (min(now + 1, len(self.step_rows)), len(self.step_rows)))

    def in_percent(self, v): return '%d %%' % (v * 100 + 1e-6)
    def count_up(self, i, v): i == self.percent and self.step_rows[i][2].configure(text=self.in_percent(v))          # the number goes up together with the bar

    def run(self, work_, done, steps=False):
        """Long work beside the window, so the window stays alive. The work itself goes to the second program with beside(). done(result) runs in the window. steps: show the loading bars of work.STEPS, else one small bar that moves"""
        self.busy = True; self.loading = steps
        if steps: self.step(0)
        else: self.fill(self.progress, None); self.progress.pack(side='right', padx=(px(12), 0))
        self.refresh(); self.root.update_idletasks()         # draws the bars before the work starts
        def go():
            try: r = (done, work_())
            except BaseException as e: r = (self.failed, (e, traceback.format_exc()))
            self.q.put(r)
        threading.Thread(target=go, daemon=True).start()

    def beside(self, name, *args, say=lambda *x: None, **more):
        """work.<name>() in the second program, so nothing here has to wait. See beside.py"""
        return beside.call(name, *args, say=say, began=self.began, **more)
    def began(self, p):
        self.second_program = p
        if self.closed: p.kill()

    def poll(self):
        try:
            while True:
                f, x = self.q.get_nowait()
                if f == 'step': self.step(*x); continue
                if f == 'part': self.fill(self.progress, x); continue
                if f == 'drop': self.dropped(*x); continue
                if f == 'later': self.waiting.append(x); continue
                if f == 'wave': x[0].got(*x[1:]); continue
                if self.loading and f != self.failed: self.step(len(self.step_rows)); self.root.after(FULL, self.finish, f, x)
                else: self.finish(f, x)
        except queue.Empty: pass
        if self.film and self.film.news: news, self.film.news = self.film.news, None; self.memory.set_video(self.job, news)          # the start is found: not again next time
        if self.waiting and not self.busy and self.free(): self.dropped(self.waiting.pop(0))         # files from the icon wait until the work is done and our own messages are closed
        self.timer = self.root.after(60, self.poll)

    def finish(self, f, x):
        self.busy = self.loading = False; self.fill(self.progress, 0); self.progress.pack_forget(); self.say(''); self.refresh(); f(x)

    def failed(self, x):
        e, trace = x; text = work.explain(e)
        if text is None: text = 'This is a fault in the program. Nothing was saved.\n\nPlease send me this file:\n' + self.fault(trace)
        self.say('Stopped. Nothing was saved.'); self.error(text, 'Something went wrong' if work.explain(e) is None else 'That did not work')

    def fault(self, trace):
        log = os.path.join(self.home, 'last fault.txt'); os.makedirs(self.home, exist_ok=True)
        with open(log, 'w', encoding='utf-8') as f: f.write(trace)
        return log

    def error(self, text, title='That did not work'): ui.message(self.root, 'error', title, [work.Part(text=t) for t in text.split('\n\n')])
    def tell_user(self, text, title='Good to know'): ui.message(self.root, 'info', title, [work.Part(text=t) for t in text.split('\n\n')])

    # 1. read and sort
    def start(self):
        self.no_preview(); self.no_video(); self.quiet(); self.job = None; a = dict(self.path); self.keep and self.keep.cleanup(); self.keep = None; self.run(lambda: self.read(a), self.ready, steps=True)

    def read(self, a):
        """Runs beside the window"""
        return self.beside('read', a['omf'], a['template'], self.temp, self.memory, say=lambda *x: self.q.put(('step', x)))

    def ready(self, job):
        self.list.delete(*self.list.get_children()); self.job = job; self.keep = job.keep; self.edits = {}; self.what.set(SHOW[0]); work.mark(job, self.memory.marks(job)); self.refresh()
        self.edits = self.memory.scenes(job); sort_omf.change_scenes(job, self.edits); self.tabs.select(self.scene_tab if job.moments else self.clip_tab)          # without any dialogue there are no scenes to look at
        self.boom = self.memory.boom(job); self.fill_boom(); self.sort(); self.fill_scenes(); self.refresh(); (self.moments if job.moments else self.list).focus_set()
        if not self.shown: self.what.set(SHOW[-1]); self.fill_clips()          # nothing to check: an empty list looks like nothing was read (User, 30 Dec 2026)
        self.film = video.Film(job, self.memory.video(job))
        if job.notes: self.tell_user('\n\n'.join(job.notes))

    def fill_boom(self):
        self.recs = work.recordings(self.job); self.goes = {}; self.at = {k: 0 for k in self.recs}; self.rec.delete(*self.rec.get_children())
        for i, k in enumerate(self.recs): self.rec.insert('', 'end', iid=str(i), values=self.rec_row(k))
        self.mics.delete(*self.mics.get_children()); self.takes.delete(*self.takes.get_children()); self.shown_rec = None; self.where.configure(text='')
        if self.recs: self.rec.selection_set('0'); self.rec.focus('0')

    def sort(self):
        self.rows = sort_omf.sort(self.job, self.boom); self.job.was = {}
        if self.second.get(): self.rows = sort_omf.shared(self.rows, self.job.template, self.job.was)
        self.goes = {r.clip: r.to for r in self.rows}; self.of = {c: g for g in self.job.groups for c in g['clips']}; self.show_size(); self.fill_clips(); self.preview and self.preview.draw(); left = [r for r in self.rows if r.to != sort_omf.LEFT_OUT]; ask = sum(r.check and r.scene <= self.job.scenes for r in left)
        x = sort_omf.extra_tracks(self.rows, self.job.template) if self.second.get() else (); far = [r for r in left if r.to in x]
        self.say('%d scenes. ' % self.job.scenes + '%d clips on %d tracks%s. Left out: %d identical, %d flat. Please check: %d. %s frames per second.' % (len(left) - len(far), len({r.to for r in left} - {r.to for r in far}), ', and %d on %d extra tracks' % (len(far), len({r.to for r in far})) if far else '', len(self.job.gone), len(self.job.flat), ask, rates.in_words(self.job.fps))); self.counts(); self.show_goes()

    # 2. scenes
    def scene_row(self, m):
        side = sorted({self.goes[c] for g in m['groups'] for c in g['clips']} - {sort_omf.LEFT_OUT}); b = any(t.upper().startswith('DX B') for t in side)
        return sort_omf.tc(m['start'], self.job.start, self.job.fps), 'Scene %d starts' % m['scene'] if m['new'] else '%d' % m['scene'], 'DX B' if b else 'DX', ' + '.join(sorted({g['rec'] for g in m['groups']})) + ('   (your choice)' if m['start'] in self.edits else '   ? same place as before, maybe the same scene' if m['new'] and any(g['check'] for g in m['groups']) else '')

    def fill_scenes(self):
        self.moments.delete(*self.moments.get_children())
        for i, m in enumerate(self.job.moments): self.moments.insert('', 'end', iid=str(i), values=self.scene_row(m), tags=('new',) if m['new'] else ())
        for b in (self.split, self.join): b.configure(state='disabled')

    def open_moment(self):
        s = self.moments.selection()
        if not s: return
        m = self.job.moments[int(s[0])]; self.split.configure(state='disabled' if m['new'] else 'normal'); self.join.configure(state='normal' if m['new'] and s[0] != '0' else 'disabled'); self.look(m['groups'][0])

    def edit_scene(self, new):
        s = self.moments.selection()
        if not s or self.busy or s[0] == '0': return
        m = self.job.moments[int(s[0])]; self.edits[m['start']] = new; sort_omf.change_scenes(self.job, self.edits)
        self.edits = {m['start']: m['new'] for m in self.job.moments if m['start'] in self.edits and m['new'] != m['suggested']}; sort_omf.change_scenes(self.job, self.edits); self.memory.set_scenes(self.job, self.edits)
        self.no_preview(); at = self.moments.yview()[0]; self.fill_boom(); self.sort(); self.fill_scenes(); self.moments.yview_moveto(at); self.moments.selection_set(s[0]); self.moments.focus(s[0])

    # the video of the session (User, 30 Dec 2026)
    def no_video(self):
        if self.film: self.film.close(); self.film = None
    def choose_video(self, path):
        if video.is_away(path): return self.error('This video is not on this computer, it is only online:\n%s\n\nIn Windows Explorer: right-click it, "Always keep on this device". When it is here, choose it again.' % path)
        self.film.choose(path)

    # preview
    def look(self, group, clip=None):
        if self.busy: return
        if not self.preview: self.preview = preview.Preview(self, self.dock); self.dock_shown(); self.preview.win and self.place_window(self.preview.win)
        self.preview.open(group, clip)

    def dock_shown(self):
        """The place for the preview at the bottom: on every page but Files, unless the preview has its own window. Without a preview it shows a hint."""
        if self.memory.apart or self.tabs.select() == str(self.file_tab): self.dock.grid_remove()
        else: self.dock.grid(row=2, column=0, sticky='ew', pady=(px(14), 0)); self.share()
        self.hint.pack_forget() if self.preview else self.hint.pack(fill='both', expand=True)

    def place_window(self, win):
        r = self.root; w, h = self.px(1000), self.px(420); r.update_idletasks()
        win.geometry(self.place or '%dx%d+%d+%d' % (w, h, max(0, r.winfo_x() + (r.winfo_width() - w) // 2), max(0, min(r.winfo_y() + r.winfo_height() - self.px(120), r.winfo_screenheight() - h - self.px(90)))))
        front = r.focus_get(); r.after(50, lambda: front and front.winfo_exists() and r.winfo_viewable() and front.focus_force())      # the arrow keys stay in the list

    def no_preview(self):
        if self.preview: self.preview.close(); self.dock_shown()

    def mic_group(self):
        """-> the selected mic in the Boom tab: its group, its track, its first clip"""
        k, s = self.current(), self.mics.selection()
        if not k or not s or self.busy: return None, None, None
        t = self.recs[k][self.at[k]]; m = t.mics[int(s[0])]; c = min((c for c in self.of if c.track == m and t.start <= c.start < t.end and self.of[c]['start'] == t.start and work.series(self.of[c]['rec']) == k), key=lambda c: c.start); return self.of[c], m, c

    def preview_mic(self):
        g, _, c = self.mic_group()
        if g: self.look(g, c)

    def picked(self, group, track):
        """Another mic was chosen in the preview: the list of mics follows, so "This is the boom" is about the same one"""
        if self.tabs.select() != str(self.boom_tab): return
        k = self.current(); t = self.recs[k][self.at[k]] if k else None
        if t and self.mic_group()[0] is group and track in t.mics: self.mics.selection_set(str(t.mics.index(track)))

    # 3. boom
    def booms_of(self, k): return work.booms(self.boom, k)
    def boom_mark(self, k, n): b = self.booms_of(k); return '' if n not in b else '   ● boom 2' if b.index(n) else '   ● boom'

    def rec_row(self, k):
        n = [len(t.mics) for t in self.recs[k]]; b = self.booms_of(k)
        return k, str(max(n)) if min(n) == max(n) else '%d to %d' % (min(n), max(n)), (' + '.join('Mic %d' % (x + 1) for x in b) or 'No boom') + (' (your choice)' if k in self.boom else ' (suggested)')

    def mic_row(self, t, j):
        m, n = t.mics[j], t.numbers[j]; k = self.shown_rec; flat = work.is_flat(self.job, t.start, t.end, m)
        goes = sorted({to for c, to in self.goes.items() if c.track == m and t.start <= c.start < t.end}, key=lambda x: (x == sort_omf.LEFT_OUT, len(x), x)); return 'Mic %d' % (n + 1) + self.boom_mark(k, n) + ('   no signal, left out' if flat else ''), m, ', '.join(x for x in goes if x != sort_omf.LEFT_OUT) or sort_omf.LEFT_OUT, flat

    def show_goes(self):
        """The tracks in the list of mics, after sorting"""
        if self.shown_rec in self.recs:
            t = self.recs[self.shown_rec][self.at[self.shown_rec]]
            for i in self.mics.get_children(): self.mics.item(i, values=self.mic_row(t, int(i)))

    def current(self):
        s = self.rec.selection(); return list(self.recs)[int(s[0])] if s and self.recs else None

    def open_rec(self):
        k = self.current()
        if not k: return
        i = self.at[k]; t = self.recs[k][i]; b = self.booms_of(k)[:1]; self.quiet(); self.sound = None
        if self.shown_rec != k:
            self.shown_rec = k; self.takes.delete(*self.takes.get_children())
            for j, x in enumerate(self.recs[k]): self.takes.insert('', 'end', iid=str(j), values=(x.scene, sort_omf.tc(x.start, self.job.start, self.job.fps), len(x.mics)))
        if self.takes.selection() != (str(i),): self.takes.selection_set(str(i)); self.takes.focus(str(i))
        self.takes.see(str(i)); self.of_rec.configure(text='Scenes with ' + k); self.where.configure(text='%d of %d' % (i + 1, len(self.recs[k])))
        self.mics.delete(*self.mics.get_children())
        for j in range(len(t.mics)): self.mics.insert('', 'end', iid=str(j), values=self.mic_row(t, j))
        self.mics.selection_set(str(t.numbers.index(b[0]) if b and b[0] in t.numbers else 0)); self.prev.configure(state='normal' if i else 'disabled'); self.next.configure(state='normal' if i < len(self.recs[k]) - 1 else 'disabled')

    def open_take(self):
        """Another scene was chosen in the list: its first mic is ready, so Space plays it at once"""
        k, s = self.current(), self.takes.selection()
        if k and s and self.shown_rec == k and int(s[0]) != self.at[k]: self.at[k] = int(s[0]); self.open_rec(); self.mics.selection_set('0')

    def move(self, d):
        """Next or Previous: the first mic is ready, so Space plays it at once (User, 27 Dec 2026)"""
        k = self.current()
        if k and 0 <= self.at[k] + d < len(self.recs[k]): self.at[k] += d; self.open_rec(); self.mics.selection_set('0'); self.to_mics()

    def to_mics(self):
        """The keys go to the list of mics. Else Space clicks the last button again."""
        s = self.mics.selection(); self.mics.focus_set(); s and self.mics.focus(s[0])

    def selected(self):
        """-> recording, number of the selected mic"""
        k, s = self.current(), self.mics.selection(); return (k, self.recs[k][self.at[k]].numbers[int(s[0])]) if k and s and not self.busy else (None, None)

    def set_boom(self, *none):
        k, n = self.selected()
        if k: self.keep_boom(k, [] if none else [n] + [x for x in self.booms_of(k)[1:] if x != n])

    def second_boom(self):
        """The selected mic is the second boom too, or not any more"""
        k, n = self.selected(); b = list(self.booms_of(k)) if k else []
        if k and b[:1] != [n]: self.keep_boom(k, b[:1] if n in b else b[:1] + [n])

    def keep_boom(self, k, b):
        self.boom[k] = b if b[1:] else b[0] if b else None; self.memory.set_boom(self.job, self.boom); self.sort(); self.rec.item(self.rec.selection()[0], values=self.rec_row(k)); sel = self.mics.selection()[0]; self.open_rec(); self.mics.selection_set(sel); self.to_mics(); self.boom_buttons()

    def boom_buttons(self):
        k, n = self.selected(); b = self.booms_of(k) if k else (); self.also.configure(text='Not a second boom' if n in b[1:] else 'Second boom', state='disabled' if not k or b[:1] == (n,) else 'normal')

    # listening
    def toggle(self, play):
        """Space: play, and stop when it still plays"""
        self.quiet() if time.perf_counter() < self.ends else play(); return 'break'

    def other_mic(self):
        self.boom_buttons()
        if self.tabs.select() != str(self.boom_tab): return
        g, m, _ = self.mic_group(); v = self.preview
        if not g or v and v.group is g and v.track == m: return          # chosen in the preview, or shown already
        again = self.ends > time.perf_counter() and not (v and v.playing and not v.led); self.preview_mic()
        if again: self.play_mic()          # another mic while it plays: the same seconds of that one

    def play_mic(self):
        g, m, _ = self.mic_group()
        if g: k = self.current(); t = self.recs[k][self.at[k]]; self.preview_mic(); self.guard(lambda: self.sound or work.excerpt(self.job, t.mics, t.start, t.end), lambda x: (setattr(self, 'sound', x), self.sing(x[1][m], g, m, x[0])))

    def play_clip(self):
        s = self.list.selection()
        if s and not self.busy: c = self.shown[int(s[0])].clip; self.guard(lambda: work.excerpt(self.job, [c.track], c.start, c.end), lambda x: self.sing(x[1][c.track], self.of[c], c.track, x[0]))

    def guard(self, make, use):
        self.root.configure(cursor='watch'); self.root.update_idletasks()
        try: use(make())
        except Exception as e: self.failed((e, traceback.format_exc()))
        finally: self.root.configure(cursor='')

    def sing(self, data, group=None, track=None, at=0):
        """group, track, at: what this is and where it starts, so the red line in the preview moves along"""
        self.quiet(); self.n += 1; p = os.path.join(self.temp, '%d.wav' % (self.n % 2)); work.write_wav(p, data); self.ends = time.perf_counter() + len(data) / 2 / work.RATE
        winsound.PlaySound(p, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        if group and self.preview: self.preview.follow(group, track, at, at + len(data) // 2)

    def quiet(self):
        self.ends = 0
        if self.preview: self.preview.halt()
        winsound.PlaySound(None, 0)

    # clips
    def fill_clips(self):
        w = SHOW.index(self.what.get()); n = self.job.scenes
        self.list.words = NOTHING[w]; self.shown = [r for r in self.rows if (r.check and r.scene <= n if w == 0 else r.to == sort_omf.LEFT_OUT if w == 1 else self.marked(r.clip) if w == 2 else True)]
        self.list.delete(*self.list.get_children()); self.why.configure(text='')
        for i, r in enumerate(self.shown): self.list.insert('', 'end', iid=str(i), values=(sort_omf.tc(r.clip.start, self.job.start, self.job.fps), r.scene, r.clip.name, r.clip.track, r.to, r.reason))
        self.count.configure(text='%d clip%s' % (len(self.shown), 's' * (len(self.shown) != 1))); self.show_mark()

    def tell(self):
        s = self.list.selection()
        self.show_mark()
        if s: r = self.shown[int(s[0])]; self.why.configure(text=r.reason); self.look(self.of[r.clip], r.clip)

    # what a clip is, when the program cannot hear it (User, 30 Dec 2026)
    def marked(self, clip):
        """-> one of sort_omf.MARKS, or None"""
        m = self.job.marks; return m['clips'].get(clip[:3]) or m['files'].get(self.job.known.rec(clip.name))

    def show_mark(self):
        s = self.list.selection(); c = self.shown[int(s[0])].clip if s and not self.busy else None; k = c and self.marked(c); self.is_a.configure(value=next((n for n, x in MARKS.items() if x == k), ''), state='normal' if c else 'disabled'); self.no_mark.configure(state='normal' if k else 'disabled')
        what, _, n = work.mark_of(self.job, c) if c else ('', (), 0); self.counts_for.configure(text='' if not c else 'Counts for this clip%s' % (', left and right' * (n > 1)) if what == 'clips' else 'Counts for all %d clips of this recording' % n if n > 1 else '')

    def mark(self, kind):
        """kind: one of sort_omf.MARKS, None = the program decides again"""
        s = self.list.selection()
        if not s or self.busy: return
        at = int(s[0]); c = self.shown[at].clip; what, keys, n = work.mark_of(self.job, c); marks = {k: dict(v) for k, v in self.job.marks.items()}
        for k in keys: marks[what].pop(k, None); kind and marks[what].update({k: kind})
        use = lambda _=None: self.use_marks(marks, at, c, n)
        if not work.to_hear(self.job, marks): return use()
        self.say('Comparing the channels of %s' % c.name); job = self.job; self.run(lambda: job.again.update(self.beside('heard', job, marks)), use)

    def use_marks(self, marks, at, c, n):
        self.quiet(); self.no_preview(); k = self.rec.selection(); top = self.list.yview()[0]; work.mark(self.job, marks); self.memory.set_marks(self.job, marks)
        sort_omf.change_scenes(self.job, self.edits)
        self.boom = {**self.boom, **self.memory.boom(self.job)}; self.fill_boom(); self.sort(); self.fill_scenes(); self.refresh(); self.list.yview_moveto(top); self.list.focus_set()
        r = next(r for r in self.rows if r.clip == c); m = self.marked(c); name = sort_omf.MARKS.get(m); self.say('%s: %s. %s' % (c.name, 'you marked it as ' + name if m else 'Checkerboy decides', '%d clip%s, this one is %s' % (n, 's' * (n != 1), 'left out' if r.to == sort_omf.LEFT_OUT else 'on ' + r.to.strip())))
        i = next((i for i, r in enumerate(self.shown) if r.clip == c), min(at, len(self.shown) - 1))          # answered: the next question is chosen
        if i >= 0: self.list.focus(str(i)); self.list.selection_set(str(i))

    # 4. save
    def ask_save(self):
        k = KINDS[self.aaf()]; end = '.' + k.lower(); p = filedialog.asksaveasfilename(parent=self.root, title='Save the new ' + k, filetypes=[(k, '*' + end)], defaultextension=end, initialdir=os.path.dirname(self.path['omf']), initialfile=work.free_name(self.path['omf'], end), confirmoverwrite=False)
        if p: self.save_as(os.path.normpath(p))

    def save_as(self, p):
        self.quiet(); job, rows, second, inside = self.job, self.rows, self.second.get(), self.inside.get(); aaf = self.aaf()
        try: handle = self.handle() if inside else None
        except work.Problem as e: self.error(str(e)); return self.field.entry.focus_set()
        self.say('Writing and checking the new %s' % KINDS[aaf] + ', embedded. This can take some minutes' * inside)
        self.run(lambda: (p, self.beside('save', job, rows, p, second, inside, handle=handle, aaf=aaf, say=lambda x: self.q.put(('part', x))), inside), self.done); self.busy = 'saving'      # no closing now, so no half file stays behind

    def done(self, x):
        asked, (extra, files), inside = x; self.saved = asked, extra, files, inside
        self.say('Saved: ' + os.path.basename(files[0])); ui.message(self.root, 'good', 'Saved', work.saved_parts(self.job, self.rows, asked, extra, files, inside))

    def close(self):
        if ui.showing: return ui.showing.lift()
        if self.busy == 'saving': return self.tell_user('The new file is being written. Please wait until it is ready.', 'Still saving')
        if self.busy and ui.message(self.root, 'wait', 'Still working', [work.Part(text='Close Checkerboy anyway?')], ('Keep open', 'Close')) != 'Close': return
        drop.hide(self.top()); self.no_preview(); self.no_video(); self.quiet(); self.root.after_cancel(self.timer); self.closed = True; p = self.second_program
        if p and p.poll() is None: p.kill(); p.wait()          # first it lets go of its files
        shutil.rmtree(self.temp, ignore_errors=True); self.root.destroy()


def splash_gone():
    """The start picture (launcher.cs) stays until the window is ready. It answers when the window may appear."""
    k = ctypes.WinDLL('kernel32'); k.OpenEventW.restype = ctypes.c_void_p; k.OpenEventW.argtypes = ctypes.c_uint, ctypes.c_int, ctypes.c_wchar_p; k.SetEvent.argtypes = ctypes.c_void_p,; k.WaitForSingleObject.argtypes = ctypes.c_void_p, ctypes.c_uint
    name = os.environ.pop('CHECKERBOY_SPLASH', ''); ready, go = (name and k.OpenEventW(0x100002, 0, name + end) for end in (' ready', ' go'))
    if ready and go: k.SetEvent(ready); k.WaitForSingleObject(go, 5000)


def only_one():
    """False when the program is open already. Windows forgets the name when this program ends, also after a crash. launcher.cs looks for the same name."""
    k = ctypes.WinDLL('kernel32', use_last_error=True); k.CreateMutexW.restype = ctypes.c_void_p; k.CreateMutexW.argtypes = ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p
    k.CreateMutexW(None, 0, 'Checkerboy open'); return ctypes.get_last_error() != 183


def main():
    if not only_one(): return
    try: ctypes.windll.shcore.SetProcessDpiAwareness(1); ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('Checkerboy.App')
    except (AttributeError, OSError): pass
    root = tk.Tk(); root.withdraw(); os.path.exists(ICO) and root.iconbitmap(default=ICO)
    app = App(root); w, h = min(px(1560), root.winfo_screenwidth() - px(20)), min(px(1080), root.winfo_screenheight() - px(80))
    root.geometry('%dx%d+%d+%d' % (w, h, (root.winfo_screenwidth() - w) // 2, max(0, (root.winfo_screenheight() - px(60) - h) // 2))); root.minsize(min(px(1220), w), min(px(800), h)); root.attributes('-alpha', 0); root.deiconify(); root.update()
    ui.dark(root); os.path.exists(ICO) and ui.sharp_icon(root, ICO); root.update(); splash_gone(); root.lift(); root.focus_force()
    for i in range(1, 11): root.after(i * 16, lambda i=i: root.attributes('-alpha', i / 10))          # comes up softly
    def begin(): app.waiting += [sys.argv[1:]] * bool(sys.argv[1:]); drop.show(app.top(), app.hwnd)        # files dropped onto the icon
    root.after(300, begin)
    root.mainloop()


if __name__ == '__main__': main()
