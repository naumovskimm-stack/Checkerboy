"""What every recording is: names of many recorders, cameras, phones and libraries, how it lies on the tracks, and the sound. All names here are made up or common ones."""
import math, random, unittest
from collections import namedtuple
import recognize as R
from recognize import by_name, families, flatness, recognize
C = namedtuple('C', 'id name wav track start end wav_start'); S = 48000
NAMES = {
    'recorder': 'TAKE-T002.WAV|12A-T03.wav|12AT3|ZOOM0001.WAV|ZOOM0012_Tr1.WAV|STE-000.wav|MONO-012.wav|DR0000_0012.wav|240612_003.WAV|24Y06M12_001.wav|F8_001.wav|MixPre-014.WAV|Sound Devices 001.wav|Production Sound 1.wav|Wild Track 3.wav',
    'camera': 'MVI_0660.MP4|DSC_0123.MOV|GOPR0042.MP4|GH010042.MP4|DJI_0001.MP4|C0012.MP4|A001_C002.mov|Cam A 01.mov|A-Cam_003.wav|Camera 2|PXL_20240101.mp4',
    'call': 'Zoom Call 3.m4a|GMT20240611-150000_Recording.m4a|Teams Meeting.mp4|WhatsApp Audio 2024.ogg|Voicemail 2.wav|911 call.wav|Skype call.wav',
    'voice': 'VO_01.wav|Voice Over final.wav|Narrator pt2.wav|LAV 1.wav|Host.wav|Guest_2.wav|ADR 12.wav|riverside_olaf_audio.wav|Boom.wav',
    'stem': 'Final Mix.wav|MIX v01.wav|DX STEM.wav|FX STEM v2.wav|MX_STEM.wav|Dialogue Stem.wav|print master.wav',
    'effect': 'Cinematic Riser 04.wav|Whoosh Fast.wav|DOORWood_Door Slam_BB.wav|AMBForst_Wind.wav|Room Tone Kitchen.wav|Impact Deep.wav|gun shot 3.wav|Foley Steps.wav',
    'music': 'PodCASTIntroTrack.wav|Theme Song.mp3|Dark Piano 120bpm.wav|Underscore_Tension.wav|Jingle long.wav|Epic Orchestral.wav'}


def clips(*l):
    """(name, tracks, start s, end s)"""
    out = []
    for name, tracks, a, b in l:
        for t in tracks: out.append(C(len(out), name, name + t, t, a * S, b * S, 0))
    return out


class Names(unittest.TestCase):
    def test_names_of_every_kind(self):
        bad = [(n, k, i and i.kind) for k, l in NAMES.items() for n in l.split('|') if (i := by_name(n)) is None or i.kind != k]
        self.assertEqual(bad, [])
    def test_which_stem_and_the_boom(self):
        self.assertEqual([by_name(n).to for n in NAMES['stem'].split('|')], ['MIX', 'MIX', 'DX STEM', 'FX STEM', 'MX STEM', 'DX STEM', 'MIX']); self.assertEqual([by_name(n).to for n in ('Boom.wav', 'LAV 1.wav')], ['boom', ''])
    def test_a_name_that_says_nothing(self):
        for n in ('Untitled.wav', 'Audio 1.wav', 'export_final_2.wav', 'Sequence 01', 'asdf.wav', 'Olaf.wav', '', 'V2.mov'): self.assertIsNone(by_name(n), n)
    def test_words_that_only_look_alike(self):
        """boomerang is no boom, a mixer is no mix, a museum is no music"""
        for n, k in (('Boomerang.wav', 'voice'), ('Mixer room.wav', 'stem'), ('Museum.wav', 'music'), ('Lavender.wav', 'voice'), ('Hostel.wav', 'voice')): i = by_name(n); self.assertFalse(i and i.kind == k, (n, i))


