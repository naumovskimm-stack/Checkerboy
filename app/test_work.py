"""Small tests with made-up sessions and audio. Nothing real is needed."""
import array, math, os, tempfile, unittest
from fractions import Fraction
from types import SimpleNamespace
import work
from unittest import mock
from test_pro_tools import make, track
from scenes import Clip as C, assign
from timeline import Clip as T
S = 48000


def export(d, start='04:59:45:00', rate='48000.000000', fps='25 Frame', wavs=('a.wav',), marks=(('48000', 'Samples', 'scene'),)):
    p = os.path.join(d, 'x.txt')
    with open(p, 'w', encoding='utf-8') as f:
        f.write('SESSION NAME:\tx\nSAMPLE RATE:\t%s\nSESSION START TIMECODE:\t%s\nTIMECODE FORMAT:\t%s\n\nF I L E S  I N  S E S S I O N\nFilename\tLocation\n' % (rate, start, fps) + ''.join('%s   \td:\\x\\\n' % w for w in wavs))
        f.write('\nM A R K E R S  L I S T I N G\n#\tLOCATION\tTIME REFERENCE\tUNITS\tNAME\tCOMMENTS\n' + ''.join('%d\t05:00:00:00\t%s\t%s\t%s\t\n' % (i, *m) for i, m in enumerate(marks, 1)))
    return p


class Export(unittest.TestCase):
    def check(self, **k):
        with tempfile.TemporaryDirectory() as d: return work.check_export(export(d, **k), 449625, 25, {'A.wav'})
    def test_good_one(self): self.assertEqual(self.check(), (True, (449625, 25)))
    def test_no_file_list_is_only_a_note(self):
        with tempfile.TemporaryDirectory() as d: self.assertFalse(work.check_export(export(d, wavs=()), 449625, 25, {'a.wav'})[0])
    def test_refusals(self):
        for word, k in (('another episode', dict(wavs=('b.wav',))), ('start at the same time', dict(start='05:00:00:00')), ('44100', dict(rate='44100.0')), ('frame rate', dict(fps='24 Frame')),
                        ('frame rate', dict(fps='29.97 Drop Frame')), ('bars and beats', dict(marks=(('1', 'Samples', 'scene'), ('2', 'Ticks', 'scene')))), ('no markers named "scene"', dict(marks=(('1', 'Samples', 'other'),)))):
            with self.subTest(word), self.assertRaisesRegex(work.Problem, word): self.check(**k)
    def test_other_text_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'a.txt'); open(p, 'w').close()
            with self.assertRaisesRegex(work.Problem, 'not a text export'): work.check_export(p, 0, 25, {'a.wav'})
    def test_marker_time_is_read_in_samples_when_the_export_shows_timecode(self):
        with tempfile.TemporaryDirectory() as d: self.assertEqual(work.markers_from_export(export(d)), [48000])


