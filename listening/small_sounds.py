"""Small sounds on the microphones: uhm, yes, a laugh. Only reads, only the standard library, no speech model.

    small_sounds(moments, audio, say=None) -> [Found(clip, start, end, word, sure)], sorted by start
        moments: lists of clips (formats/timeline.read_timeline), each list = the dialogue microphones of one recording that play at the same time;
            one source track = one microphone. Mix pairs, copies and flat clips must be out already. audio: remove_list.Audio or app/sounds.Sounds, 48000 Hz.
        start, end: timeline samples inside the clip. word: 'uhm', 'yes', 'laugh', or 'sound'. sure: 0 to 1, how sure it is that somebody at THIS microphone
            made a small sound. The word is a guess from pitch and rhythm: 'yes' is any short word, 'sound' also a short sentence. Nobody has listened yet.
        say(part): how much is done, 0 to 1, several times a second. When it raises an error the work stops (for a cancel button).

How: 1. The level of every microphone, every 0.02 s. From its loud moments we learn how much of each microphone leaks into the others. What is louder than
that leak and than the own noise is an own sound. 2. Own sounds that stand alone and are short stay; longer ones are normal talking. 3. A voice reaches its
own microphone first: what comes later than on another microphone goes. 4. Pitch, length and rhythm give the word.
Three helpers (this file, started again) share the work; when they cannot start, it is done here, slower.
Weak points: whispers and knocks are only 'sound'. A small sound at the same time as a louder voice nearby is missed, and so is one inside the own talking.
With one microphone there is nothing to compare: any short voice counts. A clip that cannot be read is left out.
Measured 30 Dec 2026: the user's own edit of Episode kept 5 to 10% of the finds with sure up to 0.2 and about 45% of those from 0.75, on the same microphone. Test words mixed into
quiet places of Podcast V2 and Episode, nearly all while others talk: 32 of 60 found down to 12 dB under normal talking, 2 of 20 at 18 dB under it.
"""
import array, math, os, pickle, queue, struct, subprocess, sys, threading
from collections import namedtuple
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path: sys.path.insert(0, HERE)
Found = namedtuple('Found', 'clip start end word sure')
HELPERS = 3
IN, RATE, HOP = 48000, 8000, 960           # samples per second in the file and here; 0.02 s
READ = 30 * IN
NONE = -120.0
OWN = 5.0                                  # dB over the leak and the noise
CAP = -5.0                                 # a leak stronger than this: that other microphone is not where the sound comes from
JOIN, ALONE = 15, 30                       # frames: a pause inside one sound, and the quiet needed around it
SHORTEST, LONGEST = 6, 125                 # frames: 0.12 to 2.5 s
AIR = 5                                    # frames added on both sides
FAR, EARLY = 120, 8                        # 1/8000 s: 5 m of air, 0.3 m of air
BAD = OSError, ValueError, ArithmeticError, IndexError, MemoryError, struct.error


# ---- sound -> levels

def _down(d, block):
    """bytes of 48000 Hz -> list of 8000 Hz (sums of six)"""
    n = len(d) // block // 6 * 6; x = bytearray(4 * n)
    for i in range(block): x[4 - block + i::4] = d[i:n * block:block]
    v = array.array('i'); v.frombytes(x); return list(map(sum, zip(v[0::6], v[1::6], v[2::6], v[3::6], v[4::6], v[5::6])))


def _levels(audio, wav, a, b):
    """dB around 1000 Hz, every 0.02 s"""
    block = audio.head(wav)[0]; out = []; s = 1 / (6 * 2 ** 31)
    for p in range(a, b, READ):
        y = [t * s for t in _down(audio.raw(wav, p, min(b, p + READ)), block)]
        for i in range(0, len(y) - 159, 160):
            z = y[i:i + 160]; e = 2 * (math.sumprod(z, z) - math.sumprod(z[4:], z[:-4])) - math.sumprod(z[:4], z[:4]) - math.sumprod(z[-4:], z[-4:])
            out.append(10 * math.log10(max(e, 0) / 320 + 1e-12))
    return out


def _quant(x, q): x = sorted(x); return x[min(len(x) - 1, int(q * len(x)))] if x else NONE


