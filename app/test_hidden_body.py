"""The real Documentary file: body cam, interviews and music (skipped when it is not on this computer). Writes nothing beside it."""
import os, unittest
import work, sort_omf
from collections import defaultdict
SRC = 'D:/Projects/Film/Documentary/OMF/documentary.omf'; PTXT = 'D:/Projects/TEMP 2.0.ptxt'


@unittest.skipUnless(os.path.exists(SRC) and os.path.exists(PTXT), 'Documentary is not here')
class Documentary(unittest.TestCase):
    def test_each_kind_has_its_own_tracks(self):
        steps = set(); job = work.prepare(SRC, '', PTXT, lambda i, *x: steps.add(i)); rows = sort_omf.sort(job); self.assertEqual(steps, set(range(len(work.STEPS)))); to = defaultdict(set)
        for r in rows:
            if r.to == sort_omf.LEFT_OUT: continue
            what = r.kind if r.kind != 'bodycam' else job.speech[r.clip.track, r.clip.start, r.clip.end][0]; to[what].add(r.to)
            if what in ('yes', 'no', 'interview', 'music'): self.assertFalse(r.check, r)
            if what == 'unsure': self.assertTrue(r.check, r)
        self.assertEqual(to['interview'], {'Dx B3', 'DX B4'}); self.assertEqual(to['music'], {'MUS S1_L', 'MUS S1_R', 'MUS S2_L', 'MUS S2_R'})
        self.assertLessEqual(to['yes'] | to['unsure'], {'Dx 3', 'Dx 4', 'DX 5', 'DX 6'}); self.assertTrue(to['no'] and all(t.startswith('FX') for t in to['no']), to['no'])


if __name__ == '__main__': unittest.main()
