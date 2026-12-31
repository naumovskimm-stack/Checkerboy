"""mp3, m4a, flac and stereo WAV in a project. Needs ffmpeg and the small test OMF of the handover folder; the project is made up from it, nothing real is used."""
import array, gc, math, os, random, shutil, subprocess, time, tkinter as tk, unittest, wave
from unittest import mock
import main, work, sort_omf
import convert
from convert import find_ffmpeg
from test_copies import Made
from test_embed import AUDIO, Inside
from test_timeline import SMALL
from timeline import read_timeline, _Omf
N = 672000


def noise(seed):
    r = random.Random(seed); y = 0.0; out = array.array('h')
    for _ in range(N): y += .3 * (r.uniform(-1, 1) - y); out.append(int(y * 20000))          # soft noise: every place in it is different, and mp3 keeps it well
    return out


class Project(Made):
    raw = {k: noise(k) for k in 'LRMF'}
    def setUp(self):
        super().setUp(); self.home = os.path.join(self.dir, 'project'); self.files = os.path.join(self.home, 'Audio Files'); shutil.copytree(AUDIO(SMALL), self.files); self.omf = os.path.join(self.home, 'show.omf'); self.temp = os.path.join(self.dir, 'temp'); os.mkdir(self.temp)
        self.stereo(0, 2, 'song.mp3'); self.file(1, 'voice.m4a'); self.file(5, 'S2 é.flac'); self.save(); shutil.move(self.src, self.omf); self.clips = read_timeline(self.omf)
        self.sound('song.mp3', 'LR', '-ar', '44100', '-b:a', '320k'); self.sound('voice.m4a', 'M', '-b:a', '256k'); self.sound('S2 é.flac', 'F')
    def sound(self, name, which, *how):
        p = os.path.join(self.dir, 'in.wav'); v = array.array('h', [x for t in zip(*(self.raw[k] for k in which)) for x in t])
        with wave.open(p, 'wb') as w: w.setnchannels(len(which)); w.setsampwidth(2); w.setframerate(48000); w.writeframes(v.tobytes())
        subprocess.run([find_ffmpeg(), '-v', 'error', '-y', '-i', p, *how, os.path.join(self.files, name)], check=True)
    def state(self): return {n: (os.path.getsize(p), os.stat(p).st_mtime_ns) for n in os.listdir(self.files) for p in [os.path.join(self.files, n)]}
    def read(self): return work.prepare(self.omf, temp=self.temp)
    def rows(self, job): return sort_omf.sort(job)
    def same(self, got, which, at, exact=False):
        want = [x / 32768 for x in self.raw[which][at:at + len(got)]]
        if exact: return self.assertEqual(list(got), want)
        self.assertGreater(math.sumprod(got, want) / math.sqrt(math.sumprod(got, got) * math.sumprod(want, want)), .95, which)

    def test_reading(self):
        before = self.state(); steps = []; job = work.prepare(self.omf, temp=self.temp, say=lambda *a: steps.append(a)); self.assertEqual(self.state(), before); self.assertEqual((job.source, job.converted, len(job.copies)), (self.omf, 3, 4)); self.assertNotEqual(job.omf, self.omf)
        self.assertRegex(job.notes[0], r'^3 sound files are not mono .* for example S2 é.flac \(FLAC\)'); self.assertEqual(len(job.notes), 1, job.notes); self.assertIn((1, .5, 'Making WAV copies, 3 of 3'), steps)
        part = [s[1] for s in steps if s[0] == 1]; self.assertEqual(part, sorted(part)); self.assertEqual(part[-1], 1)
        self.assertEqual([c[:5] for c in job.clips], [c[:5] for c in self.clips])
        for i, k in ((0, 'L'), (2, 'R'), (1, 'M'), (5, 'F')): c = next(c for c in job.clips if c.id == self.clips[i].id); self.same(job.audio.values(c.wav, c.wav_start + 5000, c.wav_start + 53000), k, c.wav_start + 5000, k == 'F')
        self.assertTrue(os.listdir(self.temp)); del job, c; gc.collect(); self.assertEqual(os.listdir(self.temp), [])           # nobody uses the copies any more

    def test_saving(self):
        before = self.state(); job = self.read(); rows = self.rows(job); a, b = (os.path.join(self.home, n) for n in ('a.omf', 'b.omf')); work.save(job, rows, a); now = self.state()
        self.assertEqual({n: now[n] for n in before}, before); self.assertEqual(set(now) - set(before), set(job.copies)); work.save(job, rows, b); self.assertEqual(self.state(), now)          # used again
        for w in _Omf(a).wavs().values(): self.assertTrue(os.path.isfile(os.path.join(self.files, w)), w)
        old = {(c.name, c.start, c.end): c for c in job.clips}; new = read_timeline(a); stay = [r for r in rows if r.to != sort_omf.LEFT_OUT]; self.assertEqual(len(new), len(stay)); fresh = work.Sounds(self.files, {})
        for c in new: x = old[c.name, c.start, c.end]; self.assertEqual((c.wav, c.wav_start, c.end), (x.wav, x.wav_start, x.end)); self.assertEqual(fresh.raw(c.wav, c.wav_start, c.wav_start + 9000), job.audio.raw(x.wav, x.wav_start, x.wav_start + 9000))
        again = work.prepare(a, temp=self.temp); self.assertEqual((again.copies, again.converted, again.omf), ({}, 0, a))          # Checkerboy opens its own file, without new copies

    def test_an_embedded_omf(self):
        """Opened without its files; saved with its sound beside the new OMF, or inside it again"""
        job = self.read(); d = os.path.join(self.dir, 'other'); os.mkdir(d); p = os.path.join(d, 'inside.omf'); work.save(job, self.rows(job), p, inside=True); old = {(c.name, c.start, c.end): job.audio.raw(c.wav, c.wav_start, c.wav_start + c.end - c.start) for c in job.clips}; del job; gc.collect()
        with open(p, 'rb') as f: whole = f.read()
        steps = []; job = work.prepare(p, temp=self.temp, say=lambda *a: steps.append(a)); rows = self.rows(job); n = len([r for r in rows if r.to != sort_omf.LEFT_OUT]); self.assertTrue(n and job.unpacked); self.assertEqual((job.source, os.listdir(d), job.notes), (p, ['inside.omf'], [])); self.assertIn((0, .9, 'Taking the sound out'), steps); self.assertEqual([s[1] for s in steps if s[0] == 0 and s[1:] and s[1] is not None], sorted(s[1] for s in steps if s[0] == 0 and s[1:] and s[1] is not None))
        def same(clips, sounds):
            self.assertEqual(len(clips), n)
            for c in clips: self.assertEqual(sounds.raw(c.wav, c.wav_start, c.wav_start + c.end - c.start), old[c.name, c.start, c.end])
        a, b, e = (os.path.join(d, x) for x in ('a.omf', 'b.omf', 'e.omf')); files = os.path.join(d, 'Audio Files')
        with mock.patch.object(sort_omf, 'save', side_effect=KeyError), self.assertRaises(KeyError): work.save(job, rows, a)
        self.assertEqual(os.listdir(d), ['inside.omf'])          # nothing stays after a fault, also no folder
        said = work.plain(work.saved_parts(job, rows, a, *work.save(job, rows, a), False)); self.assertIn('Keep the folder "Audio Files" there', said); self.assertIn(files, said); self.assertNotIn('First copy', said); self.assertNotIn(self.temp, said)
        same(read_timeline(a), work.Sounds(files, {})); have = sorted(os.listdir(files)); work.save(job, rows, b); self.assertEqual(sorted(os.listdir(files)), have)
        work.save(job, rows, e, inside=True); again = work.prepare(e, temp=self.temp); same(again.clips, again.audio)
        with open(os.path.join(files, have[0]), 'ab') as f: f.write(b'x')
        with self.assertRaisesRegex(work.Problem, 'could not put the sound files.*\n.*\n\nAnother file has this name'): work.save(job, rows, os.path.join(d, 'c.omf'))
        with open(p, 'rb') as f: self.assertEqual(f.read(), whole)
        del job, again; gc.collect(); self.assertEqual(os.listdir(self.temp), [])

    def test_failed_save_leaves_nothing(self):
        job = self.read(); rows = self.rows(job); before = self.state(); p = os.path.join(self.home, 'a.omf')
        with mock.patch.object(sort_omf, 'save', side_effect=KeyError), self.assertRaises(KeyError): work.save(job, rows, p)
        self.assertEqual(self.state(), before); n = max(job.copies)
        with open(os.path.join(self.files, n), 'w') as f: f.write('something else')
        before = self.state()
        with self.assertRaisesRegex(work.Problem, 'could not put the WAV copies.*\n.*\n\nAnother file has this name'): work.save(job, rows, p)
        self.assertEqual(self.state(), before); self.assertEqual(sorted(os.listdir(self.home)), ['Audio Files', 'show.omf'])
        os.utime(self.omf, (1, 1))
        with self.assertRaisesRegex(work.Problem, 'changed after'): work.save(job, rows, p)

    def test_embedded(self):
        before = self.state(); job = self.read(); rows = self.rows(job); p = os.path.join(self.home, 'a.omf'); size = max(work.embedded_sizes(job, work.in_use(job, rows))); work.save(job, rows, p, inside=True); self.assertEqual(self.state(), before)
        self.assertLessEqual(os.path.getsize(p), size); self.assertGreater(os.path.getsize(p), .8 * size); f = Inside(p); n = 0
        for (track, start, length), nest in f.ob.items():
            m, at, _, *_ = f.follow(nest); d = f.sound[m]; i = d.find(b'data') + 8 if isinstance(d, bytes) else 0; hits = [c for c in job.clips if (c.start, c.end - c.start) == (start, length) and job.audio.raw(c.wav, c.wav_start, c.wav_start + 9000) == d[i + at * job.audio.head(c.wav)[0]:][:9000 * job.audio.head(c.wav)[0]]]; self.assertEqual(len(hits), 1, (track, start)); n += 1
        self.assertEqual(n, sum(r.to != sort_omf.LEFT_OUT for r in rows))

    def test_one_file_that_does_not_work_never_stops_the_others(self):
        self.o = _Omf(self.omf); self.file(8, 'wide.wav'); self.src = self.omf + '2'; self.save(); os.replace(self.src, self.omf); self.sound('wide.wav', 'LR', '-c:a', 'pcm_s16le')           # stereo, but the OMF names only one channel of it
        job = self.read(); self.assertEqual(job.converted, 3); self.assertIn('wide.wav', {c.wav for c in job.clips}); self.assertRegex(' '.join(job.notes), '1 audio file could not be read completely, for example wide.wav .*which channel')
        work.save(job, self.rows(job), os.path.join(self.home, 'a.omf'))

    def test_a_file_that_is_too_short_never_stops_the_others(self):
        with mock.patch.object(Project, 'raw', {'M': self.raw['M'][:150000]}): self.sound('voice.m4a', 'M', '-b:a', '256k')
        job = self.read(); self.assertEqual(job.converted, 2); self.assertRegex(' '.join(job.notes), '1 audio file could not be read completely, for example voice.m4a .*too short for its clip: voice.m4a')

    def test_without_ffmpeg(self):
        with mock.patch.object(convert, 'find_ffmpeg', side_effect=ValueError('no ffmpeg here')):
            job = self.read(); self.assertEqual((job.copies, job.omf, len(job.clips)), ({}, self.omf, 9)); self.assertRegex(job.notes[0], '^3 audio files .*no ffmpeg here'); work.save(job, self.rows(job), os.path.join(self.home, 'a.omf'))
            self.sound('S1_FX.wav', 'L', '-ar', '44100', '-c:a', 'pcm_s16le')
            with self.assertRaisesRegex(work.Problem, '44100 Hz, for example S1_FX.wav.*\n.*no ffmpeg'): self.read()
        self.assertGreaterEqual(self.read().converted, 4)          # with ffmpeg this works too

    def test_window(self):
        """Read, play, save and close in the real window"""
        said = []; played = []
        with mock.patch.object(main.ui, 'message', lambda root, kind, title, parts, buttons=('OK',): (said.append(('error' if kind == 'error' else 'info', work.plain(parts))), buttons[-1])[1]), mock.patch.object(main.winsound, 'PlaySound', lambda p, f: p and played.append(os.path.getsize(p))):
            root = tk.Tk(); root.withdraw(); a = main.App(root, os.path.join(self.dir, 'home')); temp = a.temp

            def wait():
                end = time.time() + 60
                while a.busy and time.time() < end: root.update(); time.sleep(.01)
                root.update(); self.assertFalse(a.busy)
            a.set_path('omf', self.omf); a.start(); wait(); self.assertEqual([k for k, _ in said], ['info'], said); self.assertIn('I made WAV copies', said[0][1])
            a.what.set(main.SHOW[-1]); a.fill_clips(); a.list.selection_set(str(next(i for i, r in enumerate(a.shown) if r.clip.name == a.rows[0].clip.name))); a.play_clip(); wait(); self.assertEqual((len(played), len(said)), (1, 1), said)
            a.inside.set(False); a.save_as(os.path.join(self.home, 'a.omf')); wait(); self.assertEqual(said[-1][0], 'info'); self.assertIn('WAV copies of 3 sound files are now in this folder. Pro Tools needs them:\n' + self.files, said[-1][1])
            a.start(); wait(); self.assertEqual(len([n for n in os.listdir(temp) if n.startswith('checkerboy copies')]), 1)          # the copies of the first reading are gone
            a.close(); self.assertFalse(os.path.exists(temp))

    def test_text_for_a_file_that_cannot_be_read(self):
        with self.assertRaises(ValueError) as x: work.Sounds(self.files, {}).values('song.mp3', 0, 9)
        self.assertRegex(work.explain(x.exception), '^This sound file cannot be read:\nsong.mp3')


del Made
if __name__ == '__main__': unittest.main()
