"""Every frame rate from 24 to 30, from reading to saving. Self-made projects only: the small test OMF of the handover folder with another clock."""
import copy, os, pickle, shutil, struct, unittest
from fractions import Fraction as F
from types import SimpleNamespace
import work, sort_omf
from rates import Rate, frames, grid, in_words, rate, tc, written
from test_copies import Made
from test_embed import AUDIO
from test_timeline import SMALL
from test_work import export
from timeline import _Omf
FILM, NTSC = F(24000, 1001), F(30000, 1001)
# edit rate, whole frames, drop, start frame; the start as Pro Tools writes it, its frame rate there; what the program must say
CLOCKS = [(FILM, 24, 0, 86400, '01:00:00:00', '23.976 Frame', FILM, '23.976'), (F(24), 24, 0, 86400, '01:00:00:00', '24 Frame', 24, '24'), (F(25), 25, 0, 449625, '04:59:45:00', '25 Frame', 25, '25'),
          (NTSC, 30, 0, 107999, '00:59:59:29', '29.97 Frame', NTSC, '29.97'), (NTSC, 30, 1, 107892, '01:00:00;00', '29.97 Drop Frame', NTSC, '29.97 drop frame'), (F(30), 30, 0, 108000, '01:00:00:00', '30 Frame', 30, '30')]
ODD = [(F(2397, 100), 24, 0, FILM), (F(23976, 1000), 24, 0, FILM), (F(2398, 100), 24, 0, FILM), (F(2997, 100), 30, 0, NTSC), (F(2997, 100), 30, 1, NTSC), (F(30), 30, 1, NTSC)]


def follow(h, m, s, f, fps):
    """The next timecode, counted one by one"""
    f += 1
    if f == round(fps): f = 0; s += 1
    if s == 60: s = 0; m += 1
    if m == 60: m = 0; h += 1
    return (h, m, s, 2 if getattr(fps, 'drop', False) and f == 0 and s == 0 and m % 10 else f)


class Count(unittest.TestCase):
    def test_every_frame_of_eleven_minutes(self):
        for fps in (Rate(FILM), 24, 25, Rate(NTSC), Rate(NTSC, True), 30, Rate(30, True)):
            with self.subTest(in_words(fps)):
                at = 0, 58, 59, 0; n0 = frames(*at, fps); mark = ';' if getattr(fps, 'drop', False) else ':'
                for n in range(n0, n0 + 21000):
                    h, m, s, f = at; self.assertEqual(frames(*at, fps), n); want = '%02d:%02d:%02d%s%02d' % (h, m, s, mark, f); early = n * 48000 // F(fps)          # an OMF cuts the part of a sample off, or rounds
                    self.assertEqual([tc(x, 0, fps) for x in {early, round(n * 48000 / F(fps))}], [want] * len({early, round(n * 48000 / F(fps))})); at = follow(*at, fps)
    def test_real_time(self):
        """A day of drop frame timecode is a day; without drop an hour of 29.97 is 3.6 s longer than an hour"""
        d = Rate(NTSC, True); self.assertEqual(tc(48000 * 3600, 0, d), '01:00:00;00'); self.assertEqual(tc(48000 * 3600, 0, Rate(NTSC)), '00:59:56:12'); self.assertEqual(tc(48000 * 60, 0, d), '00:00:59;28'); self.assertEqual(tc(48048 * 60, 0, d), '00:01:00;02')
        self.assertEqual(tc(0, 107892, d), '01:00:00;00'); self.assertEqual(tc(48000, 90000, 25), '01:00:01:00'); self.assertEqual(tc(1919, 0, 25), '00:00:00:00')
    def test_names_of_rates(self):
        self.assertEqual([rate(x) for x in ('23.976', '23.98', 24, '25', '29.97', 30)], [FILM, FILM, 24, 25, NTSC, 30]); self.assertEqual([rate(x) for x in (12, 48, 50, '59.94', 60, 15)], [None] * 6)
        self.assertEqual([type(rate(x)) for x in (24, 25, 30)], [int] * 3); self.assertFalse(rate(25, True) != 25 or rate(FILM, True).drop); self.assertEqual([grid(x) for x in (FILM, 24, 25, NTSC, 30)], [2002, 2000, 1920, 1, 1600])
    def test_the_drop_is_not_lost(self):
        r = written(rate('29.97', True), F(2997, 100))
        for x in (r, pickle.loads(pickle.dumps(r)), copy.copy(r), copy.deepcopy(r)): self.assertEqual((x, x.drop, x.own, in_words(x)), (NTSC, True, F(2997, 100), '29.97 drop frame'))


