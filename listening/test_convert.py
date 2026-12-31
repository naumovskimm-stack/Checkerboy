"""python test_convert.py   makes small files in a temp folder. The tests that need ffmpeg are skipped with a message when it is missing."""
import array, math, os, random, shutil, struct, subprocess, sys, tempfile, unittest
from unittest import mock
import convert as C
import scan_wavs as S
from remove_list import Audio
from test_aiff import aiff

R = 48000; LONG = 3 * R; PLACES = (1500, R + 137, 2 * R + 911)
SOUND = [int(20000 * math.exp(-((i - 300) / 90) ** 2) * math.sin(2 * math.pi * (900 + 3 * i) * i / R)) for i in range(600)]
try: FF = C.find_ffmpeg()
except ValueError: FF = None
needs_ffmpeg = unittest.skipUnless(FF, 'ffmpeg is not on this computer')


def wav(d, channels=1, rate=R, bits=16, code=1, claim=None, block=None):
    b = block or channels * bits // 8
    return struct.pack('<4sI4s4sIHHIIHH4sI', b'RIFF', 36 + len(d), b'WAVE', b'fmt ', 16, code, channels, rate, rate * b, b, bits, b'data', len(d) if claim is None else claim) + d


def read(p):
    with open(p, 'rb') as f: return f.read()


def clicks(channels):
    """The same three sounds on every channel, each channel weaker than the one before, on a little noise"""
    r = random.Random(4); v = array.array('h', (r.randint(-9, 9) for _ in range(LONG * channels)))
    for k in PLACES:
        for i, x in enumerate(SOUND):
            for c in range(channels): v[(k + i) * channels + c] = x // (c + 1)
    return v


class Base(unittest.TestCase):
    def setUp(self): self.d = tempfile.mkdtemp(); self.out = os.path.join(self.d, 'copies'); self.addCleanup(shutil.rmtree, self.d)
    def put(self, name, b):
        p = os.path.join(self.d, name)
        with open(p, 'wb') as f: f.write(b)
        return p
    def left(self): return sorted(os.listdir(self.out)) if os.path.isdir(self.out) else []


