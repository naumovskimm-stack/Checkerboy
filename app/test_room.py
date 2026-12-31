"""Made-up pictures. python -m unittest test_room"""
import os, random, tempfile, unittest
import room, work


def shot(seed): r = random.Random(seed); return [r.randrange(20, 236) for _ in range(32 * 18 * 3)]
def take(s, r, bright=1): return bytes(min(255, max(0, int(x * bright + r.gauss(0, 12)))) for x in s)          # one shot is never twice exactly the same


class Rooms(unittest.TestCase):
    R = random.Random(1); talk = [shot(i) for i in range(4)]
    def test_the_same_shots_all_the_time(self): self.assertIs(room.same_room([[take(self.R.choice(self.talk), self.R, .6 + .05 * i) for _ in range(6)] for i in range(10)]), True)
    def test_also_with_other_pictures_in_between(self): self.assertIs(room.same_room([[take(self.R.choice(self.talk), self.R) for _ in range(4)] + [take(shot(100 + 9 * i + k), self.R) for k in range(2)] for i in range(10)]), True)
    def test_a_film(self): self.assertIs(room.same_room([[take(shot(100 + 3 * i + k % 3), self.R) for k in range(6)] for i in range(10)]), False)
    def test_two_places_one_after_the_other(self): self.assertIs(room.same_room([[take(self.talk[2 * (i > 4) + k % 2], self.R) for k in range(6)] for i in range(10)]), False)
    def test_black_or_nothing_is_no_answer(self): self.assertIsNone(room.same_room([[bytes(32 * 18 * 3)] * 6] * 10)); self.assertIsNone(room.same_room([[]] * 10))
    def test_no_video(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(room.one_room(os.path.join(d, 'a.omf'))); os.mkdir(os.path.join(d, 'Video Files')); open(os.path.join(d, 'Video Files', 'a.mp4'), 'wb').write(b'no video'); self.assertIsNone(room.one_room(os.path.join(d, 'a.omf')))


class Words(unittest.TestCase):
    def test_what_is_in_the_second_file(self): self.assertEqual([work.in_second(l) for l in (['DX 9'], ['Editor MIX'], ['DX 9', 'Editor MIX'], ['MUS 1m', 'FX 6S'])], [('the extra mics', ' extra mics'), ("the editor's mixes", ' editor mixes'), ("the extra mics and the editor's mixes", ' extra mics'), ('the extra tracks', ' extra tracks')])


if __name__ == '__main__': unittest.main()