class Whole(Made):
    """One project with every clock"""
    def setUp(self): super().setUp(); self.home = os.path.join(self.dir, 'project'); shutil.copytree(AUDIO(SMALL), os.path.join(self.home, 'Audio Files')); self.omf = os.path.join(self.home, 'show.omf')
    def clock(self, up, whole, drop, start):
        o = self.o
        for s in o.refs(o.timeline, 'MOBJ:Slots'):
            t = o.ref(s, 'MSLT:Segment')
            if o.cls(t) == 'TCCP': o.set(s, 'MSLT:EditRate', struct.pack('<ii', *up.as_integer_ratio())); o.set(t, 'TCCP:FPS', struct.pack('<H', whole)); o.set(t, 'TCCP:Drop', bytes([drop])); o.set(t, 'TCCP:Start', struct.pack('<i', start))
        self.save(); os.replace(self.src, self.omf); return self.omf
    def own_clock(self, p):
        from aaf_writer import _clock
        return _clock(_Omf(p))[1:]
    def test_read_markers_save(self):
        from aaf_writer import read_aaf
        for i, (up, whole, drop, start, text, name, fps, words) in enumerate(CLOCKS):
            with self.subTest(words):
                p = self.clock(up, whole, drop, start); job = work.prepare(p); self.assertEqual((job.fps, in_words(job.fps), job.start, job.notes), (fps, words, start, [])); self.assertEqual(sort_omf.tc(0, job.start, job.fps), text)
                first, last = min(c.start for c in job.clips), max(c.end for c in job.clips); wavs = sorted(c.wav for c in job.clips); mark = [((str((first + last) // 2)), 'Samples', 'scene')]
                txt = export(self.home, start=text, fps=name, wavs=wavs, marks=mark); marked = work.prepare(p, txt); self.assertEqual((marked.fps, in_words(marked.fps), marked.start, marked.notes), (fps, words, start, []))
                for other in CLOCKS:
                    if other[1] == whole or other is CLOCKS[i]: continue
                    with self.assertRaisesRegex(work.Problem, 'the same frame rate.*' + words): work.prepare(p, export(self.home, start=other[4], fps=other[5], wavs=wavs, marks=mark))
                with self.assertRaisesRegex(work.Problem, 'which starts at ' + text): work.prepare(p, export(self.home, start='02:00:00:00', fps=name, wavs=wavs, marks=mark))
                rows = sort_omf.sort(job); stay = [r for r in rows if r.to != sort_omf.LEFT_OUT]; key = lambda c: (c.start, c.end, c.name); want = sorted(key(job.ident[r.clip[:3]]) for r in stay)
                for j, k in enumerate((dict(), dict(inside=True), dict(inside=True, handle=7), dict(inside=True, aaf=True), dict(inside=True, aaf=True, handle=7))):
                    out = os.path.join(self.home, 'new %d %d' % (i, j) + ('.aaf' if 'aaf' in k else '.omf')); size = work.embedded_sizes(job, work.in_use(job, rows, aaf='aaf' in k), k.get('handle')); work.save(job, rows, out, **k)
                    if 'aaf' in k:
                        (hz, f, s, d, w, _), tracks = read_aaf(out); self.assertEqual((hz, f, s, d, w), (48000, F(fps), start, bool(drop), whole)); self.assertEqual(sorted((c[0], c[1]) for _, _, l in tracks for c in l), [x[:2] for x in want])
                    else: again = work.prepare(out, temp=self.dir); self.assertEqual((sorted(map(key, again.clips)), in_words(again.fps), again.start), (want, words, start)); self.assertEqual(self.own_clock(out), (up, start, bool(drop)))
                    if k: self.assertLess(os.path.getsize(out), size[0] * 1.02 + 400_000)
                self.assertEqual(work.samples(job, 7), int(7 * 48000 / F(fps)))
    def test_rates_written_in_another_way(self):
        for i, (up, whole, drop, fps) in enumerate(ODD):
            with self.subTest(up=up, drop=drop): job = work.prepare(self.clock(up, whole, drop, 0)); self.assertEqual((job.fps, job.fps.drop), (fps, bool(drop))); work.save(job, sort_omf.sort(job), os.path.join(self.home, '%d.aaf' % i), inside=True, aaf=True, handle=3)
    def test_the_session_knows_better(self):
        """The OMF says 30, the user's session says 29.97 drop frame"""
        p = self.clock(F(30), 30, 0, 108000); mark = [(str(self.clips[2].start), 'Samples', 'scene')]; job = work.prepare(p, export(self.home, start='01:00:00;00', fps='29.97 Drop Frame', wavs=[c.wav for c in self.clips], marks=mark))
        self.assertEqual((job.fps, in_words(job.fps), job.start), (NTSC, '29.97 drop frame', 107892)); work.save(job, sort_omf.sort(job), os.path.join(self.home, 'a.aaf'), inside=True, aaf=True)
    def test_other_rates_are_refused_in_words(self):
        with self.assertRaisesRegex(work.Problem, 'has 50 frames.*works with 24 to 30'): work.prepare(self.clock(F(50), 50, 0, 0))
    def test_no_timecode(self):
        o = self.o; slots = o.refs(o.timeline, 'MOBJ:Slots'); o.set_refs(o.timeline, 'MOBJ:Slots', [s for s in slots if o.cls(o.ref(s, 'MSLT:Segment')) != 'TCCP']); self.save(); os.replace(self.src, self.omf)
        job = work.prepare(self.omf); self.assertEqual((job.start, job.fps), (0, 25)); self.assertRegex(job.notes[0], 'no timecode'); work.save(job, sort_omf.sort(job), os.path.join(self.home, 'a.omf'))


if __name__ == '__main__': unittest.main()