class Looking(Base):
    def test_usable_files_need_nothing(self):
        for n, b in dict(a=wav(bytes(100)), b=wav(bytes(99), bits=24), c=aiff(bytes(100)), d=aiff(bytes(99), 24)).items(): self.assertEqual(C.needs(self.put(n + '.mp3', b)), '')
        self.assertEqual(C.needs(self.put('r.wav', wav(bytes(100), rate=44100)), 44100), '')
    def test_reasons(self):
        for want, b in {'2 channels': wav(bytes(400), 2), '44100 Hz': wav(bytes(400), rate=44100), '2 channels, 32 bit float, 96000 Hz': wav(bytes(400), 2, 96000, 32, 3), '32 bit': wav(bytes(400), bits=32),
                        '8 bit': wav(bytes(400), bits=8), 'compressed WAV': wav(bytes(400), bits=4, code=2, block=256), '8 bit AIFF': aiff(bytes(400), 8, moments=400), 'MP3': b'ID3' + bytes(99), 'FLAC': b'fLaC' + bytes(99),
                        'OGG or Opus': b'OggS' + bytes(99), 'M4A, MP4 or MOV': bytes(4) + b'ftyp' + bytes(99), 'WMA': C.ASF + bytes(99), 'AC3': b'\x0b\x77' + bytes(99), 'AAC': b'\xff\xf1' + bytes(99), 'not a WAV or AIFF file': b'hello'}.items():
            self.assertEqual(C.needs(self.put('x.bin', b)), want)
        self.assertEqual(C.needs(self.put('x.wav', b'\xff\xfb' + bytes(99))), 'MP3')          # the content counts, not the name
    def test_damaged_stays_damaged(self):
        """Same text as the reader where the reader knows the kind, and never a copy, also with ffmpeg on the computer"""
        good = wav(bytes(3000)); a = aiff(bytes(3000)); stereo = wav(bytes(4000), 2); ad = wav(bytes(2560), bits=4, code=2, block=256); u8 = aiff(bytes(400), 8, moments=400)
        rf = b'RF64\xff\xff\xff\xffWAVEds64' + struct.pack('<IQQQI', 28, 0, 4000, 1000, 0) + stereo[12:40] + b'\xff\xff\xff\xff' + bytes(4000)
        self.assertEqual(C.needs(self.put('ok.wav', rf)), 'large WAV (RF64)')
        for i, b in enumerate((good[:-1], good[:30], good[:44], a[:-1], a[:40], stereo[:-4], stereo[:2000], wav(bytes(400), 2, claim=402), wav(bytes(400), claim=0), wav(bytes(400), claim=0xFFFFFFFF), ad[:-300], u8[:-10], rf[:-4],
                               wav(bytes(400), bits=32, block=2), b'', S.MAC + bytes(4000))):
            p = self.put('x%d.wav' % i, b); why = C.needs(p); self.assertTrue(why, i); r = S.check(p); self.assertIsNone(r.silent) if i not in (5, 6) else None
            if r.problem and 'not supported' not in r.problem and 'not a WAV' not in r.problem: self.assertEqual(why, r.problem)
            with self.assertRaises(ValueError) as e: C.to_wavs(p, self.out)
            self.assertEqual(str(e.exception), why)
        for n in ('x.wav', 'x.AIF'):
            with self.assertRaisesRegex(ValueError, 'not a WAV'): C.to_wavs(self.put(n, bytes(20) + good[20:]), self.out)          # start destroyed
        self.assertEqual(self.left(), []); self.assertTrue(C.needs(os.path.join(self.d, 'not there.wav')))
    def test_find_ffmpeg(self):
        home = os.path.join(self.d, 'home [1]'); exe = '.exe' if os.name == 'nt' else ''; P = os.path.join(home, 'Microsoft', 'WinGet', 'Packages', 'Gyan.FFmpeg_x')
        with mock.patch.dict(os.environ, {'PATH': '.' + os.pathsep + 'bin', 'LOCALAPPDATA': home}):
            with self.assertRaisesRegex(ValueError, 'not on this computer'): C.find_ffmpeg()
            for v in ('ffmpeg-9.1-full', 'ffmpeg-10.0-full', 'ffmpeg-11.0-half'):
                b = os.path.join(P, v, 'bin'); os.makedirs(b)
                for n in ('ffmpeg', 'ffprobe')[:1 if 'half' in v else 2]: open(os.path.join(b, n + exe), 'w').close()
            self.assertEqual(C.find_ffmpeg(), os.path.join(P, 'ffmpeg-10.0-full', 'bin', 'ffmpeg' + exe))          # the newest that is complete
            with self.assertRaisesRegex(ValueError, 'could not be started'): C.to_wavs(self.put('a.wav', wav(bytes(400), 2)), self.out)          # an empty program can not run
        self.assertEqual(self.left(), [])
    @unittest.skipUnless(FF and os.environ.get('LOCALAPPDATA') and 'WinGet' in FF, 'ffmpeg from winget is not on this computer')
    def test_find_the_real_one_without_path(self):
        with mock.patch.dict(os.environ, {'PATH': ''}): self.assertTrue(os.path.samefile(C.find_ffmpeg(), FF))
    def test_names(self):
        a, b = self.put('Client\u2019s caf\u00e9: 1'.replace(':', '') + '.mp3', b'1'), self.put('Client\u2019s caf\u00e9 1.wav', b'1'); x, y = C._base(a, R), C._base(b, R)
        self.assertRegex(x, '^Client_s cafe 1_mp3_[0-9a-f]{8}$'); self.assertRegex(y, '^Client_s cafe 1_wav_[0-9a-f]{8}$'); self.assertNotEqual(x[-8:], y[-8:]); self.assertEqual(x, C._base(a, R)); self.assertNotEqual(x, C._base(a, 44100))
        self.assertRegex(C._base(self.put('\u0436\u0436.m4a', b'1'), R), '^audio_m4a_'); self.assertLess(len(C._base(self.put('n' * 150 + '.aiff', b'1'), R)), 48)


