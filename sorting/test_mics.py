"""python -m unittest test_mics   finding a microphone by its sound, with small made-up WAVs"""
import os, random, sys, tempfile, unittest, wave
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'listening'))
from mics import same_sound
from remove_list import Audio
from scenes import Clip, make_groups
from tracks import numbers
NAME = 'FG-B-X-001.WAV'


class Mics(unittest.TestCase):
    def setUp(self): self.dir = tempfile.TemporaryDirectory(); self.wav = {}; self.clips = []; r = random.Random(1); self.mic = [r.randbytes(3 * 60000) for _ in range(3)]
    def tearDown(self): self.dir.cleanup()
    def clip(self, track, start, mic, a, b, before=b''):
        """a, b: which part of the recording of this microphone is in the file"""
        n = 'w%d.wav' % len(self.clips); c = Clip('Audio %d' % track, start, start + 1000, NAME); self.clips.append(c); self.wav[c] = n
        with wave.open(os.path.join(self.dir.name, n), 'wb') as w: w.setnchannels(1); w.setsampwidth(3); w.setframerate(48000); w.writeframes(before + (self.mic[mic][3 * a:3 * b] if mic is not None else bytes(3 * (b - a))))
        return c
    def run_(self, out=()): G = make_groups(self.clips); s = same_sound(G, self.wav.get, Audio(self.dir.name), out); return s, {c: numbers(G, out, s)[i][c.track] for i, g in enumerate(G) for c in g['clips'] if c not in out}
    def usual(self):
        for i in range(3): self.clip(1, 10000 * i, 0, 10000 * i, 10000 * i + 9000); self.clip(3, 10000 * i, 1, 10000 * i, 10000 * i + 9000)

    def test_later_piece_of_the_same_microphone(self):
        self.usual(); c = self.clip(11, 50000, 1, 15000, 24000); s, n = self.run_(); self.assertTrue(s[c]); self.assertEqual({x.track for x in s[c]}, {'Audio 3'}); self.assertEqual(n[c], 1)
    def test_earlier_piece(self):
        self.clip(1, 0, 0, 8000, 17000); self.clip(3, 0, 1, 8000, 17000)
        for i in (1, 2): self.clip(1, 10000 * i, 0, 30000, 39000); self.clip(3, 10000 * i, 1, 30000, 39000)
        c = self.clip(11, 50000, 0, 1000, 9000); s, n = self.run_(); self.assertEqual(({x.track for x in s[c]}, n[c]), ({'Audio 1'}, 0))
    def test_another_microphone_is_not_matched(self):
        self.usual(); c = self.clip(11, 50000, 2, 0, 9000); s, n = self.run_(); self.assertFalse(s.get(c)); self.assertEqual(n[c], 2)
    def test_silence_proves_nothing(self):
        self.usual(); a, b = self.clip(11, 50000, None, 0, 9000), self.clip(13, 60000, None, 0, 9000); s, n = self.run_(); self.assertFalse(s.get(a) or s.get(b)); self.assertNotEqual(n[a], n[b])
    def test_silence_before_the_sound(self):
        self.usual(); c = self.clip(11, 50000, 1, 10000, 19000, bytes(3 * 500)); s, n = self.run_(); self.assertEqual(n[c], 1)
    def test_damaged_file_is_skipped(self):
        self.usual(); c = self.clip(11, 50000, 1, 0, 9000)
        with open(os.path.join(self.dir.name, self.wav[c]), 'wb') as f: f.write(b'nothing')
        s, n = self.run_(); self.assertEqual(n[c], 2)
    def test_normal_tracks_are_not_read(self):
        self.usual(); G = make_groups(self.clips); self.assertEqual(same_sound(G, self.wav.get, None), {})


if __name__ == '__main__': unittest.main()