class Files(unittest.TestCase):
    def test_audio_beside_or_missing(self):
        with tempfile.TemporaryDirectory() as d:
            omf = os.path.join(d, 'e.omf')
            with self.assertRaisesRegex(work.Problem, '2 of the 2 audio files'): work.audio_folder(omf, {'a.wav', 'b.wav'})
            os.mkdir(os.path.join(d, 'Audio Files')); open(os.path.join(d, 'Audio Files', 'A.WAV'), 'w').close()
            self.assertEqual(work.audio_folder(omf, {'a.wav'}), os.path.join(d, 'Audio Files'))
            with self.assertRaisesRegex(work.Problem, '1 of the 2 audio files.*\nb.wav'): work.audio_folder(omf, {'a.wav', 'b.wav'})
    def test_lost_file(self):
        with self.assertRaisesRegex(work.Problem, 'not there'): work.prepare('no.omf', 'x', 'x')
    def test_the_size_of_an_embedded_omf_is_known_before(self):
        C = lambda i, wav, at, size: SimpleNamespace(id=i, wav=wav, wav_start=at, start=0, end=size)
        heads = {'a': (3, 0, 1000000, False), 'b': (2, 0, 500000, False)}; clips = {('T', 0, 1): C(0, 'a', 100000, 1000), ('T', 1, 2): C(1, 'a', 300000, 5000), ('T', 2, 3): C(2, 'b', 499000, 2000), ('T', 3, 4): C(3, 'b', 0, 9)}
        row = lambda k, to: SimpleNamespace(clip=(*k, ''), to=to, scene=1)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'x.omf'); open(p, 'wb').close(); job = SimpleNamespace(omf=p, source=p, copies={}, unpacked=False, folder=d, fps=25, template=['Dx 1'], clips=list(clips), ident=clips, audio=SimpleNamespace(head=heads.__getitem__))
            rows = [row(k, 'Dx 1') for k in list(clips)[:3]] + [row(list(clips)[3], work.sort_omf.LEFT_OUT)]; use = work.in_use(job, rows); self.assertEqual(use, [(.75, [(3, 1000000, 100000, 305000), (2, 500000, 499000, 501000)])])          # the clip that is left out does not count
            self.assertEqual(work.embedded_sizes(job, use), [3000 + 3 * 1000000 + 2 * 501000]); self.assertEqual(work.embedded_sizes(job, use, 0), [3000 + 3 * 205000 + 2 * 2000]); self.assertEqual(work.embedded_sizes(job, use, 1), [3000 + 3 * (205000 + 2 * 1920) + 2 * (2000 + 1920)])
            for limit, want in ((10 ** 9, 999), (work.embedded_sizes(job, use, 7)[0], 7), (100, None)):
                with mock.patch.object(work, 'LIMIT', limit): self.assertEqual(work.most_handles(job, use), want)
            job.stamp = work._stamp(p)
            with mock.patch.object(work, 'LIMIT', 1000), self.assertRaisesRegex(work.Problem, 'too big for one embedded OMF'): work.save(job, rows, os.path.join(d, 'n.omf'), inside=True)
            self.assertEqual(os.listdir(d), ['x.omf'])
            for step, want in ((1920, [(3, 1000000, 100000, 101000), (3, 1000000, 300000, 305000), (2, 500000, 499000, 501000)]), (1, use[0][1])):          # in an AAF of whole frames two places inside a frame are two sounds
                with mock.patch.object(work, 'aaf_grid', return_value=step): self.assertEqual(work.in_use(job, rows, aaf=True), [(.75, want)])

    def test_an_audio_file_that_cannot_be_read_never_stops_the_reading(self):
        clips = [T('1:0', 'Audio 1', 0, S, 'x.wav', 'a.xyz', 0), T('2:0', 'Audio 2', 0, S, 'x.wav', 'b.wav', 0)]; seen = {}
        with tempfile.TemporaryDirectory() as d:
            omf = os.path.join(d, 'e.omf')
            for n in ('e.omf', 'a.xyz', 'b.wav'):
                with open(os.path.join(d, n), 'wb') as f: f.write(b'not audio at all')
            with mock.patch.object(work, 'read_timeline', lambda p: clips), mock.patch.object(work, 'sound_inside', lambda p: False), mock.patch.object(work, 'clips_with_wavs', lambda p: (None, (0, 25))), mock.patch.object(work, 'clock', lambda p, tc: (tc, '')), mock.patch.object(work, 'suggest', side_effect=AssertionError('compared')):
                job = work.prepare(omf)
        self.assertEqual((len(job.clips), job.gone, job.flat), (2, {}, {})); self.assertRegex(job.notes[0], '^2 audio files could not be read completely, for example a.xyz')
    def test_never_writes_over_a_file(self):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, 'e.omf'); open(src, 'w').close(); job = SimpleNamespace(omf=src, source=src, copies={}, unpacked=False, folder=d, fps=25, stamp=work._stamp(src))
            with self.assertRaisesRegex(work.Problem, 'already exists'): work.save(job, [], src)
            open(os.path.join(d, 'n.omf'), 'w').close()
            with self.assertRaisesRegex(work.Problem, 'already exists'): work.save(job, [], os.path.join(d, 'n.omf'))
            with self.assertRaisesRegex(work.Problem, 'end with .omf'): work.save(job, [], os.path.join(d, 'n.txt'))
            with self.assertRaisesRegex(work.Problem, 'end with .aaf'): work.save(job, [], os.path.join(d, 'm.omf'), aaf=True)
            job.stamp = 'old'
            with self.assertRaisesRegex(work.Problem, 'changed after'): work.save(job, [], os.path.join(d, 'm.omf'))
    def test_free_name(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(work.free_name(os.path.join(d, 'E05.omf')), 'E05_sorted_1.omf'); open(os.path.join(d, 'E05_sorted_1.omf'), 'w').close()
            self.assertEqual(work.free_name(os.path.join(d, 'E05.omf'), '.aaf'), 'E05_sorted_2.aaf'); self.assertEqual(work.free_name(os.path.join(d, 'E05.omf')), 'E05_sorted_2.omf'); self.assertEqual(work.free_name(os.path.join(d, 'E05_sorted_1.omf')), 'E05_sorted_2.omf')

    def test_special_characters_go_out_of_the_file_name(self):
        with tempfile.TemporaryDirectory() as d:
            d = os.path.join(d, 'Client’s'); os.mkdir(d); src = os.path.join(d, 'Client’s café.omf'); open(src, 'w').close(); self.assertEqual(work.free_name(src), 'Clients cafe_sorted_1.omf')
            open(os.path.join(d, 'Clients cafe_sorted_1.omf'), 'w').close(); self.assertEqual(work.free_name(src), 'Clients cafe_sorted_2.omf')
            j = SimpleNamespace(omf=src, source=src, copies={}, unpacked=False, folder=d, stamp=work._stamp(src)); wrote = []
            with mock.patch.object(work.sort_omf, 'save', lambda j, r, *p, **k: wrote.append((*p, k))): extra, files = work.save(j, [], os.path.join(d, 'Tom’s “é”.omf'))
            self.assertEqual((files, wrote), ([os.path.join(d, 'Toms e.omf')], [(files[0], {'extra': ''})]))          # the folder keeps its name
            open(files[0], 'w').close()
            with self.assertRaisesRegex(work.Problem, 'Toms e.omf\n\nI take special characters out of the name .’ “ é ”.'): work.save(j, [], os.path.join(d, 'Tom’s “é”.omf'))
        for asked, omf, want in (('Tom’s.omf', '', '’'), ('Clients cafe_sorted_1.omf', src, '’ é'), ('Other.omf', src, ''), ('E05_sorted_1.omf', 'E05.omf', ''), ('a\u200bb.omf', '', 'invisible')): self.assertEqual(work.odd_signs(asked, omf), want)


def job(clips, marks, left=()):
    return work.sort_omf._number(SimpleNamespace(groups=assign(clips, marks, last_scene_open=True), scenes=len(marks), same={}, left_out=set(left), stamp='s'))


class Dropped(unittest.TestCase):
    def setUp(self): t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.d = t.name; self.omf = os.path.join(self.d, 'E.OMF'); open(self.omf, 'w').close()
    def text(self, name, marks): p = os.path.join(self.d, name); os.rename(export(self.d, marks=marks), p); return p
    def test_each_file_finds_its_place(self):
        m = self.text('m.txt', (('1', 'Samples', 'scene'),)); self.assertEqual(work.dropped([self.omf]), {'omf': self.omf})
        with self.assertRaisesRegex(work.Problem, 'Markers are not needed'): work.dropped([m, self.omf])
        self.assertEqual(work.dropped([work.TEMPLATE], 'template'), {'template': work.TEMPLATE})
    def test_pro_tools_template(self):
        p = os.path.join(self.d, 'T.ptxt'); s = os.path.join(self.d, 'T.ptx')
        for q in (p, s): open(q, 'wb').write(make(track('Dx 1')))
        self.assertEqual(work.dropped([self.omf, p]), {'omf': self.omf, 'template': p}); self.assertEqual(work.dropped([s], 'template'), {'template': s})
        with self.assertRaisesRegex(work.Problem, 'drop it on the row'): work.dropped([s])
        for data, word in ((make(track('Dx 1'), kind=1), 'cannot read'), (make(), 'no tracks'), (b'', 'no tracks')):
            open(p, 'wb').write(data)
            with self.assertRaisesRegex(work.Problem, word): work.dropped([p])
    def test_refusals(self):
        o = lambda n: (open(os.path.join(self.d, n), 'w').close(), os.path.join(self.d, n))[1]; none = self.text('none.txt', ())
        for word, l, row in (('folder', [self.d], None), ('cannot use', [self.omf, o('a.wav')], None), ('not a text export', [o('a.txt')], 'template'), ('Is it your template', [none], None),
                             ('Is it your template', [work.TEMPLATE], None), ('no tracks', [none], 'template'), ('same place', [self.omf, o('b.omf')], None), ('same place', [self.omf, o('b.aaf')], None)):
            with self.subTest(word), self.assertRaisesRegex(work.Problem, word): work.dropped(l, row)


class Boom(unittest.TestCase):
    def test_only_marked_recorder_scenes_with_more_than_one_mic(self):
        mic = lambda t, a, n: C('Audio %d' % t, a * S, (a + 5) * S, n)
        l = [mic(t, 0, 'FG-A-X T01.WAV-0%d' % t) for t in (1, 2, 3, 10)] + [mic(1, 20, 'FG-B-Y001.WAV'), mic(1, 30, 'VIDEO_1.mp4'), mic(2, 30, 'VIDEO_1.mp4'), mic(1, 100, 'FG-C-Z001.WAV-01'), mic(2, 100, 'FG-C-Z001.WAV-02')]
        r = work.recordings(job(l, [50 * S], l[:1])); self.assertEqual({k: [t.mics for t in v] for k, v in r.items()}, {'FG-A-X': [['Audio 2', 'Audio 3', 'Audio 10']]})
    def test_missing_mic_keeps_the_numbers(self):
        l = [C('Audio %d' % t, a * S, (a + 5) * S, 'FG-A-X T01.WAV') for a, ts in ((0, (1, 3, 5)), (10, (5,))) for t in ts]; r = work.recordings(job(l, [50 * S])); self.assertEqual([(t.mics, t.numbers) for t in r['FG-A-X']], [(['Audio 1', 'Audio 3', 'Audio 5'], [0, 1, 2]), (['Audio 5'], [2])])
    def test_choices_are_remembered_and_bad_ones_ignored(self):
        l = [C('Audio %d' % t, 0, S, 'FG-A-X T01.WAV-0%d' % t) for t in (1, 2)]; j = job(l, [9 * S])
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'new', 's.json'); work.Memory(p).set_boom(j, {'FG-A-X': 1, 'gone': 0}); self.assertEqual(work.Memory(p).boom(j), {'FG-A-X': 1})
            work.Memory(p).set_boom(j, {'FG-A-X': None}); self.assertEqual(work.Memory(p).boom(j), {'FG-A-X': None}); work.Memory(p).set_boom(j, {'FG-A-X': 2}); self.assertEqual(work.Memory(p).boom(j), {}); j.stamp = 'other'; self.assertEqual(work.Memory(p).boom(j), {})
            with open(p, 'w') as f: f.write('broken')
            self.assertEqual(work.Memory(p).template, work.TEMPLATE)


