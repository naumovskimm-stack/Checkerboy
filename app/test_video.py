"""The video of the session: which file, which picture, and the exact start. Needs ffmpeg; the videos and sounds are made here, nothing real is used."""
import array, json, os, random, shutil, subprocess, sys, tempfile, time, unittest, wave
from collections import Counter
from fractions import Fraction
from types import SimpleNamespace
from unittest import mock
from PIL import Image
import sync, video, work
from convert import find_ffmpeg
from timeline import Clip
ONE = 1920; LONG = 60; F = sync.Found


def make(path, sounds, pictures, *how):
    """A video: raw sound (or None) and one grey picture for every number"""
    raw = path + '.raw'; d = os.path.dirname(path)
    with open(raw, 'wb') as f:
        for i, v in enumerate(pictures): f.write(bytes([v] * 160 * 85) + bytes([(i * 7) % 256] * 160 * 5))          # the last lines hold the number of the picture
    call = [find_ffmpeg(), '-v', 'error', '-nostdin', '-y', '-f', 'rawvideo', '-pix_fmt', 'gray', '-s', '160x90', '-r', '25', '-i', raw]
    if sounds is not None:
        with open(raw + '2', 'wb') as f: f.write(sounds.tobytes())
        call += ['-f', 's16le', '-ar', '48000', '-ac', '1', '-i', raw + '2', '-c:a', 'aac', '-b:a', '192k']
    subprocess.run([*call, '-c:v', 'libx264', '-qp', '4', '-pix_fmt', 'yuv420p', *how, path], check=True); [os.remove(p) for p in (raw, raw + '2') if os.path.exists(p)]


class Frame(unittest.TestCase):
    def test_the_cuts_and_the_sound_have_to_agree(self):
        f = lambda at, votes: video.frame(at if at is None else F(at, 24, 24, []), Counter(votes), Fraction(25))
        self.assertEqual(f(125 * ONE - 1026, {125: 10, 90: 1}), (125, True, 'sound and picture')); self.assertEqual(f(0, {0: 9}), (0, True, 'sound and picture'))
        self.assertEqual(f(125 * ONE - 1026, {124: 9, 125: 8}), (125, True, 'sound and picture'))                    # half frames
        self.assertEqual(f(125 * ONE, {}), (125, True, 'sound')); self.assertEqual(f(None, {7: 9, 6: 8}), (7, True, 'picture')); self.assertIsNone(f(None, {}))
        self.assertFalse(f(125 * ONE - 1026, {300: 9})[1]); self.assertEqual(f(125 * ONE + 700, {}), (125, False, 'sound'))          # it says "please check"


class Files(unittest.TestCase):
    def setUp(self): self.d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.d); self.omf = os.path.join(self.d, 'S', 'OMF', 'a.omf'); self.v = os.path.join(self.d, 'S', 'Video Files'); os.makedirs(os.path.dirname(self.omf))
    def file(self, name, t, n=1):
        p = os.path.join(self.v, name)
        with open(p, 'wb') as f: f.write(b'x' * n)
        os.utime(p, (t, t)); return p
    def test_the_videos_that_are_here(self):
        self.assertEqual(video.videos(self.omf), ([], [])); os.makedirs(self.v); old = self.file('old.mov', 1000); new = self.file('new.MP4', 2000); self.file('empty.mov', 3000, 0); self.file('notes.txt', 4000); self.file('._new.mov', 4000)
        self.assertEqual(video.videos(self.omf), ([new, old], []))
        with mock.patch.object(video, 'is_away', lambda p: p == new): self.assertEqual(video.videos(self.omf), ([old], ['new.MP4']))