@needs_ffmpeg
class Converting(Base):
    def make(self, name, *how, src=None, channels=2):
        """A file made by ffmpeg from the known sounds"""
        src = src or self.put('src%d.wav' % channels, wav(clicks(channels).tobytes(), channels)); p = os.path.join(self.d, name)
        subprocess.run([FF, '-v', 'error', '-nostdin', '-y', '-i', src, *how, 'file:' + p], check=True, **C.QUIET); return p
    def values(self, p):
        with open(p, 'rb') as f: (code, ch, rate, bits), block, at, n, turn = S.find_audio(f, os.path.getsize(p))
        self.assertEqual((code, ch, rate, turn), (1, 1, R, False)); self.assertEqual(C.needs(p), '')
        return bits, [round(x * 32768) for x in Audio(os.path.dirname(p)).values(os.path.basename(p), 0, n // block)]
    def at(self, v, move=0, places=PLACES, reach=12):
        """All sounds stand exactly 'move' samples from their place"""
        for k in places:
            fit = {s: sum(map(int.__mul__, SOUND, v[k + move + s:k + move + s + 600])) for s in range(-reach, reach + 1)}; self.assertEqual(max(fit, key=fit.get), 0, 'place %d' % k)
    def same_level(self, x, y): a, b = (max(map(abs, v[R:R + 900])) for v in (x, y)); self.assertAlmostEqual(a / b, 2, delta=.1)

    def test_exact_to_the_sample(self):
        """name: (how it is made, bits of the copy)"""
        K = {'a.mp3': (['-c:a', 'libmp3lame'], 24), 'v.mp3': (['-c:a', 'libmp3lame', '-q:a', '4'], 24), 'a44.mp3': (['-ar', '44100', '-c:a', 'libmp3lame'], 24), 'a.m4a': (['-c:a', 'aac'], 24), 'a44.m4a': (['-ar', '44100', '-c:a', 'aac'], 24),
             'alac.m4a': (['-c:a', 'alac'], 16), 'a.flac': (['-c:a', 'flac'], 16), 'f44.flac': (['-ar', '44100', '-c:a', 'flac'], 16), 'a.ogg': (['-c:a', 'libvorbis'], 24), 'a.opus': (['-c:a', 'libopus'], 24), 'a.caf': (['-c:a', 'pcm_s16be'], 16),
             'a.w64': ([], 16), 'rf.wav': (['-rf64', 'always'], 16), 'a.mov': (['-c:a', 'pcm_s16le'], 16), 'a.mp4': (['-c:a', 'aac'], 24), 'mp3.mov': (['-c:a', 'libmp3lame'], 24), 'st.wav': ([], 16), 'st.aiff': ([], 16), 'f32.wav': (['-c:a', 'pcm_f32le'], 24),
             's32.wav': (['-c:a', 'pcm_s32le'], 24), 'u8.wav': (['-c:a', 'pcm_u8'], 24), 's8.aiff': (['-c:a', 'pcm_s8'], 24), 'f32.aifc': (['-c:a', 'pcm_f32be', '-f', 'aiff'], 24), '96.wav': (['-ar', '96000', '-c:a', 'pcm_s24le'], 24), '44.wav': (['-ar', '44100'], 16),
             'adpcm.wav': (['-c:a', 'adpcm_ms'], 24), 'ulaw.wav': (['-c:a', 'pcm_mulaw'], 24)}
        for n, (how, bits) in K.items():
            with self.subTest(n):
                p = self.make(n, *how); self.assertTrue(C.needs(p)); notes = []; w = C.to_wavs(p, self.out, notes=notes); self.assertEqual(len(w), 2); self.assertEqual(notes, [])
                (b1, x), (b2, y) = map(self.values, w); self.assertEqual((b1, b2), (bits, bits)); self.assertEqual(len(x), len(y)); self.assertLessEqual(abs(len(x) - LONG), 0 if 'adpcm' not in n else 2048); self.at(x); self.at(y); self.same_level(x, y)
    def test_start_not_certain(self):
        """These are not corrected, only told"""
        for n, how, move in (('p.mp3', ['-c:a', 'libmp3lame', '-write_xing', '0'], 1105), ('a.aac', ['-c:a', 'aac'], 1024), ('a.ac3', ['-c:a', 'ac3'], 256), ('a.wma', ['-c:a', 'wmav2'], -2048), ('n.m4a', ['-c:a', 'aac', '-use_editlist', '0'], 1024), ('m.wav', ['-c:a', 'libmp3lame'], 1105)):
            with self.subTest(n): notes = []; w = C.to_wavs(self.make(n, *how), self.out, notes=notes); self.assertIn('not certain', ''.join(notes)); self.at(self.values(w[0])[1], move, PLACES[1:])
    def test_lossless_is_the_same_bit_for_bit(self):
        r = random.Random(8); d = r.randbytes(3 * 6 * 5000)
        for channels in (2, 3, 6):
            src = self.put('s.wav', wav(d, channels, bits=24)); want = [b''.join(d[i + 3 * c:i + 3 * c + 3] for i in range(0, len(d), 3 * channels)) for c in range(channels)]
            for n, how in (('t.wav', ['-c:a', 'copy']), ('t.flac', ['-sample_fmt', 's32']), ('t.aiff', ['-c:a', 'pcm_s24be']), ('t.w64', ['-c:a', 'pcm_s24le']), ('f.wav', ['-c:a', 'pcm_f32le'])):
                if channels == 3 and n == 't.flac': continue
                with self.subTest(n, channels=channels):
                    p = src if n == 't.wav' else self.make(n, *how, src=src); w = C.to_wavs(p, self.out); A = Audio(self.out); self.assertEqual([A.raw(os.path.basename(x), 0, 10 ** 9) for x in w], want)
        d = r.randbytes(2 * 8 * 999); w = C.to_wavs(self.put('e.wav', wav(d, 8)), self.out); self.assertEqual([Audio(self.out).raw(os.path.basename(x), 0, 999) for x in w], [b''.join(d[i + 2 * c:i + 2 * c + 2] for i in range(0, len(d), 16)) for c in range(8)])
        w = C.to_wavs(self.put('odd.wav', wav(d[:3 * 2 * 333], 2, bits=24)), self.out); self.assertEqual(os.path.getsize(w[0]), 44 + 999 + 1); self.assertEqual(S.check(w[0]).samples, 333)
    def test_movies(self):
        """Sound that starts half a second after the picture, and more than one sound track"""
        pic = ['-f', 'lavfi', '-i', 'testsrc=s=64x64:r=25:d=3']; src = self.put('s.wav', wav(clicks(2).tobytes(), 2)); one = self.put('o.wav', wav(clicks(1).tobytes()))
        for n, codec in (('l.mov', 'pcm_s16le'), ('l.mp4', 'aac')):
            p = os.path.join(self.d, n); subprocess.run([FF, '-v', 'error', '-nostdin', *pic, '-itsoffset', '0.5', '-i', src, '-c:v', 'mpeg4', '-c:a', codec, p], check=True, **C.QUIET)
            w = C.to_wavs(p, self.out); v = self.values(w[1])[1]; self.at(v, R // 2); self.assertFalse(any(v[:20000]))
        p = os.path.join(self.d, 'two.mov'); subprocess.run([FF, '-v', 'error', '-nostdin', *pic, '-i', one, '-i', src, '-map', '0', '-map', '1', '-map', '2', '-c:v', 'mpeg4', '-c:a', 'pcm_s16le', p], check=True, **C.QUIET)
        w = C.to_wavs(p, self.out); self.assertEqual(len(w), 3); x, y, z = (self.values(q)[1] for q in w); self.assertEqual(x[R:2 * R], array.array('h', clicks(1)).tolist()[R:2 * R]); self.same_level(y, z)
        p = os.path.join(self.d, 'mute.mp4'); subprocess.run([FF, '-v', 'error', '-nostdin', *pic, '-c:v', 'mpeg4', p], check=True, **C.QUIET)
        with self.assertRaisesRegex(ValueError, 'no audio'): C.to_wavs(p, self.out)
    def test_damaged_copies_are_refused(self):
        half = lambda d: d[:len(d) * 6 // 10]; gone = lambda d: d[:len(d) // 2] + d[len(d) // 2 + 3000:]
        for n, how, hurt in (('a.mp3', ['-c:a', 'libmp3lame'], (half, gone)), ('p.mp3', ['-c:a', 'libmp3lame', '-write_xing', '0'], (gone,)), ('a.flac', [], (half, gone)), ('a.m4a', ['-c:a', 'aac'], (half,)), ('f.m4a', ['-c:a', 'aac', '-movflags', '+faststart'], (half, gone)),
                             ('a.ogg', ['-c:a', 'libvorbis'], (gone,)), ('a.opus', ['-c:a', 'libopus'], (gone,)), ('a.wma', ['-c:a', 'wmav2'], (half, gone)), ('a.caf', [], (half,)), ('a.w64', [], (half,)), ('rf.wav', ['-rf64', 'always'], (half,)), ('ad.wav', ['-c:a', 'adpcm_ms'], (half,))):
            with open(self.make(n, *how), 'rb') as f: d = f.read()
            for i, h in enumerate(hurt):
                with self.subTest(n, hurt=i), self.assertRaises(ValueError): C.to_wavs(self.put('h' + n, h(d)), self.out)
        with self.assertRaises(ValueError): C.to_wavs(self.put('x.txt', b'only text ' * 500), self.out)
        with self.assertRaises(ValueError): C.to_wavs(self.put('l.m3u8', b'#EXTM3U\n#EXTINF:3,\nsrc2.wav\n#EXT-X-ENDLIST\n'), self.out)          # a list of other files is not opened
        self.assertEqual(self.left(), [])
    def test_never_over_a_file(self):
        p = self.make('a.flac'); a = C.to_wavs(p, self.out); old = [read(x) for x in a]; b = C.to_wavs(p, self.out); self.assertRegex(os.path.basename(b[1]), r'^a_flac_\w{8}_2_ch2\.wav$')
        self.assertEqual(len(self.left()), 4); os.remove(a[0]); c = C.to_wavs(p, self.out); self.assertRegex(c[0], '_3_ch1'); self.assertEqual(read(a[1]), old[1]); self.assertFalse(set(c) & set(a + b))
        with mock.patch.object(C.os.path, 'lexists', lambda p: False) if os.name == 'nt' else mock.patch.object(C, 'STEP', C.STEP): self.assertRegex(C.to_wavs(p, self.out)[0], '_4_ch1')          # somebody took the name at the last moment
        self.assertEqual(len(self.left()), 7)
    def test_nothing_stays_when_it_stops(self):
        p = self.make('a.flac'); seen = []
        def stop(done, of): seen.append((done, of)); raise KeyboardInterrupt
        with mock.patch.object(C, 'STEP', 4000), self.assertRaises(KeyboardInterrupt): C.to_wavs(p, self.out, progress=stop)
        self.assertEqual(seen, [(1000, LONG)]); self.assertEqual(self.left(), [])
        with mock.patch.object(C, 'MOST', 100000), self.assertRaisesRegex(ValueError, '4 GB'): C.to_wavs(p, self.out)
        real = os.rename; n = []
        def fail(a, b):
            n.append(b)
            if len(n) == 2: raise OSError(28, 'No space left on device')
            real(a, b)
        with mock.patch.object(C.os, 'rename', fail), self.assertRaisesRegex(ValueError, 'disk is full'): C.to_wavs(p, self.out)
        self.assertEqual(self.left(), [])
    def test_strange_names_and_the_original(self):
        for n in ("-i \u0436\u00e9 100% %03d 'x' & [1].flac", 'concat;a.flac'):
            p = self.make(n); b = read(p), os.stat(p).st_mtime_ns; w = C.to_wavs(p, self.out); self.at(self.values(w[0])[1]); self.assertTrue(os.path.basename(w[0]).isascii()); self.assertEqual((read(p), os.stat(p).st_mtime_ns), b)
    def test_notes(self):
        loud = array.array('f', [1.7 * math.sin(i / 9) for i in range(9000)]).tobytes(); quiet = array.array('f', [.9 * math.sin(i / 9) for i in range(9000)]).tobytes(); notes = []
        C.to_wavs(self.put('q.wav', wav(quiet, bits=32, code=3)), self.out, notes=notes); self.assertEqual(notes, []); C.to_wavs(self.put('l.wav', wav(loud, bits=32, code=3)), self.out, notes=notes); self.assertEqual(len(notes), 1); self.assertIn('highest level', notes[0])
        with open(self.make('a.flac'), 'rb') as f: d = f.read()
        notes = []; C.to_wavs(self.put('t.flac', d + b'something else' * 50), self.out, notes=notes); self.assertEqual(len(notes), 1); self.assertIn('small faults', notes[0])


if __name__ == '__main__': unittest.main()