class Scenes(unittest.TestCase):
    def test_choices_are_remembered_and_strange_ones_ignored(self):
        j = SimpleNamespace(stamp='s', moments=[dict(start=0), dict(start=S)])
        with tempfile.TemporaryDirectory() as d: p = os.path.join(d, 's.json'); work.Memory(p).set_scenes(j, {S: False, 7: True}); self.assertEqual(work.Memory(p).scenes(j), {S: False}); j.stamp = 'other'; self.assertEqual(work.Memory(p).scenes(j), {})
    def test_two_booms_and_the_place_of_the_preview_are_remembered(self):
        j = SimpleNamespace(stamp='s'); m = mock.patch.object(work, 'recordings', lambda job: {k: [SimpleNamespace(numbers=[0, 1, 2])] for k in 'ABCDEF'}); m.start(); self.addCleanup(m.stop)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 's.json'); m = work.Memory(p); self.assertEqual((m.apart, m.inside), (False, False)); m.set_boom(j, {'A': [0, 2], 'B': 1, 'C': None, 'D': [1, 1], 'E': [0, 'x'], 'F': [1, 2, 3]}); self.assertFalse(m.aaf); m.aaf = m.apart = m.inside = True; m = work.Memory(p); self.assertTrue(m.aaf)
            self.assertEqual((m.apart, m.inside, m.boom(j)), (True, True, {'A': [0, 2], 'B': 1, 'C': None})); self.assertEqual((m.short, m.frames), (False, 25)); m.short = True; m.frames = 50; self.assertEqual((work.Memory(p).short, work.Memory(p).frames), (True, 50)); m.data['embedded_frames'] = -1; self.assertEqual(m.frames, 25); self.assertEqual([work.booms(m.boom(j), k) for k in 'ABC'], [(0, 2), (1,), ()])
    def test_a_name_with_a_part_number_is_not_free(self):
        with tempfile.TemporaryDirectory() as d:
            o = os.path.join(d, 'E (1).omf'); self.assertEqual(work.free_name(o), 'E (1)_sorted_1.omf')
            for n in ('E (1)_sorted_1 2 of 3.omf', 'E (1)_sorted_2 track plan.csv', 'E (1)_sorted_33.omf'): open(os.path.join(d, n), 'w').close()
            self.assertEqual(work.free_name(o), 'E (1)_sorted_3.omf')
    def test_music_stays_stereo_also_when_both_sides_are_the_same(self):
        c = lambda i, t: SimpleNamespace(id=i, track=t, start=0, end=9); row = lambda c, s: SimpleNamespace(clip=c, suggestion=s, pair=1)
        a, b, x, y = l = c(1, 'Audio 5_L'), c(2, 'Audio 5_R'), c(3, 'Audio 6_L'), c(4, 'Audio 6_R'); self.assertEqual([r.clip for r in work.stereo([row(a, 'keep'), row(b, 'remove'), row(x, 'remove'), row(y, 'remove')], l) if r.suggestion == 'remove'], [x, y])
    def test_short_list_of_tracks(self):
        for l, want in ((['DX 9', 'DX 10', 'DX 11', 'DX C1', 'DX C3', 'DX C4'], 'DX 9 to DX 11, DX C1, DX C3, DX C4'), (['MUS S1_L', 'MUS S1_R', 'FX 6S'], 'MUS S1_L, MUS S1_R, FX 6S'), ([], ''), (['Audio 9'], 'Audio 9')): self.assertEqual(work.short(l), want)

    def test_what_is_said_about_stereo_music(self):
        j = SimpleNamespace(template=['MUS S1 (Stereo)', 'MUS S2 (Stereo)', 'FX 1m ']); r = lambda t, k='music': SimpleNamespace(to=t, kind=k)
        self.assertIn('stereo track MUS S1:', work.stereo_music(j, [r('MUS S1_L'), r('MUS S1_R')])); self.assertEqual(work.stereo_music(j, [r('MUS S9_L'), r('MUS 1m'), r('MUS S2_L', 'effect')]), '')
    def test_monitor_room_has_no_boom(self): self.assertIsNone(work.suggested_boom('FG-A- MONITOR ROOM')); self.assertEqual(work.suggested_boom('FG-B-E05BOAT'), 0)


