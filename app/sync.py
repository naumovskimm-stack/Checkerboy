"""Finds where a video starts on the timeline of the OMF.

The editor's video holds the editor's own sound mix, and the OMF holds the same sounds as clips. So the loud places of the clips
are looked for in the sound of the video: first the rough shape of 10 seconds, then the wave itself. Many places have to give the same answer.
"start" is always the place of the first picture on the timeline, in samples of 48000 Hz; it is below 0 when the video starts before the OMF.
"""
import array, math, os, re, subprocess, sys
from collections import namedtuple
HERE = os.path.dirname(os.path.abspath(__file__))
for p in ('listening',):
    if (p := os.path.join(os.path.dirname(HERE), p)) not in sys.path and os.path.isdir(p): sys.path.insert(0, p)
from convert import QUIET, find_ffmpeg

RATE = 48000; LOW = 8000; STEP = RATE // LOW      # the sounds are compared at 8000 Hz: 320 numbers for one picture
BLOCK = 320; LONG = 10 * LOW // BLOCK             # the rough shape: 25 numbers a second, 10 seconds
WAVE = 2 * LOW                                    # the wave itself: 2 seconds
SURE = 0.3                                        # how alike the waves have to be: 0.46 to 0.99 at the right place of the user's two projects, 0.08 at the most in a wrong video
Found = namedtuple('Found', 'start places tried others')      # others: [(place, start)] sure too, but with another start


