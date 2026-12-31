"""Checks safe_names.py.   python -W ignore test_safe_names.py"""
import unittest
from safe_names import odd, safe, safe_file


class Words(unittest.TestCase):
    def test_words(self):
        for a, b in {'Client’s café: 1/2': 'Clients cafe_ 1_2', '“Scene” – 4*': 'Scene - 4_', 'Ærø Straße Łódź': 'AEro Strasse Lodz', 'Куќа Џез Љубов': 'Kukja Djez Ljubov', 'Ѓорѓи й ї': 'Gjorgji j i',
                     'e\u0301 a\u200bb c\u00a0d': 'e ab c d', '日本': 'Untitled', '🎬 take 1': '_ take 1', 'a\tb': 'a_b', '': '', '…wait': '...wait'}.items(): self.assertEqual(safe(a), b)
        for ok in ('10FG-C-INTE-T004.WAV-03', 'Music (final) & more, 50% #2 [x]+', 'Dx 1 '): self.assertEqual((safe(ok), odd(ok)), (ok, ''))
        self.assertEqual(odd('Client’s café: 1/2 /'), '’é:/')

    def test_every_character_becomes_plain(self):
        for n in range(1, 0x20000):
            if 0xD800 <= n < 0xE000: continue
            s = safe('a' + chr(n)); self.assertTrue(s.isascii() and s.isprintable() and not odd(s), n)

    def test_file(self):
        self.assertEqual(safe_file(r'C:\Client’s\Client’s cut_sorted_1.omf'), r'C:\Client’s\Clients cut_sorted_1.omf'); self.assertEqual(safe_file(r'C:\x\a b.omf'), r'C:\x\a b.omf'); self.assertEqual(safe_file(r'C:\x\日本.omf'), r'C:\x\Untitled.omf')


if __name__ == '__main__': unittest.main(verbosity=2)
