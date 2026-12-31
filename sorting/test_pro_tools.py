"""python -m unittest test_pro_tools   a small made-up template, and the user's real ones when they are on this computer (only read)"""
import os, struct, tempfile, unittest
import pro_tools
from tracks import template_names
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'OMF-Sorter-Handover', 'session-exports'); D = 'D:/Projects/'
def block(kind, content, data): return b'\x5a' + struct.pack('<HIH', kind, len(data) + 2, content) + data
def track(name, kind=0, stereo=0): b = name.encode(); return block(1, 0x251a, struct.pack('<HI', kind, len(b)) + b + bytes([stereo]) + b'more')
def scramble(b, kind=5, value=0x4d): return b[:0x12] + bytes([kind, value]) + pro_tools._plain(b[:0x12] + bytes([5, value]) + b[0x14:])[0x14:]
def make(*tracks, kind=5):
    l = block(2, 0x2519, b'\x07\x00' + b''.join(tracks)); return scramble(pro_tools.MAGIC[:0x11].ljust(0x12, b'\0')[:0x12] + b'\0\0' + bytes(9000) + l + block(1, 0x1015, b'Not a track') + l, kind)


class Template(unittest.TestCase):
    def read(self, data):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'a.ptxt')
            with open(p, 'wb') as f: f.write(data)
            return template_names(p)
    def test_names_are_exact_and_only_audio(self):
        self.assertEqual(self.read(make(track('Dx 1'), track('FX 1m '), track('Verb', 2, 1), track('FX 6S', 0, 1), track('Glas š'), track('Master', 5, 1))), ['Dx 1', 'FX 1m ', 'FX 6S (Stereo)', 'Glas š'])
    def test_no_tracks(self): self.assertEqual(self.read(make()), [])
    def test_unknown_version_and_half_a_file_are_refused_or_empty(self):
        with self.assertRaises(ValueError): self.read(make(track('a'), kind=1))
        self.assertEqual(self.read(make(track('a'))[:9010]), [])
    def test_text_export_still_works(self): self.assertEqual(self.read('TRACK NAME:\tFX 1m \r\nx\n'.encode()), ['FX 1m '])
    @unittest.skipUnless(os.path.exists(D + 'TEMP 2.0.ptxt'), 'no real template here')
    def test_real_template_is_the_same_as_its_text_export(self): self.assertEqual(template_names(D + 'TEMP 2.0.ptxt'), template_names(os.path.join(R, 'template-empty.txt')))


if __name__ == '__main__': unittest.main()
