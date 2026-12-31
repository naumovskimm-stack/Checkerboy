"""An AAF from opening to saving, and the message after saving. Self-made project: the small test OMF of the handover folder."""
import gc, os, shutil, unittest
import main, sort_omf, work          # main: with everything that the window needs
from scenes import Clip as C
from test_copies import Made
from test_embed import AUDIO
from test_timeline import SMALL


class Small(Made):
    def setUp(self):
        super().setUp(); self.home = os.path.join(self.dir, 'project'); self.files = os.path.join(self.home, 'Audio Files'); shutil.copytree(AUDIO(SMALL), self.files); self.omf = os.path.join(self.home, 'show.omf'); self.save(); shutil.move(self.src, self.omf); self.temp = os.path.join(self.dir, 'temp'); os.mkdir(self.temp)
        self.job = work.prepare(self.omf, temp=self.temp); self.rows = sort_omf.sort(self.job); a, b = self.job.clips[:2]


class Message(Small):
    def test_the_message(self):
        T = ['Dx 1', 'DX 8']; self.job.template = T; R = lambda t: sort_omf.Row(C('Audio 1', 0, 9, 'x'), t, 'recorder', 1, False, ''); rows = [R(t) for t in ('Dx 1', 'DX 9', 'DX 10', 'DX B9', 'DX C1', 'Editor MIX')]; was = {}
        new = sort_omf.shared([r._replace(clip=C('Audio %d' % i, 0, 9, 'x')) for i, r in enumerate(rows)], T, was); self.job.was = was; self.assertEqual([r.to for r in new], ['Dx 1', 'DX 8.dup1', 'DX 8.dup2', 'DX 8.dup3', 'DX 8.dup4', 'Editor MIX'])
        text = work.plain(work.saved_parts(self.job, new, 'C:\\x\\a.omf', True, ['C:\\x\\a.omf', 'C:\\x\\a extra mics.omf'], True))
        for x in ('1. Open a copy of your template.\n2. Click the name of the track DX 8, then Track > Duplicate. Number of Duplicates: 4.\n3. File > Import > Session Data, and choose the first OMF.\n4. Click Match Tracks. Set Track Data to Import to None.\n5. Do the same with the second OMF.',
                  'DX 8.dup1 to DX 8.dup3: the extra mics\nDX 8.dup4: what goes on DX C', '1 track of the second OMF is not in your template\n\nIn the import window, click the menu beside it and choose New Track.\n\nEditor MIX'): self.assertIn(x, text)


class Aaf(Small):
    """An AAF with its sound inside is opened, sorted and saved"""
    def test_opened_like_the_omf(self):
        p = os.path.join(self.dir, 'cut', 'from the editor.aaf'); os.mkdir(os.path.dirname(p)); rows = [r._replace(to=r.clip.track) for r in self.rows]; work.save(self.job, rows, p, inside=True, aaf=True); steps = []
        job = work.prepare(p, temp=self.temp, say=lambda *a: steps.append(a)); self.assertEqual((job.source, job.unpacked, job.fps, job.start), (p, True, self.job.fps, self.job.start)); self.assertEqual(work.dropped([p]), {'omf': p}); self.assertTrue(any(s[2:] == ('Taking the sound out',) for s in steps))
        key = lambda j: sorted((c.start, c.end, j.audio.raw(c.wav, c.wav_start, c.wav_start + c.end - c.start)) for c in j.clips); self.assertEqual([x[:2] for x in key(job)], [x[:2] for x in key(self.job)]); new = sort_omf.sort(job); stay = sum(r.to != sort_omf.LEFT_OUT for r in new)
        for n, k in (('a.omf', {}), ('b.omf', dict(inside=True)), ('c.aaf', dict(inside=True, aaf=True))):
            q = os.path.join(self.home, 'new', n); os.makedirs(os.path.dirname(q), exist_ok=True); work.save(job, new, q, **k); self.assertTrue(os.path.isfile(q))
            if n[-3:] == 'omf': again = work.prepare(q, temp=self.temp); self.assertEqual((len(again.clips), again.notes), (stay, [])); del again; gc.collect()
        self.assertTrue(os.path.isdir(os.path.join(self.home, 'new', 'Audio Files'))); self.assertIn('Keep the folder "Audio Files" there', work.plain(work.saved_parts(job, new, 'x.omf', '', [os.path.join(self.home, 'new', 'a.omf')], False)))
        del job; gc.collect(); self.assertEqual(os.listdir(self.temp), [])
    def test_a_file_that_is_no_aaf(self):
        p = os.path.join(self.home, 'x.aaf'); open(p, 'wb').write(b'no' * 900)
        with self.assertRaises(Exception) as e: work.prepare(p, temp=self.temp)
        self.assertTrue(work.explain(e.exception)); gc.collect(); self.assertEqual(os.listdir(self.temp), [])


if __name__ == '__main__': unittest.main()
