"""The real window with the real Episode (skipped when it is not on this computer): read, play, choose a boom, save. No sound is played and it saves only to a temporary folder."""
import ctypes, filecmp, msvcrt, os, shutil, struct, sys, tempfile, threading, time, tkinter as tk, unittest
from collections import Counter
from unittest import mock
from types import SimpleNamespace as Mouse
import drop, main, work, sort_omf
from timeline import read_timeline
R = os.path.join(work.HERE, '..', '..', 'OMF-Sorter-Handover')
SRC = os.path.normpath('D:/Projects/Show/Episode/OMF/episode.omf')
TXT = os.path.join(R, 'Episode_markers.txt'); LIST = os.path.join(work.HERE, '..', 'listening', 'results', 'Episode remove list.csv')
PTXT = 'D:/Projects/TEMP 2.0.ptxt'


@unittest.skipUnless(os.path.exists(SRC), 'Episode is not here')
class Window(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); self.said = []; self.played = []
        self.message = main.ui.message
        for t, n, f in ((main.ui, 'message', lambda root, kind, title, parts, buttons=('OK',): (self.said.append(('error' if kind == 'error' else 'info', work.plain(parts))), buttons[-1])[1]),
                        (main.winsound, 'PlaySound', lambda p, f: p and self.played.append(os.path.getsize(p)))):
            m = mock.patch.object(t, n, f); m.start(); self.addCleanup(m.stop)
        self.root = tk.Tk(); self.root.withdraw(); self.root.geometry('1220x800+60+40'); self.app = main.App(self.root, os.path.join(self.d, 'home')); self.addCleanup(shutil.rmtree, self.d)
    def tearDown(self): self.app.close()

    def here(self):
        """The work in this program, not in the second one (beside.py), so that a mock counts"""
        m = mock.patch.object(main.beside, 'call', lambda name, *a, say, began, **k: getattr(work, name)(*a, say=say, **k)); m.start(); self.addCleanup(m.stop)

    def wait(self):
        end = time.time() + 90
        while self.app.busy and time.time() < end: self.root.update(); time.sleep(.01)
        self.root.update(); self.assertFalse(self.app.busy)
    def front(self):
        """Shows the window. One test at a time on this computer, because only one window can have the keys"""
        f = open(os.path.join(tempfile.gettempdir(), 'checkerboy test window'), 'w'); self.addCleanup(f.close); end = time.time() + 240
        while True:
            try: msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1); break
            except OSError:
                if time.time() > end: raise
                self.root.update(); time.sleep(.05)
        self.root.deiconify(); self.root.update(); self.root.lift(); self.root.focus_force(); self.root.update()
    def state(self, b): return str(b.cget('state'))

    def test_whole_way(self):
        a = self.app; self.assertEqual((self.state(a.go), self.state(a.save)), ('disabled', 'disabled')); a.set_path('omf', SRC); self.assertEqual(self.state(a.go), 'normal'); a.second.set(False); a.set_second(); a.start(); self.assertEqual(self.state(a.go), 'disabled'); self.wait()
        self.assertEqual([k for k, _ in self.said if k == 'error'], []); self.assertEqual(len(a.recs), 11); gone, look = sort_omf.identical(LIST); del look['Audio 1_L', 240000, 245760]; self.assertEqual((set(a.job.gone), a.job.look), (set(gone), look))   # the list is older: Bars and Tone was an unknown clip then
        first = [r.to for r in a.rows]; p = os.path.join(self.d, 'a.omf'); a.save_as(p); self.wait(); self.assertIn('First copy the new OMF into this folder', self.said[-1][1])
        ref = os.path.join(self.d, 'ref'); self.assertEqual(len(a.job.flat), 85); sort_omf.build(SRC, '', work.TEMPLATE, LIST, ref, 'a', a.job.flat, a.job.audio)                     # the same as without the window
        self.assertTrue(filecmp.cmp(p, os.path.join(ref, 'a.omf'), False)); self.assertEqual([f for f in os.listdir(self.d) if f.endswith('.csv')], [])
        a.save_as(p); self.wait(); self.assertEqual(self.said[-1][0], 'error'); self.assertIn('already exists', self.said[-1][1])
        # listening
        k = '10FG-C-INTE'; a.rec.selection_set(str(list(a.recs).index(k))); self.root.update(); self.assertEqual(len(a.mics.get_children()), 2); a.play_mic(); a.mics.selection_set('1'); a.play_mic(); self.assertEqual(len(self.played), 2); self.assertGreater(min(self.played), 100000)
        a.move(1); self.assertEqual(a.at[k], 1); a.list.selection_set('0'); a.play_clip(); self.assertEqual(len(self.played), 3)
        # boom
        a.mics.selection_set('1'); a.set_boom(); self.assertEqual(a.boom, {k: 1}); now = [r.to for r in a.rows]; moved = [r.clip.name for r, x, y in zip(a.rows, first, now) if x != y]
        self.assertTrue(moved); self.assertTrue(all(n.startswith(k) for n in moved)); self.assertIn('your choice', a.rec.item(a.rec.selection()[0], 'values')[2])
        q = os.path.join(self.d, 'b.omf'); a.save_as(q); self.wait(); key = lambda c: (c.wav, c.wav_start, c.start, c.end, c.name, c.fade_in, c.fade_out)
        A, B = read_timeline(p), read_timeline(q); self.assertEqual(Counter(map(key, A)), Counter(map(key, B))); self.assertNotEqual(Counter((c.track, *key(c)) for c in A), Counter((c.track, *key(c)) for c in B))
        count = []
        for w in main.SHOW: a.what.set(w); a.fill_clips(); count.append(len(a.shown))
        self.assertEqual(count, [13, 186, 0, 2610])
        a.set_path('omf', SRC); self.assertIsNone(a.job); self.assertEqual(self.state(a.save), 'disabled'); a.start(); self.wait(); self.assertEqual(a.boom, {k: 1})      # remembered

    def until(self, ok):
        end = time.time() + 30
        while not ok() and time.time() < end: self.root.update(); time.sleep(.01)
        self.assertTrue(ok())

    def test_without_markers(self):
        a = self.app; a.set_path('omf', SRC); a.start(); self.wait(); self.assertEqual([k for k, _ in self.said if k == 'error'], []); n = a.job.scenes; self.assertGreater(n, 100); self.assertIsNone(a.preview)
        kept = [r for r in a.rows if r.to != sort_omf.LEFT_OUT]; self.assertEqual(len(kept), 2424); self.assertLess(sum(r.check for r in a.rows), 40); self.assertIn('Left out: 101 identical, 85 flat', a.status.cget('text')); self.assertEqual([r.to for r in kept if r.to == r.clip.track], [])          # nothing stays on a track of the editor
        self.assertNotIn('after the last', ' '.join(r.reason for r in a.rows))
        self.assertEqual(str(a.tabs.tab(a.scene_tab, 'state')), 'normal'); self.assertEqual(len(a.moments.get_children()), len(a.job.moments)); self.assertEqual(a.booms_of('FG-A- MONITOR ROOM'), ()); self.assertEqual(len(a.what.cget('values')), 4)
        # scenes: join, then back to the suggestion
        i = next(i for i, m in enumerate(a.job.moments) if m['new'] and i); a.moments.selection_set(str(i)); self.root.update(); self.assertEqual((self.state(a.split), self.state(a.join)), ('disabled', 'normal')); self.assertIsNotNone(a.preview)
        old = [r.to for r in a.rows]; a.edit_scene(False); self.root.update(); self.assertLess(a.job.scenes, n); self.assertEqual(len(a.memory.scenes(a.job)), 1); self.assertNotEqual(old, [r.to for r in a.rows]); a.edit_scene(True); self.root.update(); self.assertEqual((a.job.scenes, a.memory.scenes(a.job), [r.to for r in a.rows]), (n, {}, old))
        # preview
        r = next(i for i, r in enumerate(a.rows) if '9FG-C-HALL' in r.clip.name and i > 300); c = a.rows[r].clip; a.what.set(main.SHOW[-1]); a.fill_clips(); a.list.selection_set(str(r)); self.root.update(); v = a.preview; self.until(lambda: v.gain is not None)
        self.assertEqual((len(v.tracks), v.track, v.at), (5, c.track, c.start)); self.assertEqual(self.played, []); v.toggle(); self.assertEqual(len(self.played), 1); self.until(lambda: v.at > c.start); v.toggle(); self.assertIsNone(v.playing)
        left, w, h = v.area(); v.press(Mouse(x=left + w // 2, y=1)); v.release(Mouse(x=left + w // 2, y=1)); self.assertEqual((v.track, len(self.played)), (v.tracks[0], 2)); self.assertAlmostEqual((v.at - v.start) / (v.end - v.start), .5, delta=.05); self.assertTrue(v.playing)
        v.press(Mouse(x=left, y=1)); self.assertIsNone(v.playing); v.drag(Mouse(x=left + w // 4, y=h * 4)); v.release(None); self.assertEqual((v.track, len(self.played)), (v.tracks[0], 3)); self.assertLess(self.played[-1], 12000); v.other(1); self.assertEqual(v.track, v.tracks[1])
        a.no_preview(); self.assertIsNone(a.preview); a.tell(); self.assertIsNotNone(a.preview)          # a click on the same row opens it again
        # no boom, a new file, and the user's choices come back
        a.tabs.select(a.boom_tab); a.rec.selection_set(str(list(a.recs).index('FG-B-E05BOAT'))); self.root.update(); a.set_boom(None); self.assertEqual(a.rec.item(a.rec.selection()[0], 'values')[2], 'No boom (your choice)'); a.moments.selection_set(str(i)); self.root.update(); a.edit_scene(False); n = a.job.scenes
        p = os.path.join(self.d, 'n.omf'); a.save_as(p); self.wait(); self.assertEqual([t for k, t in self.said if k == 'error'], []); self.assertEqual((len(read_timeline(p)), len(read_timeline(a.saved[1]))), (1438, 986)); a.start(); self.wait(); self.assertEqual((a.job.scenes, a.boom), (n, {'FG-B-E05BOAT': None}))

    def test_space_and_flat_mics_in_the_boom_tab(self):
        a = self.app; a.set_path('omf', SRC); a.start(); self.wait(); self.front(); a.tabs.select(a.boom_tab); self.root.update(); a.rec.selection_set(str(list(a.recs).index('9FG-C-HALL'))); self.root.update()
        def press(w=a.mics): w.focus_force(); self.root.update(); w.event_generate('<space>'); self.root.update()
        press(); self.assertEqual(len(self.played), 1); self.assertGreater(a.ends, time.perf_counter()); press(); self.assertEqual((len(self.played), a.ends), (1, 0)); press(); self.assertEqual(len(self.played), 2)
        a.mics.selection_set('1'); self.root.update(); self.assertEqual(len(self.played), 3)              # another mic while it plays
        a.ends = time.perf_counter(); press(); self.assertEqual(len(self.played), 4); press(a.rec); self.assertEqual(len(self.played), 4); a.mics.selection_set('2'); self.root.update(); self.assertEqual(len(self.played), 4)
        k = 'FG-B-E05BOAT'; a.rec.selection_set(str(list(a.recs).index(k))); self.root.update(); n = next(i for i, t in enumerate(a.recs[k]) if work.is_flat(a.job, t.start, t.end, t.mics[-1])); a.at[k] = n; a.open_rec(); self.root.update()
        self.assertIn('no signal, left out', a.mics.item(a.mics.get_children()[-1], 'values')[0]); self.assertEqual(len(a.mics.get_children()), len(a.recs[k][n].mics))
        t = next(i for i, t in enumerate(a.recs[k]) if t.numbers == [5]); a.at[k] = t; a.open_rec(); self.assertEqual(a.mics.item('0', 'values')[0], 'Mic 6'); a.set_boom(); self.assertEqual(a.boom[k], 5)

    def ready(self, k=None):
        a = self.app; a.set_path('omf', SRC); a.start(); self.wait(); self.front(); a.tabs.select(a.boom_tab); self.root.update()
        if k: a.rec.selection_set(str(list(a.recs).index(k))); self.root.update()
        return a
    def key(self, name, n=1):
        for _ in range(n):
            if not self.root.focus_get(): self.app.mics.focus_force(); self.root.update()          # another window came in front
            self.root.focus_get().event_generate(name); self.root.update()

    def test_the_red_line_moves_after_next_and_space(self):
        a = self.ready('9FG-C-HALL'); a.next.invoke(); self.root.update(); v = a.preview; g, m, c = a.mic_group(); self.assertEqual((v.group is g, v.track, v.playing), (True, m, None)); self.assertIsNone(v.win)
        self.key('<space>'); self.assertEqual(len(self.played), 1); self.assertTrue(v.playing); at = v.at; self.assertTrue(g['start'] <= at < g['end']); x = v.canvas.coords('needle')[0]; end = time.time() + 1
        while time.time() < end: self.root.update(); time.sleep(.01)
        self.assertAlmostEqual((v.at - at) / work.RATE, 1, delta=.3); self.assertGreater(v.canvas.coords('needle')[0], x); self.key('<space>'); self.assertIsNone(v.playing); stop = v.at; self.root.update(); time.sleep(.1); self.root.update(); self.assertEqual((v.at, len(self.played)), (stop, 1))
        self.key('<space>'); self.key('<Down>'); self.assertEqual((v.track, len(self.played), bool(v.playing)), (a.mic_group()[1], 3, True)); self.assertNotEqual(v.track, m)          # the next mic, still playing
        v.playing = (v.playing[0] - 6, *v.playing[1:]); self.until(lambda: v.playing is None); self.assertEqual(a.ends, 0)          # the five seconds are over

    def test_quick_scroll_through_the_scenes(self):
        a = self.ready(); k = max(a.recs, key=lambda k: len(a.recs[k])); a.rec.selection_set(str(list(a.recs).index(k))); self.root.update(); n = len(a.recs[k]); self.assertGreater(n, 10); self.assertEqual(len(a.takes.get_children()), n)
        a.to_mics(); t = time.time(); self.key('<Right>', 10); self.assertLess(time.time() - t, 4); self.assertEqual((a.at[k], a.takes.selection(), a.mics.selection()), (10, ('10',), ('0',))); self.key('<Left>'); self.assertEqual(a.at[k], 9)
        a.takes.selection_set(str(n - 1)); self.root.update(); self.assertEqual((a.at[k], self.state(a.next), a.where.cget('text')), (n - 1, 'disabled', '%d of %d' % (n, n))); self.assertIs(a.preview.group, a.mic_group()[0]); a.takes.focus_force(); self.root.update(); self.key('<space>'); self.assertEqual(len(self.played), 1)
        self.until(lambda: a.preview.gain is not None)

    def test_preview_in_the_window_and_apart(self):
        a = self.ready('9FG-C-HALL'); a.preview_mic(); v = a.preview; self.assertIsNone(v.win); self.assertEqual([w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel)], []); self.until(lambda: v.gain is not None); self.assertTrue(v.canvas.winfo_ismapped()); g, t = v.group, v.track
        v.swap(); self.root.update(); self.assertIsNotNone(v.win); self.assertEqual((v.group, v.track, len(v.waves)), (g, t, 5)); self.assertTrue(work.Memory(a.memory.path).apart); self.assertEqual(a.dock.winfo_manager(), ''); a.next.invoke(); self.root.update(); self.assertIs(v.group, a.mic_group()[0])
        v.win.focus_force(); self.root.update(); v.win.event_generate('<Escape>'); self.root.update(); self.assertIsNone(v.win); self.assertIs(a.preview, v); self.assertFalse(work.Memory(a.memory.path).apart); self.assertEqual(a.dock.winfo_manager(), 'grid'); a.no_preview(); a.preview_mic(); self.assertIsNone(a.preview.win)

    def test_too_big_for_one_embedded_omf(self):
        a = self.ready(); a.second.set(True); a.set_second(); show = lambda: (self.root.update(), a.size.cget('text'))[1]; p = os.path.join(self.d, 'T.omf')
        def frames(n): a.field.entry.delete(0, 'end'); a.field.entry.insert(0, str(n)); return show()
        self.assertEqual((show(), self.state(a.save), a.size_row.winfo_manager()), ('', 'normal', '')); a.inside_box.invoke(); text = show(); self.assertRegex(text, r'^Too big for one OMF: about [3-9]\.\d GB, limit 2\.0 GB\. Handles of up to \d+ frames fit\.$'); most = int(text.split()[-3])
        self.assertEqual((self.state(a.save), a.apart.winfo_ismapped()), ('disabled', 1)); a.save_as(p); self.wait(); self.assertEqual(self.said[-1][0], 'error'); self.assertIn('too big for one embedded OMF', self.said[-1][1]); self.assertEqual([n for n in os.listdir(self.d) if n != 'home'], []); self.assertEqual(self.state(a.save), 'disabled')
        a.as_aaf.invoke(); self.assertRegex(show(), r'^About [3-9]\.\d GB'); self.assertEqual((self.state(a.save), a.aaf(), work.Memory(a.memory.path).aaf), ('normal', True, True)); a.kind.pick('OMF'); self.assertIn('Too big', show())          # also when OMF | AAF was never on the screen before
        a.sort_of.set(main.PART); a.sort_of.event_generate('<<Chosen>>'); self.assertRegex(frames(most), r'^About \d\.\d GB, and .* for the extra mics$'); self.assertEqual((self.state(a.save), a.apart.winfo_manager()), ('normal', '')); self.assertIn('Too big', frames(most + 1)); self.assertEqual(self.state(a.save), 'disabled')
        end = lambda: a.size_row.winfo_width() >= max(w.winfo_x() + w.winfo_width() for w in (a.kind, a.size, a.as_aaf, a.apart) if w.winfo_ismapped()); self.assertTrue(end())
        a.as_aaf.invoke(); self.assertRegex(show(), r'^About \d\.\d GB, and .* for the extra mics$'); self.assertEqual((self.state(a.save), a.as_aaf.winfo_manager(), a.kind.winfo_ismapped(), a.aaf(), work.Memory(a.memory.path).aaf), ('normal', '', 1, True, True)); self.assertTrue(end())          # an AAF can be bigger
        a.kind.pick('OMF'); self.assertIn('Too big', show()); a.apart.invoke(); self.assertEqual((show(), a.inside.get(), self.state(a.save), a.size_row.winfo_manager(), work.Memory(a.memory.path).inside), ('', False, 'normal', '', False))

    def test_an_aaf(self):
        self.here(); a = self.ready(); a.inside_box.invoke(); a.kind.pick('AAF'); a.sort_of.pick(main.PART); self.root.update(); calls = []; asked = []
        def write(src, folder, out, tracks, clips, fps, handle, say, copies, leave_out): say(1, 2); calls.append((os.path.basename(out), tracks, clips, handle, leave_out)); open(out, 'x').close(); return [out]
        def broken(*k, **v):
            if calls: raise work.OmfError('no room')
            return write(*k, **v)
        import aaf_writer; new = lambda: sorted(n for n in os.listdir(self.d) if n != 'home')
        with mock.patch.object(aaf_writer, 'write_aaf', broken): a.save_as(os.path.join(self.d, 'A.aaf')); self.wait()
        self.assertEqual((self.said[-1], new()), (('error', 'no room'), [])); calls.clear()          # no half of the work
        with mock.patch.object(main.filedialog, 'asksaveasfilename', lambda **k: asked.append(k) or os.path.join(self.d, 'Client’s.aaf')), mock.patch.object(aaf_writer, 'write_aaf', write): a.ask_save(); self.wait()
        self.assertEqual(new(), ['Clients extra mics.aaf', 'Clients.aaf']); self.assertTrue(asked[0]['initialfile'].endswith('.aaf')); self.assertEqual(asked[0]['filetypes'], [('AAF', '*.aaf')]); self.assertEqual([(c[0], c[3]) for c in calls], [('Clients extra mics.aaf', 48000), ('Clients.aaf', 48000)])
        for _, tracks, clips, _, out in calls: self.assertEqual(len(clips) + len(out), len(a.job.clips)); self.assertEqual({c['track'] for c in clips}, {t for t, _ in tracks})
        text = self.said[-1][1]; self.assertIn('choose the first AAF', text); self.assertRegex(text, 'Do the same with the second AAF|Import the second AAF'); self.assertIn('Special characters (’) are out', text); self.assertNotIn('OMF', text)
        a.save_as(os.path.join(self.d, 'B.omf')); self.wait(); self.assertIn('must end with .aaf', self.said[-1][1])
        a.job.fps = work.Fraction(30000, 1001); a.set_kind(); self.root.update(); self.assertTrue(a.aaf() and a.kind.winfo_ismapped()); self.assertRegex(a.size.cget('text'), '^About '); self.assertEqual(self.state(a.save), 'normal')          # an AAF at every frame rate (User, 30 Dec 2026)

    def test_audio_inside_the_new_omf(self):
        m = mock.patch.object(work, 'LIMIT', 10 ** 12); m.start(); self.addCleanup(m.stop)          # the complete Episode is too big for one embedded OMF
        self.here(); a = self.ready(); calls = []; handles = []; self.assertFalse(a.inside.get()); self.root.update(); self.assertFalse(a.handles.winfo_ismapped()); self.assertTrue(a.save.winfo_ismapped()); a.inside_box.invoke(); self.root.update(); self.assertTrue(a.handles.winfo_ismapped()); self.assertLessEqual(a.handles.winfo_rootx() + a.handles.winfo_width(), a.save.winfo_rootx()); self.assertLessEqual(a.save.winfo_rootx() + a.save.winfo_width(), self.root.winfo_rootx() + self.root.winfo_width()); self.assertEqual((a.sort_of.get(), self.state(a.field)), (main.WHOLE, 'disabled')); self.assertTrue(work.Memory(a.memory.path).inside); p = os.path.join(self.d, 'I.omf')
        def choose(v): a.sort_of.set(v); a.sort_of.event_generate('<<Chosen>>'); self.root.update()
        def embed(src, folder, out, handle, say, copies): self.assertEqual(copies, {}); handles.append(handle); calls.append((read_timeline(src), folder)); say(1, 2); shutil.copy(src, out); return [out]
        def broken(src, folder, out, handle, say, copies):
            if calls: raise work.OmfError('no room')
            return embed(src, folder, out, handle, say, copies)
        with mock.patch.object(work, 'embed', broken): a.save_as(p); self.wait()
        self.assertEqual(self.said[-1], ('error', 'no room')); self.assertEqual([n for n in os.listdir(self.d) if n != 'home'], []); calls.clear()          # no half of the work
        with mock.patch.object(work, 'embed', embed): a.save_as(p); self.wait()
        self.assertEqual([len(c) for c, _ in calls], [sum(r.to != sort_omf.LEFT_OUT and (r.to in sort_omf.extra_tracks(a.rows, a.job.template)) == x for r in a.rows) for x in (False, True)]); self.assertEqual({f for _, f in calls}, {a.job.folder}); self.assertEqual(a.inside_box['text'], 'Embedded'); self.assertIn('The audio is inside', self.said[-1][1]); self.assertNotIn('First copy', self.said[-1][1])
        self.assertEqual(sorted(n for n in os.listdir(self.d) if n != 'home'), ['I extra mics.omf', 'I.omf']); self.assertEqual(set(handles), {None}); handles.clear(); choose(main.PART); self.assertTrue(work.Memory(a.memory.path).short); self.assertEqual((a.frames.get(), self.state(a.field)), ('25', 'normal')); self.assertIn('= 1.0 s', a.note.cget('text'))
        with mock.patch.object(work, 'embed', embed): a.save_as(os.path.join(self.d, 'J.omf')); self.wait()
        self.assertEqual(handles, [48000, 48000])
        for n, want in (('50', 96000), ('0', 0), ('7', 13440)):          # The user's own handles, in frames
            handles.clear(); a.field.entry.delete(0, 'end'); a.field.entry.insert(0, n); self.root.update(); self.assertEqual(work.Memory(a.memory.path).frames, int(n))
            with mock.patch.object(work, 'embed', embed): a.save_as(os.path.join(self.d, 'K%s.omf' % n)); self.wait()
            self.assertEqual(handles, [want, want])
        a.field.entry.insert(0, 'x-'); self.assertEqual(a.frames.get(), '7'); a.field.entry.delete(0, 'end'); self.root.update(); a.save_as(os.path.join(self.d, 'L.omf')); self.wait(); self.assertIn('type the handles in frames', self.said[-1][1]); self.assertFalse(os.path.exists(os.path.join(self.d, 'L.omf'))); self.assertEqual(work.Memory(a.memory.path).frames, 7)

    def test_two_booms(self):
        k = '10FG-C-INTE'; a = self.ready(k); self.assertEqual((a.booms_of(k), self.state(a.also)), ((0,), 'disabled')); a.mics.selection_set('1'); self.root.update(); self.assertEqual(self.state(a.also), 'normal'); a.also.invoke(); self.root.update()
        self.assertEqual((a.boom[k], a.also.cget('text'), a.rec.item(a.rec.selection()[0], 'values')[2]), ([0, 1], 'Not a second boom', 'Mic 1 + Mic 2 (your choice)')); self.assertIn('boom 2', a.mics.item('1', 'values')[0]); self.assertEqual(work.Memory(a.memory.path).boom(a.job)[k], [0, 1])
        l = [r for r in a.rows if work.series(self.app.of[r.clip]['rec']) == k and r.to != sort_omf.LEFT_OUT]; self.assertTrue(l); self.assertLessEqual({r.to.upper().replace('B', '').replace('C', '') for r in l}, {'DX 1', 'DX 2', 'DX1', 'DX2'})
        a.also.invoke(); self.assertEqual(a.boom[k], 0); a.none.invoke(); self.assertEqual(a.booms_of(k), ())

    def test_space_after_a_button_in_the_boom_tab(self):
        a = self.app; a.set_path('omf', SRC); a.start(); self.wait(); self.front(); a.tabs.select(a.boom_tab); self.root.update(); k = '9FG-C-HALL'; a.rec.selection_set(str(list(a.recs).index(k))); self.root.update(); a.boom[k] = 2
        def click(b):        # a real click: the button takes the keys
            b.focus_force(); self.root.update(); b.event_generate('<Enter>'); b.event_generate('<ButtonPress-1>', x=5, y=5); b.event_generate('<ButtonRelease-1>', x=5, y=5); self.root.update()
        def space(): w = self.root.focus_get(); w.event_generate('<KeyPress-space>'); w.event_generate('<KeyRelease-space>'); self.root.update()
        for n, b, at in ((1, a.next, 1), (2, a.next, 2), (3, a.prev, 1)):
            click(b); self.assertEqual((a.at[k], a.mics.selection(), a.mics.focus(), self.root.focus_get()), (at, ('0',), '0', a.mics)); space(); self.assertEqual((len(self.played), a.at[k]), (n, at)); space(); self.assertEqual((len(self.played), a.ends), (n, 0))
        a.mics.selection_set('1'); self.root.update(); click(a.none); self.assertIsNone(a.boom[k]); space(); self.assertEqual((len(self.played), a.mics.selection()), (4, ('1',))); click(a.stop1); self.assertEqual(a.ends, 0); space(); self.assertEqual(len(self.played), 5); space(); click(a.play); space(); self.assertEqual((len(self.played), a.ends), (6, 0))

    def test_the_first_page_has_no_empty_room(self):
        """User, 30 Dec 2026: "there is a lot of empty room when opening checkerboy, fix that". Also after choosing, while it reads, and in a small window"""
        self.front(); a = self.app; f = a.file_tab
        def full(*top):
            self.root.update(); l = [w for w in f.winfo_children() if w.winfo_ismapped()]; self.assertEqual({w for w in l if w.winfo_y() == 0}, set(top)); self.assertGreaterEqual(max(w.winfo_y() + w.winfo_height() for w in l), f.winfo_height() - 2)
            for w in top:
                for x in w.winfo_children():
                    if x.winfo_ismapped(): self.assertTrue(0 <= x.winfo_y() and x.winfo_y() + x.winfo_height() <= w.winfo_height(), (x, x.winfo_y(), x.winfo_height(), w.winfo_height()))
                self.assertLess(min(x.winfo_y() for x in w.winfo_children()), w.winfo_height() // 3)
        for size in ('1560x1080', '1220x800'):
            self.root.geometry(size + '+60+40'); full(a.zone, a.empty); a.loading = a.busy = True; a.refresh(); full(a.steps); a.loading = a.busy = False; a.refresh()
        asked = []
        with mock.patch.object(main.filedialog, 'askopenfilename', lambda **k: asked.append(k) or os.path.normpath(SRC)): a.zone.event_generate('<ButtonRelease-1>', x=30, y=30); self.root.update()
        self.assertEqual((len(asked), a.path['omf'], a.zone_name.cget('text'), a.show['omf'].cget('text')), (1, os.path.normpath(SRC), os.path.basename(SRC), os.path.dirname(os.path.normpath(SRC)))); full(a.zone, a.empty)

    def test_an_omf_without_dialogue_or_questions(self):
        """No scenes and nothing to check: the clips are shown, never only empty lists (User, 30 Dec 2026: "it gave me no files in checkerboy at all")"""
        self.here(); a = self.app; real = work.prepare
        def quiet(*x): job = real(*x); job.moments = []; return job
        with mock.patch.object(work, 'prepare', quiet), mock.patch.object(sort_omf, 'change_scenes'), mock.patch.object(main.sort_omf, 'shared', lambda rows, *x: [r._replace(check=False) for r in rows]): a.set_path('omf', SRC); a.start(); self.wait()
        self.assertEqual((a.tabs.select(), a.what.get()), (str(a.clip_tab), 'All clips')); self.assertEqual(len(a.list.get_children()), len(a.rows)); self.assertTrue(a.rows); a.what.set('Please check'); a.fill_clips(); self.assertIn('Nothing to check', a.list.words)

    def test_a_loading_bar_for_every_step(self):
        self.here(); a = self.app; go = threading.Event(); at = lambda: [(str(b.cget('mode')), round(float(b.cget('value'))), str(t.cget('text'))) for _, b, t, _ in a.step_rows]; dots = lambda: [str(d.cget('state')) for *_, d in a.step_rows]
        def prepare(omf, txt, template, say, temp): say(0); say(1, .5, '5 of 10 files'); go.wait(20); say(7); raise work.Problem('stop')
        a.set_path('omf', SRC); self.root.update(); self.assertEqual((a.empty.winfo_manager(), a.steps.winfo_manager()), ('grid', ''))
        with mock.patch.object(work, 'prepare', prepare):
            a.start(); self.until(lambda: '5 of 10 files' in [x[2] for x in at()]); self.assertEqual((a.empty.winfo_manager(), a.steps.winfo_manager(), a.status.cget('text')), ('', 'grid', 'Step 2 of 8'))
            self.assertEqual(at(), [('determinate', 100, 'Done'), ('determinate', 50, '5 of 10 files')] + [('determinate', 0, '')] * 6); self.assertEqual(dots(), ['done', 'now'] + ['wait'] * 6); go.set(); self.wait()
        self.assertEqual(self.said, [('error', 'stop')]); self.assertEqual((a.empty.winfo_manager(), a.steps.winfo_manager()), ('grid', '')); self.assertEqual([x[2] for x in at()], ['Done'] * 7 + ['Working…'])
        a.step(0); self.assertEqual(at()[0][0], 'indeterminate'); a.step(0, .25); self.assertEqual(at()[0], ('determinate', 25, '25 %'))

    @unittest.skipUnless(os.path.exists(PTXT), 'no real template here')
    def test_pro_tools_template(self):
        a = self.app; self.drop(PTXT); p = os.path.normpath(PTXT); self.assertEqual((a.path['template'], a.memory.template, self.said), (p, p, [])); self.assertTrue(a.show['template'].cget('text').endswith('(60 tracks)'))
        a.set_path('omf', SRC); a.start(); self.wait(); self.assertEqual(a.job.template, work.tracks_in(work.TEMPLATE)); self.assertEqual(self.said, [])

    def test_a_message_of_our_own(self):
        """User, 30 Dec 2026: in the look of Checkerboy, and no sound. So it is not a message of Windows"""
        a = self.app; self.front(); seen = []; parts = [work.Part(files=[('A.aaf', 'first')]), work.Part('Tracks', '1. One\n2. Two', names='DX 9, DX 10'), work.Part(text='D:\\' + 'long' * 60)]
        def look(do):
            def f():
                w = main.ui.showing; self.root.update(); seen.append((w.winfo_ismapped(), a.free(), len(w.buttons), w.winfo_width() < self.root.winfo_width())); a.close(); self.assertTrue(self.root.winfo_exists()); do(w)          # the main window does not close or take files now
            self.root.after(150, f)
        look(lambda w: w.buttons[0].invoke()); self.assertEqual(self.message(self.root, 'good', 'Saved', parts), 'OK')
        look(lambda w: w.buttons[1].invoke()); self.assertEqual(self.message(self.root, 'wait', 'Still working', [work.Part(text='Close?')], ('Keep open', 'Close')), 'Close')
        look(lambda w: (w.focus_force(), w.update(), w.event_generate('<Escape>'))); self.assertEqual(self.message(self.root, 'wait', 'Still working', [work.Part(text='Close?')], ('Keep open', 'Close')), 'Keep open')
        self.assertEqual(seen, [(1, False, 1, True), (1, False, 2, True), (1, False, 2, True)]); self.assertIsNone(main.ui.showing); self.assertTrue(a.free())
        for f in os.listdir(work.HERE): f.endswith('.py') and not f.startswith('test_') and self.assertNotRegex(open(os.path.join(work.HERE, f), encoding='utf-8').read(), r'messagebox|MessageBeep|\.bell\(', f)

    @unittest.skipUnless(os.path.exists(PTXT), 'no real template here')
    def test_second_omf_for_the_mics_that_do_not_fit(self):
        a = self.app; self.assertTrue(a.second.get()); a.set_path('template', os.path.normpath(PTXT)); a.set_path('omf', SRC); a.start(); self.wait(); on = a.rows; have = {t.replace(' (Stereo)', '') for t in a.job.template}
        a.second.set(False); a.set_second(); off = a.rows; self.assertFalse(work.Memory(a.memory.path).second); a.second.set(True); a.set_second(); self.assertEqual(a.rows, on); self.assertTrue(work.Memory(a.memory.path).second)
        far = sort_omf.extra_tracks(on + off, a.job.template); extra = lambda r: r.to in far; self.assertEqual([extra(r) for r in on], [extra(r) for r in off]); self.assertEqual([r for r in on if not extra(r)], [r for r in off if not extra(r)])      # what fits stays where it was
        was = lambda r: a.job.was.get(r.to, r.to).replace('B', ''); names = dict.fromkeys(was(r) for r in on if extra(r)); self.assertEqual({(r.clip, was(r)) for r in on if extra(r)}, {(r.clip, r.to.replace('B', '')) for r in off if extra(r)}); self.assertIn('extra tracks', a.status.cget('text'))      # and the others keep their number
        p = os.path.join(self.d, 'E.omf'); a.save_as(p); self.wait(); self.assertEqual([t for k, t in self.said if k == 'error'], []); q = os.path.join(self.d, 'E extra mics.omf'); self.assertEqual(a.saved[1], q); self.assertIn('extra mics', self.said[-1][1]); self.assertIn('2. Click the name of the track DX 8, then Track > Duplicate. Number of Duplicates: 20.\n', self.said[-1][1]); self.assertIn('DX 8.dup1 to DX 8.dup15: the extra mics\nDX 8.dup16 to DX 8.dup20: what goes on DX C', self.said[-1][1]); self.assertNotIn('Your template does not have', self.said[-1][1]); A, B = read_timeline(p), read_timeline(q)
        self.assertEqual({c.track for c in A} - have, set())          # User, 30 Dec 2026: only tracks of the template in the first file, also no DX C
        self.assertFalse({c.track.lower() for c in B} & {t.lower() for t in have}); self.assertEqual([f for f in os.listdir(self.d) if f.endswith('.csv')], [])          # so Match Tracks replaces nothing; and no plan file
        self.assertEqual({c.track for c in B}, {'DX 8.dup%d' % n for n in range(1, 21)}); self.assertEqual(a.job.was, {'DX 8.dup%d' % i: t for i, t in enumerate(['DX %d' % n for n in range(9, 24)] + ['DX C%d' % n for n in (1, 3, 4, 5, 6)], 1)})
        key = lambda c: (c.wav, c.wav_start, c.start, c.end, c.name, c.fade_in, c.fade_out); of = {r.clip[:3]: r.to for r in on}; want = Counter((of[c[1:4]], *key(c)) for c in a.job.clips if of[c[1:4]] != sort_omf.LEFT_OUT)
        self.assertEqual(Counter((c.track, *key(c)) for c in A + B), want); self.assertEqual(want.total(), 2424); a.save_as(p); self.wait(); self.assertEqual(self.said[-1][0], 'error')
        self.assertNotIn('Special characters', self.said[-2][1]); a.save_as(os.path.join(self.d, 'Client’s é.omf')); self.wait(); self.assertIn('Special characters (’ é) are out', self.said[-1][1]); self.assertNotIn('Client’s', self.said[-1][1]); self.assertEqual([os.path.basename(f) for f in a.saved[2]], ['Clients e.omf', 'Clients e extra mics.omf']); self.assertTrue(filecmp.cmp(p, a.saved[2][0], False))

    def test_the_user_says_what_a_clip_is(self):
        """User, 30 Dec 2026: "an option to like mark or flag the files as sfx, music, foley, dialog". In the list of clips, for the whole recording, remembered, and it can be taken back"""
        a = self.app; a.set_path('omf', SRC); a.start(); self.wait(); self.front(); a.tabs.select(a.clip_tab); self.root.update(); first = list(a.rows); n = len(a.shown); self.assertGreater(n, 5); self.assertEqual((self.state(a.is_a), self.state(a.no_mark)), ('disabled', 'disabled'))
        a.list.selection_set('0'); self.root.update(); c = a.shown[0].clip; rec = a.job.known.rec(c.name); mine = [r for r in a.rows if a.job.known.rec(r.clip.name) == rec]; self.assertEqual((a.is_a.get(), self.state(a.is_a), self.state(a.no_mark)), ('', 'normal', 'disabled')); self.assertIn('all %d clips' % len(mine), a.counts_for.cget('text'))
        a.is_a.pick('SFX'); self.wait(); now = [r for r in a.rows if a.job.known.rec(r.clip.name) == rec]; self.assertEqual({r.to[:3] for r in now if r.to != sort_omf.LEFT_OUT}, {'FX '}); self.assertFalse(any(r.check for r in now)); self.assertIn('you marked it as SFX', a.status.cget('text'))
        self.assertLess(len(a.shown), n); self.assertEqual(a.list.selection(), ('0',)); self.assertNotEqual(a.shown[0].clip, c); self.assertEqual(a.is_a.get(), '')          # the question is gone, the next one is chosen
        a.what.set('Marked by you'); a.fill_clips(); self.assertEqual(len(a.shown), len(mine)); marked = list(a.rows); a.start(); self.wait(); self.assertEqual(a.rows, marked)          # remembered
        a.what.set('Marked by you'); a.fill_clips(); a.list.selection_set('0'); self.root.update(); self.assertEqual((a.is_a.get(), self.state(a.no_mark)), ('SFX', 'normal')); a.no_mark.invoke(); self.wait(); self.assertEqual((a.rows, a.shown), (first, [])); self.assertEqual(work.Memory(a.memory.path).marks(a.job), {'files': {}, 'clips': {}}); self.assertEqual(self.state(a.is_a), 'disabled')
        p = os.path.join(self.d, 'm.omf'); a.what.set('Please check'); a.fill_clips(); a.list.selection_set('0'); self.root.update(); a.is_a.pick('Music'); self.wait(); to = Counter(r.to for r in a.rows if r.to != sort_omf.LEFT_OUT); a.save_as(p); self.wait(); self.assertEqual([t for k, t in self.said if k == 'error'], []); self.assertEqual(Counter(c.track for f in a.saved[2] for c in read_timeline(f)), to)

    def test_bars_that_glide(self):
        """User, 30 Dec 2026: "i want the loading bars ... to be fancier and smoother". A bar never shows more than is done, it gets there, and then nothing moves any more"""
        a = self.app; self.front(); a.empty.grid_remove(); a.steps.grid(); a.step(1, 0); self.root.update(); bar, text, dot = a.step_rows[1][1:]; clock = bar.clock(); seen = []; self.assertTrue(bar.seen)
        a.step(1, .5); end = time.time() + 3
        while time.time() < end and bar.shown < .5: self.root.update(); seen.append(bar.shown); self.assertEqual(text.cget('text'), '%d %%' % (bar.shown * 100 + 1e-6)); time.sleep(.002)
        self.assertEqual((bar.shown, text.cget('text')), (.5, '50 %')); self.assertEqual(seen, sorted(seen)); self.assertGreater(len(set(seen)), 15); self.assertIn(dot, clock.live)
        a.step(1, None); self.until(lambda: bar.free == 1); self.assertEqual(text.cget('text'), 'Working…')
        a.step(8); self.assertEqual(a.status.cget('text'), 'Step 8 of 8'); self.until(lambda: clock.timer is None); self.assertEqual(([b.shown for _, b, _, _ in a.step_rows], [d.pop for *_, d in a.step_rows], clock.live), ([1] * 8, [1] * 8, []))
        a.step(0); self.root.update(); self.assertIn(a.step_rows[0][1], clock.live); a.steps.grid_remove(); self.root.update(); self.until(lambda: clock.timer is None); a.step(3, .25); self.assertEqual((clock.live, a.step_rows[3][1].shown), ([], .25))          # what nobody sees does not move
    def test_the_last_bar_fills_before_the_page_changes(self):
        a = self.app; at = []; stop = threading.Event()
        with mock.patch.object(a, 'read', lambda x: (stop.wait(20), 'job')[1]), mock.patch.object(a, 'ready', lambda j: at.append((j, a.busy, [round(float(b.cget('value'))) for _, b, _, _ in a.step_rows]))):
            a.set_path('omf', SRC); a.start(); stop.set(); t = time.time(); self.wait()
        self.assertEqual(at, [('job', False, [100] * 8)]); self.assertGreaterEqual(time.time() - t, main.FULL / 1000 - .05)
        with mock.patch.object(a, 'read', side_effect=work.Problem('stop')): a.start(); self.wait()
        self.assertEqual(self.said, [('error', 'stop')])

    def test_no_markers_from_pro_tools(self):
        """User, 30 Dec 2026: "i dont think we need the option to import markers from pro tools" """
        a = self.app; self.assertEqual((sorted(a.path), sorted(a.pick)), (['omf', 'template'], ['omf', 'template'])); a.set_path('omf', SRC); was = dict(a.path)
        for y in (0, 10): self.said.clear(); self.drop(TXT, y=y); self.assertIn('Markers are not needed', self.said[-1][1]); self.assertEqual(a.path, was)

    def drop(self, *paths, y=0):
        """The same message that Windows sends after a real drop"""
        d = struct.pack('<IiiII', 20, 5, y, 0, 1) + ('\0'.join(paths) + '\0\0').encode('utf-16-le'); k = ctypes.WinDLL('kernel32'); k.GlobalAlloc.restype = k.GlobalLock.restype = ctypes.c_void_p; k.GlobalLock.argtypes = k.GlobalUnlock.argtypes = ctypes.c_void_p,
        h = k.GlobalAlloc(0x42, ctypes.c_size_t(len(d))); ctypes.memmove(k.GlobalLock(h), d, len(d)); k.GlobalUnlock(h); drop.user.PostMessageW(ctypes.c_void_p(self.app.hwnd), drop.WM_DROPFILES, ctypes.c_void_p(h), None)
        end = time.time() + .3
        while time.time() < end: self.root.update(); time.sleep(.01)
    def takes(self): return bool(drop.user.GetWindowLongW(ctypes.c_void_p(self.app.hwnd), -20) & 0x10)

    def test_drop(self):
        self.front(); a = self.app; row = lambda k: a.pick[k].winfo_rooty() - self.root.winfo_rooty() + a.pick[k].winfo_height() // 2; own = os.path.join(self.d, 'Señor Šime 日本 ' + 'x' * 60 + '.txt'); shutil.copy(work.TEMPLATE, own)
        self.assertTrue(self.takes()); self.drop(SRC); self.assertEqual((a.path['omf'], self.said), (SRC, [])); self.assertEqual(self.state(a.go), 'normal')
        self.drop(own, y=row('omf')); self.assertIn('Is it your template?', self.said.pop()[1]); self.assertEqual(a.path['template'], work.TEMPLATE)
        self.drop(own, y=row('template')); self.assertEqual((a.path['template'], a.memory.template, self.said), (own, own, []))
        a.busy = True; a.refresh(); self.assertFalse(self.takes()); a.set_path('omf', ''); self.drop(SRC); self.assertEqual(a.path['omf'], ''); a.busy = False; a.refresh(); self.assertTrue(self.takes())
        with mock.patch.object(drop, 'enabled', lambda h: False): self.drop(SRC); self.assertEqual(a.path['omf'], '')

    def test_files_of_a_second_start_wait(self):
        a = self.app; a.busy = True; a.q.put(('later', [SRC])); end = time.time() + .3
        while time.time() < end: self.root.update(); time.sleep(.01)
        self.assertEqual((a.path['omf'], a.waiting), ('', [[SRC]])); a.busy = False; self.until(lambda: a.path['omf'] == SRC); self.assertEqual((a.waiting, self.said), ([], []))

    def test_omf_without_audio_says_so(self):
        p = os.path.join(self.d, 'x.omf'); shutil.copy(SRC, p); a = self.app; a.set_path('omf', p); a.start(); self.wait()
        self.assertEqual(self.said[-1][0], 'error'); self.assertIn('2610 of the 2610 audio files are missing', self.said[-1][1]); self.assertEqual((self.state(a.save), self.state(a.go)), ('disabled', 'normal'))

    def test_fault_in_the_program_is_written_down(self):
        self.here()
        with mock.patch.object(work, 'prepare', side_effect=KeyError('oops')): self.app.set_path('omf', SRC); self.app.start(); self.wait()
        with open(os.path.join(self.d, 'home', 'last fault.txt'), encoding='utf-8') as f: self.assertIn('oops', f.read())


if __name__ == '__main__': unittest.main()
