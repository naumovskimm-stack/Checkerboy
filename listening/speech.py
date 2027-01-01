"""Does somebody speak in a clip? Made for body-cam sound. Only reads, only the standard library, no speech model.

    dialogue(clips, audio, say=lambda i, n: None) -> {clip.id: ('yes' | 'no' | 'unsure', reason)}
        clips: from formats/timeline.read_timeline. audio: remove_list.Audio(folder), mono 48000 Hz files (the rate is not checked).
        say(done, all) is called once after every clip. When it raises an error, the work stops (for a cancel button).

How: a voice has a pitch between 70 and 430 Hz that moves, while the colour of the sound changes with every syllable. Beeps and held
notes stand still in pitch or in colour, steps, clicks and wind have no pitch. Every 0.016 s the pitch is measured, and pieces that belong together are linked.
Their length and clearness give a score; the best 6 seconds of a clip count. Only what the clip plays is judged, 8 seconds of the file
on both sides are used to learn the noise.
The two sides of a stereo pair (Audio 1_L and Audio 1_R, same time, same place in the file) get one answer: the one closest to speech.

'unsure' also for what can not be read, is too short, or goes past the end of its file without clear speech before it.
Weak points: whispering has no pitch, so it can be a 'no'. Singing, melodies and some electronic sounds can be a 'yes'. Very faint voices can be missed.
The limits below were measured on Documentary and on named effects, music and microphones of other projects (27 Dec 2026). Nobody listened to the clips.
"""
import cmath, math, re, statistics
YES, MAYBE = 4.0, 0.7         # score in 6 seconds
SHORT, WORD = 0.15, 0.5       # seconds; under SHORT nothing can be told, under WORD never a 'no': one short word is easily missed
SILENT = 10 ** (-65 / 20)     # the same limit as for flat clips
IN, RATE = 48000, 8000
N, HOP = 512, 128             # 0.064 s, 0.016 s
BLOCK, OVER, AROUND = 6 * IN, IN // 4, 8 * IN
LOW, HIGH = 6, 205            # places in the spectrum: 95 to 3200 Hz
LAG0, LAG1 = 16, 115          # 500 to 70 Hz
RANK = {'no': 0, 'unsure': 1, 'yes': 2}

