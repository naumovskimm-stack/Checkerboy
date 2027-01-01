"""python -m unittest -v test_flat_list   uses small made-up WAVs in a temporary folder"""
import os, random, tempfile, unittest
from collections import namedtuple
import flat_list, speech
from flat_list import BARELY, SILENT, flat_places, save, flat_clips
from remove_list import Audio
from test_listening import s24, wav
Clip = namedtuple('Clip', 'id track start end name wav wav_start')
N = 150000; FULL = 2 ** 23


class Flat(unittest.TestCase):
    def setUp(self): self.t = tempfile.TemporaryDirectory()
    def tearDown(self): self.t.cleanup()
    def run_(self, audio, start=20000, length=100000, cut=0):
        d = wav(s24(*audio))
        with open(os.path.join(self.t.name, 'a.wav'), 'wb') as f: f.write(d[:len(d) - cut])
        self.clip = Clip('1', 'Audio 1', 1000, 1000 + length, 'x.wav', 'a.wav', start); return list(flat_places([self.clip], Audio(self.t.name)).values())
    def hiss(self, db): r = random.Random(1); t = FULL * 10 ** (db / 20); return [int(r.uniform(-t, t)) for _ in range(N)]

    def test_no_signal(self): self.assertEqual(self.run_([0] * N), [SILENT])
    def test_last_bit_flickers(self): r = random.Random(2); self.assertEqual(self.run_([r.randint(-1, 1) for _ in range(N)]), [BARELY])
    def test_barely_any(self): self.assertEqual(self.run_(self.hiss(-80)), [BARELY])
    def test_just_under_and_just_over_the_limit(self): self.assertEqual(self.run_(self.hiss(-65.5)), [BARELY]); self.assertEqual(self.run_(self.hiss(-64.5)), [])
    def test_body_cam_check_has_the_same_limit(self): self.assertAlmostEqual(speech.SILENT, 10 ** (flat_list.LIMIT / 20))
    def test_quiet_room_stays(self): self.assertEqual(self.run_(self.hiss(-60)), [])
    def test_one_tiny_sound_in_silence_stays(self):
        for at in (20000, 24799, 24800, 119999): a = [0] * N; a[at] = int(FULL * .002); self.assertEqual(self.run_(a), [], at)      # -54 dB, half swing -60
    def test_sound_outside_the_played_part_does_not_count(self): a = [0] * N; a[19999] = a[120000] = FULL // 2; self.assertEqual(self.run_(a), [SILENT])
    def test_constant_offset_is_not_sound(self): self.assertEqual(self.run_([FULL // 10] * N), [SILENT])
    def test_slow_drift_over_many_blocks_is_seen(self): self.assertEqual(self.run_([i * 40 for i in range(N)]), [])
    def test_too_short_audio_is_never_flat(self): self.assertEqual(self.run_([0] * N, length=N), [])
    def test_damaged_and_missing_audio_is_never_flat(self):
        self.assertEqual(self.run_([0] * N, cut=300), []); os.remove(os.path.join(self.t.name, 'a.wav')); self.assertEqual(flat_places([self.clip], Audio(self.t.name)), {})
    def test_list_is_never_written_over(self):
        self.run_([0] * N); out = os.path.join(self.t.name, 'f.csv'); save(out, flat_clips([self.clip], Audio(self.t.name)), (449625, 25))
        with open(out, encoding='utf-8-sig') as f: self.assertEqual(len(f.read().splitlines()), 2)
        with self.assertRaises(FileExistsError): save(out, [], None)


if __name__ == '__main__': unittest.main()
