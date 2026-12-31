"""Tests for timeline.py.   "C:\\Program Files\\Python313\\python.exe" test_timeline.py [Small] [Real] [Real.test_own_tracks ...]
Uses the real Episode OMF (only read), the small test OMF and the Pro Tools text export from the handover folder.
New files go to a temp folder that is removed at the end. The output is compared with a second, separate reader (below),
which compares the stored bytes of every clip and fade, not only what read_timeline says."""
import gc, os, random, re, struct, subprocess, shutil, sys, tempfile, unittest
from unittest import mock
from collections import defaultdict
from omf_container import load, names
from timeline import OmfError, read_timeline, write_sorted

gc.disable()      # a full-size OMF is hundreds of thousands of small objects; the tests run much faster without the search for unused ones
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.append(os.path.join(HERE, '..', 'listening'))
from mix_pairs import mix_places
PAIRS = os.path.join(HERE, '..', 'listening', 'results', 'Episode mix pairs.csv'); HAND = os.path.join(HERE, '..', '..', 'OMF-Sorter-Handover')
REAL = r'D:\Projects\Show\Episode\OMF\episode.omf'
SMALL = os.path.join(HAND, 'test-files', 'OMFTest-works-in-Pro-Tools', 'sort_test.omf')
EXPORT = os.path.join(HAND, 'Episode_markers.txt'); TEMPLATE = os.path.join(HAND, 'session-exports', 'template-empty.txt')