def video_sound(path, stop=lambda: False, say=lambda t: None, length=0):
    """The whole sound of a video, one channel, 8000 Hz. The first number belongs to the first picture. Empty when it has no sound."""
    call = [find_ffmpeg(), '-v', 'error', '-nostdin', '-protocol_whitelist', 'file,crypto,data', '-i', 'file:' + path, '-map', '0:a:0?', '-vn', '-sn', '-dn', '-ac', '1', '-af', 'aresample=%d:async=1:first_pts=0' % LOW, '-f', 's16le', '-']
    p = subprocess.Popen(call, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **QUIET); out = bytearray()
    try:
        while d := p.stdout.read(1 << 20):
            out += d
            if stop(): p.kill(); break
            if length: say(min(1, len(out) / 2 / LOW / length))
    finally: p.stdout.close(); p.wait()
    v = array.array('h'); v.frombytes(bytes(out[:len(out) // 2 * 2])); return v


def shape(v):
    """How much louder or quieter it gets every 1/25 second, on a scale like the ear. (Louder and quieter tell the places apart much better than the loudness itself.)"""
    e = [math.log10(.01 + math.sumprod(x, x) / BLOCK) for x in (v[i:i + BLOCK] for i in range(0, len(v) - BLOCK + 1, BLOCK))]; return [b - a for a, b in zip(e, e[1:])]


class Timeline:
    """What all the clips play together, at 8000 Hz"""
    def __init__(self, clips, audio): self.clips = sorted(clips, key=lambda c: c.start); self.audio = audio; self.bad = set()
    def values(self, a, n):
        """n numbers from sample a on"""
        out = [0.0] * n; b = a + n * STEP; seen = set()
        for c in self.clips:
            if c.start >= b: break
            if c.end <= a or c.wav in self.bad: continue
            lo = max(0, -(-(c.start - a) // STEP)); hi = min(n, (c.end - a) // STEP); at = c.wav_start + a + lo * STEP - c.start
            if hi <= lo or (c.wav, at) in seen: continue
            seen.add((c.wav, at))
            try: v = self.audio.values(c.wav, at, at + (hi - lo) * STEP)
            except (OSError, ValueError): self.bad.add(c.wav); continue
            parts = [v[i::STEP] for i in range(STEP)]; out[lo:hi] = map(math.fsum, zip(out[lo:hi], *parts))
        return [x / STEP for x in out]


def _likeness(small, big, lags):
    """[(how alike -1 to 1, lag)] of small against every place of big"""
    n = len(small); m = math.fsum(small) / n; small = [x - m for x in small]; e = math.sumprod(small, small); out = []
    if not e: return out
    add = [0.0]; sq = [0.0]; lo, hi = lags.start, lags.stop; part = big[lo:hi + n]
    for x in part: add.append(add[-1] + x); sq.append(sq[-1] + x * x)
    for i in range(hi - lo):
        x = part[i:i + n]
        if len(x) < n: break
        s = add[i + n] - add[i]; f = sq[i + n] - sq[i] - s * s / n
        if f > 1e-9 * n: out.append((math.sumprod(small, x) / math.sqrt(e * f), lo + i))
    return out


def sharp(v):
    """Turns down the low rumble, so that two waves fit at one place only"""
    return [b - .95 * a for a, b in zip(v, v[1:])]


def _loud(v):
    """Start of the 2 seconds with the most going on"""
    n = WAVE // BLOCK; e = [math.sumprod(x, x) for x in (v[i:i + BLOCK] for i in range(0, len(v) - BLOCK + 1, BLOCK))]
    return max(range(len(e) - n + 1), key=lambda i: math.fsum(math.sqrt(x) for x in e[i:i + n])) * BLOCK


def look(piece, at, sound, form, near=None):
    """One piece of the timeline (from sample "at" on) against the whole video, or only against the place where it is when the video starts at near.
    -> (how alike, start of the video) or None"""
    small = shape([x * 32768 for x in piece])
    if max(small) - min(small) < .5: return None                    # nothing going on
    picks = []
    if near is None:
        for s, i in sorted(_likeness(small, form, range(0, len(form) - LONG + 2)), reverse=True)[:400]:
            if all(abs(i - j) > 2 for j in picks): picks.append(i)
            if len(picks) == 8: break
    p = _loud(piece); wave = sharp(piece[p:p + WAVE]); best = None
    for a in [i * BLOCK + p for i in picks] if near is None else [(at - near) // STEP + p]:
        if a < 0: continue
        lo = max(0, a - BLOCK * 3 // 2); got = _likeness(wave, sharp(sound[lo:a + BLOCK * 3 // 2 + WAVE + 1]), range(0, min(3 * BLOCK, max(0, len(sound) - lo - WAVE - 1))))
        if got and (best is None or max(got)[0] > best[0]): s, j = max(got); best = (s, at + p * STEP - (lo + j) * STEP)
    return best


def places(clips, count):
    """Where to look: spread over the programme, only where something plays. In an order that jumps over the whole length."""
    end = max(c.end for c in clips); size = LONG * BLOCK * STEP; hop = min(size, max(size // 8, end // 60)); n = max(1, end // hop); full = [0] * n
    for c in clips:
        for i in range(max(0, (c.start - size) // hop), min(n, c.end // hop + 1)): full[i] += max(0, min(c.end, i * hop + size) - max(c.start, i * hop))
    good = [i for i in range(n) if full[i] > size // 4]; out = []; k = 1
    while len(out) < min(count, len(good)) and k < 1000:
        i = good[int(k * .6180339887 % 1 * len(good))]; k += 1
        if i not in out: out.append(i)
    return [i * hop for i in out]


def by_sound(clips, audio, sound, stop=lambda: False, say=lambda t, start=None: None, count=24, wide=8):
    """-> Found, or None when the sound of the video does not fit. Until two places agree every place is looked for in the whole video, after that beside the answer first."""
    if len(sound) < LONG * BLOCK * 2: return None
    line = Timeline(clips, audio); form = shape(sound); got = []; tried = 0; start = None; same = []; seen = []
    long = max(c.end for c in clips) - min(c.start for c in clips); more = min(3, max(1, long / STEP / len(sound)))        # a video of only a part of the programme: look at more places
    wide = round(wide * more); todo = places(clips, round(count * more))
    for n, at in enumerate(todo):
        if stop(): return None
        if start is not None and not 0 <= at - start <= (len(sound) - LONG * BLOCK) * STEP: continue            # outside the video
        piece = line.values(at, LONG * BLOCK); r = start is not None and look(piece, at, sound, form, start)
        if not (r and r[0] >= SURE) and wide: r = look(piece, at, sound, form); wide -= 1
        tried += 1; seen.append(at)
        if r and r[0] >= SURE: got.append((r[1], at))
        same = _same(got)
        if len(same) >= 2: start = _middle(same)
        elif not wide: return None
        say((n + 1) / len(todo), start)
    if start is None or len(same) < .3 * sum(1 for at in seen if 0 <= at - start <= (len(sound) - LONG * BLOCK) * STEP): return None
    return Found(start, len(same), tried, sorted((a, s) for s, a in got if abs(s - start) > 240))


def _same(got): return max(([g for g in got if abs(g[0] - s) <= 240] for s, _ in got), key=len, default=[])       # 5 ms
def _middle(same): return sorted(s for s, _ in same)[len(same) // 2]
