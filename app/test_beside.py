"""The second program that does the long work (User, 30 Dec 2026: "can it be smooth everytime?")"""
import io, os, subprocess, sys, tempfile, threading, time, traceback, unittest
import beside, work
SRC = os.path.normpath('D:/Projects/Show/Episode/OMF/episode.omf'); HB = os.path.normpath('D:/Projects/Film/Documentary/OMF/documentary.omf')


class Beside(unittest.TestCase):
    def fault(self, name, *a):
        try: beside.call(name, *a, say=lambda *x: None)
        except BaseException as e: return e, traceback.format_exc()
        self.fail('nothing was raised')

    def test_words_for_the_user_come_back(self):
        """The same error as without the second program"""
        d = tempfile.mkdtemp(); p = os.path.join(d, 'a.omf'); e, _ = self.fault('read', p, work.TEMPLATE, d, work.Memory(''))
        self.assertIsInstance(e, work.Problem); self.assertEqual(work.explain(e), 'This file is not there any more:\n' + p)
        with open(p, 'wb') as f: f.write(b'x' * 99)
        e, _ = self.fault('read', p, work.TEMPLATE, d, work.Memory('')); self.assertIsInstance(e, work.OmfError); self.assertIn('not an OMF file', work.explain(e)); self.assertEqual(os.listdir(d), ['a.omf'])

    def test_a_fault_says_where(self):
        e, text = self.fault('digits', 1); self.assertIsInstance(e, TypeError); self.assertIsNone(work.explain(e)); self.assertIn('in alone', text)          # for "last fault.txt"
        e, _ = self.fault('no such name'); self.assertIsInstance(e, AttributeError)

    def test_it_is_stopped(self):
        """Closing the window ends the second program, and nobody waits for it"""
        if not os.path.exists(SRC): self.skipTest('Episode is not here')
        got = []; out = []
        def go():
            try: beside.call('read', SRC, work.TEMPLATE, tempfile.gettempdir(), work.Memory(''), say=lambda *x: None, began=got.append)
            except RuntimeError as e: out.append(str(e))
        t = threading.Thread(target=go); t.start(); end = time.time() + 20
        while not got and time.time() < end: time.sleep(.01)
        time.sleep(.5); got[0].kill(); t.join(5); self.assertFalse(t.is_alive()); self.assertIn('stopped', out[0])

    def test_it_ends_with_the_window(self):
        """Also when the window crashes"""
        code = 'import sys, os, threading, time; sys.path.insert(0, %r); import beside, work\nthreading.Thread(target=lambda: beside.call("read", %r, work.TEMPLATE, None, work.Memory(""), say=print, began=lambda p: print(p.pid, flush=True)), daemon=True).start(); time.sleep(1.5); os._exit(3)' % (beside.HERE, SRC)
        if not os.path.exists(SRC): self.skipTest('Episode is not here')
        r = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, timeout=60); self.assertEqual(r.returncode, 3); pid = r.stdout.split()[0]; end = time.time() + 5
        alive = lambda: pid in subprocess.run(['tasklist', '/fi', 'PID eq ' + pid, '/fo', 'csv', '/nh'], capture_output=True, text=True).stdout
        while alive() and time.time() < end: time.sleep(.1)
        self.assertFalse(alive())

    def test_the_same_job_and_no_bar_goes_back(self):
        if not os.path.exists(HB): self.skipTest('Documentary is not here')
        said = []; d = tempfile.mkdtemp(); a = beside.call('read', HB, work.TEMPLATE, d, work.Memory(''), say=lambda *x: said.append(x)); b = work.prepare(HB, temp=d)
        self.assertEqual(work.sort_omf.sort(a), work.sort_omf.sort(b)); self.assertEqual((a.gone, a.look, a.flat, a.notes, a.stamp, a.scenes), (b.gone, b.look, b.flat, b.notes, b.stamp, b.scenes))
        self.assertEqual([s[0] for s in said], sorted(s[0] for s in said)); self.assertEqual({s[0] for s in said}, set(range(8)))
        for n in range(8): l = [s[1] for s in said if s[0] == n and s[1] is not None]; self.assertEqual(l, sorted(l))

    def test_a_bar_never_goes_back(self):
        """User, 30 Dec 2026: "it even restarted" """
        l = []; say = work.forward(lambda *x: l.append(x)); say(0); say(0, .5, 'Taking the sound out'); say(0); say(0, .2); say(0, .9); say(1, 0); say(1, 0, 'x'); say(1, .3); say(2)
        self.assertEqual(l, [(0, None, ''), (0, .5, 'Taking the sound out'), (0, .5, ''), (0, .5, ''), (0, .9, ''), (1, 0, ''), (1, 0, 'x'), (1, .3, ''), (2, None, '')])


if __name__ == '__main__': unittest.main()