class Sound(unittest.TestCase):
    def test_piece_is_the_loudest_and_mics_keep_their_difference(self):
        a = array.array('d', [0.0] * (20 * S)); a[12 * S:15 * S] = array.array('d', [0.01 * math.sin(i / 7) for i in range(3 * S)]); b = array.array('d', [x / 2 for x in a]); A = {'a': a, 'b': b}
        j = SimpleNamespace(clips=[T(n, t, 0, 20 * S, 'x', n, 0) for n, t in (('a', '1'), ('b', '2'))], audio=SimpleNamespace(values=lambda w, s, e: A[w][s:e]))
        at, d = work.excerpt(j, ['1', '2'], 0, 20 * S); self.assertTrue(10 * S <= at <= 12 * S, at / S); v = {k: max(array.array('h', x)) for k, x in d.items()}
        self.assertEqual(len(d['1']), 2 * 5 * S); self.assertAlmostEqual(v['1'], 0.3 * 32767, delta=200); self.assertAlmostEqual(v['1'] / v['2'], 2, delta=.01)
    def test_silence_and_a_very_short_clip(self):
        j = SimpleNamespace(clips=[T('a', '1', 10, 20, 'x', 'a', 0)], audio=SimpleNamespace(values=lambda w, s, e: array.array('d', [0.0] * (e - s)))); self.assertEqual(work.excerpt(j, ['1'], 10, 20), (10, {'1': bytes(20)}))