_TURN = {n: [cmath.exp(-2j * math.pi * k / n) for k in range(n // 2)] for n in (2 ** i for i in range(1, 10))}
_WINDOW = [.5 - .5 * math.cos(2 * math.pi * (i + .5) / N) for i in range(N)]
TAPS = 95
_FILTER = [(math.sin(2 * math.pi * 3700 / IN * x) / (math.pi * x) if x else 2 * 3700 / IN) * (.54 + .46 * math.cos(2 * math.pi * x / TAPS)) for x in range(-(TAPS // 2), TAPS // 2 + 1)]
_edges = [round(150 * 2 ** (i * .27) / RATE * N) for i in range(16)]
BANDS = [(a, max(b, a + 1)) for a, b in zip(_edges, _edges[1:])]          # 150 to 2500 Hz, about 4 per octave


# ---- sound -> spectra

def _fft(x):
    n = len(x)
    if n == 1: return x
    a = _fft(x[::2]); t = [p * q for p, q in zip(_TURN[n], _fft(x[1::2]))]
    return [p + q for p, q in zip(a, t)] + [p - q for p, q in zip(a, t)]


def _down(v):
    """48000 -> 8000 Hz, without what is under 80 Hz"""
    pad = [0.0] * (TAPS // 2); v = pad + list(v) + pad; y = [math.sumprod(_FILTER, v[i:i + TAPS]) for i in range(0, len(v) - TAPS + 1, 6)]; a = math.exp(-2 * math.pi * 80 / RATE)
    for _ in range(2):
        p = q = 0.0; out = []
        for x in y: q = a * (q + x - p); p = x; out.append(q)
        y = out
    return y


def _spectra(y, hop=HOP):
    """Energy of 257 frequencies for every moment. Two moments share one transform, that is twice as fast."""
    at = list(range(0, max(1, len(y) - N + 1), hop)); y = y + [0.0] * N; out = []
    for i in range(0, len(at), 2):
        a, b = at[i], at[min(i + 1, len(at) - 1)]; X = _fft([complex(p * w, q * w) for p, q, w in zip(y[a:a + N], y[b:b + N], _WINDOW)]); P = []; Q = []
        for k in range(N // 2 + 1): z = X[k]; m = X[-k % N].conjugate(); u = z + m; v = z - m; P.append((u.real ** 2 + u.imag ** 2) / 4); Q.append((v.real ** 2 + v.imag ** 2) / 4)
        out.append(P)
        if i + 1 < len(at): out.append(Q)
    return out


def _bands(P): return [10 * math.log10(sum(P[a:b]) / (b - a) + 1e-13) for a, b in BANDS]


def _noise(audio, wav, a, b, own):
    """The quiet fifth of the moments in and around the clip"""
    S = own[::5]; long = TAPS + 6 * N; n = audio.length(wav); near = []
    for x in [*range(a - 16000, a - AROUND - 1, -16000), *range(b, b + AROUND, 16000)]:
        if 0 <= x and x + long <= n: near += _spectra(_down(audio.values(wav, x, x + long))[:N])
    S = [P for P in S + near if sum(P) > 1e-11] or S; S.sort(key=lambda P: sum(P[10:230])); q = max(1, len(S) // 5); m = [sum(P[k] for P in S[:q]) / q for k in range(N // 2 + 1)]
    return [sum(m[max(0, k - 4):k + 5]) / len(m[max(0, k - 4):k + 5]) for k in range(N // 2 + 1)]


# ---- spectra -> pitch

def _regular(P, noise):
    """How strongly the sound repeats itself, for every pitch from 500 down to 70 Hz (1 = exactly). [] = nothing there"""
    A = [math.sqrt(max(0.0, p - f)) for p, f in zip(P, noise)]; c = [0.0]; W = [0.0] * N
    for a in A: c.append(c[-1] + a)
    for k in range(LOW, HIGH):
        a = max(LOW, k - 13); b = min(HIGH, k + 14); m = (c[b] - c[a]) / (b - a)
        if m: W[k] = W[N - k] = min(max(0.0, A[k] / m - 1), 3.0)
    if not any(W): return []
    R = _fft([complex(x) for x in W]); return [z.real / R[0].real for z in R[LAG0 - 1:LAG1 + 2]]


def _candidates(F, wide):
    """Up to 4 pitches per moment: (clearness, Hz). Averaged over `wide` moments on both sides, so that noise goes away."""
    out = []
    for i in range(len(F)):
        X = [f[0] for f in F[max(0, i - wide):i + wide + 1] if f[0]]; R = [sum(x) / len(X) for x in zip(*X)]; C = []
        for j in range(1, len(R) - 1):
            a, b, d = R[j - 1:j + 2]
            if b >= a and b > d and b > .1: C.append((b, RATE / (LAG0 - 1 + j + .5 * (a - d) / (a - 2 * b + d))))
        out.append(sorted(C, reverse=True)[:4])
    return out


def _paths(F, C, base):
    """Links the pitches of moments that follow each other -> [[(moment, Hz, clearness), ...], ...], best first, no moment twice"""
    T = []; before = []
    for f, c in zip(F, C):
        now = []
        for r, hz in (c if sum(f[1]) / len(f[1]) > 2.5 else ()):          # at least 2.5 dB over the noise
            best = 0.0; back = None
            for j, (score, _, h, _) in enumerate(before):
                jump = abs(math.log2(hz / h)) * 12
                if jump < 1.6 and score - .08 * jump > best: best = score - .08 * jump; back = j
            now.append((best + r - base, back, hz, r))
        T.append(now); before = now
    used = set(); out = []
    for score, i, j in sorted(((-x[0], i, j) for i, t in enumerate(T) for j, x in enumerate(t) if x[0] >= .25)):
        path = []
        while j is not None and i not in used and T[i][j][0] > 0: path.append((i, T[i][j][2], T[i][j][3])); j = T[i][j][1]; i -= 1
        if len(path) >= 4: out.append(path[::-1]); used.update(p[0] for p in path)
    return out


def _voice(F, path):
    """Does this path move like a voice, and not like a beep or a held note? 1 = yes, 0 = no, 0.5 = could be"""
    I = [p[0] for p in path]; f = [12 * math.log2(p[1] / 100) for p in path]; f = [statistics.median(f[max(0, i - 1):i + 2]) for i in range(len(f))]
    if not 70 < statistics.median(p[1] for p in path) < 430: return 0
    if statistics.median(F[i][3] for i in I) >= .5: return 0                    # one single tone
    E = [F[i][2] for i in I]; E = [[x - sum(e) / len(e) for x in e] for e in E]
    colour = statistics.mean(math.sqrt(sum((p - q) ** 2 for p, q in zip(a, b)) / len(a)) for a, b in zip(E, E[3:])); still = 1.0
    if len(f) >= 10: still = statistics.median(abs(a - b) for a, b in zip(f, f[2:]))
    if still < .012 or colour < 3.9: return 0                                   # a beep, a held note, wind
    return 1 if colour > (4.7 if still < .05 else 4.2) else .5                  # a deep calm voice stands nearly still, but its colour changes a lot


def _score(audio, wav, a, b):
    S = _spectra(_down(audio.values(wav, a, b))); noise = _noise(audio, wav, a, b, S); low = _bands(noise); F = []
    for P in S: B = _bands(P); F.append((_regular(P, noise), [max(0.0, p - q) for p, q in zip(B, low)], B, max(P[LOW:HIGH]) / (sum(P[LOW:HIGH]) + 1e-15)))
    best = 0.0
    for wide, base in ((2, .2), (3, .17)):
        sure = maybe = 0.0
        for path in _paths(F, _candidates(F, wide), base):
            v = _voice(F, path); x = sum(p[2] - base for p in path)
            if v == 1: sure += x
            elif v: maybe += x / 2
        best = max(best, sure, min(sure + maybe, YES - .1))                     # doubtful pieces alone are never a 'yes'
        if best >= YES: break
    return best


# ---- answers

def _judge(c, audio):
    a = c.wav_start; b = a + c.end - c.start; n = audio.length(c.wav); end = min(b, n)
    if a < 0 or end <= a: return 'unsure', 'the clip plays a place that is not in its sound file'
    if (end - a) < SHORT * IN: return 'unsure', 'too short to tell'
    best = peak = 0.0; x = a
    while True:
        y = end if end - x < BLOCK + IN else x + BLOCK          # no tiny piece at the end
        top = max(map(abs, audio.values(c.wav, x, y))); peak = max(peak, top)
        if top >= SILENT: best = max(best, _score(audio, c.wav, x, y))
        if best >= YES: return 'yes', 'a voice with changing pitch'
        if y == end: break
        x = y - OVER
    if end < b: return 'unsure', 'part of the sound file is missing'
    if peak < SILENT: return 'no', 'no sound, or barely any'
    if best >= MAYBE: return 'unsure', 'something that could be a voice, but weak or short'
    if end - a < WORD * IN: return 'unsure', 'too short to be sure'
    return 'no', 'no voice found'


def _side(c):
    """Same for the left and the right clip of a stereo pair"""
    m = re.fullmatch(r'(.*)_[LR]\s*', c.track); return (m[1], c.name, c.start, c.end, c.wav_start) if m else c.id


def dialogue(clips, audio, say=lambda i, n: None):
    clips = list(clips); found = {}; done = {}
    for i, c in enumerate(clips, 1):
        k = _side(c)
        if found.get(k, ('',))[0] != 'yes':
            try: new = _judge(c, audio)
            except (OSError, ValueError, ArithmeticError, IndexError, MemoryError): new = 'unsure', 'the sound file is missing, damaged or of another kind'
            if k not in found or RANK[new[0]] > RANK[found[k][0]]: found[k] = new
        done[c.id] = k; say(i, len(clips))
    return {i: found[k] for i, k in done.items()}
