"""python -m unittest test_scenes   every part of the user's scene rule has a test"""
import random, unittest
from scenes import Clip, assign, across, recording, RATE
S = lambda x: int(x * RATE)
def C(name, a, b, track='Audio 1'): return Clip(track, S(a), S(b), name)
def run(clips, marks, **k): return assign(clips, [S(m) for m in marks], **k)
def of(G, clip): return next(g for g in G if clip in g['clips'])
BASE = [C('A.wav', 0, 50), C('A.wav', 60, 80), C('B.wav', 115, 140), C('B.wav', 150, 190)]   # marker at 100


class SceneRule(unittest.TestCase):
    def test_whole_clip_after_marker_goes_back(self):
        x = C('A.wav', 101, 105); g = of(run(BASE + [x], [100]), x)
        self.assertEqual((g['scene'], g['home'], g['check'], across(g, x, [S(100)])), (1, 2, False, 'whole'))
    def test_whole_clip_before_marker_goes_forward(self):
        x = C('B.wav', 95, 99); g = of(run(BASE + [x], [100]), x); self.assertEqual((g['scene'], g['check']), (2, False))
    def test_crossing_clip_follows_its_recording_not_its_length(self):
        x = C('A.wav', 98, 110); g = of(run(BASE + [x], [100]), x); self.assertEqual((g['scene'], g['home'], across(g, x, [S(100)])), (1, 2, 'part'))
    def test_match_in_both_uses_length_and_check(self):
        x = C('A.wav', 98, 110); g = of(run(BASE + [C('A.wav', 160, 170), x], [100]), x); self.assertEqual((g['scene'], g['check']), (2, True))
    def test_match_in_neither_uses_length_and_check(self):
        x = C('Z.wav', 92, 103); g = of(run(BASE + [x], [100]), x); self.assertEqual((g['scene'], g['check']), (1, True))
    def test_only_within_15_seconds(self):
        near, far = C('A.wav', 115, 117), C('A.wav', 115.1, 117)
        self.assertEqual(of(run(BASE + [near], [100]), near)['scene'], 1)
        g = of(run(BASE + [far], [100]), far); self.assertEqual((g['scene'], g['check']), (2, False))
    def test_all_microphones_stay_together(self):
        mics = [C('A.wav', 98, 104, 'Audio 1'), C('A.wav-01', 101, 110, 'Audio 3'), C('A.wav-12', 99, 109, 'Audio 5')]
        G = run(BASE + mics, [100]); self.assertEqual({id(of(G, m)) for m in mics}, {id(of(G, mics[0]))}); self.assertEqual(of(G, mics[1])['scene'], 1)
    def test_two_pieces_do_not_swap(self):
        short, long = C('Q.wav', 97, 99), C('Q.wav', 100, 106); G = run(BASE + [short, long], [100])
        self.assertEqual((of(G, short)['scene'], of(G, long)['scene'], of(G, long)['check']), (2, 2, True))
    def test_emptied_scene_is_listed(self):
        x = C('A.wav', 99, 105); g = of(run([C('A.wav', 60, 80), x, C('B.wav', 115, 140)], [100, 110]), x)
        self.assertEqual((g['scene'], g['home'], g['check']), (1, 2, True))
    def test_one_frame_over_a_marker_is_not_compared_with_a_far_scene(self):
        x = C('A.wav', 109.96, 118); g = of(run([C('A.wav', 60, 80), C('B.wav', 101, 105), x], [100, 110]), x); self.assertEqual((g['scene'], g['check']), (3, True))
    def test_last_scene_without_end_is_no_proof(self):
        x = C('B.wav', 95, 99); g = of(run(BASE + [x], [100], last_scene_open=True), x); self.assertEqual((g['scene'], g['check']), (1, True))
    def test_clips_are_not_changed_and_order_does_not_matter(self):
        cl = BASE + [C('A.wav', 98, 110), C('Z.wav', 92, 103), C('B.wav', 95, 99, 'Audio 9')]; key = lambda G: [(g['clips'], g['scene'], g['check'], g['reason']) for g in G]
        want = key(run(cl, [100])); self.assertEqual(sorted(c for g in want for c in g[0]), sorted(cl))
        for seed in range(20):
            y = cl[:]; random.Random(seed).shuffle(y); self.assertEqual(key(run(y, [100])), want)
    def test_recording_name(self):
        self.assertEqual([recording(x) for x in ('A3-0030_TAKE12_A01', 'A3-0030_TAKE12', 'TAKE12_A01')], ['TAKE12', 'A3-0030_TAKE12', 'TAKE12_A01'])          # what Resolve puts around the name
        self.assertEqual([recording(x) for x in ('Beep.mp3_L', 'Beep.mp3_R', 'Beep.wav_R-02', 'TAKE_L')], ['Beep.mp3', 'Beep.mp3', 'Beep.wav', 'TAKE_L'])
        self.assertEqual([recording(x) for x in ('FG-B-E05HALL-001.WAV-12', 'FG-B-E05HALL-001.WAV', 'a - 2026.mp4')], ['FG-B-E05HALL-001.WAV', 'FG-B-E05HALL-001.WAV', 'a - 2026.mp4'])


if __name__ == '__main__': unittest.main()
