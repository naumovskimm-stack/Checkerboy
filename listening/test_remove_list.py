"""python -m unittest -v test_remove_list   uses small made-up WAVs in a temporary folder"""
import os, random, tempfile, unittest
from collections import namedtuple
import scan_wavs as S
import remove_list
from remove_list import Audio, remove_places, save, suggest
from test_listening import s24, wav
Clip = namedtuple('Clip', 'id track start end name wav wav_start')
N = 60000


def noise(seed, n=N): r = random.Random(seed); return [r.randint(-900000, 900000) for _ in range(n)]
BOOM, LAV, LAV2 = noise(1), noise(2), noise(3)
MIX = [int(.7 * a + .8 * b) for a, b in zip(BOOM, LAV)]; ZERO = [0] * N
KIND = lambda name: 'effect' if 'fx' in name else 'recorder' if 'FG' in name else 'unknown'


class Remove(unittest.TestCase):
    def setUp(self): self.t = tempfile.TemporaryDirectory(); self.n = 0; self.clips = []
    def tearDown(self): self.t.cleanup()
    def add(self, track, audio, name='FG.wav', start=1000, wav_start=5000, length=50000):
        self.n += 1; w = '%d.wav' % self.n
        with open(os.path.join(self.t.name, w), 'wb') as f: f.write(wav(s24(*audio)))
        self.clips.append(Clip(str(self.n), track, start, start + length, name, w, wav_start))
    def run_(self): return suggest(self.clips, Audio(self.t.name), S.scan(self.t.name)[1], KIND)
    def gone(self): return sorted(r.clip.track for r in self.run_() if r.suggestion == 'remove')
    def pair(self, *a, **k):
        for i, x in enumerate(a): self.add('Audio %d' % (2 * i + 1), x, **k)

    def test_dialogue_loses_both(self):
        self.pair(MIX, MIX, BOOM, LAV); R = self.run_()
        self.assertEqual([(r.clip.track, r.suggestion, r.check) for r in R], [('Audio 1', 'remove', False), ('Audio 3', 'remove', False)]); self.assertGreater(R[0].share, .999)
    def test_the_pair_may_be_on_any_tracks(self): self.pair(BOOM, LAV, MIX, MIX); self.assertEqual(self.gone(), ['Audio 5', 'Audio 7'])
    def test_mix_with_changing_levels(self): m = [int((.9 if i < N // 2 else .3) * a + .5 * b) for i, (a, b) in enumerate(zip(BOOM, LAV))]; self.pair(m, m, BOOM, LAV); self.assertEqual(len(self.gone()), 2)
    def test_microphone_that_is_only_in_the_mix_is_not_lost(self): m = [int(.7 * (a + b)) for a, b in zip(MIX, LAV2)]; self.pair(m, m, BOOM, LAV); self.assertEqual(self.gone(), ['Audio 3']); self.assertTrue(self.run_()[0].check)
    def test_one_microphone_twice_keeps_one(self): self.pair(BOOM, BOOM, LAV); self.assertEqual(self.gone(), ['Audio 3'])
    def test_only_the_pair_keeps_one(self): self.pair(MIX, MIX); self.assertEqual(self.gone(), ['Audio 3'])
    def test_silent_other_microphone_does_not_count(self): self.pair(MIX, MIX, ZERO); self.assertEqual(self.gone(), ['Audio 3'])
    def test_other_microphones_must_play_all_the_time(self):
        self.pair(MIX, MIX)
        for t, a in (('Audio 5', BOOM), ('Audio 7', LAV)): self.add(t, a, length=25000)
        self.assertEqual(self.gone(), ['Audio 3'])
    def test_microphones_of_another_recording_do_not_count(self): self.pair(MIX, MIX); self.add('Audio 5', BOOM, 'FG2.wav'); self.add('Audio 7', LAV, 'FG2.wav'); self.assertEqual(self.gone(), ['Audio 3'])
    def test_effect_and_unknown_lose_one(self):
        for name in ('fx.wav', 'song.wav'):
            self.clips = []; self.add('Audio 1_L', BOOM, name); self.add('Audio 1_R', BOOM, name); self.assertEqual(self.gone(), ['Audio 1_R'], name)
    def test_effect_that_plays_twice_stays_twice(self): self.add('Audio 1', BOOM, 'fx.wav'); self.add('Audio 1', BOOM, 'fx.wav', start=90000); self.add('Audio 3', BOOM, 'fx.wav', start=200000); self.assertEqual(self.run_(), [])
    def test_same_file_but_other_part_is_not_identical(self): self.add('Audio 1', BOOM, 'fx.wav'); self.add('Audio 3', BOOM, 'fx.wav', wav_start=5001); self.assertEqual(self.run_(), [])
    def test_one_different_sample_is_not_identical(self): self.pair(MIX, MIX[:-1] + [MIX[-1] + 1], BOOM, LAV); self.assertEqual(self.run_(), [])
    def test_silent_channels_are_not_this_rule(self): self.pair(ZERO, ZERO, BOOM); self.assertEqual(self.run_(), [])
    def test_cut_differently_is_found_and_the_longest_stays(self): self.add('Audio 1', MIX[:-1920], length=48080); self.add('Audio 3', MIX); self.assertEqual(self.gone(), ['Audio 1'])
    def test_cut_differently_and_a_mix_loses_both(self): self.add('Audio 1', MIX[:-1920], length=48080); self.add('Audio 3', MIX); self.add('Audio 5', BOOM); self.add('Audio 7', LAV); self.assertEqual(self.gone(), ['Audio 1', 'Audio 3'])
    def long(self, *gains, **k):
        """A pair of 3 seconds that is the sum of three microphones; only the first two have their own track, and these start at odd places"""
        n = 3 * 48000; mics = [noise(s, n) for s in (4, 5, 6)]; m = [int(sum(g * x for g, x in zip(gains, v))) for v in zip(*mics)]
        for t, a in (('Audio 1', m), ('Audio 3', m)): self.add(t, a, wav_start=0, length=n)
        for t, a, cut in (('Audio 5', mics[0], 0), ('Audio 7', mics[1], k.get('cut', 0))): self.add(t, a[cut:], start=1000 + cut, wav_start=0, length=n - cut)
    def steps(self):
        """-> rows, the steps that share_in() was called with"""
        real = remove_list.share_in; used = []
        def spy(c, o, a, step=1, *k): used.append(step); return real(c, o, a, step, *k)
        remove_list.share_in = spy
        try: return self.run_(), used
        finally: remove_list.share_in = real
    def test_long_clip_is_measured_the_quick_way(self):
        self.long(.6, .5, 0); R, used = self.steps(); self.assertEqual((used, [r.suggestion for r in R]), ([remove_list.STEP], ['remove', 'remove'])); self.assertGreater(R[0].share, .999)
    def test_long_clip_keeps_a_microphone_that_is_only_in_the_mix(self): self.long(.6, .5, .5); R, used = self.steps(); self.assertEqual((used, [r.suggestion for r in R]), ([remove_list.STEP], ['keep', 'remove'])); self.assertTrue(R[0].check)
    def test_near_the_limit_every_sample_is_measured(self):
        self.long(.6, .6, .28); R, used = self.steps(); self.assertEqual(used, [remove_list.STEP, 1]); self.assertAlmostEqual(R[0].share, .9, delta=.03)
    def test_quick_and_full_agree_when_a_microphone_starts_at_an_odd_place(self):
        self.long(.6, .5, .2, cut=30011); c, o, a = self.clips[0], self.clips[2:], Audio(self.t.name); full = remove_list.share_in(c, o, a); self.assertLess(full, .93); self.assertAlmostEqual(remove_list.share_in(c, o, a, remove_list.STEP), full, delta=.01)
    def test_short_clip_is_measured_fully(self): self.pair(MIX, MIX, BOOM, LAV); self.assertEqual(self.steps()[1], [1])
    def test_say_goes_from_0_to_1_and_changes_nothing(self):
        self.long(.6, .5, 0); said = []; g = S.scan(self.t.name)[1]; a = suggest(self.clips, Audio(self.t.name), g, KIND, say=said.append); self.assertEqual(a, self.run_())
        self.assertEqual(said, sorted(said)); self.assertEqual((len(said), said[-1]), (6, 1))
    def test_saved_list(self):
        self.pair(MIX, MIX, BOOM, LAV); out = os.path.join(self.t.name, 'r.csv'); save(out, self.run_(), (449625, 25))
        self.assertEqual(set(remove_places(out)), {('Audio 1', 1000, 51000), ('Audio 3', 1000, 51000)})
        with self.assertRaises(FileExistsError): save(out, [], None)


if __name__ == '__main__': unittest.main()
