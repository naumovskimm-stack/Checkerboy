"""python -m unittest test_tracks   every track rule has a test"""
import os, random, unittest
from scenes import Clip, assign, RATE
from recognize import recognize
from tracks import music_pairs, place, template_names, futz_ranges, kind, kinds, numbers, series, order_of, unusual
S = lambda x: int(x * RATE)
T = ['Guide', 'Dx 1', 'Dx 2', 'Dx 3', 'Dx 4', 'DX 5', 'DX 6', 'DX 7', 'DX 8', 'DX B1', 'DX B2', 'Dx B3', 'DX B4', 'DX B5', 'DX B6', 'Dx B7', 'Dx B8', 'FX 1m ', 'FX 2m ', 'DX STEM']
def mics(name, a, b, tracks): return [Clip('Audio %s' % t, S(a), S(b), name) for t in tracks]
def run(clips, marks=(100, 200, 300), last=3, **k): return {p.clip: p for p in place(assign(clips, [S(m) for m in marks]), last, T, **k)}
def names(r, clips): return [r[c].track for c in clips]


class Tracks(unittest.TestCase):
    def test_scenes_alternate_boom_on_top_exact_names(self):
        a, b, c = (mics('FG-B-X-00%d.WAV' % i, *t, (1, 3, 5)) for i, t in enumerate([(20, 60), (120, 160), (220, 260)]))
        r = run(a + b + c); self.assertEqual([names(r, x) for x in (a, b, c)], [['Dx 1', 'Dx 3', 'Dx 4'], ['DX B1', 'Dx B3', 'DX B4'], ['Dx 1', 'Dx 3', 'Dx 4']])
    def test_scene_without_clips_is_skipped(self):
        a, b, c = (mics('FG-B-X-00%d.WAV' % i, *t, (1,)) for i, t in enumerate([(20, 60), (220, 260), (420, 460)]))   # scenes 1, 3, 5; scenes 2 and 4 are empty
        r = run(a + b + c, marks=(100, 200, 300, 400, 500), last=5); self.assertEqual(names(r, a + b + c), ['Dx 1', 'DX B1', 'Dx 1'])
    def test_first_scene_with_clips_is_dx(self):
        a = mics('FG-B-X-001.WAV', 120, 160, (1,)); self.assertEqual(names(run(a), a), ['Dx 1'])
    def test_the_user_can_choose_another_boom(self):
        a = mics('FG-B-X-001.WAV', 20, 60, (1, 3, 5)); r = run(a, boom={'FG-B-X': 2}); self.assertEqual(names(r, a), ['Dx 3', 'Dx 4', 'Dx 1'])
    def test_mix_pair_makes_the_third_track_the_boom(self):
        a = mics('FG-B-X-001.WAV', 20, 60, (1, 3, 5, 7)); r = run(a, mix=a[:2]); self.assertEqual(names(r, a), ['Dx 4', 'DX 5', 'Dx 1', 'Dx 3'])
    def test_microphone_keeps_its_track_in_a_scene(self):
        a, b = mics('FG-B-X-001.WAV', 20, 40, (1, 3)), mics('FG-B-X-002.WAV', 50, 70, (7, 9)); r = run(a + b); self.assertEqual(names(r, a), names(r, b))
    def test_microphone_missing_in_a_take_does_not_move_the_others(self):
        a, b, c = mics('FG-B-X-001.WAV', 20, 40, (1, 3, 5)), mics('FG-B-X-001.WAV', 50, 60, (5,)), mics('FG-B-X-002.WAV', 70, 80, (3, 5)); r = run(a + b + c)
        self.assertEqual([names(r, x) for x in (a, b, c)], [['Dx 1', 'Dx 3', 'Dx 4'], ['Dx 4'], ['Dx 3', 'Dx 4']]); self.assertFalse(any(x.check for x in r.values())); self.assertFalse(any(x.reason for x in r.values()))
        r = run(a + b + c, boom={'FG-B-X': 2}); self.assertEqual([names(r, x) for x in (a, b, c)], [['Dx 3', 'Dx 4', 'Dx 1'], ['Dx 1'], ['Dx 4', 'Dx 1']])
    def test_only_real_questions_are_please_check(self):
        a, b = mics('VIDEO_1.mp4', 20, 30, (1,)), mics('A001_260511_CANON', 40, 50, (1,)); r = run(a + b); self.assertEqual([(r[x].check, bool(r[x].reason)) for x in a + b], [(False, True)] * 2)
    def test_more_microphones_than_tracks(self):
        a = mics('FG-A-X T01.wav', 20, 60, range(1, 11)); b = mics('FG-B-X-001.WAV', 20, 60, range(11, 16)); r = run(a + b)
        lanes = T[1:9] + ['DX %d' % i for i in range(9, 16)]
        self.assertEqual((names(r, a), names(r, b)), (lanes[:1] + lanes[2:11], lanes[1:2] + lanes[11:]))      # both booms on top
    def test_all_booms_on_top_when_recorders_play_together(self):
        a, b, c = mics('FG-A-X T01.wav', 20, 60, (1, 2, 3)), mics('FG-B-X-001.WAV', 20, 60, (4, 5)), mics('9FG-C-X-T001.WAV', 25, 50, (6, 7)); d = mics('FG-B-X-002.WAV', 70, 80, (4, 5)); r = run(a + b + c + d)
        self.assertEqual([names(r, x) for x in (a, b, c, d)], [['Dx 1', 'Dx 4', 'DX 5'], ['Dx 2', 'DX 6'], ['Dx 3', 'DX 7'], ['Dx 2', 'DX 6']]); self.assertFalse(any(x.check for x in r.values()))
        r = run(a + b + c + d, boom={'FG-B-X': 1}); self.assertEqual([names(r, x) for x in (a, b, c, d)], [['Dx 1', 'Dx 4', 'DX 5'], ['DX 6', 'Dx 2'], ['Dx 3', 'DX 7'], ['DX 6', 'Dx 2']])
    # body cam, interviews and music (User, 27 Dec 2026)
    def test_names_of_body_cam_interview_and_music(self):
        self.assertEqual([kind(x) for x in ('(Extraction_1.1)_Axon_Body_3_Video_2021-03-16_1131.mp4', 'Interview North 2021-03-09.mp4', 'Monument Music - Chapter Two.wav', 'Artlist Musical Logos.wav', 'Woosh Sound 10.1.wav', 'AB12 Intro.wav', 'FG-A-INTERVIEW T01.wav')], ['bodycam', 'interview', 'music', 'music', 'effect', 'unknown', 'recorder'])
    def test_unknown_name_is_music_only_when_all_its_tracks_are_for_music(self):
        c = lambda t, n: Clip(t, 0, 1, n); l = [c('Audio 5', 'x music.wav'), c('Audio 5', 'song.wav'), c('Audio 1', 'voice.wav'), c('Audio 5', 'both.wav'), c('Audio 1', 'both.wav'), c('Audio 6', 'y music.wav'), c('Audio 6', 'Interview 1.mp4'), c('Audio 6', 'z.wav')]
        self.assertEqual(kinds(l), {'x music.wav': 'music', 'song.wav': 'music', 'voice.wav': 'unknown', 'both.wav': 'unknown', 'y music.wav': 'music', 'Interview 1.mp4': 'interview', 'z.wav': 'unknown'})
    def pair(self, name, a, b, n): return [Clip('Audio %d_%s' % (n, e), S(a), S(b), name) for e in 'LR']
    def test_body_cam_and_interview_are_never_in_the_same_group(self):
        a, b, c, d = self.pair('Axon_Body_1.mp4', 10, 20, 1), self.pair('Interview 1.mp4', 30, 40, 1), self.pair('Axon_Body_1.mp4', 110, 120, 1), self.pair('Interview 1.mp4', 130, 140, 1); r = run(a + b + c + d, speech={x: ('yes', '') for x in a + c})
        self.assertEqual([names(r, x) for x in (a, b, c, d)], [['Dx 3', 'Dx 4'], ['Dx B3', 'DX B4']] * 2); self.assertFalse(any(x.check for x in r.values()))
    def test_body_cam_without_dialogue_goes_to_effects(self):
        a, b, c, d = (self.pair('Axon_Body_1.mp4', 10 * i, 10 * i + 5, 1) for i in range(1, 5)); r = run(a + b + c + d, speech={a[0]: ('no', ''), a[1]: ('no', ''), b[0]: ('no', ''), b[1]: ('yes', ''), c[0]: ('no', ''), c[1]: ('unsure', 'only a breath')})
        self.assertEqual([names(r, x) for x in (a, b, c, d)], [['FX 1m ', 'FX 2m '], ['Dx 3', 'Dx 4'], ['Dx 3', 'Dx 4'], ['Dx 3', 'Dx 4']]); self.assertEqual([r[x[0]].check for x in (a, b, c, d)], [False, False, True, True]); self.assertIn('only a breath', r[c[0]].reason)
    def test_body_cam_recording_keeps_its_tracks_and_never_overlaps(self):
        a, b, c, d = self.pair('Axon_Body_1.mp4', 10, 20, 1), self.pair('Axon_Body_2.mp4', 15, 25, 3), self.pair('Axon_Body_2.mp4', 40, 45, 1), self.pair('Axon_Body_1.mp4', 43, 50, 3); r = run(a + b + c + d, speech={x: ('yes', '') for x in a + b + c + d})
        self.assertEqual([names(r, x) for x in (a, b, c, d)], [['Dx 3', 'Dx 4'], ['DX 5', 'DX 6'], ['DX 5', 'DX 6'], ['Dx 3', 'Dx 4']])
    def test_microphones_come_before_body_cam(self):
        a, b = mics('FG-B-X-001.WAV', 20, 60, (1, 3, 5)), self.pair('Axon_Body_1.mp4', 10, 30, 7); r = run(a + b, speech={x: ('yes', '') for x in b}); self.assertEqual((names(r, a), names(r, b)), (['Dx 1', 'Dx 3', 'Dx 4'], ['DX 5', 'DX 6']))
    def test_futzed_body_cam_goes_to_c(self):
        a = self.pair('Axon_Body_1.mp4', 10, 20, 1); self.assertEqual(names(run(a, futz=[(S(5), S(25))], speech={x: ('yes', '') for x in a}), a), ['DX C3', 'DX C4'])
    def test_music_goes_to_the_music_tracks(self):
        a, b, c = self.pair('a music.wav', 10, 20, 5), self.pair('b music.wav', 15, 30, 6), self.pair('a music.wav', 40, 50, 5); G = lambda l: assign(l, []); go = lambda l, t: names({p.clip: p for p in place(G(l), 1, T + t)}, l)
        self.assertEqual(go(a + b + c, ['MUS S1 (Stereo)', 'MX STEM (Stereo)']), ['MUS S1_L', 'MUS S1_R', 'MUS S2_L', 'MUS S2_R', 'MUS S1_L', 'MUS S1_R']); self.assertEqual(go(a, ['MX 1', 'MX 2 ']), ['MX 1', 'MX 2 ']); self.assertEqual(go(a, []), ['MUS S1_L', 'MUS S1_R'])
        m = [Clip('Audio 5', S(1), S(2), 'a music.wav')]; self.assertEqual((go(m, ['MUS S1 (Stereo)']), go(m, ['MX 1'])), (['MUS 1m'], ['MX 1']))
    def test_finished_mixes_get_new_tracks(self):
        own = ['MIX (Stereo)', 'DX STEM (Stereo)', 'FX 1m ']; a, b, c = self.pair('Final Mix.wav', 10, 20, 1), self.pair('DX STEM.wav', 10, 20, 2), self.pair('MIX v2.wav', 15, 30, 3); known = recognize(a + b + c)
        for t in (own, []):
            r = {p.clip: p for p in place(assign(a + b + c, [], known=known), 1, T + t)}; self.assertEqual([names(r, x) for x in (a, b, c)], [['Editor MIX_L', 'Editor MIX_R'], ['Editor DX STEM_L', 'Editor DX STEM_R'], ['Editor MIX 2_L', 'Editor MIX 2_R']]); self.assertFalse(any(p.check for p in r.values()))
        self.assertEqual(order_of(['Editor FX STEM_L', 'Editor MIX 2_L', 'Editor DX STEM_L', 'Editor MIX_R', 'Editor MIX_L', 'FX 1m ', 'MUS S1'], []), ['FX 1m ', 'MUS S1', 'Editor MIX_L', 'Editor MIX_R', 'Editor MIX 2_L', 'Editor DX STEM_L', 'Editor FX STEM_L'])
    def test_music_is_stereo(self):
        one = lambda *t: [Clip(x, S(10), S(20), 'a music.wav') for x in t]; go = lambda l: {p.clip.track: (p.track, p.check) for p in place(assign(l, []), 1, T + ['MUS S1 (Stereo)'])}
        self.assertEqual(go(one('Audio 5', 'Audio 6')), {'Audio 5': ('MUS S1_L', False), 'Audio 6': ('MUS S1_R', False)}); self.assertEqual(go(one('Audio 5_L')), {'Audio 5_L': ('MUS 1m', True)})
        self.assertEqual([[c.track for c in l] for l in music_pairs(one('Audio 5_L', 'Audio 5_R', 'Audio 7', 'Audio 9', 'Audio 10', 'Audio 8'))], [['Audio 5_L', 'Audio 5_R'], ['Audio 7', 'Audio 8'], ['Audio 9', 'Audio 10']]); self.assertEqual(len(music_pairs(one('Audio 5', 'Audio 6', 'Audio 7'))), 3)
    def test_music_tracks_are_below_the_effects(self): self.assertEqual(order_of(['MUS S2_L', 'FX 6S_L', 'MUS S1_R', 'Audio 1', 'MUS S1_L', 'Dx 1'], []), ['Dx 1', 'FX 6S_L', 'MUS S1_L', 'MUS S1_R', 'MUS S2_L', 'Audio 1'])
    def test_boom_goes_above_a_recorder_without_a_boom(self):
        a, b = mics('FG-A-X T01.wav', 20, 60, (1, 2)), mics('FG-B-X-001.WAV', 30, 50, (4, 5)); r = run(a + b, boom={'FG-A-X': None}); self.assertEqual((names(r, a), names(r, b)), (['Dx 4', 'DX 5'], ['Dx 1', 'Dx 3']))
    def test_boom_goes_above_camera_sound(self):
        a, b = mics('A001_260511_CANON', 20, 60, (1, 2)), mics('FG-B-X-001.WAV', 30, 50, (4, 5)); r = run(a + b); self.assertEqual((names(r, a), names(r, b)), (['Dx 4', 'DX 5'], ['Dx 1', 'Dx 3']))
    def test_boom_stays_on_top_when_another_scene_plays_on(self):
        a, c = mics('FG-A-X T01.wav', 90, 104, (1, 3)), mics('FG-B-Y-001.WAV', 101, 130, (5, 7)); v = Clip('Audio 9', S(100), S(100.5), 'VIDEO_1.mp4')      # scenes 1 and 3 are both on DX, as in the test of the neighbours; the first has no boom
        r = run(a + c + [v], marks=(100, 100.5, 200), last=3, boom={'FG-A-X': None}); self.assertEqual((names(r, a), names(r, c), r[a[0]].check, r[c[0]].check), (['DX C3', 'DX C4'], ['Dx 1', 'Dx 3'], True, False))
    def test_futz_goes_to_c(self):
        a, b = mics('FG-B-X-001.WAV', 20, 30, (1, 3)), mics('FG-B-X-001.WAV', 40, 50, (1, 3)); r = run(a + b, futz=[(S(38), S(52))])
        self.assertEqual((names(r, a), names(r, b), r[b[0]].check), (['Dx 1', 'Dx 3'], ['DX C1', 'DX C3'], False))
    def test_half_futzed_clip_is_listed(self):
        a = mics('FG-B-X-001.WAV', 20, 30, (1,)); r = run(a, futz=[(S(28), S(40))]); self.assertEqual((names(r, a), r[a[0]].check), (['Dx 1'], True))
    def test_futz_without_end(self):
        self.assertEqual(futz_ranges([10, 20, 50], [30]), ([(20, 30)], [10, 50]))
    def test_neighbours_on_the_same_group_never_overlap(self):
        a, c = mics('FG-B-X-001.WAV', 90, 104, (1, 3)), mics('FG-B-Y-001.WAV', 101, 130, (5, 7)); v = Clip('Audio 9', S(100), S(100.5), 'VIDEO_1.mp4')   # scene 2 has only a DX C clip, so scenes 1 and 3 are both on DX
        r = run(a + c + [v], marks=(100, 100.5, 200), last=3); self.assertEqual(r[v].track, 'DX C3')
        self.assertFalse(set(names(r, a)) & set(names(r, c)))
        self.assertEqual((names(r, c), r[c[0]].check, r[a[0]].check), (['DX C1', 'DX C3'], True, False)); self.assertIn('DX was busy', r[c[0]].reason)
    def test_two_takes_of_one_recorder_at_the_same_time(self):
        a, b, c = mics('FG-B-X-001.WAV', 20, 60, (1, 3)), mics('FG-B-X-002.WAV', 50, 70, (7, 9)), mics('FG-B-X-003.WAV', 75, 80, (7, 9)); r = run(a + b + c)
        self.assertEqual([names(r, x) for x in (a, b, c)], [['Dx 1', 'Dx 3'], ['DX C1', 'DX C3'], ['Dx 1', 'Dx 3']]); self.assertTrue(all(r[x].check and 'plays twice' in r[x].reason for x in b)); self.assertFalse(any(r[x].check for x in a + c))
    def test_crossfade_on_one_track_is_no_clash(self):
        a, b = mics('FG-B-X-001.WAV', 20, 31, (1,)), mics('FG-B-X-002.WAV', 30, 40, (1,)); r = run(a + b); self.assertEqual(names(r, a + b), ['Dx 1', 'Dx 1'])
    # one microphone, one track, the whole file (User, 27 Dec 2026)
    def test_microphone_has_the_same_number_in_every_scene(self):
        a, b, c, d = (mics('FG-B-X-00%d.WAV' % i, 100 * i + 20, 100 * i + 60, t) for i, t in enumerate([(1, 3, 5), (3, 5), (5,), (1, 3, 5)])); run = lambda l, **k: globals()['run'](l, marks=(100, 200, 300, 400), last=4, **k); r = run(a + b + c + d)      # one take in each scene
        self.assertEqual([names(r, x) for x in (a, b, c, d)], [['Dx 1', 'Dx 3', 'Dx 4'], ['Dx B3', 'DX B4'], ['Dx 4'], ['DX B1', 'Dx B3', 'DX B4']]); self.assertFalse(any(x.check for x in r.values()))
        r = run(a + b + c + d, futz=[(S(118), S(162))]); self.assertEqual(names(r, b), ['DX C3', 'DX C4'])
        r = run(a + b + c + d, boom={'FG-B-X': 1}); self.assertEqual([names(r, x) for x in (a, b, c)], [['Dx 3', 'Dx 1', 'Dx 4'], ['DX B1', 'DX B4'], ['Dx 4']])
    def test_whole_take_on_other_tracks_keeps_its_order(self):
        l = [mics('FG-B-X-00%d.WAV' % i, 10 * i, 10 * i + 5, t) for i, t in enumerate([(1, 3, 5)] * 3 + [(11, 13, 15), (3,)])]; r = run(sum(l, [])); self.assertEqual([names(r, x) for x in l[2:]], [['Dx 1', 'Dx 3', 'Dx 4']] * 2 + [['Dx 3']])
    def test_one_strange_moment_does_not_change_the_others(self):
        l = [mics('FG-B-X-00%d.WAV' % i, 10 * i, 10 * i + 5, t) for i, t in enumerate([(3, 5)] * 3 + [(1, 3, 5)])]; r = run(sum(l, [])); self.assertEqual([names(r, x) for x in l[2:]], [['Dx 1', 'Dx 3'], ['Dx 4', 'Dx 1', 'Dx 3']])
    def test_microphone_on_another_track_is_found_by_its_sound(self):
        l = [mics('FG-B-X-001.WAV', 10 * i, 10 * i + 5, t) for i, t in enumerate([(1, 3, 5)] * 3 + [(11,), (11,), (9,)])]; r = run(sum(l, [])); self.assertEqual([names(r, x) for x in l[3:]], [['DX 6'], ['DX 6'], ['DX 5']])
        r = run(sum(l, []), same={l[3][0]: {l[1][2]}}); self.assertEqual([names(r, x) for x in l[3:]], [['Dx 4'], ['Dx 4'], ['DX 5']])      # the other clip on track 11 of this recording follows; track 9 is not known
    def test_left_out_clip_can_show_that_two_others_are_the_same(self):
        l = [mics('FG-B-X-001.WAV', 10 * i, 10 * i + 5, t) for i, t in enumerate([(1, 3)] * 3 + [(1, 3, 9), (11,)])]; x = l[3][2]; r = run(sum(l, []), left_out={x}, same={x: {l[1][1]}, l[4][0]: {x}}); self.assertEqual(names(r, l[4]), ['Dx 3'])
    def test_same_microphone_twice_in_one_moment(self):
        l = [mics('FG-B-X-001.WAV', 10 * i, 10 * i + 5, (1, 3)) for i in range(3)]; a, b = mics('FG-B-X-001.WAV', 40, 50, (1, 3)), mics('FG-B-X-001.WAV', 48, 60, (5, 7)); r = run(sum(l, []) + a + b, same={b[0]: {l[0][0]}, b[1]: {l[0][1]}})
        self.assertEqual((names(r, a), names(r, b)), (['Dx 1', 'Dx 3'], ['DX C1', 'DX C3'])); self.assertTrue(r[b[0]].check)
    def test_recorder_with_one_microphone_at_a_time(self):
        a, b, c = (mics('FG-B-X-001.WAV', 10 * i, 10 * i + 5, (t,)) for i, t in enumerate((1, 7, 1))); r = run(a + b + c); self.assertEqual(names(r, a + b + c), ['Dx 1', 'Dx 3', 'Dx 1'])
    def test_team_keeps_its_tracks_when_one_recorder_is_alone(self):
        a, b, c = mics('FG-A-X T01.wav', 20, 60, (1, 2)), mics('FG-B-X-001.WAV', 20, 60, (4, 5)), mics('FG-B-X-002.WAV', 120, 140, (4, 5)); r = run(a + b + c); self.assertEqual([names(r, x) for x in (a, b, c)], [['Dx 1', 'Dx 3'], ['Dx 2', 'Dx 4'], ['DX B2', 'DX B4']])
    def test_recorders_that_only_touch_are_no_team(self):
        a, b, c = mics('FG-A-X T01.wav', 20, 60, (1, 2)), mics('FG-B-Y-009.WAV', 58, 75, (4, 5)), mics('FG-B-Y-001.WAV', 120, 180, (4, 5)); r = run(a + b + c); self.assertEqual([names(r, x) for x in (a, b, c)], [['Dx 1', 'Dx 3'], ['DX C1', 'DX C3'], ['DX B1', 'Dx B3']]); self.assertIn('somebody else', r[b[0]].reason)
    def test_which_moments_are_listened_to(self):
        t = [(1, 3)] * 3 + [(5,), (3, 5), (5, 7), (3,)]; G = assign(sum((mics('FG-B-X-001.WAV', 10 * i, 10 * i + 5, x) for i, x in enumerate(t)), []), [S(100)]); self.assertEqual([g['start'] // S(10) for g in unusual(G)], [3, 4])      # (5, 7) is a whole take on other tracks
        self.assertEqual(numbers(G)[0], {'Audio 1': 0, 'Audio 3': 1})
    def test_effects_move_only_when_they_overlap(self):
        a, b, c = (Clip('Audio %d' % t, S(x), S(y), 'Door sound effect.wav-0%d' % t) for t, x, y in ((1, 10, 20), (2, 30, 40), (3, 35, 45)))
        r = run([a, b, c]); self.assertEqual(names(r, [a, b, c]), ['FX 1m ', 'FX 1m ', 'FX 2m '])
    def test_stereo_effect(self):
        a = [Clip('Audio 9' + s, S(10), S(20), 'Tone SOUND Effect.m4a') for s in ('_L', '_R')]; r = run(a); self.assertEqual((names(r, a), r[a[0]].check), (['FX 1m ', 'FX 2m '], False))
    def test_effect_with_one_channel_left_is_mono(self):
        a = [Clip('Audio 9' + s, S(10), S(20), 'Tone SOUND Effect.m4a') for s in ('_L', '_R')]; r = run(a, left_out={a[1]}); self.assertEqual((list(r), names(r, a[:1])), (a[:1], ['FX 1m ']))
    def test_boom_is_the_first_microphone_after_the_mix_is_left_out(self):
        a = mics('FG-B-X-001.WAV', 120, 160, (1, 3, 5, 7)) + mics('FG-B-X-002.WAV', 20, 60, (1, 3)); r = run(a, left_out=set(a[:2])); self.assertEqual((len(r), names(r, a[2:4])), (4, ['DX B1', 'Dx B3']))
    def test_unmarked_clips_stay_and_unknown_ones_go_to_a_free_effects_track(self):
        a, b = mics('Intro.mov', 20, 30, (1,)), mics('FG-B-X-001.WAV', 350, 360, (3,)); r = run(a + b); self.assertEqual((names(r, a + b), r[a[0]].check, r[b[0]].check), (['FX 1m ', 'Audio 3'], True, True))
        a = mics('Intro.mov', 20, 30, (1, 2, 3)); self.assertEqual(names(run(a), a), ['FX 1m ', 'FX 2m ', 'Audio 3'])      # never a new track for these
    # first two tracks only for booms (User, 27 Dec 2026)
    def test_without_a_boom_everything_starts_at_track_3(self):
        a, b, c, d = mics('FG-A-X T01.wav', 20, 60, (1, 2)), mics('FG-A-X T02.wav', 120, 160, (1, 2)), mics('A001_260511_CANON', 70, 80, (1,)), mics('VIDEO_1.mp4', 70, 80, (2,)); r = run(a + b + c + d, boom={'FG-A-X': None})
        self.assertEqual([names(r, x) for x in (a, b, c, d)], [['Dx 3', 'Dx 4'], ['Dx B3', 'DX B4'], ['Dx 3'], ['DX C3']]); m = mics('FG-A- MONITOR ROOMT10.wav', 20, 60, (1, 2)); self.assertEqual(names(run(m), m), ['Dx 3', 'Dx 4'])
    def test_two_booms_of_one_recorder(self):
        a, b = mics('FG-B-X-001.WAV', 20, 60, (1, 3, 5, 7)), mics('FG-B-X-002.WAV', 120, 160, (5, 7)); r = run(a + b, boom={'FG-B-X': [2, 0]}); self.assertEqual([names(r, x) for x in (a, b)], [['Dx 2', 'Dx 3', 'Dx 1', 'Dx 4'], ['DX B1', 'DX B4']])
        r = run(a + b, boom={'FG-B-X': [0, 9]}); self.assertEqual((names(r, a), r[a[0]].check), (['Dx 1', 'Dx 3', 'Dx 4', 'DX 5'], True))
    def test_more_than_two_booms_at_the_same_time_come_first(self):
        a, b = mics('FG-A-X T01.wav', 20, 60, (1, 2, 3)), mics('FG-B-X-001.WAV', 20, 60, (4, 5)); r = run(a + b, boom={'FG-A-X': [0, 1]}); self.assertEqual((names(r, a), names(r, b)), (['Dx 1', 'Dx 3', 'Dx 4'], ['Dx 2', 'DX 5']))
    # nothing that the template does not have, as long as there is room (User, 27 Dec 2026)
    def test_stereo_effects_use_free_mono_tracks(self):
        t = T[:17] + ['FX %dm' % i for i in range(1, 6)]; tone = lambda i, a, b, e='Tone SOUND Effect.m4a': [Clip('Audio %d%s' % (i, s), S(a), S(b), e) for s in ('_L', '_R')]
        a, b, c, d, e = tone(9, 10, 20), tone(11, 15, 25, 'Bell sound effect.wav'), tone(13, 17, 19, 'Intro.mov'), mics('Door sound effect.wav', 12, 13, (30,)), tone(9, 40, 50); l = a + b + c + d + e
        r = {p.clip: p for p in place(assign(l, [S(100)]), 1, t)}; self.assertEqual([names(r, x) for x in (a, b, c, d, e)], [['FX 2m', 'FX 3m'], ['FX 4m', 'FX 5m'], ['Audio 13_L', 'Audio 13_R'], ['FX 1m'], ['FX 2m', 'FX 3m']]); self.assertEqual([r[x[0]].check for x in (a, b, c, d, e)], [False, False, True, False, False])
        c = tone(13, 17, 19, 'Alarm sound effect.wav'); r = {p.clip: p for p in place(assign(a + b + c, [S(100)]), 1, t)}; self.assertEqual(names(r, c), ['FX 6S_L', 'FX 6S_R'])
    def test_kinds(self):
        self.assertEqual([kind(x) for x in ('10FG-C-INTE-T004.WAV', 'AC0011C265A260518_115910VX_CANON', 'Team 1_ x - Recording.mp4', 'MVI_0651.MP4')], ['recorder', 'camera', 'call', 'unknown'])
        self.assertEqual([series(x) for x in ('10FG-C-INTE-T004.WAV', 'FG-A- MONITOR ROOMT10.wav', 'FG-B-E05BOAT-003.WAV')], ['10FG-C-INTE', 'FG-A- MONITOR ROOM', 'FG-B-E05BOAT'])
    def test_same_result_every_time_and_no_clip_lost(self):
        cl = mics('FG-A-X T01.wav', 20, 60, range(1, 6)) + mics('FG-B-X-001.WAV', 50, 130, range(6, 10)) + mics('Intro.mov', 5, 9, (1,)) + mics('FG-B-X-002.WAV', 95, 110, (11, 12))
        want = place(assign(cl, [S(100), S(200)]), 2, T); self.assertEqual(sorted(p.clip for p in want), sorted(cl))
        for seed in range(20):
            y = cl[:]; random.Random(seed).shuffle(y); self.assertEqual(place(assign(y, [S(100), S(200)]), 2, T), want)
    def test_order_from_top_to_bottom(self):
        self.assertEqual(order_of(['Audio 3', 'DX C1', 'FX 1m ', 'DX 9', 'Dx B3', 'Dx 1'], T), ['Dx 1', 'DX 9', 'Dx B3', 'DX C1', 'FX 1m ', 'Audio 3'])
        self.assertEqual(order_of(['DX 8.dup10', 'DX B1', 'DX 8.dup2', 'DX 8', 'DX 7'], []), ['DX 7', 'DX 8', 'DX 8.dup2', 'DX 8.dup10', 'DX B1'])
    def test_real_template_names(self):
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'OMF-Sorter-Handover', 'session-exports', 'template-empty.txt'); n = template_names(p)
        self.assertTrue({'Dx 1', 'DX 5', 'Dx B3', 'FX 1m ', 'FX 5m'} <= set(n)); self.assertEqual(len(n), 60)


if __name__ == '__main__': unittest.main()
