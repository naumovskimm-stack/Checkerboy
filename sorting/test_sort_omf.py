"""The whole chain on the real Episode file (skipped when it is not on this computer). Writes only to a temporary folder."""
import filecmp, os, tempfile, unittest
import sort_omf
from collections import Counter
from timeline import Clip, read_timeline
from flat_list import flat_places
from remove_list import Audio
R = os.path.join(sort_omf.HERE, '..', '..', 'OMF-Sorter-Handover')
SRC = 'D:/Projects/Show/Episode/OMF/episode.omf'
ARGS = (SRC, os.path.join(R, 'Episode_markers.txt'), os.path.join(R, 'session-exports', 'template-empty.txt'), os.path.join(sort_omf.HERE, '..', 'listening', 'results', 'Episode remove list.csv'))


class Flat(unittest.TestCase):
    def sort(self, flat, clips, look=()):
        T = [Clip(str(i), 'Audio %s' % t, a * 48000, b * 48000, n, 'w', 0, 0, 0, None, None) for i, (n, t, a, b) in enumerate(clips)]; key = lambda c: (c.track, c.start, c.end)
        job = sort_omf.read('', '', ARGS[2], {}, {key(T[i]): 'x' for i in look}, clips=T, flat={key(T[i]): 'flat' for i in flat}); return job, [next(r.to for r in sort_omf.sort(job) if r.clip[:3] == key(c)) for c in T]
    def test_the_others_keep_their_track(self):
        l = [('FG-B-X-001.WAV', t, 0, 9) for t in (1, 3, 5, 7)] + [('FG-B-Y-001.WAV', t, 9, 20) for t in (1, 3)] + [('FG-B-Z-001.WAV', t, 20, 30) for t in (1, 3)]; _, a = self.sort((), l); self.assertEqual(a, ['Dx 1', 'Dx 3', 'Dx 4', 'DX 5', 'DX B1', 'Dx B3', 'Dx 1', 'Dx 3'])
        for flat in ((0,), (1, 2), (4, 5)):          # the boom; two in the middle; a whole scene: the next scene stays on its side
            job, b = self.sort(flat, l); self.assertEqual(b, [sort_omf.LEFT_OUT if i in flat else x for i, x in enumerate(a)]); self.assertEqual(list(job.groups[0]['mics']), ['Audio 1', 'Audio 3', 'Audio 5', 'Audio 7'])
    def test_stereo_goes_only_when_both_sides_are_flat(self):
        l = [('Sound Effect a.wav', '1_L', 0, 5), ('Sound Effect a.wav', '1_R', 0, 5)]; self.assertEqual(self.sort((0,), l)[1], ['FX 2m ', 'FX 3m ']); self.assertEqual(self.sort((0, 1), l)[1], [sort_omf.LEFT_OUT] * 2)