class Made(unittest.TestCase):
    """A self-made programme of one minute: 30 clips, a new picture at every clip"""
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp(); cls.addClassCleanup(shutil.rmtree, cls.d, True); r = random.Random(5); n = LONG * 48000; cls.sound = array.array('h')
        for i in range(LONG * 10): k = r.choice((.01, .05, .2, .5)); cls.sound.extend([int(x * k) for x in array.array('h', r.randbytes(9600))])
        os.makedirs(os.path.join(cls.d, 'Audio Files'))
        with wave.open(os.path.join(cls.d, 'Audio Files', 'mix.wav'), 'wb') as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(48000); w.writeframes(cls.sound.tobytes())
        at = sorted({0, LONG * 25, *(r.randrange(10, LONG * 25 - 10) for _ in range(30))}); cls.cuts = at; cls.shade = [0] * (LONG * 25)
        cls.clips = [Clip(**{**dict.fromkeys(Clip._fields, 0), 'track': 'A%d' % (i % 2), 'start': a * ONE, 'end': b * ONE, 'wav': 'mix.wav', 'wav_start': a * ONE, 'name': 'c%d' % i}) for i, (a, b) in enumerate(zip(at, at[1:]))]
        for i, (a, b) in enumerate(zip(at, at[1:])): cls.shade[a:b] = [40 + i * 77 % 160] * (b - a)
        cls.job = SimpleNamespace(clips=cls.clips, folder=os.path.join(cls.d, 'Audio Files'), copies={}, source=os.path.join(cls.d, 'a.omf'), start=0, fps=25); cls.job.audio = work.Sounds(cls.job.folder, {}); os.mkdir(os.path.join(cls.d, 'Video Files')); cls.film = os.path.join(cls.d, 'Video Files', 'v.mp4')
        make(cls.film, cls.sound[137 * ONE:], cls.shade[137:])                       # it starts 137 frames after the OMF
    def path(self, n): return os.path.join(self.d, n)

    def test_right_pictures(self):
        p = video.Pictures(self.film); self.addCleanup(p.close); self.assertEqual((p.fps, p.count, p.size), (25, LONG * 25 - 137, (160, 90)))
        for n in (0, 1, 2, 500, 501, 503, 300, 1362):
            i = p.get(n, (160, 90)).convert('L'); self.assertAlmostEqual(i.getpixel((80, 88)), n * 7 % 256, delta=6); self.assertAlmostEqual(i.getpixel((80, 30)), self.shade[n + 137], delta=6)
        self.assertIsNone(p.get(-1, (160, 90))); self.assertIsNone(p.get(1363, (160, 90))); self.assertEqual(p.get(5, (80, 80)).size, (80, 44))

    def test_exact_start(self):
        r = video.find_start(self.film, self.clips, self.job.audio); self.assertEqual((r.at, r.sure, r.how, r.others), (137 * ONE, True, 'sound and picture', []))
    def test_video_that_starts_before_the_omf(self):
        p = self.path('b.mp4'); make(p, array.array('h', (x % 5 for x in range(63 * ONE))) + self.sound, [16] * 63 + self.shade); r = video.find_start(p, self.clips, self.job.audio); self.assertEqual((r.at, r.sure), (-63 * ONE, True))
    def test_without_sound(self):
        p = self.path('c.mp4'); make(p, None, self.shade[20:]); r = video.find_start(p, self.clips, self.job.audio); self.assertEqual((r.at, r.sure, r.how), (20 * ONE, True, 'picture'))
    def test_wrong_video(self):
        r = random.Random(9); s = array.array('h')
        for i in range(LONG * 10): k = r.choice((.01, .05, .2, .5)); s.extend([int(x * k) for x in array.array('h', r.randbytes(9600))])
        p = self.path('d.mp4'); make(p, s, self.shade); self.assertIsNone(video.find_start(p, self.clips, self.job.audio))

    def until(self, ok):
        end = time.time() + 90
        while not ok() and time.time() < end: time.sleep(.02)
        self.assertTrue(ok())
    def test_beside_the_window(self):
        f = video.Film(self.job); self.addCleanup(f.close); self.until(lambda: f.state != 'looking'); self.assertEqual((f.state, f.start, os.path.basename(f.path)), ('sure', 137 * ONE, 'v.mp4'), f.text); known = f.news
        def picture(n, f=f): c = f.count; f.want(n * ONE, (160, 90)); self.until(lambda: f.count > c and f.shown); return f.shown[1:]
        self.assertAlmostEqual(picture(400)[0].convert('L').getpixel((80, 88)), 263 * 7 % 256, delta=6); self.assertEqual(picture(3), (None, 'There is no picture here. This video starts at 00:00:05:12.'))
        f.move(-1); self.assertEqual((f.state, f.start, f.news['state']), ('hand', 136 * ONE, 'hand')); f.move(1); self.assertEqual((f.state, f.start), ('sure', 137 * ONE))
        g = video.Film(self.job, known); self.addCleanup(g.close); self.until(lambda: g.state != 'looking'); self.assertEqual((g.state, g.start, g.find), ('sure', 137 * ONE, None))          # remembered: no second search
        g = video.Film(self.job); self.until(lambda: g.find is not None); p = g.find; g.close(); p.wait(10); self.assertIsNotNone(p.poll())               # closing stops the search
    def project(self, *files):
        """A session with these videos, the newest last: (name, sound, pictures)"""
        d = tempfile.mkdtemp(dir=self.d); os.mkdir(os.path.join(d, 'Video Files')); out = []
        for i, (n, *x) in enumerate(files): out.append(os.path.join(d, 'Video Files', n)); make(out[-1], *x); os.utime(out[-1], (1000 + i, 1000 + i))
        return SimpleNamespace(**{**vars(self.job), 'source': os.path.join(d, 'a.omf')}), out
    def look(self, job, *known): f = video.Film(job, *known); self.addCleanup(f.close); self.until(lambda: f.state != 'looking'); return f
    def test_the_newest_video_is_cut_in_another_way(self):
        """User, 30 Dec 2026, Podcast: the older video belongs to the OMF. Here with the real search."""
        r = random.Random(3); s = lambda n: array.array('h', [x // 8 for x in array.array('h', r.randbytes(2 * n * ONE))]); new = self.sound[:0]; pic = []
        for a, b in ((0, 300), (380, 800), (900, LONG * 25)): new += s(90) + self.sound[a * ONE:b * ONE]; pic += [16] * 90 + self.shade[a:b]
        job, (old, recut) = self.project(('old.mp4', self.sound, self.shade), ('new.mp4', new, pic)); f = self.look(job)
        self.assertEqual((f.path, f.start, f.state, f.note), (old, 0, 'sure', '"new.mp4" is newer, but it is cut in another way.')); self.assertEqual(f.text, 'In sync: sound and cuts fit')
    def test_which_video_and_what_is_remembered(self):
        """Only the choice, the search itself says here what the test wants"""
        S = lambda at, n, *others: video.Start(at * ONE, True, 'sound and picture', n, 24, [(200 * ONE, x * ONE) for x in others]); part = 500, 1000; all_ = 0, LONG * 25
        says = {'old': S(0, 24), 'new': S(90, 9, 10, 190, 190, 10), 'wrong': None, 'trailer': S(500, 8), 'loner': S(5, 23, 77), 'late': S(20, 24)}; asked = []
        def search(film, turn, path, more=''): n = os.path.basename(path)[:-4]; asked.append(n); return says[n]
        def case(*names): return self.project(*((n + '.mp4', None, [9] * ((part[1] - part[0]) if n == 'trailer' else LONG * 25)) for n in names))
        with mock.patch.object(video.Film, '_search', search):
            job, (old, recut) = case('old', 'new'); f = self.look(job); self.assertEqual((f.path, f.start, f.state, f.note), (old, 0, 'sure', '"new.mp4" is newer, but it is cut in another way.')); asked.clear()
            g = self.look(job, json.loads(json.dumps(f.news))); self.assertEqual((g.path, g.start, g.state, g.note, asked), (old, 0, 'sure', f.note, []))          # remembered
            before = {**video.sign(recut), 'mine': False, 'start': 90 * ONE, 'state': 'sure', 'text': 'In sync: sound and cuts fit. But near 00:00:20:00 the video is cut in another way.'}
            self.assertEqual(self.look(job, before).path, old)                                                      # what an earlier Checkerboy remembered is looked for again
            asked.clear(); self.assertEqual(self.look(job, {**before, 'mine': True}).path, recut); self.assertEqual(asked, [])          # but the user's own choice stays
            fine = {**before, 'text': 'In sync: sound and cuts fit'}; self.assertEqual((self.look(job, fine).path, asked), (recut, []))          # and so does one that fitted everywhere
            make(p := os.path.join(os.path.dirname(old), 'late.mp4'), None, [9] * LONG * 25); h = self.look(job, f.news); self.assertEqual((h.path, h.start, h.note, asked), (p, 20 * ONE, '', ['late']))          # a new video is looked at
            f.choose(recut); self.until(lambda: f.state != 'looking'); self.assertEqual((f.path, f.state, f.news['mine']), (recut, 'check', True)); self.assertRegex(f.text, '^This video is cut in another way than the file from the editor.*not near 00:00:08:00')
            job, (old, wrong, trailer) = case('old', 'wrong', 'trailer'); f = self.look(job); self.assertEqual((f.path, f.state, f.note), (old, 'sure', '"trailer.mp4" is newer, but it holds only a part.'))
            job, (old, wrong) = case('old', 'wrong'); self.assertEqual(self.look(job).note, '"wrong.mp4" is newer, but it does not fit this file.')
            job, (a, b) = case('new', 'wrong'); f = self.look(job); self.assertEqual((f.path, f.state), (a, 'check'))                 # nothing fits everywhere: the best one, and it says so
            job, (a,) = case('wrong'); f = self.look(job); self.assertEqual((f.path, f.state, f.start), (a, 'lost', 0)); asked.clear(); self.assertEqual((self.look(job, f.news).state, asked), ('lost', []))
            job, (old, loner) = case('old', 'loner'); f = self.look(job); self.assertEqual((f.path, f.state, f.note), (loner, 'sure', '')); self.assertRegex(f.text, 'fit. But near 00:00:08:00 the video is cut in another way$')          # one place of 24: maybe a sound that comes twice
    def test_the_search_ends_with_the_window(self):
        """The program that looks for the start stood there for 50 minutes after its window was gone (31 Dec 2026)"""
        import subprocess
        window = subprocess.Popen([sys.executable, '-c', 'input()'], stdin=subprocess.PIPE); p = subprocess.Popen([sys.executable, video.__file__, str(window.pid)], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)          # it never gets its work
        try:
            time.sleep(2); self.assertIsNone(p.poll()); window.kill(); self.assertEqual(p.wait(10), 1)
        finally: window.kill(); p.kill(); window.wait(); p.wait(); window.stdin.close(); p.stdin.close()

    def test_no_video_and_a_broken_one(self):
        d = tempfile.mkdtemp(dir=self.d); j = SimpleNamespace(**{**vars(self.job), 'source': os.path.join(d, 'x', 'a.omf')}); os.makedirs(os.path.join(d, 'x', 'Video Files')); f = video.Film(j); self.addCleanup(f.close); self.until(lambda: f.state != 'looking'); self.assertEqual((f.state, f.path), ('none', None))
        p = os.path.join(d, 'bad.mp4')
        with open(p, 'wb') as h: h.write(b'nothing' * 99)
        f.choose(p); self.until(lambda: f.state == 'fault'); self.assertIn('could not be read', f.text)


if __name__ == '__main__': unittest.main()