class Tracks(unittest.TestCase):
    def test_a_recorder_is_known_by_its_tracks(self):
        k = recognize(clips(('Olaf talk.wav', ('A1', 'A2', 'A3', 'A4'), 0, 60), ('Untitled.wav', ('A5',), 0, 60))); self.assertEqual((k.kind('Olaf talk.wav'), k.info[k.rec('Olaf talk.wav')].why, k.kind('Untitled.wav')), ('recorder', R.LAID, 'unknown'))
    def test_one_file_for_each_microphone(self):
        l = clips(*((('ZOOM0007_Tr%d.WAV' % i, ('A%d' % i,), 0, 60) for i in (1, 2, 3, 4))), ('ZOOM0008_Tr1.WAV', ('A1',), 60, 90)); f = families(l); self.assertEqual(len({f[r] for r in f}), 1); self.assertEqual(len(f), 4); k = recognize(l); self.assertEqual({k.rec('ZOOM0007_Tr%d.WAV' % i) for i in (1, 2, 3, 4)}, {k.rec('ZOOM0007_Tr1.WAV')}); self.assertEqual(k.kind('ZOOM0007_Tr3.WAV'), 'recorder')
    def test_files_that_only_look_like_a_family(self):
        """Song 1 and Song 2, one after the other"""
        self.assertEqual(families(clips(('Song 1.wav', ('A1',), 0, 60), ('Song 2.wav', ('A1',), 60, 90))), {}); self.assertEqual(families(clips(('Theme 1.wav', ('A1',), 0, 60), ('Theme 2.wav', ('A2',), 0, 60))), {})
    def test_unknown_between_music_is_music(self):
        k = recognize(clips(('Theme Song.mp3', ('A9_L', 'A9_R'), 0, 60), ('Untitled.wav', ('A9_L', 'A9_R'), 60, 90), ('Untitled2.wav', ('A1',), 60, 90))); self.assertEqual([k.kind(n) for n in ('Untitled.wav', 'Untitled2.wav')], ['music', 'unknown'])
    def test_no_clips(self): self.assertEqual(recognize([]).info, {})


class Sound(unittest.TestCase):
    def told(self, name, tracks, answer, long=60):
        k = recognize(clips((name, tracks, 0, long)), lambda l: answer); i = k.info[k.rec(name)]; return i.kind, i.sure
    def test_the_sound_decides_when_the_name_does_not(self):
        one, two = ('A1',), ('A1_L', 'A1_R')
        for name, tracks, answer, want in (('Olaf.wav', one, ('yes', False, False), ('voice', False)), ('Olaf.wav', ('A1', 'A2'), ('yes', False, False), ('recorder', False)), ('Olaf.wav', two, ('no', True, True), ('music', False)), ('Olaf.wav', two, ('yes', True, True), ('music', False)),
                                           ('Olaf.wav', one, ('no', False, False), ('effect', False)), ('Olaf.wav', one, (None, False, False), ('unknown', False)), ('Trailer.mp4', two, ('yes', False, True), ('video', True)), ('Trailer.mp4', one, ('yes', False, False), ('voice', False)), ('MVI_0660.MP4', one, ('no', False, False), ('effect', True)), ('MVI_0660.MP4', one, ('yes', False, False), ('camera', True))):
            with self.subTest(name=name, answer=answer): self.assertEqual(self.told(name, tracks, answer), want)
        self.assertEqual(self.told('Olaf.wav', two, ('no', True, True), 3), ('effect', False))          # a short sound with notes is no music
    def test_a_known_name_is_not_listened_to(self):
        def never(l): raise AssertionError(l)
        recognize(clips(('TAKE-T002.WAV', ('A1',), 0, 60), ('Theme Song.mp3', ('A2',), 0, 60), ('LAV 1.wav', ('A3',), 0, 60)), never)
    def test_notes_and_noise(self):
        r = random.Random(1); n = 12288; self.assertLess(flatness([math.sin(i * 2 * math.pi * 440 / S) + .5 * math.sin(i * 2 * math.pi * 660 / S) for i in range(n)]), .01); self.assertGreater(flatness([r.gauss(0, 1) for _ in range(n)]), .4)


if __name__ == '__main__': unittest.main()
