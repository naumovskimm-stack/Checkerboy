"""python -m unittest -v test_speech   uses a made-up voice and made-up effects in a temporary folder"""
import array, math, os, random, tempfile, unittest
from collections import namedtuple
from remove_list import Audio
from speech import dialogue
from test_listening import wav
Clip = namedtuple('Clip', 'id track start end name wav wav_start')
R = 48000


def pack(v): a = array.array('i', (int(max(-1, min(1, x)) * 8388607) * 256 for x in v)).tobytes(); return b''.join(a[i + 1:i + 4] for i in range(0, len(a), 4))
def hiss(seconds, level=.002, seed=1): r = random.Random(seed); return [r.gauss(0, level) for _ in range(int(seconds * R))]
def mix(*a): return [sum(x) for x in zip(*a)]


def voice(seconds, hz=120, move=.15, level=.05):
    """Syllables: a buzzing pitch that goes up and down, and two mouth colours that move"""
    out = []; ph = 0.0; y = [[0.0, 0.0], [0.0, 0.0]]
    for i in range(int(seconds * R)):
        t = i / R; ph += hz * (1 + move * math.sin(2 * math.pi * 1.3 * t)) / R; x = 0.0
        if ph >= 1: ph -= 1; x = 1.0
        if not i % 48: K = [(2 * .994 * math.cos(2 * math.pi * f / R), .994 ** 2) for f in (500 + 250 * math.sin(2 * math.pi * 2.9 * t), 1500 + 600 * math.sin(2 * math.pi * 2.1 * t + 1))]
        s = 0.0
        for m, (p, q) in zip(y, K): z = x + p * m[0] - q * m[1]; m[1] = m[0]; m[0] = z; s += z
        out.append(s * level * min(1, 3 * abs(math.sin(math.pi * 2 * t))))
    return out


def tone(seconds, *hz): return [.05 * sum(math.sin(2 * math.pi * f * i / R) for f in hz) for i in range(int(seconds * R))]


def clicks(seconds):
    r = random.Random(4); out = [0.0] * int(seconds * R)
    for at in range(9000, len(out) - 3000, 17000):
        for i in range(2400): out[at + i] = r.gauss(0, .2) * math.exp(-i / 400)
    return out


def swish(seconds): h = hiss(seconds, .2, 5); return [x * math.sin(math.pi * i / len(h)) ** 2 for i, x in enumerate(h)]
QUIET = hiss(2); VOICE = QUIET + mix(voice(2), hiss(2, seed=2)) + QUIET          # speech from 2 to 4 seconds


class Speech(unittest.TestCase):
    def setUp(self): self.t = tempfile.TemporaryDirectory(); self.clips = []
    def tearDown(self): self.t.cleanup()
    def file(self, name, data):
        with open(os.path.join(self.t.name, name), 'wb') as f: f.write(data)
    def add(self, v, a=0.0, b=None, track='Audio 1', start=0, name='Axon'):
        n = len(self.clips) + 1; w = '%d.wav' % n
        if v is not None: self.file(w, wav(pack(v)))
        a = int(a * R); b = len(v) if b is None else int(b * R); self.clips.append(Clip(str(n), track, start, start + b - a, name, w, a))
    def all(self, **k): return [x[0] for x in dialogue(self.clips, Audio(self.t.name), **k).values()]
    def one(self, *a, **k): self.clips = []; self.add(*a, **k); return self.all()[0]

    def test_voice(self): self.assertEqual(self.one(VOICE, 1.9, 4.1), 'yes')
    def test_deep_calm_voice(self): self.assertNotEqual(self.one(QUIET + mix(voice(2, 88, .02), hiss(2, seed=2)) + QUIET, 2, 4), 'no')
    def test_high_voice(self): self.assertEqual(self.one(QUIET + mix(voice(2, 230), hiss(2, seed=2)) + QUIET, 2, 4), 'yes')
    def test_only_the_used_part_counts(self): self.assertEqual(self.one(VOICE, 0, 1.7), 'no')
    def test_one_word_in_a_long_clip(self): self.assertNotEqual(self.one(hiss(9) + mix(voice(.6), hiss(.6, seed=2)) + QUIET), 'no')
    def test_effects(self):
        for name, v in (('hiss', hiss(2, .05)), ('beep', mix(tone(2, 1000), hiss(2))), ('held chord', mix(tone(2, 220, 277, 330, 440), hiss(2))), ('clicks', mix(clicks(2), hiss(2))), ('swish', mix(swish(2), hiss(2)))):
            with self.subTest(name): self.assertEqual(self.one(QUIET + v + QUIET, 2, 4), 'no')
    def test_silence(self): self.assertEqual(self.one([0.0] * 2 * R), 'no')
    def test_too_short(self): self.assertEqual(self.one(VOICE, 2.5, 2.6), 'unsure'); self.assertEqual(self.one(hiss(3), 1, 1.4), 'unsure')
    def test_bad_files(self):
        self.assertEqual(self.one(None, 0, 1), 'unsure')
        for name, data in (('empty', b''), ('no wav', b'hello' * 99), ('stereo', wav(b'\0' * 6 * R, channels=2)), ('cut head', wav(b'')[:30])):
            with self.subTest(name): self.clips = []; self.add(None, 0, 1); self.file('1.wav', data); self.assertEqual(self.all(), ['unsure'])
    def test_past_the_end(self): self.assertEqual(self.one(QUIET, 1, 3), 'unsure'); self.assertEqual(self.one(QUIET, 5, 6), 'unsure'); self.assertEqual(self.one(VOICE, 2, 7), 'yes')
    def test_a_bad_file_does_not_stop_the_others(self): self.add(None, 0, 1); self.add(VOICE, 2, 4); self.assertEqual(self.all(), ['unsure', 'yes'])
    def test_left_and_right_get_the_same_answer(self):
        self.add(hiss(6), 2, 4, 'Audio 1_L'); self.add(VOICE, 2, 4, 'Audio 1_R'); self.add(hiss(6), 2, 4, 'Audio 2_L'); self.assertEqual(self.all(), ['yes', 'yes', 'no'])
    def test_same_answer_twice_and_say(self):
        self.add(VOICE, 2, 4); self.add(QUIET); n = []; a = dialogue(self.clips, Audio(self.t.name), lambda i, k: n.append((i, k)))
        self.assertEqual(n, [(1, 2), (2, 2)]); self.assertEqual(a, dialogue(self.clips, Audio(self.t.name))); self.assertTrue(all(len(x) == 2 and x[1] for x in a.values()))
    def test_nothing_asked(self): self.assertEqual(dialogue([], Audio(self.t.name)), {})
    def test_cancel(self):
        def stop(i, n): raise ValueError('stop')
        self.add(QUIET); self.assertRaises(ValueError, self.all, say=stop)


if __name__ == '__main__': unittest.main()