class Raw:
    """The second reader. tracks = {name: [(position, kind, length, content)]}; content = all bytes of the piece and everything below it."""
    def __init__(self, path):
        with open(path, 'rb') as f: self.A = load(f.read())
        self.N = {k: v[1] for k, v in names(self.A).items()}; self.memo = {}; g = self.get
        self.cm = next(i for i in self.arr(g(1, 'HEAD:Mobs')) if g(i, 'OOBJ:ObjClass') == b'CMOB'); self.tracks = {}; self.numbers = []
        for s in self.arr(g(self.cm, 'MOBJ:Slots')):
            seg, desc = self.one(g(s, 'MSLT:Segment')), self.one(g(s, 'MSLT:TrackDesc'))
            self.numbers.append(self.one(g(desc, 'TRKD:TrackID')))
            if g(seg, 'OOBJ:ObjClass') == b'TCCP': self.timecode = self.content(s); continue
            pos = 0; row = self.tracks[g(desc, 'TRKD:TrackName')[:-1].decode()] = []
            for x in self.arr(g(seg, 'SEQU:Components')):
                kind = g(x, 'OOBJ:ObjClass').decode(); n = self.one(g(x, 'CPNT:Length'))
                if kind == 'TRAN': pos -= n; row.append((pos, kind, n, self.content(x))); continue
                row.append((pos, kind, n, self.content(x))); pos += n
            assert pos == self.one(g(seg, 'CPNT:Length')), 'track length'
    one = staticmethod(lambda b: struct.unpack('<I', b)[0])
    arr = staticmethod(lambda b: struct.unpack_from('<%dI' % ((len(b) - 2) // 4), b, 2))
    def get(self, i, n): return next(v.d for (p, t), v in self.A[i].items() if self.N.get(p) == 'OMFI:' + n)
    def below(self, t, d): return (self.one(d),) if self.N.get(t) == 'omfi:ObjRef' else self.arr(d) if self.N.get(t) == 'omfi:ObjRefArray' else None
    def content(self, i):
        if i not in self.memo: self.memo[i] = tuple((self.N[p], v.d if self.below(t, v.d) is None else tuple(map(self.content, self.below(t, v.d)))) for (p, t), v in sorted(self.A[i].items()))   # write() sorts the values of an object
        return self.memo[i]
    def clips(self):
        """{content of the clip: (track, start, length, fade in, fade out, crossfade in, crossfade out)}, a fade = (length, content)"""
        out = {}
        for track, row in self.tracks.items():
            for j, (pos, kind, n, c) in enumerate(row):
                if kind != 'NEST': continue
                i = row[j - 1] if j and row[j - 1][1] == 'TRAN' else None; o = row[j + 1] if j + 1 < len(row) and row[j + 1][1] == 'TRAN' else None
                assert c not in out
                out[c] = (track, pos, n, i and i[2:], o and o[2:], bool(i) and row[j - 2][1] == 'NEST', bool(o) and row[j + 2][1] == 'NEST')
        return out
    def media(self):
        """{content of a recording: its WAV or tape name or clip name} for every entry in the list of recordings; also checks the second list"""
        L = self.arr(self.get(1, 'HEAD:Mobs')); P = self.arr(self.get(1, 'HEAD:PrimaryMobs')); assert len(set(L)) == len(L) and set(P) == {i for i in L if self.get(i, 'OOBJ:ObjClass') != b'SMOB'}
        return {self.content(i) for i in L if i != self.cm}
    def orphans(self):
        """Objects that nothing points to (old tracks that were left behind)."""
        seen = set(); todo = [1]
        while todo:
            i = todo.pop()
            if i in seen: continue
            seen.add(i)
            for (p, t), v in self.A[i].items():
                todo += self.below(t, v.d) or ()
                if v.ref is not None: seen.add(v.ref)
        return {i for i in self.A if i not in seen and i not in self.N}


def random_placement(clips, tracks, seed):
    """A mixed-up but allowed placement: no overlap. Every second crossfade stays together."""
    r = random.Random(seed); free = {t: 0 for t in tracks}; out = {}; n = 0
    for c in sorted(clips, key=lambda c: (c.start, c.end)):
        if c.fade_in_with:
            n += 1
            if n % 2 and free[out[c.fade_in_with]] == next(p.end for p in clips if p.id == c.fade_in_with): out[c.id] = t = out[c.fade_in_with]; free[t] = c.end; continue
        t = r.choice([t for t in tracks if free[t] <= c.start and not (c.fade_in_with and t == out[c.fade_in_with])]); out[c.id] = t; free[t] = c.end
    return out


class Base(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(); self.addCleanup(d.cleanup); self.dir = d.name; self.out = os.path.join(d.name, 'new.omf')

    def start_check(self, path):
        """Runs check_omf.py beside the test, because it takes a while on a full-size file. finish_check gives its number of clips."""
        p = subprocess.Popen([sys.executable, os.path.join(HERE, 'check_omf.py'), path], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', env={**os.environ, 'PYTHONIOENCODING': 'utf-8', 'TMP': self.dir, 'TEMP': self.dir})
        self.addCleanup(lambda: (p.kill(), p.communicate()) if p.returncode is None else None); return p      # stops before the temp folder goes
    def finish_check(self, p):
        text = p.communicate()[0]; self.assertEqual(p.returncode, 0, text)
        self.assertEqual(re.findall(r'broken references \d+', text), ['broken references 0']); self.assertIn('round trip identical: True', text)
        return sum(int(x) for x in re.findall(r"(\d+) clips \(name", text))
    def check_omf(self, path): return self.finish_check(self.start_check(path))


class Small(Base):
    def setUp(self):
        super().setUp(); self.clips = read_timeline(SMALL); self.own = {c.id: c.track for c in self.clips}; self.order = list(dict.fromkeys(c.track for c in self.clips))

    def refused(self, text, placement=None, order=None, leave_out=()):
        with self.assertRaisesRegex(OmfError, text): write_sorted(SMALL, self.out, self.own if placement is None else placement, order or self.order, leave_out)
        self.assertEqual(os.listdir(self.dir), [])

    def test_track_name_keeps_space_at_the_end(self):
        self.assertIn('FX 1m ', self.order); write_sorted(SMALL, self.out, self.own, self.order); self.assertIn('FX 1m ', Raw(self.out).tracks)

    def test_track_order_and_empty_tracks(self):
        order = self.order[::-1] + ['Empty']; self.assertEqual(write_sorted(SMALL, self.out, self.own, order), self.order[::-1])
        self.assertEqual(list(Raw(self.out).tracks), self.order[::-1])

    def test_refuses_missing_clip(self): p = dict(self.own); p.popitem(); self.refused('1 clips have no target', p)
    def test_refuses_unknown_clip(self): self.refused('not in this OMF: 99:1', {**self.own, '99:1': 'Dx 1'})
    def test_refuses_unknown_track(self): self.refused('not in the track list', order=self.order[1:])
    def test_refuses_double_track(self): self.refused('twice', order=self.order + self.order[:1])
    def test_refuses_overlap(self): self.refused('overlaps on one track', {i: 'Dx 1' for i in self.own})

    def without(self, *ids): return {i: t for i, t in self.own.items() if i not in ids}
    def test_leave_out_refuses_clip_in_both(self): self.refused('1 clips have a target track and are also left out: ' + self.clips[0].id, leave_out=[self.clips[0].id])
    def test_leave_out_refuses_clip_in_neither(self): a, b = self.clips[0].id, self.clips[1].id; self.refused('1 clips have no target track: ' + b, self.without(a, b), leave_out={a})
    def test_leave_out_refuses_unknown_clip(self): self.refused('1 clip ids are not in this OMF: 99:1', leave_out=['99:1'])
    def test_leave_out_refuses_everything(self): self.refused('Every clip is left out', {}, leave_out=list(self.own))

    def test_leave_out_each_clip_in_turn(self):
        """Only that clip and its recording are gone; every other clip, and all silence around it, is as before."""
        old = Raw(SMALL); media = old.media()
        for c in self.clips:
            out = os.path.join(self.dir, c.id.replace(':', '_') + '.omf'); write_sorted(SMALL, out, self.without(c.id), self.order, (x for x in [c.id])); new = Raw(out)      # any collection will do
            a, b = old.clips(), new.clips(); gone = [k for k in a if k not in b]
            self.assertEqual([a[k][:3] for k in gone], [(c.track, c.start, c.end - c.start)]); self.assertEqual(b, {k: v for k, v in a.items() if k not in gone})
            self.assertEqual(new.media() - media, set()); self.assertEqual(len(media - new.media()), 2)      # the clip's own entry and its WAV
            self.assertEqual(new.orphans(), old.orphans()); self.assertEqual(self.check_omf(out), 8)

    def test_own_check_catches_a_wrong_file(self):
        """Pretend the writer makes a mistake: one clip too few, one too many, or the wrong one missing. Then nothing may be saved."""
        a, b = self.clips[0].id, self.clips[1].id
        with tempfile.TemporaryDirectory() as d:
            for n, ids in enumerate([(a, b), (), (b,)]):
                bad = os.path.join(d, '%d.omf' % n); write_sorted(SMALL, bad, self.without(*ids), self.order, ids)
                with mock.patch('timeline.write', lambda path, F: shutil.copyfile(bad, path)): self.refused('did not pass its own check', self.without(a), leave_out=[a])

    def test_leave_out_nothing_is_the_same_file(self):
        b = os.path.join(self.dir, 'b.omf'); write_sorted(SMALL, self.out, self.own, self.order); write_sorted(SMALL, b, self.own, self.order, leave_out=set())
        with open(self.out, 'rb') as f, open(b, 'rb') as g: self.assertEqual(f.read(), g.read())

    def test_refuses_existing_output(self):
        with open(self.out, 'w') as f: f.write('keep me')
        with self.assertRaisesRegex(OmfError, 'already exists'): write_sorted(SMALL, self.out, self.own, self.order)
        with open(self.out) as f: self.assertEqual(f.read(), 'keep me')


class Real(Base):
    @classmethod
    def setUpClass(cls):
        cls.clips = read_timeline(REAL); cls.raw = Raw(REAL); cls.own = {c.id: c.track for c in cls.clips}

    def test_reader_agrees_with_pro_tools(self):
        """Every clip and fade that Pro Tools showed after its import, by track and sample."""
        want = defaultdict(set); got = defaultdict(set)
        for c in self.clips:
            t = 'T ' + c.track; a = c.start + c.fade_in; a -= a == c.end      # fade as long as the clip: Pro Tools keeps one sample beside the fade
            want[t].add((a, c.end - c.fade_out, 'clip'))
            if c.fade_in: want[t].add((c.start, a, '(cross fade)' if c.fade_in_with else '(fade in)'))
            if c.fade_out: want[t].add((c.end - c.fade_out, c.end, '(cross fade)' if c.fade_out_with else '(fade out)'))
        with open(EXPORT, encoding='utf-8', errors='replace') as f:
            track = None
            for l in f:
                if l.startswith('TRACK NAME:'): track = l.rstrip('\r\n').split('\t')[1]
                if l.startswith('M A R K E R S'): break
                p = [x.strip() for x in l.split('\t')]
                if track and track.startswith('T ') and len(p) == 7 and p[1].isdigit(): got[track].add((int(p[3]), int(p[4]), p[2] if p[2].startswith('(') else 'clip'))
        diff = [(t, sorted(want[t] - got[t]), sorted(got[t] - want[t])) for t in sorted({*want, *got}) if want[t] != got[t]]
        print('\nreader against Pro Tools: %d clips and fades, different:' % sum(map(len, want.values())), diff)
        self.assertLessEqual(sum(len(a) + len(b) for _, a, b in diff), 2)     # the one clip whose WAV is too short

    def test_own_tracks(self):
        order = list(self.raw.tracks); self.assertEqual(write_sorted(REAL, self.out, self.own, order), order); check = self.start_check(self.out); new = Raw(self.out)
        self.assertEqual(list(new.tracks), order)
        for t in order: self.assertEqual(new.tracks[t], self.raw.tracks[t], t)      # clips, fades, silences: same place, same bytes
        self.assertEqual(new.timecode, self.raw.timecode); self.assertEqual(new.numbers, self.raw.numbers)
        self.assertEqual([c[1:9] for c in read_timeline(self.out)], [c[1:9] for c in self.clips]); self.assertEqual(self.finish_check(check), 2610)
        self.assertEqual(new.orphans(), self.raw.orphans())

    def test_shuffle_1(self): self.shuffled(1)
    def test_shuffle_2(self): self.shuffled(2)
    def test_shuffle_3(self): self.shuffled(3)

    def shuffled(self, seed):
        with open(TEMPLATE, encoding='utf-8') as f: tracks = [l.rstrip('\r\n').split('\t')[1] for l in f if l.startswith('TRACK NAME:')]
        old = self.raw.clips(); self.assertEqual(len(old), 2610); media = [self.raw.content(i) for i in self.raw.arr(self.raw.get(1, 'HEAD:Mobs')) if i != self.raw.cm]
        out = os.path.join(self.dir, 'shuffled%d.omf' % seed); place = random_placement(self.clips, tracks, seed); write_sorted(REAL, out, place, tracks); check = self.start_check(out)
        raw = Raw(out); new = raw.clips(); self.assertEqual(new.keys(), old.keys())      # same bytes: source, start in the WAV, gain, pan
        where = {(c.track, c.start): place[c.id] for c in self.clips}
        for k, (t, start, n, fi, fo, xi, xo) in old.items():
            self.assertEqual(new[k][:5], (where[t, start], start, n, fi, fo))            # new track; same start, length and fades
        tran = lambda R: sum(x[1] == 'TRAN' for row in R.tracks.values() for x in row); cross = sum(v[5] for v in new.values())
        self.assertEqual(cross + tran(raw) - tran(self.raw), 13); self.assertTrue(0 < cross < 13)
        for c in self.clips:                                                              # crossfade only when both sides share a track
            if c.fade_in_with: self.assertEqual(place[c.id] == place[c.fade_in_with], next(v[5] for v in new.values() if v[:2] == (place[c.id], c.start)))
        self.assertEqual([raw.content(i) for i in raw.arr(raw.get(1, 'HEAD:Mobs')) if i != raw.cm], media); self.assertEqual(raw.timecode, self.raw.timecode)
        self.assertEqual(self.finish_check(check), 2610); self.assertEqual(raw.orphans(), self.raw.orphans())
        tight = sum(row[j][1] == 'TRAN' and row[j - 1][1] == 'NEST' and row[j + 1][1] == 'FILL' and row[j + 1][2] == row[j][2] for row in raw.tracks.values() for j in range(1, len(row) - 1))
        print('\nshuffle %d: %d tracks used, %d clips changed track, crossfades kept %d, split %d, fade out right before the next clip %d' % (seed, len(raw.tracks), sum(place[c.id] != c.track for c in self.clips), cross, 13 - cross, tight))

    def left_out(self, ids, count):
        """Leaves these clips out, all others on their own tracks, and compares every byte that stays. -> (second reader, its clips)"""
        ids = set(ids); order = list(self.raw.tracks); write_sorted(REAL, self.out, {i: t for i, t in self.own.items() if i not in ids}, order, leave_out=ids); check = self.start_check(self.out)
        new = Raw(self.out); a, b = self.raw.clips(), new.clips(); where = {(c.track, c.start) for c in self.clips if c.id in ids}
        self.assertEqual(len(where), count); self.assertEqual({v[:2] for k, v in a.items() if k not in b}, where); self.assertEqual(len(b), 2610 - count)
        for k, v in b.items(): self.assertEqual(v[:5], a[k][:5])                         # sound, gain, pan (k), track, start, length, both fades
        wav = {c.wav for c in self.clips if c.id in ids}; media = self.raw.media(); left = new.media()
        self.assertTrue(left < media); self.assertEqual(len(media - left), 2 * count)     # one clip entry and one WAV entry each
        text = repr(sorted(map(repr, left))); self.assertEqual([w for w in wav if w in text], []); self.assertEqual([c.wav for c in self.clips if c.id not in ids and c.wav not in text], [])
        self.assertEqual(new.timecode, self.raw.timecode); self.assertEqual(self.finish_check(check), 2610 - count)
        a, b2 = self.raw.orphans(), new.orphans(); self.assertTrue(b2 < a); self.assertEqual(len(b2) * 2610, len(a) * (2610 - count))      # Premiere's unused second copy of a clip goes with it
        return new, b

    def test_leave_out_the_94_mix_clips(self):
        places = mix_places(PAIRS); ids = [c.id for c in self.clips if (c.track, c.start, c.end) in places]; self.assertEqual((len(places), len(ids)), (94, 94))
        new, b = self.left_out(ids, 94); self.assertEqual(sum(v[5] for v in b.values()), 13)      # no crossfade was touched
        print('\n94 left out: %d clips stay on %d tracks, %d objects instead of %d' % (len(b), len(new.tracks), len(new.A), len(self.raw.A)))

    def crossfade(self, side):
        """All 13 crossfades of the real file, with this side left out."""
        right = [c for c in self.clips if c.fade_in_with]; self.assertEqual(len(right), 13); ids = {c.fade_in_with if side == 'left' else c.id for c in right}
        new, b = self.left_out(ids, len(ids)); at = {v[:2]: v for v in b.values()}; by = {c.id: c for c in self.clips}; tested = 0
        for c in right:
            s = by[c.fade_in_with] if side == 'right' else c
            if s.id in ids: continue
            v = at[s.track, s.start]; fade, both = (v[4], v[6]) if side == 'right' else (v[3], v[5]); tested += 1
            self.assertEqual((v[2], fade[0], both), (s.end - s.start, c.fade_in, False))   # full length, own fade, no crossfade
        print('\n%s side left out: %d clips keep their own fade' % (side, tested)); self.assertGreater(tested, 0)
    def test_leave_out_left_side_of_crossfades(self): self.crossfade('left')
    def test_leave_out_right_side_of_crossfades(self): self.crossfade('right')

    def test_refuses_overlap_that_is_not_its_crossfade(self):
        c = next(c for c in self.clips if c.fade_in_with); other = next(x for x in self.clips if x.track != c.track and x.start < c.end and x.end > c.start)
        with self.assertRaisesRegex(OmfError, 'overlaps'): write_sorted(REAL, self.out, {**self.own, other.id: c.track}, list(self.raw.tracks))
        self.assertEqual(os.listdir(self.dir), [])


if __name__ == '__main__':
    unittest.main()
