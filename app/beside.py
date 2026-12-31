"""Long work in a second program beside the window (User, 30 Dec 2026: "it stutters a lot on "reading the file" ... can it be smooth everytime?").
In one Python only one thing runs at a time, so work in a thread always takes turns with the loading bars. A second program has a Python of its own, and the window never waits for it.
The window calls call(). The second program is this same file, see alone(): it gets the name of a function in work.py, and gives back what that function says and returns."""
import ctypes, os, pickle, subprocess, sys, threading, time, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
OFTEN = .03          # seconds between two reports to the window
FLAGS = getattr(subprocess, 'CREATE_NO_WINDOW', 0) | getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0)          # the window comes first


class There(Exception):
    """Where in the second program it went wrong, for "last fault.txt" """


def call(name, *args, say, began=lambda p: None, **more):
    """work.<name>(*args, say=say, **more) in the second program -> what it returns; what it raises is raised here. Runs in a thread of the window. began(p): the program, so that the window can stop it"""
    p = subprocess.Popen([sys.executable, os.path.abspath(__file__), str(os.getpid())], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=FLAGS); end = None
    try:
        began(p)
        try: pickle.dump((name, args, more), p.stdin, -1); p.stdin.close()
        except OSError: pass          # it stopped already; told below
        while end is None:
            kind, x = pickle.load(p.stdout)
            if kind == 'say': say(*x)
            else: end = kind, x
    except (EOFError, pickle.UnpicklingError): pass
    finally:
        if end is None: p.kill()
        p.stdout.close(); p.wait()
    if end is None: raise RuntimeError('the second program stopped (%s) in %s' % (p.returncode, name))
    if end[0] == 'result': return end[1]
    e, trace = end[1]; raise (e or RuntimeError('fault in the second program')) from There(trace)


def with_window(pid):
    """Ends this program as soon as the window is gone, also after a crash of the window"""
    k = ctypes.WinDLL('kernel32'); k.OpenProcess.restype = ctypes.c_void_p; k.WaitForSingleObject.argtypes = ctypes.c_void_p, ctypes.c_uint; h = k.OpenProcess(0x100000, 0, pid)
    if not h or k.WaitForSingleObject(h, 0xFFFFFFFF) == 0: os._exit(1)


def alone():
    out = os.fdopen(os.dup(1), 'wb'); sys.stdout = sys.stderr = open(os.devnull, 'w')          # nothing else may write between the reports
    threading.Thread(target=with_window, args=(int(sys.argv[1]),), daemon=True).start(); lock = threading.Lock(); last = [0, None]
    def send(kind, x):
        b = pickle.dumps((kind, x), -1)
        with lock: out.write(b); out.flush()
    def say(*x):
        now = time.monotonic()
        if now - last[0] >= OFTEN or len(x) > 1 and x[0] != last[1]: last[:] = now, x[0]; send('say', x)          # a new step is always told
    try:
        sys.path.insert(0, HERE); import work
        name, args, more = pickle.load(sys.stdin.buffer); send('result', getattr(work, name)(*args, say=say, **more))
    except BaseException as e:
        try: pickle.loads(pickle.dumps(e, -1))
        except Exception: e = RuntimeError('%s: %s' % (type(e).__name__, e))
        send('fault', (e, traceback.format_exc()))


if __name__ == '__main__': alone()