class Extra(unittest.TestCase):
    T = ['Dx 1', 'Dx 2', 'DX B1', 'DX B2']
    def share(self, *l): return sort_omf.share([(t, s, a, b) for t, s, a, b in l], self.T)
    def test_one_set_of_extra_tracks(self): self.assertEqual(self.share(('Dx 1', 1, 0, 9), ('DX 3', 1, 0, 9), ('DX B2', 2, 9, 20), ('DX B3', 2, 9, 20), ('DX B4', 2, 9, 20), ('DX C3', 2, 9, 20), ('left out', 2, 9, 20)), ['Dx 1', 'DX 3', 'DX B2', 'DX 3', 'DX 4', 'DX C3', 'left out'])
    def test_scenes_that_overlap_stay_apart(self): self.assertEqual(self.share(('DX 3', 1, 0, 10), ('DX B3', 2, 9, 20), ('DX B4', 2, 9, 20), ('DX B3', 4, 30, 40)), ['DX 3', 'DX B3', 'DX B4', 'DX 3'])
    def test_never_on_a_track_that_the_template_has(self): self.T = ['Dx 1', 'Dx 2', 'Dx 3', 'DX B1']; self.assertEqual(self.share(('DX B3', 2, 0, 9), ('DX B4', 2, 0, 9)), ['DX B3', 'DX 4']); self.T = ['Dx 1']; self.assertEqual(self.share(('DX B4', 2, 0, 9)), ['DX B4'])
    def test_all_that_the_template_does_not_have_is_extra(self):
        def far(*on, template=('Dx 1', 'DX B1', 'FX 1m ', 'MUS S1 (Stereo)')): return sort_omf.extra_tracks([sort_omf.Row(None, t, '', 1, False, '') for t in on], template)
        self.assertEqual(far('Dx 1', 'DX B1', 'FX 1m ', 'MUS S1', 'left out'), set()); self.assertEqual(far('Dx 1', 'DX 3', 'DX B3', 'DX C1', 'FX 6S_L', 'FX 6S', 'Audio 1', 'MUS S2', 'left out'), {'DX 3', 'DX B3', 'DX C1', 'FX 6S_L', 'FX 6S', 'Audio 1', 'MUS S2'})
        self.assertEqual(far('MUS S1_L', 'MUS S1_R', 'MUS S2_L', 'Dx 1_L'), {'MUS S2_L', 'Dx 1_L'}); self.assertEqual(far('Dx 1', 'DX C1', template=('Dx 1', 'DX C1')), set())
        self.assertEqual(far('DX C1', 'left out'), set())          # never a first file without clips
    def test_names_of_copies_of_the_last_track(self):
        """User, 30 Dec 2026: "the extra mics aaf opens and lands on the correct tracks" (DX 8.dup1 ...)"""
        rows = [sort_omf.Row(Clip(str(i), t, i, i + 1, '', '', 0), t, '', 1, False, '') for i, t in enumerate(('Dx 1', 'DX B1', 'DX 10', 'DX 9', 'DX C3', 'DX C1', 'FX 6S', 'left out'))]; to = lambda T, was=None: [r.to for r in sort_omf.shared(rows, T, was)]; was = {}
        self.assertEqual(to(['Dx 1', 'Dx 8', 'DX B1'], was), ['Dx 1', 'DX B1', 'Dx 8.dup2', 'Dx 8.dup1', 'Dx 8.dup4', 'Dx 8.dup3', 'FX 6S', 'left out']); self.assertEqual(was, {'Dx 8.dup1': 'DX 9', 'Dx 8.dup2': 'DX 10', 'Dx 8.dup3': 'DX C1', 'Dx 8.dup4': 'DX C3'})
        self.assertEqual(to(['Dx 1', 'Dx 8', 'Dx 8.dup1', 'DX B1', 'DX C1'])[2:6], ['Dx 8.dup3', 'Dx 8.dup2', 'DX C1.dup1', 'DX C1']); self.assertEqual(to(['FX 6S']), [r.to for r in rows])
    def test_no_half_work_stays_behind(self):
        from types import SimpleNamespace as N; from unittest import mock
        c = [Clip(str(i), 'Audio %d' % i, 0, 9, 'x', 'w', 0) for i in (1, 2)]; job = N(omf='', clips=c, ident={x[1:4]: x for x in c}, template=self.T, start=0, fps=25); rows = [sort_omf.Row(x[1:4] + ('x',), t, 'recorder', 1, False, '') for x, t in zip(c, ('Dx 1', 'DX 3'))]
        def write(src, out, to, order, leave_out):
            if out.endswith('main'): raise ValueError('stop')
            open(out, 'w').close(); self.assertEqual((to, order, leave_out), ({'2': 'DX 3'}, ['DX 3'], {'1'}))
        with tempfile.TemporaryDirectory() as d, mock.patch.object(sort_omf, 'write_sorted', write), self.assertRaisesRegex(ValueError, 'stop'): sort_omf.save(job, rows, *(os.path.join(d, n) for n in ('main', 'plan', 'extra')))
        with tempfile.TemporaryDirectory() as d, mock.patch.object(sort_omf, 'write_sorted', write):
            with self.assertRaises(ValueError): sort_omf.save(job, rows, *(os.path.join(d, n) for n in ('main', 'plan', 'extra')))
            self.assertEqual(os.listdir(d), [])


@unittest.skipUnless(os.path.exists(SRC), 'Episode is not here')
class Whole(unittest.TestCase):
    def test_same_result_twice_and_only_identical_channels_left_out(self):
        with tempfile.TemporaryDirectory() as d:
            for n in 'ab': sort_omf.build(*ARGS, os.path.join(d, n), 'x')
            a, b = (os.path.join(d, n) for n in 'ab')
            self.assertEqual(filecmp.cmpfiles(a, b, os.listdir(a), shallow=False)[0].__len__(), 2)
            key = lambda c: (c.wav, c.wav_start, c.start, c.end, c.name, c.fade_in, c.fade_out)
            src = read_timeline(SRC); gone = {c.id for c in src if c[1:4] in sort_omf.identical(ARGS[3])[0]}
            self.assertEqual(len(gone), 101); self.assertEqual(Counter(key(c) for c in src if c.id not in gone), Counter(map(key, read_timeline(os.path.join(a, 'x.omf')))))
            with self.assertRaises(SystemExit): sort_omf.build(*ARGS, a, 'x')

    def test_flat_clips_are_gone_and_nothing_else_changes(self):
        T = read_timeline(SRC); flat = flat_places(T, Audio(os.path.join(os.path.dirname(SRC), 'Audio Files'))); self.assertEqual(len(flat), 85)
        with tempfile.TemporaryDirectory() as d:
            for n, f in (('a', None), ('b', flat)): sort_omf.build(*ARGS, os.path.join(d, n), 'x', f)
            key = lambda c: c[1:9]; a, b = (Counter(map(key, read_timeline(os.path.join(d, n, 'x.omf')))) for n in 'ab'); self.assertEqual((a - b).total(), 85); self.assertEqual((b - a).total(), 0)      # same tracks, times, sound and fades
            wav = {(c.wav, c.wav_start) for c in T if c[1:4] in flat}; self.assertEqual({(k[4], k[5]) for k in a - b} - wav, set())

    def test_list_of_another_omf_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'l.csv')
            with open(p, 'w', encoding='utf-8-sig') as f: f.write('Track;Suggestion;Check;Reason;Start sample;End sample\nAudio 1;remove;;x;1;2\n')
            with self.assertRaises(SystemExit): sort_omf.build(*ARGS[:3], p, os.path.join(d, 'o'), 'x')
            self.assertFalse(os.path.exists(os.path.join(d, 'o')))


if __name__ == '__main__': unittest.main()
