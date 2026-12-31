"""Left and right on one stereo track of the AAF. Made-up clips."""
import unittest
from types import SimpleNamespace as N
import sort_aaf
from scenes import Clip as C
from sort_omf import LEFT_OUT, Row
from timeline import Clip as T
TEMPLATE = ['FX 1m ', 'MUS S1 (Stereo)', 'MUS S2 (Stereo)']


def made(*l, volume=None):
    """l: (id, new track, start, end, more). -> what stereo() gives: {id: new track}, {stereo track: [(id, id)]}"""
    clips = [T(i, 'Audio %d' % i, a, b, 'x', 'w%d' % i, 0, **(more[0] if more else {})) for i, _, a, b, *more in l]; job = N(ident={(c.track, c.start, c.end): c for c in clips}, template=TEMPLATE, clips=clips)
    rows, pairs = sort_aaf.stereo(job, [Row(C(c.track, c.start, c.end, 'x'), t[1], 'music', 1, False, '') for c, t in zip(clips, l)], {c.id: (volume or {}).get(c.id) for c in clips}); of = lambda r: job.ident[r.clip[:3]].id
    return {of(r): r.to for r in rows}, {t: [(of(a), of(b)) for a, b in p] for t, p in pairs.items()}


class Stereo(unittest.TestCase):
    def test_left_and_right_become_one(self):
        self.assertEqual(made((1, 'MUS S1_R', 0, 9), (2, 'MUS S1_L', 0, 9), (3, 'FX 1m ', 0, 9), (4, LEFT_OUT, 0, 9), (5, 'MUS S9_L', 0, 9), (6, 'MUS S9_R', 0, 9)), ({1: 'MUS S1', 2: 'MUS S1', 3: 'FX 1m ', 4: LEFT_OUT, 5: 'MUS S9', 6: 'MUS S9'}, {'MUS S1': [(2, 1)], 'MUS S9': [(5, 6)]}))
    def test_the_mixes_of_the_editor_are_stereo_too(self): self.assertEqual(made((1, 'Editor DX STEM_L', 0, 9), (2, 'Editor DX STEM_R', 0, 9), (3, 'Editor MIX 2_L', 0, 9))[1], {'Editor DX STEM': [(1, 2)], 'Editor MIX 2': [(3, 3)]})
    def test_one_side_plays_on_both(self):
        self.assertEqual(made((1, 'MUS S1_L', 0, 9), (2, 'MUS S1_L', 9, 20), (3, 'MUS S1_R', 9, 20))[1], {'MUS S1': [(1, 1), (2, 3)]})
        self.assertEqual(made((1, 'MUS S1_L', 0, 9), (2, 'MUS S1_L', 8, 20), (3, 'MUS S1_R', 8, 20)), ({1: 'MUS S1_L', 2: 'MUS S1', 3: 'MUS S1'}, {'MUS S1': [(2, 3)]}))          # two sounds at once do not fit on one track
    def test_what_cannot_be_one_clip_stays_mono(self):
        pair = (1, 'MUS S1_L', 0, 9), (2, 'MUS S1_R', 0, 9)
        self.assertEqual(made(*pair, volume={2: ((0, .5), (9, .5))}), ({1: 'MUS S1_L', 2: 'MUS S1_R'}, {})); self.assertEqual(made(pair[0], (*pair[1], dict(fade_in=3))), ({1: 'MUS S1_L', 2: 'MUS S1_R'}, {}))
    def test_a_source_track_only_when_everything_on_it_is_a_pair(self):
        a = (1, 'Audio 5_L', 0, 9), (2, 'Audio 5_R', 0, 9); self.assertEqual(made(*a)[1], {'Audio 5': [(1, 2)]}); self.assertEqual(made(*a, (3, 'Audio 5_L', 20, 30))[1], {})
    def test_a_fade_between_two_clips_needs_two_pairs(self):
        F = lambda i: dict(fade_in=2, fade_in_with=i); a = [(1, 'MUS S1_L', 0, 9), (2, 'MUS S1_R', 0, 9)]; b = [(3, 'MUS S1_L', 7, 20), (4, 'MUS S1_R', 7, 20)]
        self.assertEqual(made(*a, (*b[0], F(1)), (*b[1], F(2)))[1], {'MUS S1': [(1, 2), (3, 4)]}); self.assertEqual(made(*a, (*b[0], F(1)), (*b[1], F(99)))[1], {'MUS S1': [(1, 2)]})


if __name__ == '__main__': unittest.main()
