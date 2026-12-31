"""python -m unittest -v test_aiff   uses small made-up AIFFs and WAVs in a temporary folder"""
import os, random, struct, tempfile, unittest
from collections import namedtuple
import scan_wavs as S
from flat_list import SILENT, flat_places
from remove_list import Audio, suggest
from test_listening import s24, wav
Clip = namedtuple('Clip', 'id track start end name wav wav_start')
R48 = bytes.fromhex('400ebb80000000000000')


def part(kind, data, claim=None): return kind + struct.pack('>I', len(data) if claim is None else claim) + data + b'\0' * (len(data) & 1)
def aiff(data, bits=16, channels=1, rate=R48, how=None, offset=0, before=b'', after=b'', moments=None, claim=None, sound_first=False):
    """data: the bytes as they stand in the file"""
    n = len(data) // (channels * bits // 8) if moments is None else moments
    comm = part(b'COMM', struct.pack('>HIH', channels, n, bits) + rate + (how + b'\0\0' if how else b'')); body = struct.pack('>II', offset, 0) + b'\x55' * offset + data
    ssnd = part(b'SSND', body, None if claim is None else 8 + offset + claim); x = before + (ssnd + comm if sound_first else comm + ssnd) + after
    return b'FORM' + struct.pack('>I', len(x) + 4) + (b'AIFC' if how else b'AIFF') + x


def big(v, width): return b''.join(x.to_bytes(width, 'big', signed=True) for x in v)
def little(v, width): return b''.join(x.to_bytes(width, 'little', signed=True) for x in v)
def noise(seed, n, top): r = random.Random(seed); return [r.randint(-top, top - 1) for _ in range(n)]