def _smooth(x):
    p = [10 ** (v / 10) for v in x]; p = [p[0], *p, p[-1]] if p else p
    return [10 * math.log10((a + b + c) / 3) for a, b, c in zip(p, p[1:], p[2:])]


# ---- one moment

def _own(L):
    """L: {microphone: levels}, all equally long. -> {microphone: dB over its noise and over what leaks in from the others}"""
    noise = {t: _quant([x for x in l if x > NONE + 1], .1) for t, l in L.items()}; leak = {}; out = {}
    for j, l in L.items():
        g = max(_quant([v for v in l if v > noise[j] + 10], .7), noise[j] + 12); I = [i for i, v in enumerate(l) if v >= g]
        for k, m in L.items():
            if k != j: r = [m[i] - l[i] for i in I if m[i] > NONE + 1]; leak[k, j] = _quant(r, .15) if len(r) >= 10 else -30.0
    for t, l in L.items():
        top = [noise[t]] * len(l)
        for j, m in L.items():
            if j != t and leak[t, j] < CAP: a = leak[t, j]; top = [x if x > y + a else y + a for x, y in zip(top, m)]
        out[t] = [v - x for v, x in zip(l, top)]
    return out


def _alone(e):
    """Short own sounds with quiet around them -> [(first frame, last frame + 1)]"""
    runs = []
    for i, v in enumerate(e):
        if v > OWN:
            if runs and i - runs[-1][1] <= JOIN: runs[-1][1] = i + 1; runs[-1][2] += 1
            else: runs.append([i, i + 1, 1])
    runs = [r for r in runs if r[2] >= 3]; out = []
    for k, (a, b, n) in enumerate(runs):
        if SHORTEST <= b - a <= LONGEST and n >= SHORTEST and (not k or a - runs[k - 1][1] >= ALONE) and (k + 1 == len(runs) or runs[k + 1][0] - b >= ALONE): out.append((a, b))
    return out


def _part(audio, c, a, b):
    """What the clip plays from a to b on the timeline, 8000 Hz"""
    s = c.wav_start - c.start; return _down(audio.raw(c.wav, s + a, s + b), audio.head(c.wav)[0])


def _lag(x, y):
    """(how alike, how much later y is than x in 1/8000 s); x and y with the high notes lifted"""
    x = [p - .95 * q for p, q in zip(x[1:], x)]; y = [p - .95 * q for p, q in zip(y[1:], y)]; n = min(len(x), len(y)) - 2 * FAR
    if n < 400: return 0.0, 0
    m = x[FAR:FAR + n]; s = math.sqrt(math.sumprod(m, m) * math.sumprod(y, y) * n / len(y))
    if not s: return 0.0, 0
    r = [abs(math.sumprod(m, y[FAR + l:FAR + l + n])) / s for l in range(-FAR, FAR + 1)]; k = max(range(len(r)), key=r.__getitem__); return r[k], k - FAR


def _shape(x):
    """Per 0.02 s: (dB, pitch or 0, how regular, colour). Colour: how alike neighbours are, 1 step to 6 steps away"""
    a = .94; p = q = 0.0; y = []
    for v in x: q = a * (q + v - p); p = v; y.append(q)          # without what is under 80 Hz
    out = []
    for i in range(0, len(y) - 479, 160):
        z = y[i:i + 320]; e = math.sumprod(z, z)
        if e < 1: out.append((NONE, 0, 0.0, (0.0,) * 6)); continue
        best = 0.0; R = []
        for l in range(18, 116): w = y[i + l:i + l + 320]; R.append(math.sumprod(z, w[:320] + [0.0] * (320 - len(w))) / math.sqrt(e * max(1.0, math.sumprod(w, w))))
        best = max(R); k = next(j for j, r in enumerate(R) if r >= best - .12 * abs(best) and (not j or R[j - 1] <= r) and (j + 1 == len(R) or R[j + 1] <= r))
        out.append((10 * math.log10(e / 320 / (6 * 2 ** 31) ** 2 + 1e-12), RATE / (18 + k) if 0 < k < 97 else 0, best, tuple(math.sumprod(z[l:], z[:-l]) / e for l in range(1, 7))))
    return out


