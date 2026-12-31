"""python -m unittest -v test_listening   uses small made-up WAVs in a temporary folder"""
import os, struct, tempfile, unittest
import scan_wavs as S
from mix_pairs import Clip, find_pairs, mix_places, save, timecode


def wav(data, rate=48000, bits=24, channels=1, code=1, extra=b'', claim=None):
    b = channels * bits // 8
    body = b'WAVEfmt ' + struct.pack('<IHHIIHH', 16, code, channels, rate, rate * b, b, bits) + extra + b'data' + struct.pack('<I', len(data) if claim is None else claim) + data
    return b'RIFF' + struct.pack('<I', len(body)) + body


def s24(*v): return b''.join(x.to_bytes(3, 'little', signed=True) for x in v)


class Scan(unittest.TestCase):
    def setUp(self): self.t = tempfile.TemporaryDirectory(); self.d = self.t.name
    def tearDown(self): self.t.cleanup()
    def put(self, name, data):
        with open(os.path.join(self.d, name), 'wb') as f: f.write(data)
        return os.path.join(self.d, name)
    def one(self, data): return S.check(self.put('x.wav', data))

    def test_all_zero_is_silent(self):
        r = self.one(wav(bytes(3 * 5000))); self.assertIs(r.silent, True); self.assertEqual((r.samples, r.first, r.last), (5000, None, None))
    def test_one_smallest_sample_is_not_silent_wherever_it_is(self):
        n = 400000; edge = S.STEP // 3                       # also around the border between two read blocks
        for at in (0, 1, 12345, edge - 1, edge, edge + 1, n - 1):
            for value in (1, -1, 256, 65536, -8388608):
                d = bytearray(3 * n); d[3 * at:3 * at + 3] = s24(value)
                r = self.one(wav(bytes(d))); self.assertIs(r.silent, False, (at, value)); self.assertEqual((r.first, r.last), (at, at))
    def test_first_and_last(self):
        r = self.one(wav(s24(0, 0, 7, 0, 0, -3, 0))); self.assertEqual((r.first, r.last), (2, 5))
    def test_text_around_the_audio_does_not_count(self):
        r = self.one(wav(bytes(300), extra=b'LIST' + struct.pack('<I', 5) + b'hello\0') + b'id3 ' + struct.pack('<I', 4) + b'text'); self.assertIs(r.silent, True)
    def test_unreadable_files_are_never_silent(self):
        for bad in (b'', b'RIFF', b'not a wav at all', wav(b''), wav(bytes(30), claim=3000), wav(bytes(31)), wav(bytes(30), bits=8), wav(bytes(30))[:36]):
            r = self.one(bad); self.assertIsNone(r.silent); self.assertTrue(r.problem)
    def test_copies(self):
        a = s24(*range(1, 2000))
        self.put('a.wav', wav(a)); self.put('b.WAV', wav(a, extra=b'LIST' + struct.pack('<I', 2) + b'hi')); self.put('one sample other.wav', wav(a[:-3] + s24(5)))
        self.put('one longer.wav', wav(a + s24(0))); self.put('other rate.wav', wav(a, rate=44100)); self.put('zero1.wav', wav(bytes(300))); self.put('zero2.wav', wav(bytes(300)))
        self.put('broken1.wav', b'x'); self.put('broken2.wav', b'x'); self.put('note.txt', b'x')
        W, g = S.scan(self.d); self.assertEqual(g, {'a.wav': 1, 'b.WAV': 1}); self.assertEqual(len(W), 9)
        out = os.path.join(self.d, 'r.csv'); S.save(out, W, g); r = S.read_results(out)
        self.assertEqual((r['a.wav']['Silent'], r['a.wav']['Copy group'], r['zero1.wav']['Silent'], r['zero1.wav']['Copy group'], r['broken1.wav']['Silent']), ('no', '1', 'yes', '', '?'))
        with self.assertRaises(FileExistsError): S.save(out, W, g)
    def test_audio_is_not_changed(self):
        p = self.put('a.wav', wav(s24(1, 2, 3)))
        def now():
            with open(p, 'rb') as f: return f.read(), os.stat(p).st_mtime_ns
        old = now(); S.scan(self.d); self.assertEqual(now(), old)


def moment(rec, start, letters, first=1):
    """letters: one per track; the same letter means the same audio"""
    return [Clip('Audio %d' % (first + 2 * i), start, start + 100, rec + '-0%d' % (i + 1), '%s%d%s%d.wav' % (rec, start, x, i)) for i, x in enumerate(letters)]
def groups(clips, silent=''):
    return {c.wav: c.wav.rsplit('.wav', 1)[0][:-1] for c in clips if c.wav.rsplit('.wav', 1)[0][-2] not in silent}


class Pairs(unittest.TestCase):
    def find(self, clips, silent=''): return find_pairs(clips, groups(clips, silent))
    def test_mix_pair_gives_third_track(self):
        p, = self.find(moment('A.wav', 0, 'MMbc', first=7)); self.assertEqual((p.suggestion, p.mix1, p.mix2, p.boom), ('probably mix pair', 'Audio 7', 'Audio 9', 'Audio 11'))
    def test_different_tracks_and_later_copies_are_no_mix_pair(self): self.assertEqual(self.find(moment('A.wav', 0, 'abcc') + moment('B.wav', 0, 'a')), [])
    def test_silent_tracks_are_no_mix_pair(self): self.assertEqual(self.find(moment('A.wav', 0, 'SSbc'), silent='S'), [])
    def test_only_two_tracks(self):
        p, = self.find(moment('A.wav', 0, 'MM')); self.assertEqual((p.suggestion, p.boom), ('only the pair', ''))
    def test_not_sure_when_another_moment_differs(self):
        p, = self.find(moment('A.wav', 0, 'MMb') + moment('A.wav', 500, 'abc')); self.assertEqual((p.suggestion, p.boom), ('not sure', ''))
    def test_other_recording_does_not_matter(self): self.assertEqual(self.find(moment('A.wav', 0, 'MMb') + moment('B.wav', 0, 'abc', first=21))[0].suggestion, 'probably mix pair')
    def test_stereo_is_left_out(self):
        c = [Clip('Audio 1' + s, 0, 9, 'x.wav', s) for s in ('_L', '_R')]; self.assertEqual(find_pairs(c, {'_L': '1', '_R': '1'}), [])
    def test_same_file_twice_is_no_pair(self):
        c = [Clip('Audio %d' % i, 0, 9, 'x.wav', 'same.wav') for i in (1, 3, 5)]; self.assertEqual(find_pairs(c, {'same.wav': '1'}), [])
    def test_track_order_is_by_number(self):
        p, = self.find(moment('A.wav', 0, 'MMbcde', first=7)[::-1]); self.assertEqual((p.mix1, p.mix2, p.boom), ('Audio 7', 'Audio 9', 'Audio 11'))
    def test_saved_list_for_the_sorting_code(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, 'm.csv'); save(out, self.find(moment('A.wav', 0, 'MMb') + moment('B.wav', 50, 'MM')), (449625, 25)); self.assertEqual(mix_places(out), {('Audio 1', 0, 100), ('Audio 3', 0, 100)})
    def test_timecode(self): self.assertEqual(timecode(240000, (449625, 25)), '04:59:50:00')


if __name__ == '__main__': unittest.main()
