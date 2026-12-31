"""python test_small_sounds.py   made-up voices on three microphones; no client material"""
import array, math, os, random, sys, tempfile, unittest, wave
from collections import namedtuple
sys.dont_write_bytecode = True
import small_sounds as s
from remove_list import Audio
Clip = namedtuple('Clip', 'id track start end name wav wav_start')
IN = 48000; START = 1000 * IN; LONG = 40


def voice(sec, hz, vowels, size):
    """A voice: pulses of the pitch, with the colour of the vowels (two resonances each), at 48000 Hz"""
    n = int(sec * IN); out = [0.0] * n; at = 0.0; f = [0.0] * 4
    for i in range(n):
        k = vowels[min(len(vowels) - 1, i * len(vowels) // n)]; at += hz * (1 + .08 * math.sin(i / IN * 9)) / IN; x = 0.0
        if at >= 1: at -= 1; x = 1.0
        if k is None: x = 0.0; k = 600, 1100
        for j, q in enumerate(k): r = .995; f[2 * j], f[2 * j + 1] = x + 2 * r * math.cos(2 * math.pi * q / IN) * f[2 * j] - r * r * f[2 * j + 1], f[2 * j]
        out[i] = (f[0] - f[2]) * min(1, i / 480, (n - i) / 480)
    top = max(map(abs, out)); return [x * size / top for x in out]


A, I, O, E = (750, 1200), (300, 2200), (450, 850), (520, 1800)


class Small(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory(); rnd = random.Random(1); mics = [[rnd.gauss(0, 3e-4) for _ in range(LONG * IN)] for _ in range(3)]
        def add(mic, sec, v):                      # loud on its own microphone, 14 dB down and 4 ms later on the others
            for m in range(3):
                g, d = (1, 0) if m == mic else (.2, 192); x = mics[m]; p = int(sec * IN) + d
                for i, q in enumerate(v): x[p + i] += g * q
        talk = [voice(4, 120, [A, I, O, E, A, O, I, A, E, O, I, A, O, E, A, I], .3) for _ in range(1)][0]
        for t in (1, 6, 11, 16, 26, 31): add(0, t, talk)                                       # microphone 0 talks
        for t in (21.0,): add(1, t, voice(2.9, 200, [E, O, A, I, O, E, A, O, E, I], .3))       # microphone 1 talks too long to be small
        add(1, 13, voice(.5, 200, [O], .2)); add(2, 36.5, voice(.4, 160, [E, I], .2)); add(1, 38, voice(1.1, 220, [A, None] * 4, .2))
        for m, x in enumerate(mics): cls.save('%d.wav' % m, x)
        cls.save('silent.wav', [0.0] * IN + voice(.5, 200, [O], .2) + [0.0] * IN)
        cls.mics = [Clip(m, 'Audio %d' % m, START, START + LONG * IN, 'x', '%d.wav' % m, 0) for m in range(3)]; cls.audio = Audio(cls.dir.name)
    @classmethod
    def tearDownClass(cls): cls.dir.cleanup()
    @classmethod
    def save(cls, name, x):
        with wave.open(os.path.join(cls.dir.name, name), 'wb') as w: w.setparams((1, 2, IN, 0, 'NONE', '')); w.writeframes(array.array('h', [int(max(-1, min(1, q)) * 32767) for q in x]).tobytes())

    def test_found_once_on_its_own_microphone(self):
        got = s.small_sounds([self.mics], self.audio); at = [(f.clip.id, round((f.start - START) / IN, 1), f.word) for f in got]
        self.assertEqual([x[0] for x in at], [1, 2, 1], at)
        for (m, t, w), (sec, long, word) in zip(at, ((13, .5, 'uhm'), (36.5, .4, None), (38, 1.1, 'laugh'))):
            f = got[at.index((m, t, w))]; self.assertTrue(START + sec * IN - .3 * IN <= f.start <= START + sec * IN and START + (sec + long * .8) * IN <= f.end <= START + (sec + long + .3) * IN, at)
            if word: self.assertEqual(w, word, at)
        for f in got: self.assertIs(type(f), s.Found); self.assertTrue(f.clip in self.mics and f.clip.start <= f.start < f.end <= f.clip.end and 0 <= f.sure <= 1)

    def test_place_in_the_file(self):
        c = Clip(7, 'Audio 9', 5000, 5000 + int(2.6 * IN), 'x', '1.wav', int(37.3 * IN)); f, = s.small_sounds([[c]], self.audio); self.assertEqual(f.clip, c); self.assertTrue(5000 + .4 * IN <= f.start <= 5000 + .75 * IN, f)

    def test_silence_missing_and_tiny(self):
        gone = self.mics[0]._replace(id=8, wav='gone.wav'); short = self.mics[0]._replace(id=9, end=START + 100); quiet = Clip(5, 'Audio 5', 0, int(2.5 * IN), 'x', 'silent.wav', 0); past = self.mics[1]._replace(wav_start=LONG * IN - 1000)
        self.assertEqual(s.small_sounds([], self.audio), []); self.assertEqual(s.small_sounds([[], [gone], [short], [past]], self.audio), [])
        self.assertEqual([f.clip.id for f in s.small_sounds([[quiet, gone._replace(start=0, end=IN)]], self.audio)], [5])

    def test_without_helpers_the_same(self):
        M = [self.mics, self.mics[1:]]; told = []; a = s.small_sounds(M, self.audio, told.append); old = s.sys.executable; s.sys.executable = 'no such program.exe'
        try: more = []; b = s.small_sounds(M, self.audio, more.append)
        finally: s.sys.executable = old
        self.assertEqual(a, b); self.assertTrue(a)
        for l in (told, more): self.assertEqual((l, l[-1]), (sorted(l), 1.0))

    def test_helper_that_breaks(self):
        old = s.__file__; s.__file__ = os.path.join(self.dir.name, 'broken.py')
        with open(s.__file__, 'w') as f: f.write('raise SystemExit(3)')
        try: self.assertEqual(len(s.small_sounds([self.mics], self.audio)), 3)
        finally: s.__file__ = old

    def test_cancel(self):
        class Stop(Exception): pass
        kept = []; real = s.subprocess.Popen
        def watch(*a, **k): p = real(*a, **k); kept.append(p); return p
        def say(x): raise Stop
        s.subprocess.Popen = watch
        try: self.assertRaises(Stop, s.small_sounds, [self.mics] * 4, self.audio, say)
        finally: s.subprocess.Popen = real
        self.assertTrue(kept and all(p.poll() is not None for p in kept))


if __name__ == '__main__': unittest.main()