def _word(S):
    """The shape of a sound -> (word, facts)"""
    top = max(s[0] for s in S); n = len(S); near = lambda i: range(max(0, i - 1), min(n, i + 2)); mean = lambda x: sum(x) / len(x)
    loud = [i for i in range(n) if S[i][0] > top - 15]; voice = [i for i in loud if S[i][1] and S[i][2] > .6]; core = [i for i in voice if S[i][0] > top - 10]
    l = [mean([S[j][0] for j in near(i)]) for i in range(n)]; hills = []; low = l[0]; high = None          # hills at least 4 dB high
    for i, v in enumerate(l):
        if high is None:
            low = min(low, v)
            if v > low + 4 and v > top - 14: high = v, i
        elif v > high[0]: high = v, i
        elif v < high[0] - 4: hills.append(high[1]); high = None; low = v
    if high: hills.append(high[1])
    colour = [[mean([S[j][3][k] for j in near(i)]) for k in range(6)] for i in hills]; steps = [q - p for p, q in zip(hills, hills[1:])]
    repeats = len(hills) >= 3 and all(5 <= s <= 20 for s in steps) and max(steps) <= 2 * min(steps) and mean([math.dist(p, q) for i, p in enumerate(colour) for q in colour[:i]]) < .35
    middle = [sorted(S[i][3][k] for i in core)[len(core) // 2] for k in range(6)] if core else None; moves = mean([math.dist(S[i][3], middle) for i in core]) if core else 1.0
    part = len(voice) / len(loud); long = loud[-1] - loud[0] + 1
    if part < .4 or len(core) < 4: w = 'sound'
    elif repeats: w = 'laugh'                                  # the same vowel again and again
    elif len(hills) < 2 and moves < .3: w = 'uhm'              # one vowel that stands still
    elif len(hills) < 3 and long <= 35: w = 'yes'              # any short word
    else: w = 'sound'
    return w, dict(part=part, long=long, hills=len(hills), moves=moves, bright=1 - mean([S[i][3][0] for i in loud]))


def _moment(clips, audio, facts=False, tick=lambda part: None):
    a0 = min(c.start for c in clips); n = (max(c.end for c in clips) - a0) // HOP + 1; L = {}; use = []; C = []; out = []; taken = []
    for k, c in enumerate(clips):
        tick(.7 * k / len(clips))
        try: l = _levels(audio, c.wav, c.wav_start, c.wav_start + c.end - c.start)
        except BAD: continue
        m = L.setdefault(c.track, [NONE] * n); i = (c.start - a0) // HOP; l = l[:n - i]; m[i:i + len(l)] = l; use.append(c)
    L = {t: _smooth(l) for t, l in L.items()}
    E = _own(L)
    for t, e in E.items():
        for a, b in _alone(e):
            c = next((c for c in use if c.track == t and c.start <= a0 + a * HOP and a0 + b * HOP <= c.end + HOP), None)
            if c: C.append((sum(sorted(e[a:b])[-6:]) / 6, t, a, b, c))
    for over, t, a, b, c in sorted(C, key=lambda x: -x[0]):
        try:
            p, q = max(c.start, a0 + (a - AIR) * HOP), min(c.end, a0 + (b + AIR) * HOP); e = [max(0.0, x) for x in E[t][max(0, a - 12):b + 13]]; top = max(range(a, b), key=lambda i: (sum(e[max(0, i - a):i - a + 25]), L[t][i])); u, v = max(p, a0 + (top - 12) * HOP), min(q, a0 + (top + 13) * HOP)
            others = sorted((o for o in use if o.track != t and o.start <= u and o.end >= v and max(L[o.track][top - 5:top + 6]) > L[t][top] - 25), key=lambda o: -L[o.track][top])[:3]
            x = _part(audio, c, u, v); lags = {o.id: _lag(x, _part(audio, o, u, v)) for o in others}
            if any(r >= .4 and k < -EARLY for r, k in lags.values()) and over < 20: continue                       # it comes from another microphone
            double = [o for o, y, z in taken if o.track != t and y < b and a < z]                                   # the same sound, closer to another microphone?
            if any((lags.get(o.id) or _lag(x, _part(audio, o, u, v)))[0] >= .3 for o in double if o.start <= u and o.end >= v): continue
            S = _shape(_part(audio, c, p, q))
            if not S: continue
            w, f = _word(S)
        except BAD: continue
        first = [(k, r) for r, k in lags.values() if r > .15]; k, r = min(first) if first else (None, 0.0); taken.append((c, a, b)); f.update(over=over, lag=k, alike=r, mics=len(L), level=max(L[t][a:b]))
        out.append((Found(c, p, q, w, _sure(f)), f))
    return out if facts else [f for f, x in out]


def _sure(f):
    """Counted on Episode: what the user kept on the same microphone depends most on a clear pitch, then on who hears it first"""
    s = .75 if f['part'] >= .7 else .4 if f['part'] >= .4 else .2
    if f['over'] >= 17: s += .1
    if f['lag'] is not None and f['lag'] < -EARLY and f['over'] < 20: s -= .3        # weakly like something that another microphone heard earlier
    if f['bright'] > .4: s -= .1                                                     # cloth, clicks, hiss
    return round(min(.95, max(.05, s)), 2)


# ---- all moments

def _size(m): return sum(c.end - c.start for c in m) or 1


def _work(m, audio, facts, tick): return [(m.index(f.clip), *f[1:], x) if facts else (m.index(f.clip), *f[1:]) for f, x in _moment(m, audio, True, tick)]


def _helper():
    """The other side of _run(): moments come in, (None, part) and at the end (True, answer) go out"""
    i, o = sys.stdin.buffer, sys.stdout.buffer; sys.stdout = sys.stderr; paths = pickle.load(i); sys.path[:] = paths + [p for p in sys.path if p not in paths]; audio = pickle.load(i); facts = pickle.load(i)
    def send(*x): pickle.dump(x, o); o.flush()
    while True:
        try: m = pickle.load(i)
        except EOFError: return
        send(True, _work(m, audio, facts, lambda part: send(None, part)))


def _run(moments, audio, say, helpers, facts=False):
    work = queue.SimpleQueue(); news = queue.SimpleQueue(); todo = sorted(range(len(moments)), key=lambda i: -_size(moments[i])); pipes = []; stop = threading.Event(); out = {}; total = sum(map(_size, moments)) or 1; done = {}; shown = 0.0
    for i in todo: work.put(i)
    def told():
        nonlocal shown
        shown = max(shown, min(1.0, sum(_size(moments[i]) * x for i, x in done.items()) / total))
        if say: say(shown)
    def drive(p):
        try:
            for x in (sys.path[:], audio, facts): pickle.dump(x, p.stdin)
            while not stop.is_set():
                try: i = work.get_nowait()
                except queue.Empty: break
                pickle.dump(moments[i], p.stdin); p.stdin.flush(); end = None
                while not end: end, x = pickle.load(p.stdout); news.put((i, end, x))
        except Exception: pass                 # this helper is gone; what it did not finish is done below
        finally: news.put(None)
    try:
        quiet = {'creationflags': subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS} if os.name == 'nt' else {}
        for _ in range(min(helpers, len(moments))):
            try: p = subprocess.Popen([sys.executable, os.path.abspath(__file__), '--helper'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **quiet)
            except OSError: break
            thread = threading.Thread(target=drive, args=(p,), daemon=True); thread.start(); pipes.append((p, thread))
        alive = len(pipes)
        while alive:
            try: r = news.get(timeout=.3)
            except queue.Empty: told(); continue            # also when nothing is new, so that a cancel never waits
            if r is None: alive -= 1; continue
            i, end, x = r; done[i] = 1 if end else x; told()
            if end: out[i] = x
        for i in todo:
            if i not in out:
                def tick(x): done[i] = x; told()
                out[i] = _work(moments[i], audio, facts, tick); tick(1)
    finally:
        stop.set()
        for p, _ in pipes: p.kill()
        for p, thread in pipes:
            p.wait(); thread.join(); p.stdout.close()
            try: p.stdin.close()
            except OSError: pass
    return out


def small_sounds(moments, audio, say=None):
    moments = [list(m) for m in moments if m]; out = _run(moments, audio, say, HELPERS)
    return sorted((Found(moments[i][k], *f) for i, l in out.items() for k, *f in l), key=lambda f: (f.start, f.end, f.clip.track))


if __name__ == '__main__' and sys.argv[1:] == ['--helper']: _helper()
