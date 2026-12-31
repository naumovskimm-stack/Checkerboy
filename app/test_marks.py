"""The user says what a clip is (30 Dec 2026: "an option to like mark or flag the files as sfx, music, foley, dialog"). With the real Documentary and Episode, skipped when they are not on this computer. Writes nothing beside them."""
import os, tempfile, unittest
import work, sort_omf
from sort_omf import LEFT_OUT
M = 'D:/Projects/'; HB = M + 'Film/Documentary/OMF/documentary.omf'; EP = M + 'Show/Episode/OMF/episode.omf'; PTXT = M + 'TEMP 2.0.ptxt'; NONE = {'files': {}, 'clips': {}}


class Marks(unittest.TestCase):
    def read(self, src):
        if not os.path.exists(src) or not os.path.exists(PTXT): self.skipTest('the project is not here')
        self.job = work.prepare(os.path.normpath(src), '', PTXT); self.first = self.sort(NONE)
    def sort(self, marks): work.listen_again(self.job, marks); work.mark(self.job, marks); sort_omf.change_scenes(self.job, {}); return sort_omf.sort(self.job)
    def of(self, rows, start): return [r for r in rows if self.job.known.rec(r.clip.name).startswith(start)]

    def test_documentary(self):
        self.read(HB); job = self.job; rec = 'AB12 Intro.wav'; n = sum(r.check for r in self.first); self.assertEqual(sum(r.check for r in self.of(self.first, rec)), 1)
        for kind, tracks in (('voice', {'Dx 3'}), ('effect', {'FX 1m '}), ('foley', {'FOL 1'}), ('music', {'MUS 1m'})):          # the whole recording, and nothing is left to ask
            with self.subTest(kind): R = self.sort({'files': {rec: kind}, 'clips': {}}); l = self.of(R, rec); self.assertEqual(({r.to for r in l}, len(l), sum(r.check for r in R)), (tracks, 6, n - 1)); self.assertEqual({r.reason.split(';')[0] for r in l}, {'you marked it as ' + sort_omf.MARKS[kind]})
        # a body-cam recording has both, so a mark counts for one clip and its other side
        c = next(r.clip for r in self.first if r.kind == 'bodycam' and r.check); what, keys, k = work.mark_of(job, c); self.assertEqual((what, k), ('clips', 2)); rest = [r for r in self.first if r.clip[:3] not in keys and r.clip.name == c.name]; self.assertTrue(rest)
        for kind, start in (('voice', 'dx'), ('effect', 'fx'), ('foley', 'fol'), ('music', 'mus')):
            with self.subTest('body cam ' + kind):
                R = self.sort({'files': {}, 'clips': dict.fromkeys(keys, kind)}); l = [r for r in R if r.clip[:3] in keys]; self.assertEqual(len({r.to for r in l}), 2); self.assertTrue(all(r.to.lower().startswith(start) and not r.check for r in l), l); self.assertEqual([r.kind for r in R if r.clip[:3] not in keys and r.clip.name == c.name], [r.kind for r in rest])
        self.assertEqual(self.sort(NONE), self.first)          # taken back: as if nothing was marked
        # remembered for this project only, and only what still fits
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 's.json'); m = {'files': {rec: 'foley'}, 'clips': dict.fromkeys(keys, 'effect')}; work.Memory(p).set_marks(job, m); again = work.Memory(p); self.assertEqual(again.marks(job), m)
            again.data['kinds'][job.stamp] = {'files': {rec: 'no such kind', 'other.wav': 'music'}, 'clips': {'1|2|x': 'music'}}; self.assertEqual(again.marks(job), NONE); again.data['kinds'][job.stamp] = {'files': [1]}; self.assertEqual(again.marks(job), NONE); old = job.stamp; job.stamp = 'other'; self.assertEqual(again.marks(job), NONE); job.stamp = old

    def test_identical_channels_follow_the_mark(self):
        """Dialogue loses both identical channels, effects and foley one of them, music none"""
        self.read(EP); rec = 'FG-A-OFFICE T01'; out = lambda R: sum(r.to == LEFT_OUT and r.clip[:3] not in self.job.flat for r in self.of(R, rec)); name = self.job.known.rec(self.of(self.first, rec)[0].clip.name); n = {k: out(self.sort({'files': {name: k}, 'clips': {}})) for k in sort_omf.MARKS}
        self.assertEqual((n['voice'], n['music'], n['effect']), (out(self.first), 0, n['foley'])); self.assertGreater(n['voice'], n['effect']); self.assertGreater(n['effect'], 0)
        for kind in ('effect', 'foley', 'music'): self.assertFalse(any(r.check for r in self.of(self.sort({'files': {name: kind}, 'clips': {}}), rec)), kind)
        self.assertEqual(self.sort(NONE), self.first)


if __name__ == '__main__': unittest.main()
