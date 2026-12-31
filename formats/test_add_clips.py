"""Tests for add_clips.py.   "C:\\Program Files\\Python313\\python.exe" test_add_clips.py [Made] [Refused] [Apart] [Loud] [Episode] [Podcast] [Hidden]
Made:    a made-up OMF with beeps. Place, name, volume and every sample of the new clips, and then everything that the program does with an OMF.
Apart:   embed() and write_aaf() with apart=True, followed by the second readers of test_embed.py and test_aaf_writer.py.
Loud:    volumes far above 1, also the points of a real AAF on which add_clips() broke.
The real projects are only read (test_many: only their OMF; test_apart: also their sound, a file on D: that is online only is refused). Everything goes to the temp folder and is removed at the end."""
import os, random, struct, time, unittest
from fractions import Fraction
from unittest import mock
import add_clips as module
from aaf_writer import _gain, write_aaf
from add_clips import add_clips
from copies import use_copies
from embed import embed
from open_aaf import open_aaf
from test_aaf_writer import C, CLIPS, TRACKS, Clock, With, Seen, disk, sound, tone
from test_embed import AUDIO, Inside, chunks
from test_timeline import REAL, Base, Raw
from timeline import OmfError, _Omf, _read, read_timeline, write_sorted
from unpack import unpack

CHECK = 'CHECK yes', 'CHECK uhm'


def level(points, size, t):
    """The volume at sample t. points: from _gain, None = as recorded"""
    if points is None: return 1.
    for (a, x), (b, y) in zip(points, points[1:]):
        if a <= t <= b: return float(x + (y - x) * Fraction(t - a, b - a)) if b > a else float(y)