class Aiff(unittest.TestCase):
    def setUp(self): self.t = tempfile.TemporaryDirectory(); self.d = self.t.name
    def tearDown(self): self.t.cleanup()
    def put(self, name, data):
        with open(os.path.join(self.d, name), 'wb') as f: f.write(data)
        return name
    def one(self, data): return S.check(os.path.join(self.d, self.put('x.aif', data)))
    def same(self, a, w, v, width):
        """the AIFF gives the same as the WAV, everywhere"""
        self.put('a.aif', a); self.put('b.wav', w); A = Audio(self.d); n = len(v); self.assertEqual(A.length('a.aif'), n)
        for p, q in ((0, n), (1, 2), (3, n - 1), (n - 2, n + 5), (0, 0), (n + 1, n + 9)):
            self.assertEqual(A.raw('a.aif', p, q), little(v[p:q], width)); self.assertEqual(A.raw('a.aif', p, q), A.raw('b.wav', p, q)); self.assertEqual(A.values('a.aif', p, q), A.values('b.wav', p, q))
        x, y = (S.check(os.path.join(self.d, f)) for f in ('a.aif', 'b.wav')); self.assertEqual(x, y); self.assertEqual(x.problem, ''); self.assertEqual(S.scan(self.d)[1], {'a.aif': 1, 'b.wav': 1})

    def test_16_and_24_bit_are_the_same_as_a_wav(self):
        for width in (2, 3):
            for n in (1001, 1000): v = noise(width, n, 2 ** (8 * width - 1)); v[:3] = 1, -1, 256; self.same(aiff(big(v, width), 8 * width), wav(little(v, width), bits=8 * width), v, width)
    def test_longer_than_one_read_block(self):
        for width in (2, 3): v = noise(width, 500, 2 ** 15) * 2400; self.assertGreater(len(v) * width, 2 * S.STEP); self.same(aiff(big(v, width), 8 * width), wav(little(v, width), bits=8 * width), v, width)
    def test_parts_in_other_order_with_padding_and_offset(self):
        v = noise(5, 501, 2 ** 23); b = big(v, 3); w = wav(little(v, 3)); text = part(b'NAME', b'odd') + part(b'APPL', b'x' * 77)
        for k in (dict(before=text), dict(after=text), dict(offset=7), dict(offset=512, before=text), dict(sound_first=True, before=text, offset=3)): self.same(aiff(b, 24, **k), w, v, 3)
    def test_filler_after_the_last_sample_does_not_count(self): r = self.one(aiff(bytes(200) + b'\x55' * 60, moments=100)); self.assertEqual((r.silent, r.samples), (True, 100))
    def test_aifc_without_compression(self):
        for width in (2, 3): v = noise(6, 700, 2 ** 15); w = wav(little(v, width), bits=8 * width); self.same(aiff(big(v, width), 8 * width, how=b'NONE'), w, v, width); self.same(aiff(little(v, width), 8 * width, how=b'sowt'), w, v, width)
    def test_aifc_with_compression_is_refused(self):
        for how in (b'ima4', b'fl32', b'ulaw', b'\xff\0\1\2'): r = self.one(aiff(bytes(300), how=how)); self.assertIsNone(r.silent); self.assertIn('kind of AIFF not supported', r.problem)
    def test_first_and_last_and_smallest_sample(self):
        r = self.one(aiff(big([0, 0, 7, 0, 0, -3, 0], 2))); self.assertEqual((r.silent, r.first, r.last), (False, 2, 5)); n = 1200000
        for width in (2, 3):
            edge = S.STEP // width
            for at in (0, edge - 1, edge, edge + 1, n - 1): d = bytearray(width * n); d[width * at + width - 1] = 1; r = self.one(aiff(bytes(d), 8 * width)); self.assertEqual((r.silent, r.first, r.last), (False, at, at))
    def test_sample_rates(self):
        def of(rate):
            p = os.path.join(self.d, self.put('r.aif', aiff(bytes(20), rate=bytes.fromhex(rate))))
            with open(p, 'rb') as f: return S.find_audio(f, os.path.getsize(p))[0]
        self.assertEqual(of('400ebb80000000000000'), (1, 1, 48000, 16)); self.assertIs(type(of('400ebb80000000000000')[2]), int)
        self.assertEqual(of('400eac44000000000000')[2], 44100); self.assertEqual(of('400fbb80000000000000')[2], 96000); self.assertEqual(of('400ebb80800000000000')[2], 48000.5)
    def test_unreadable_files_are_never_silent(self):
        ok = aiff(bytes(3000)); self.assertIs(self.one(ok).silent, True)
        for bad in (b'FORM', ok[:12], ok[:20], ok[:40], ok[:50], ok[:54], ok[:-1], ok[:2000], aiff(b''), aiff(bytes(300), claim=3000), aiff(bytes(300), moments=151), aiff(bytes(300), bits=8), aiff(bytes(300), bits=20, moments=100),
                    aiff(bytes(300), channels=0, moments=100), aiff(bytes(300), rate=bytes(10)), aiff(bytes(300), rate=b'\x7f\xff' + b'\xff' * 8), aiff(bytes(300), offset=0, moments=2 ** 32 - 1), ok.replace(b'COMM', b'XXXX'), ok.replace(b'SSND', b'XXXX'), ok.replace(b'AIFF', b'8SVX')):
            r = self.one(bad); self.assertIsNone(r.silent, bad[:60]); self.assertTrue(r.problem)
        self.assertIn('cut off', self.one(ok[:2000]).problem)
    def test_which_files_are_listed(self):
        a = aiff(big(range(1, 500), 2)); mac = S.MAC + bytes(4092)
        for n in ('a.aif', 'b.AIFF', 'c.aifc', 'd.wav', '._own.aif'): self.put(n, a)
        for n in ('._a.aif', '._d.wav', 'note.txt', 'e.aif.asd'): self.put(n, mac)
        self.put('f.aif', mac); W, g = S.scan(self.d); self.assertEqual(sorted(W), ['._own.aif', 'a.aif', 'b.AIFF', 'c.aifc', 'd.wav', 'f.aif']); self.assertEqual(len(set(g.values())), 1); self.assertIsNone(W['f.aif'].silent)
    def test_flat_and_identical_across_both_kinds(self):
        n = 60000; v = noise(1, n, 2 ** 22); o = noise(2, n, 2 ** 22); C = []
        for i, d in enumerate((aiff(big(v, 3), 24), wav(s24(*v)), aiff(big(o, 3), 24), aiff(bytes(2 * n)))): w = self.put('%d.%s' % (i, 'wav' if i == 1 else 'aif'), d); C.append(Clip(str(i), 'Audio %d' % (i + 1), 1000, 51000, 'fx.aif', w, 5000))
        A = Audio(self.d); g = S.scan(self.d)[1]; self.assertEqual(g, {'0.aif': 1, '1.wav': 1}); self.assertEqual(flat_places(C, A), {('Audio 4', 1000, 51000): SILENT})
        self.assertEqual([(r.clip.track, r.suggestion) for r in suggest(C, A, g, lambda name: 'effect')], [('Audio 1', 'keep'), ('Audio 2', 'remove')])
        self.put('1.wav', wav(s24(*v[:-1920]))); C[1] = C[1]._replace(end=50000); self.assertEqual([r.suggestion for r in suggest(C, Audio(self.d), {}, lambda name: 'effect')], ['keep', 'remove'])       # other length: compared sample by sample
    def test_audio_is_not_changed(self):
        p = os.path.join(self.d, self.put('a.aif', aiff(big([1, 2, 3], 2))))
        def now():
            with open(p, 'rb') as f: return f.read(), os.stat(p).st_mtime_ns
        old = now(); S.scan(self.d); Audio(self.d).values('a.aif', 0, 3); self.assertEqual(now(), old)


if __name__ == '__main__': unittest.main()
