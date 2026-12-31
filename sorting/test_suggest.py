"""Small tests with made-up clips. python -m unittest test_suggest"""
import unittest
from scenes import Clip as C
from suggest import assign, moments, place_of
from tracks import place
S = 48000


def one(name, a, b, *mics): return [C('Audio %d' % t, a * S, b * S, name) for t in (mics or (1,))]
def scenes(clips, edits=None): return [m['scene'] for m in assign(clips, edits)[1]]


class Names(unittest.TestCase):
    def test_place(self):
        for rec, p in (('9FG-C-HALL-T001.WAV', 'HALL'), ('FG-B-E05HALL-001.WAV', 'HALL'), ('FG-A- HALL T01.wav', 'HALL'), ('FG-A- MONITOR ROOMT10.wav', 'MONITOR ROOM'), ('FG-B-E05garage-003.WAV', 'GARAGE'), ('FG-AT03.wav', ''), ('FG-B-008.WAV', ''), ('2FG-C-T014.WAV', '')):
            self.assertEqual(place_of(rec), p, rec)


class Scenes(unittest.TestCase):
    A, B, I = 'FG-A- HALL T01.wav', 'FG-B-E05HALL-001.WAV', '10FG-C-INTE-T004.WAV'
    def test_new_recording_starts_a_scene_and_the_old_one_coming_back_too(self): self.assertEqual(scenes(one(self.A, 0, 5) + one(self.A, 5, 9) + one(self.I, 9, 12) + one(self.A, 12, 20)), [1, 1, 2, 3])
    def test_two_recorders_in_one_place_are_one_moment(self):
        l = one(self.A, 0, 5) + one(self.B, 0, 5, 2) + one(self.B, 5, 9, 2) + one(self.A, 6, 9); self.assertEqual(scenes(l), [1, 1]); self.assertEqual(len(assign(l)[1][0]['groups']), 2)
    def test_other_place_at_the_same_time_is_its_own_scene(self): self.assertEqual(scenes(one(self.A, 0, 10) + one(self.I, 2, 8, 2)), [1, 2])
    def test_same_place_other_take_is_a_scene_but_please_check(self):
        G, M = assign(one(self.I, 0, 5) + one('10FG-C-INTE-T003.WAV', 5, 9)); self.assertEqual([m['scene'] for m in M], [1, 2]); self.assertEqual([g['check'] for g in G], [False, True])
    T = 'FG-A-TALK T%02d.wav'
    def talk(self, *at): return [c for i, (n, a, b) in enumerate(at) for c in one(self.T % n, a, b)]
    def test_the_picture_says_one_room(self):
        l = self.talk((2, 0, 5), (4, 5, 9), (5, 9, 12), (2, 12, 60)); go = lambda l, x, e=None: [m['scene'] for m in assign(l, e, None, x)[1]]
        self.assertEqual((go(l, True), go(l, False), go(l, None)), ([1] * 4, [1, 2, 3, 4], [1, 2, 3, 4])); self.assertFalse(any(g['check'] for g in assign(l, None, None, True)[0]))
        self.assertEqual(go(l, True, {5 * S: True}), [1, 2, 2, 2])          # by hand it still works
        self.assertEqual(go(one(self.A, 0, 5) + one(self.I, 5, 9) + one(self.A, 9, 12), True), [1, 2, 3])          # another place in the name is a new scene
        self.assertEqual(go(one(self.A, 0, 5) + one('A001_260511_CANON', 5, 9) + one(self.A.replace('T01', 'T02'), 9, 12), True), [1, 1, 1])          # a camera has no place in its name
        two = one('FG-A-GUEST T01.wav', 0, 10) + one('FG-B-HOST-001.WAV', 1, 10, 2) + one('FG-A-GUEST T02.wav', 10, 20) + one('FG-B-HOST-003.WAV', 30, 40, 2); self.assertEqual((go(two, True), go(two, False)), ([1] * 4, [1, 2, 3, 4]))          # two recorders in one room
    def test_without_a_video_long_takes_of_one_place_are_one_scene(self):
        l = self.talk((2, 0, 1500), (4, 1500, 2000), (5, 2000, 2400)); G, M = assign(l); self.assertEqual([m['scene'] for m in M], [1, 1, 1]); self.assertEqual([g['check'] for g in G], [False, True, False])          # a guess: one question
        self.assertEqual(scenes(l, {1500 * S: False}), [1, 1, 1]); self.assertEqual(scenes(l + one('FG-A-BAR T01.wav', 2400, 3000)), [1, 2, 3, 4]); self.assertEqual(scenes(self.talk((2, 0, 100), (4, 100, 200), (5, 200, 300))), [1, 2, 3])
    def test_calls_effects_and_unknown_clips_take_the_running_scene(self):
        G, M = assign(one('Sound Effect x.wav', 0, 1, 9) + one(self.A, 2, 5) + one('VIDEO_1.mp4', 5, 7) + one('MVI_0651.MP4', 7, 8) + one(self.A, 8, 9) + one(self.I, 9, 12)); self.assertEqual([m['scene'] for m in M], [1, 1, 2]); self.assertEqual([g['scene'] for g in G], [1, 1, 1, 1, 1, 2])
    def test_cameras_in_a_row_are_one_scene_and_a_camera_beside_a_recorder_joins_it(self):
        cam = 'A00%d_260511_CANON'; self.assertEqual(scenes(one(self.A, 0, 5) + one(cam % 1, 5, 7) + one(cam % 2, 7, 9) + one(self.I, 9, 12)), [1, 2, 2, 3])
        G, M = assign(one(cam % 1, 0, 6, 5) + one(self.I, 1, 12) + one(self.I, 12, 15)); self.assertEqual([m['scene'] for m in M], [1, 1]); self.assertEqual({g['scene'] for g in G}, {1})
    def test_the_user_joins_and_splits(self):
        l = one(self.A, 0, 5) + one(self.I, 5, 9) + one(self.A, 9, 12) + one(self.A, 12, 15); self.assertEqual(scenes(l), [1, 2, 3, 3])
        self.assertEqual(scenes(l, {5 * S: False}), [1, 1, 1, 1]); self.assertEqual(scenes(l, {12 * S: True}), [1, 2, 3, 4]); self.assertEqual(scenes(l, {0: False}), [1, 2, 3, 3])
    def test_every_scene_is_sorted_and_they_take_turns(self):
        G, M = assign(one(self.A, 0, 5) + one(self.I, 5, 9) + one(self.A, 9, 12)); self.assertEqual([p.track for p in place(G, 3, ['Dx 1', 'DX B1'])], ['Dx 1', 'DX B1', 'Dx 1'])
    def test_no_dialogue(self): self.assertEqual(assign(one('Sound Effect x.wav', 0, 1))[0][0]['scene'], 1); self.assertEqual(moments([]), [])


class NoBoom(unittest.TestCase):
    def test_lavs_start_on_the_third_track(self):
        G, _ = assign(one('FG-A- MONITOR ROOMT10.wav', 0, 5, 3, 4)); p = place(G, 1, ['Dx 1', 'Dx 2'], boom={'FG-A- MONITOR ROOM': None}); self.assertEqual([(x.track, x.check) for x in p], [('DX 3', False), ('DX 4', False)])


if __name__ == '__main__': unittest.main()