class Preview(unittest.TestCase):
    def test_a_short_sound_is_never_lost(self):
        v = array.array('d', [0.0] * 60000); v[31234] = -.5; p = work.peaks(v, 1200); self.assertEqual(len(p), 1200); self.assertEqual([i for i, x in enumerate(p) if x != (0, 0)], [624]); self.assertEqual(p[624], (-.5, 0)); self.assertEqual(len(work.peaks(v[:3], 10)), 10)
    def test_other_recordings_on_the_same_track_are_not_in_it(self):
        cs = [T(0, '1', 0, 10, 'x', 'a', 0), T(1, '1', 5, 20, 'y', 'b', 0)]; j = SimpleNamespace(ident={c[1:4]: c for c in cs}, audio=SimpleNamespace(values=lambda w, s, e: array.array('d', [1.0 if w == 'a' else 2.0] * (e - s))))
        self.assertEqual(list(work.mic_values(j, dict(start=0, end=12, clips=[C('1', 0, 10, 'x')]), '1')), [1.0] * 10 + [0.0] * 2)


class Words(unittest.TestCase):
    def test_faults_of_the_program_are_not_hidden(self):
        self.assertIsNone(work.explain(KeyError('x'))); self.assertIsNone(work.explain(ValueError('x'))); self.assertEqual(work.explain(work.sort_omf.Refused('refused: a')), 'a'); self.assertEqual(work.explain(work.OmfError('b')), 'b')


if __name__ == '__main__': unittest.main()