class Check(Base):
    def same(self, src, out, pieces, ids, near=1e-5):
        """The old clips byte by byte with the second reader, the new ones with their place, start in the recording and volume."""
        x, y = Raw(src), Raw(out); self.assertEqual(x.tracks, {t: r for t, r in y.tracks.items() if t in x.tracks}); self.assertEqual(x.timecode, y.timecode); self.assertLessEqual(x.media(), y.media()); self.assertEqual(y.orphans(), x.orphans()); self.assertEqual(len(set(y.numbers)), len(y.numbers))
        (o, (a, m, _)), (q, (b, n, _)) = ((v, _read(v)) for v in map(_Omf, (src, out))); self.assertEqual(b[:len(a)], a); self.assertEqual(len(b), len(a) + len(pieces)); old, new = {c.id: c for c in a}, {c.id: c for c in b}; self.assertEqual({len(r) and r[-1][0] + r[-1][2] for r in y.tracks.values()}, {len(r) and r[-1][0] + r[-1][2] for r in x.tracks.values()})
        for i, (was, start, end, name, track) in zip(ids, pieces):
            c, d = old[was], new[i]; self.assertEqual(d[1:], (track, start, end, name, c.wav, c.wav_start + start - c.start, 0, 0, None, None)); u, v = _gain(o, m[was], '', c.end - c.start), _gain(q, n[i], '', end - start)
            for t in range(0, end - start + 1, max(1, (end - start) // 7)): self.assertAlmostEqual(level(v, end - start, t), level(u, c.end - c.start, t + start - c.start), delta=near + 2 / (end - start))
        return new


    def apart(self, src, audio, handle, fps, copies={}):
        """Both embedded files of an OMF. Every clip: place, name, volume, every sample, time stamp. Every recording: only what its clips need. -> sizes, number of recordings"""
        clips = read_timeline(src); full = {}; a, b = (os.path.join(self.dir, 'apart' + x) for x in ('.omf', '.aaf')); t = time.time(); self.assertEqual(embed(src, audio, a, handle=handle, copies=copies, apart=True), [a]); mid = time.time()
        write_aaf(src, audio, b, [(x, 1) for x in dict.fromkeys(c.track for c in clips)], [dict(track=c.track, clip=c) for c in clips], fps, handle=handle, copies=copies, apart=True); print('\n%s: OMF %.1f s, AAF %.1f s' % (type(self).__name__, mid - t, time.time() - mid)); real = {}

        def head(w):
            """number of samples, bytes in one, time stamp"""
            if w not in full:
                p = copies.get(w) or os.path.join(audio, w); self.assertFalse(os.stat(p).st_file_attributes & 0x400000, 'online only')
                with open(p, 'rb') as f:
                    if f.read(4) == b'FORM':
                        f.seek(12)
                        while (h := f.read(8))[:4] != b'COMM': f.seek(-(-struct.unpack('>I', h[4:])[0] // 2) * 2, 1)
                        full[w] = struct.unpack('>I', f.read(6)[2:])[0], disk(p, 0, 1)[1], 0, None
                    else:
                        f.seek(12); at = None; stamp = 0
                        while len(h := f.read(8)) == 8:
                            n, = struct.unpack('<I', h[4:]); here = f.tell()
                            if h[:4] == b'fmt ': size = struct.unpack_from('<H', f.read(14), 12)[0]
                            if h[:4] == b'bext': stamp, = struct.unpack_from('<Q', f.read(346), 338)
                            if h[:4] == b'data': at = here, n
                            f.seek(here + n + n % 2)
                        full[w] = at[1] // size, size, stamp, at[0]
            return full[w]
        def played(c):
            if c.id not in real:
                n, size, _, at = head(c.wav); p = copies.get(c.wav) or os.path.join(audio, c.wav); long = c.end - c.start
                if at is None: real[c.id] = disk(p, c.wav_start, long)[0]
                else:
                    with open(p, 'rb') as f: f.seek(at + c.wav_start * size); real[c.id] = f.read(max(0, min(long, n - c.wav_start)) * size).ljust(long * size, b'\0')
            return real[c.id]
        def parts(uses, step=0, least=0):
            """uses = {recording: [(clip, its first sample in there)]}, long = {recording: samples}: nothing too much, and parts of one file that are kept apart do not touch"""
            by = {}
            for m, l in uses.items():
                w, = {c.wav for c, _ in l}; cut, = {c.wav_start - at for c, at in l}; n = head(w)[0]; first = min(c.wav_start for c, _ in l); last = max(c.wav_start + c.end - c.start for c, _ in l); low = max(0, first - handle)
                self.assertTrue(max(0, low - step) <= cut <= low or cut < step and low < step, (cut, low)); high = max(last, min(n, last + handle)); self.assertEqual(cut + long[m], max(high, cut + -(-least // head(w)[1]))); by.setdefault((w, cut % step if step else 0), []).append((cut, high))
                spans = sorted((c.wav_start - handle - step, c.wav_start + c.end - c.start + handle) for c, _ in l); end = spans[0][1]
                for x, y in spans[1:]: self.assertLessEqual(x, end); end = max(end, y)                       # and what is together, belongs together
            for l in by.values(): l.sort(); self.assertTrue(all(y[0] > x[1] for x, y in zip(l, l[1:])), l)
            return len(uses)

        old = Raw(src); new = Inside(a); want = {(c.track, c.start, c.end - c.start): c for c in clips}; self.assertEqual(set(new.ob), set(want)); self.assertEqual(new.timecode, old.timecode); uses = {}; long = {}; self.check_omf(a); self.assertEqual(len(new.media()), len(set(new.arr(new.get(1, 'HEAD:Mobs')))) - 1)
        with open(a, 'rb') as f: raw = f.read()
        o = _Omf(src); cs, nest, _ = _read(o); q = _Omf(a, raw); gain = {(c.track, c.start, c.end - c.start): _gain(o, nest[c.id], '', c.end - c.start) for c in cs}
        for key, x in new.ob.items():
            c = want[key]; m, at, n, tape, length, _ = new.follow(x); uses.setdefault(m, []).append((c, at)); long[m] = length; n_, size, stamp, _ = head(c.wav); d = new.sound[m]
            self.assertEqual(n, key[2]); self.assertEqual(d[44 + at * size:44 + (at + n) * size], played(c), c); self.assertEqual(q.text(q.mobs[q.get(q.refs(x, 'NEST:Slots')[0], 'SCLP:SourceID')], 'MOBJ:Name'), c.name); self.assertEqual(_gain(q, x, '', n), gain[key])
        for m, l in uses.items():
            c, at = l[0]; part = chunks(new.sound[m]); _, size, stamp, _ = head(c.wav); self.assertEqual(len(part[b'data']), long[m] * size)
            if b'bext' in part: self.assertEqual(struct.unpack_from('<Q', part[b'bext'], 338)[0], stamp + c.wav_start - at)
        used = {q.mobs[q.get(q.refs(x, 'NEST:Slots')[0], 'SCLP:SourceID')] for x in new.ob.values()}; self.assertEqual({i for i in q.mobs.values() if q.cls(i) == 'MMOB'}, used); self.assertEqual(set(uses), set(new.sound))          # no clip or sound that nothing plays
        count = parts(uses); s = Seen(b); uses = {}; long = s.sounds; no = {}
        by = {t: sorted((c for c in clips if c.track == t), key=lambda c: c.start) for t in s.tracks}; self.assertEqual(sum(map(len, by.values())), len(clips))
        for t, l in by.items():
            self.assertEqual(len(l), len(s.tracks[t][1]))
            for c, x in zip(l, s.tracks[t][1]):
                self.assertEqual(x[:4], (c.start, c.end, c.fade_in, c.fade_out)); (name, snd, size), = x[7]; self.assertEqual((name, snd), (c.name, played(c))); y = gain[c.track, c.start, c.end - c.start]; self.assertEqual(x[6] is None, y is None)
                for (i, u), (j, v) in zip(x[6] or (), y or ()): self.assertEqual(i, j); self.assertAlmostEqual(u, float(v), delta=1e-5)
        comp = next(m for m in s.f.content.mobs if type(m).__name__ == 'CompositionMob')
        for sl in comp.slots:
            if sl.name not in by: continue
            row = iter(by[sl.name])
            for x in sl.segment.components:
                if type(x).__name__ in ('Filler', 'Transition'): continue
                while type(x).__name__ == 'OperationGroup': x, = x['InputSegments'].value
                c = next(row); m = next(iter(next(iter(s.f.content.mobs.get(x.mob_id).slots)).segment.components)).mob_id; at = x.start * s.unit; uses.setdefault(m, []).append((c, at)); self.assertEqual(s.tape[m] + at, head(c.wav)[2] + c.wav_start)
        aafs = parts(uses, s.unit if s.unit > 1 else 0, 4096); s.close(); return os.path.getsize(a), os.path.getsize(b), count, aafs


class Made(With, Check):
    def pieces(self, i=None):
        i = i or self.ids; c = {c.id: c for c in read_timeline(self.src)}; s = lambda k, a, b: (i[k], c[self.ids[k]].start + a, c[self.ids[k]].start + b)
        return [(*s(5, 1000, 9001), 'uhm? 1', CHECK[1]), (*s(2, 5, 1005), 'yes? 1', CHECK[0]), (*s(0, 0, 192000), 'uhm? 1', 'Laughs '), (*s(0, 30001, 90000), 'Song L', CHECK[0]), (*s(3, 0, 3000), 'laugh? \u00e9', CHECK[1]), (*s(2, 1005, 1006), 'yes? 1', CHECK[0]), (*s(6, 0, 3840), 'Door', 'Laughs ')]

    def test_and_everything_after_it(self):
        p = self.pieces(); a, b = (os.path.join(self.dir, n) for n in ('a.omf', 'b.omf')); ids = add_clips(self.src, a, p); new = self.same(self.src, a, p, ids); self.check_omf(a); add_clips(self.src, b, p)
        with open(a, 'rb') as f, open(b, 'rb') as g: self.assertEqual(f.read(), g.read())             # the same every time
        self.assertEqual(list(dict.fromkeys(c.track for c in new.values()))[-3:], [CHECK[1], CHECK[0], 'Laughs ']); facts = lambda l: sorted((c.start, c.end, c.track, c.name, c.fade_in, c.fade_out) for c in l)
        tracks = list(dict.fromkeys(c.track for c in new.values())); own = {i: c.track for i, c in new.items()}; s = os.path.join(self.dir, 's.omf'); write_sorted(a, s, own, tracks[::-1]); self.assertEqual(facts(read_timeline(s)), facts(new.values())); self.check_omf(s)
        less = os.path.join(self.dir, 'less.omf'); gone = {self.ids[5], ids[1]}; write_sorted(a, less, {i: t for i, t in own.items() if i not in gone}, tracks, gone); self.assertEqual(facts(read_timeline(less)), facts(c for i, c in new.items() if i not in gone)); self.check_omf(less)

        def sounds(omf, folder): return sorted((c.start, c.track, c.name, disk(os.path.join(folder, c.wav), c.wav_start, c.end - c.start)) for c in read_timeline(omf))
        want = sounds(a, self.audio)
        for handle in (None, 960): inside = os.path.join(self.dir, 'in %s.omf' % handle); embed(s, self.audio, inside, handle=handle); q, home = unpack(inside, os.path.join(self.dir, 'out %s' % handle)); self.assertEqual(sounds(q, home), want)
        back = read_timeline(q); i = [next(c.id for c in back if c.track == d.track and c.start == d.start and c.end == d.end) for d in map(new.get, self.ids)]; p = self.pieces(i); p = [(*x[:4], 'Two ' + x[4]) for x in p]; z = os.path.join(self.dir, 'z.omf'); self.same(q, z, p, add_clips(q, z, p)); self.check_omf(z); self.assertEqual(len(sounds(z, home)), len(want) + len(p))          # after unpack
        plan = self.plan() + [dict(track=t, clip=c) for c, (*_, t) in zip(ids, self.pieces())]; aaf = os.path.join(self.dir, 'x.aaf'); write_aaf(a, self.audio, aaf, TRACKS + [(t, 1) for t in tracks[-3:]], plan, 25)
        r = Seen(aaf); self.assertEqual([(s, e, l[0][0], l[0][1:]) for t in tracks[-3:] for s, e, *_, l in r.tracks[t][1]], [(c.start, c.end, c.name, disk(os.path.join(self.audio, c.wav), c.wav_start, c.end - c.start)) for t in tracks[-3:] for c in new.values() if c.track == t]); r.close()
        q, home = open_aaf(aaf, os.path.join(self.dir, 'opened')); self.assertEqual([x for x in sounds(q, home) if x[1] in tracks[-3:]], [x for x in want if x[1] in tracks[-3:]])

    def test_copies_of_files(self):
        """The WAV copies come before or after"""
        w = os.path.join(self.dir, 'copy.wav'); sound(w, tone(300, 3), 24); a, b, c, d = (os.path.join(self.dir, n + '.omf') for n in 'abcd'); p = self.pieces()
        back = use_copies(self.src, a, {'Voice.aif': [w]}); self.assertEqual(back, {'copy.wav': w}); self.same(a, b, p, add_clips(a, b, p)); self.check_omf(b); add_clips(self.src, c, p); use_copies(c, d, {'Voice.aif': [w]}); self.check_omf(d); self.assertEqual(read_timeline(b), read_timeline(d))
        embed(b, self.audio, os.path.join(self.dir, 'in.omf'), copies=back); self.assertEqual(sum(x.wav == 'copy.wav' for x in read_timeline(b)), 6)


class Apart(With, Check):
    def make(self, l, name='pieces.omf'):
        """an OMF with only pieces: [(number of the clip, first sample in it, length, name)]"""
        c = read_timeline(self.src); p = [(c[k].id, c[k].start + a, c[k].start + a + n, name, 'CHECK %d' % (3 * k + i % 3)) for i, (k, a, n, name) in enumerate(l)]; a, b = os.path.join(self.dir, 'all.omf'), os.path.join(self.dir, name); ids = set(add_clips(self.src, a, p)); new = read_timeline(a)
        write_sorted(a, b, {x.id: x.track for x in new if x.id in ids}, sorted({x.track for x in new if x.id in ids}), [x.id for x in new if x.id not in ids]); os.remove(a); return b
    def both(self, src, handle, **k):
        r = self.apart(src, self.audio, handle, 25, **k); [os.remove(os.path.join(self.dir, 'apart' + x)) for x in ('.omf', '.aaf')]; return r

    def test_touching_or_not(self):
        """Two pieces of one recording with a gap of 2 handles stay together, one sample more and they go apart"""
        for gap, want in ((9999, 1), (10000, 1), (10001, 2)):
            src = self.make([(0, 20000, 5000, 'uhm?'), (0, 25000 + gap, 5000, 'uhm?')]); self.assertEqual(self.both(src, 5000)[2:], (want, want), gap); os.remove(src)
        src = self.make([(0, 9600, 5760, 'a'), (0, 48000, 5760, 'a'), (0, 11520, 40000, 'b')]); self.assertEqual(self.both(src, 0)[2], 1)               # a long one that covers the others

    def test_every_kind(self):
        """one name in many places, 16 and 24 bit, WAV and AIFF, odd places, moving volume, the start and the end of a file, silence after its end"""
        l = [(0, i * 13001, 2000 + 7 * i, 'uhm?') for i in range(14)] + [(1, 19200 * i, 3840, 'yes?') for i in range(9)] + [(3, 1920 * 9 * i, 1920, 'laugh? \u00e9') for i in range(6)] + [(2, 5 + i * 9000, 1001, 'uhm?') for i in range(6)] + [(5, i * 9999, 555, 'uhm? %d' % (i % 2)) for i in range(7)] + [(6, 0, 3840, 'x')] + [(7, 0, 1920, 'x'), (7, 19200, 19200, 'end')]
        src = self.make(l); sizes = [self.both(src, h)[2:] for h in (0, 1, 777, 4000, 48000)]; self.assertEqual(sizes, sorted(sizes, reverse=True)); self.assertGreater(sizes[0][0], 35); self.assertEqual(sizes[-1][0], 5)
        w = os.path.join(self.dir, 'copy.wav'); sound(w, tone(300, 3), 24); b = os.path.join(self.dir, 'copied.omf'); back = use_copies(src, b, {'Voice.aif': [w]}); self.both(b, 777, copies=back)
        inside = os.path.join(self.dir, 'in.omf'); embed(src, self.audio, inside, handle=777, apart=True); q, home = unpack(inside, os.path.join(self.dir, 'out')); facts = lambda omf, folder: sorted((c.start, c.track, c.name, disk(os.path.join(folder, c.wav), c.wav_start, c.end - c.start)) for c in read_timeline(omf)); self.assertEqual(facts(q, home), facts(src, self.audio))
        aaf = os.path.join(self.dir, 'in.aaf'); clips = read_timeline(src); write_aaf(src, self.audio, aaf, [(t, 1) for t in sorted({c.track for c in clips})], [dict(track=c.track, clip=c) for c in clips], 25, handle=777, apart=True); q, home = open_aaf(aaf, os.path.join(self.dir, 'opened')); self.assertEqual(facts(q, home), facts(src, self.audio))

    def test_whole_project_with_fades(self):
        """all the made-up clips, with fades, a crossfade and a moving volume"""
        self.both(self.src, 0); self.both(self.src, 960)

    def test_same_every_time_and_without_handle(self):
        src = self.make([(0, i * 13001, 2000, 'uhm?') for i in range(14)]); out = [os.path.join(self.dir, '%d.omf' % i) for i in range(4)]
        for p, k in zip(out, (dict(handle=9, apart=True), dict(handle=9, apart=True), dict(apart=True), {})): embed(src, self.audio, p, **k)
        data = [open(p, 'rb').read() for p in out]; self.assertEqual(data[0], data[1]); self.assertEqual(data[2], data[3]); self.assertLess(len(data[0]), len(data[2]) // 3)

    def test_several_files(self):
        """over the limit: whole tracks go to several files, each only with its own parts"""
        src = self.make([(0, i * 13001, 9000, 'uhm?') for i in range(14)]); limit = os.path.getsize(src) + 230_000; files = embed(src, self.audio, self.out, handle=100, limit=limit, apart=True); self.assertEqual(len(files), 3); got = []
        for f in files: self.assertLessEqual(os.path.getsize(f), limit); self.check_omf(f); q, home = unpack(f, f + ' out'); got += [(c.track, c.start, c.end, c.name, disk(os.path.join(home, c.wav), c.wav_start, c.end - c.start)) for c in read_timeline(q)]
        self.assertEqual(sorted(got), sorted((c.track, c.start, c.end, c.name, disk(os.path.join(self.audio, c.wav), c.wav_start, c.end - c.start)) for c in read_timeline(src)))

    def test_own_check(self):
        """a part that is cut or numbered wrongly is not saved"""
        import embed as e
        src = self.make([(0, i * 13001, 2000, 'uhm?') for i in range(14)]); have = set(os.listdir(self.dir)); real = e._sounds
        def wrong(o, *a): x = real(o, *a); m = list(x)[3]; x[m] = x[m]._replace(a=x[m].a + 1, b=x[m].b + 1); return x
        def swap(o, *a): x = real(o, *a); m, n = list(x)[3:5]; x[m], x[n] = x[n], x[m]; return x
        for bad in (wrong, swap):
            with mock.patch.object(e, '_sounds', bad), self.assertRaisesRegex(OmfError, 'own check'): embed(src, self.audio, self.out, handle=9, apart=True)
            self.assertEqual(set(os.listdir(self.dir)), have)


class Loud(With, Check):
    """The first clip has the size and the points of the real one: 75200 samples, and the piece is 59200 samples from 3200 on"""
    N = 10 ** 8; clock = Clock(Fraction(30)); F = Fraction
    clips = [C('A1', 'real', 'Music L.wav', 0, 47, points=((0, F(446683531, N)), (F(1, 47), F(446683531, N)), (F(9, 47), F(1778279431, N)), (1, F(29232909, 4000000)))),
             C('A1', 'louder', 'Voice.aif', 50, 97, 1600, points=((0, F(251234567, 10 ** 7)), (F(7, 47), F(998765432, 10 ** 6)), (F(20, 47), 0), (F(30, 47), 999), (1, F(1, 3)))),
             C('A2', 'both', 'Music R.wav', 3, 50, gain=F(214748364, 10 ** 8), points=((0, F(1778279431, N)), (F(31, 47), F(1, N)), (1, F(1999999999, N))))]

    def test_everything(self):
        c = read_timeline(self.src); self.assertEqual(c[0].end - c[0].start, 75200); cut = [(0, 3200, 59200), (0, 0, 75200), (0, 14399, 3), (0, 1, 1), (1, 1601, 70001), (1, 11199, 20011), (1, 47999, 27201), (2, 777, 74000), (2, 49599, 2)]
        p = [(c[k].id, c[k].start + a, c[k].start + a + n, 'uhm? %d' % i, 'CHECK %d' % i) for i, (k, a, n) in enumerate(cut)]; a = os.path.join(self.dir, 'a.omf'); ids = add_clips(self.src, a, p); self.same(self.src, a, p, ids, .02); self.check_omf(a)
        o = _Omf(a); _, nest, _ = _read(o); at = lambda t: self.F(446683531, self.N) + (self.F(1778279431, self.N) - self.F(446683531, self.N)) * (t - 1600) / 12800; end = lambda t: self.F(1778279431, self.N) + (self.F(29232909, 4000000) - self.F(1778279431, self.N)) * (t - 14400) / 60800
        for (t, v), (u, w) in zip(_gain(o, nest[ids[0]], '', 59200), ((0, at(3200)), (11200, at(14400)), (59200, end(62400))), strict=True): self.assertEqual(t, u); self.assertAlmostEqual(float(v), float(w), delta=2e-8)
        self.apart(a, self.audio, 960, 30); own = {x.id: x.track for x in read_timeline(a)}; s = os.path.join(self.dir, 's.omf'); write_sorted(a, s, own, list(dict.fromkeys(own.values()))); self.check_omf(s)

    def test_every_volume_fits(self):
        """as today where that fits, else as near as 32 bits allow"""
        r = random.Random(3); top = 2 ** 31 - 1; F = self.F; l = [F(0), F(1), F(top), F(1, top), F(top, 2), F(top, top - 1), F(2 ** 31, 3), F(top) - F(1, 5), F(top) - F(1, 2 ** 40), F(-2 ** 31), F(-10 ** 12, 999), F(446683531 * 3 + 1, 3 * 10 ** 8)]
        for _ in range(20000): e = r.randint(1, 31); y = F(r.randint(0, 2 ** e - 1)) + F(r.randint(0, 10 ** 6), r.randint(10 ** 6, 10 ** r.randint(6, 18))); l.append(min(y, F(top)))
        for y in l:
            z = module._fit(y); struct.pack('<ii', *z.as_integer_ratio()); old = y if y.denominator < 2 ** 31 else y.limit_denominator(10 ** 6)
            if abs(old.numerator) < 2 ** 31: self.assertEqual(z, old)
            else: self.assertLessEqual(abs(z - y), abs(y) / 10 ** 9)


class Refused(With):
    def no(self, text, *pieces, src=None):
        with self.assertRaisesRegex(OmfError, text): add_clips(src or self.src, self.out, pieces)
        self.assertEqual([n for n in os.listdir(self.dir) if n != 'in.omf'], [])
    def test_all(self):
        c = read_timeline(self.src)[2]; i, a, b = c.id, c.start, c.end
        self.no('no clips to add'); self.no("1 clip ids are not in this OMF: 9:9", ('9:9', a, b, 'x', 'T')); self.no('overlaps on one track', (i, a, a + 9, 'x', 'T'), (i, a + 8, a + 20, 'x', 'T'))
        for s, e in ((a - 1, b), (a, b + 1), (a, a), (a + 5, a + 4), (a + .5, b)): self.no('not inside its clip', (i, s, e, 'x', 'T'))
        for t in ('', 'T\u00e9', 'T\n'): self.no('track name cannot', (i, a, b, 'x', t))
        for n in ('', 'x\0y'): self.no('clip name cannot', (i, a, b, n, 'T'))
        self.no('already a track with this name', (i, a, b, 'x', c.track)); inside = os.path.join(self.dir, 'in.omf'); embed(self.src, self.audio, inside); self.no('inside the OMF', (i, a, b, 'x', 'T'), src=inside)
        real = module.write
        def wrong(path, F): real(path, {i: {k: tuple(v.replace(b'Room.wav', b'Boom.wav') if isinstance(v, bytes) else v for v in x) for k, x in o.items()} for i, o in F.items()})
        with mock.patch.object(module, 'write', wrong): self.no('own check', (i, a, b, 'x', 'T'))
        with mock.patch.object(module, 'write', side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt): add_clips(self.src, self.out, [(i, a, b, 'x', 'T')])
        self.assertEqual(os.listdir(self.dir), ['in.omf']); add_clips(self.src, self.out, [(i, a, b, 'x', 'T')])
        with self.assertRaisesRegex(OmfError, 'already exists'): add_clips(self.src, self.out, [(i, a, b, 'x', 'T')])


class Episode(Check):
    src = REAL; many = 700; fps = 25; handle = 48000; own = None
    def test_apart(self):
        """only the CHECK clips, as the program saves them. own: a list of pieces instead of the random ones"""
        r = random.Random(5); all_, only = (os.path.join(self.dir, n) for n in ('all.omf', 'only.omf')); p = self.own or self.some(r); ids = set(add_clips(self.src, all_, p)); new = read_timeline(all_)
        write_sorted(all_, only, {c.id: c.track for c in new if c.id in ids}, list(dict.fromkeys(c.track for c in new if c.id in ids)), [c.id for c in new if c.id not in ids]); a, b, m, n = self.apart(only, AUDIO(self.src), self.handle, self.fps)
        print('%s: %d clips, %d recordings, OMF %.1f MB with %d parts, AAF %.1f MB with %d parts' % (type(self).__name__, len(ids), len({c.wav for c in new if c.id in ids}), a / 1e6, m, b / 1e6, n))
    def some(self, r):
        """Random pieces of random clips on as many CHECK tracks as they need"""
        self.assertFalse(os.stat(self.src).st_file_attributes & 0x400000, 'the OMF is online only'); clips = [c for c in read_timeline(self.src) if c.end - c.start > 5000]; pieces = []; free = []
        for c in sorted(r.sample(clips, min(self.many, len(clips))), key=lambda c: c.start):
            n = r.randint(4000, min(60000, c.end - c.start)); pieces.append([c.id, a := r.randint(c.start, c.end - n), a + n, r.choice(('yes? %d', 'uhm? %d', 'laugh? %d')) % r.randint(1, 99)])
        for p in sorted(pieces, key=lambda p: p[1]):
            k = next((k for k, e in enumerate(free) if e <= p[1]), len(free)); free[k:k + 1] = [p[2]]; p.append('CHECK %d' % (k + 1))
        return pieces
    def test_many(self):
        r = random.Random(5); pieces = self.some(r); free = {p[4] for p in pieces}; t = time.time(); ids = add_clips(self.src, self.out, pieces); print('\n%s: %d clips on %d new tracks, %.1f s' % (type(self).__name__, len(pieces), len(free), time.time() - t)); check = self.start_check(self.out); new = self.same(self.src, self.out, pieces, ids)
        gone = {c.id for c in new.values() if c.id not in ids and int(c.id.split(':')[1]) % 3 == 0}; out = os.path.join(self.dir, 'sorted.omf'); write_sorted(self.out, out, {i: c.track for i, c in new.items() if i not in gone}, list(dict.fromkeys(c.track for c in new.values())), gone)
        self.assertEqual([c[2:9] for c in read_timeline(out) if c.track.startswith('CHECK ')], [c[2:9] for c in new.values() if c.track.startswith('CHECK ')]); self.finish_check(check); self.check_omf(out)
class Podcast(Episode): src = r'D:\Projects\Podcast\Podcast episode\OMF\Podcast Edit V2.omf'; many = 250; fps = Fraction(30000, 1001); handle = 40040
class Hidden(Episode): src = r'D:\Projects\Film\Documentary\OMF\documentary.omf'


if __name__ == '__main__': unittest.main()
