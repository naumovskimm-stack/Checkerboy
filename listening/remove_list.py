"""python remove_list.py <file.omf> <folder with WAVs or AIFFs> <results of scan_wavs.py> <new file.csv>   only reads; it removes nothing itself

The user's rule of 27 Dec 2026: when two channels are identical, dialogue loses both (they are the recorder's mix of boom and
LAVs), sound effects and music lose only one.
Two clips are identical when they come from the same recording, play at the same time on different tracks, one covers the
other, and all audio both files have there is the same, sample for sample. Silent audio is left out of this.

One safety step, so that no microphone is lost: in dialogue both go only when the other tracks of that recording really hold
the sound of the pair (at least 90% of its energy, measured per half second). Otherwise one stays and is marked "please check".
Clips of an unknown kind keep one. The one that stays is the longest, then the one on the lowest track number.

One row per clip (separator ;): Pair, Suggestion (remove / keep), Track, Start, End, Clip, Kind, Check, Reason,
In the other mics (0 to 1), Start sample, End sample. For the sorting code: remove_places(path) -> {(track, start, end): reason}
Not looked at: the gain and pan of the clips.
"""
import array, csv, math, os, re, struct, sys
from collections import defaultdict, namedtuple
HERE = os.path.dirname(os.path.abspath(__file__))
for d in ('formats', 'sorting'): sys.path.append(os.path.join(HERE, '..', d))
from scan_wavs import find_audio, read_results, turned
from mix_pairs import _order, clips_with_wavs, timecode

HEAD = ['Pair', 'Suggestion', 'Track', 'Start', 'End', 'Clip', 'Kind', 'Check', 'Reason', 'In the other mics', 'Start sample', 'End sample']
Row = namedtuple('Row', 'pair suggestion clip kind check reason share')
DIALOGUE = ('recorder', 'camera', 'call')
ENOUGH = 0.9          # measured on Episode: real mix pairs 0.95 to 1.00, all others 0.78 or less
WINDOW = 24000
READ = 10 * WINDOW    # read from the files at once
STEP = 16             # share_in() looks at every 16th sample; WINDOW must be a multiple of it. Measured on Episode and Podcast V2: the share changes by 0.006 at most
SHORT = 96000         # clips under 2 seconds: every sample, because few samples and many microphones always seem to fit
NEAR = 0.04           # this near to ENOUGH it looks at every sample


class Audio:
    """Reads parts of mono WAVs and AIFFs. Places are samples in the file. raw() always gives the bytes in the order of a WAV."""
    def __init__(self, folder): self.folder = folder; self.info = {}
    def head(self, wav):
        if wav not in self.info:
            p = os.path.join(self.folder, wav)
            with open(p, 'rb') as f: fmt, block, at, n, turn = find_audio(f, os.fstat(f.fileno()).st_size)
            if fmt[1] != 1 or fmt[0] != 1 or fmt[3] not in (16, 24): raise ValueError('not a mono 16 or 24 bit WAV or AIFF: ' + wav)
            self.info[wav] = (block, at, n // block, turn)
        return self.info[wav]
    def length(self, wav): return self.head(wav)[2]
    def raw(self, wav, a, b):
        block, at, n, turn = self.head(wav); a = max(0, a); b = min(b, n)
        with open(os.path.join(self.folder, wav), 'rb') as f: f.seek(at + a * block); d = f.read(max(0, b - a) * block)
        return turned(d, block) if turn else d
    def values(self, wav, a, b):
        """Exactly b - a numbers; past the end of the file they are 0"""
        block = self.head(wav)[0]; d = self.raw(wav, a, b); n = len(d) // block; x = bytearray(4 * n)
        for i in range(block): x[4 - block + i::4] = d[i::block]
        v = array.array('i'); v.frombytes(x); v = array.array('d', [s / 2 ** 31 for s in v]); v.extend([0.0] * (b - a - n)); return v


def identical(a, b, audio, group):
    """a, b: timeline clips (formats/timeline.py)"""
    if a.track == b.track or a.wav == b.wav or not ((a.start <= b.start and b.end <= a.end) or (b.start <= a.start and a.end <= b.end)): return False
    za, zb = a.start - a.wav_start, b.start - b.wav_start; la, lb = audio.length(a.wav), audio.length(b.wav)   # where each file begins on the timeline
    if za == zb and la == lb: return bool(group.get(a.wav)) and group.get(a.wav) == group.get(b.wav)
    lo, hi = max(za, zb), min(za + la, zb + lb)
    if hi - lo < min(a.end - a.start, b.end - b.start): return False
    probe = (lo + hi) // 2
    if audio.raw(a.wav, probe - za, probe - za + 1000) != audio.raw(b.wav, probe - zb, probe - zb + 1000): return False
    x = audio.raw(a.wav, lo - za, hi - za); return bool(x.strip(b'\0')) and x == audio.raw(b.wav, lo - zb, hi - zb)


def _solve(G, h):
    n = len(h); M = [[*r, h[i]] for i, r in enumerate(G)]
    for i in range(n): M[i][i] = M[i][i] * (1 + 1e-9) + 1e-30
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(M[r][i])); M[i], M[p] = M[p], M[i]
        for r in range(n):
            if r != i: q = M[r][i] / M[i][i]; M[r] = [x - q * y for x, y in zip(M[r], M[i])]
    return [M[i][n] / M[i][i] for i in range(n)]


def _part(c, a, b, step, audio):
    """What the clip plays at the places a, a + step, a + 2 * step ... before b on the timeline; 0 where it does not play. None: it does not play there at all"""
    s, e = max(a, c.start), min(b, c.end); s += (a - s) % step
    if s >= e: return None
    block = audio.head(c.wav)[0]; d = audio.raw(c.wav, c.wav_start + s - c.start, c.wav_start + e - c.start); jump = block * step; x = bytearray(4 * -(-len(d) // jump))
    for i in range(block): x[4 - block + i::4] = d[i::jump]
    v = array.array('i'); v.frombytes(x); front = (s - a) // step
    return [0.0] * front + array.array('d', v).tolist() + [0.0] * (len(range(a, b, step)) - front - len(v))


def share_in(clip, others, audio, step=1, tick=lambda: None):
    """How much of what the clip plays is a sum of the other clips, 0 to 1. Every half second may have its own gains.
    step: look at every step-th sample of every half second. A sum holds for each sample, so this gives nearly the same (see STEP) and skips no moment. tick() is called after every half second."""
    whole = rest = 0.0; w = WINDOW // step
    for a in range(clip.start, clip.end, READ):
        b = min(a + READ, clip.end); Y = _part(clip, a, b, step, audio); P = [p for o in others if (p := _part(o, a, b, step, audio))]
        for k in range(0, len(Y), w):
            y = Y[k:k + w]; energy = left = math.sumprod(y, y)
            if energy:
                X = [x for p in P if any(x := p[k:k + w])]; n = len(X); G = [[0.0] * n for _ in X]
                for i in range(n):
                    for j in range(i, n): G[i][j] = G[j][i] = math.sumprod(X[i], X[j])
                if X: h = [math.sumprod(x, y) for x in X]; left -= math.fsum(p * q for p, q in zip(_solve(G, h), h))
            whole += energy; rest += min(energy, max(0.0, left)); tick()
    return 1 - rest / whole if whole else 0.0


def measured(clip, others, audio, tick=lambda: None):
    """share_in() the quick way; when that comes near ENOUGH, again with every sample"""
    if clip.end - clip.start < SHORT: return share_in(clip, others, audio, 1, tick)
    share = share_in(clip, others, audio, STEP, tick)
    return share_in(clip, others, audio) if abs(share - ENOUGH) < NEAR else share


def _longest(same): return max(same, key=lambda c: c.end - c.start)
def _size(same, others): c = _longest(same); return len(range(c.start, c.end, WINDOW)) * (len(others) + 1) if others else 0


def suggest(clips, audio, group, kind, say=None):
    """clips: from read_timeline. group: {WAV: copy group}. kind: function name -> recorder, camera, call, effect, unknown. say(part): how much is done, 0 to 1. -> [Row]"""
    by = defaultdict(list); out = []; n = 0
    for c in clips: by[re.sub(r'(\.[A-Za-z0-9]{2,4})-\d+$', r'\1', c.name)].append(c)
    sets = []
    for l in by.values():
        l.sort(key=lambda c: (c.start, _order(c.track))); used = set()
        for i, a in enumerate(l):
            if a.id in used: continue
            same = [a]
            for b in l[i + 1:]:
                if b.start >= a.end: break
                if b.id not in used and all(identical(x, b, audio, group) for x in same): same.append(b)
            if len(same) > 1: used.update(c.id for c in same); sets.append((same, [c for c in l if c not in same and c.start < a.end and a.start < c.end]))
    work = sum(_size(same, others) for same, others in sets if kind(same[0].name) in DIALOGUE); done = 0
    def tick(z):
        nonlocal done; done += z
        if say: say(min(1, done / work))
    for same, others in sorted(sets, key=lambda s: (s[0][0].start, _order(s[0][0].track))):
        n += 1; k = kind(same[0].name); share = ''; both = False; check = False
        if k in DIALOGUE:
            share = max(0.0, measured(_longest(same), others, audio, lambda: tick(len(others) + 1))) if others else ''
            both = bool(others) and share >= ENOUGH; check = not both
            if both: why = 'identical channels: the mix of the other microphones'
            elif not others: why = 'identical channels, but no other microphone of this recording is here, so one stays'
            else: why = 'identical channels, but they hold sound that is not on the other microphones of this recording, so one stays'
        else: why = 'identical channels, not dialogue: one stays'; check = k != 'effect'
        keep = None if both else min(same, key=lambda c: (c.start - c.end, _order(c.track)))
        for c in sorted(same, key=lambda c: _order(c.track)): out.append(Row(n, 'keep' if c is keep else 'remove', c, k, check, why, share))
    return out


def save(out, rows, tc):
    with open(out, 'x', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f, delimiter=';'); w.writerow(HEAD)
        for r in rows:
            c = r.clip; w.writerow([r.pair, r.suggestion, c.track, timecode(c.start, tc), timecode(c.end, tc), c.name, r.kind, 'please check' if r.check else '', r.reason, r.share if r.share == '' else '%.2f' % r.share, c.start, c.end])


def remove_places(path):
    """For the sorting code: {(track, start sample, end sample): reason} of every clip to leave out"""
    with open(path, newline='', encoding='utf-8-sig') as f:
        return {(r['Track'], int(r['Start sample']), int(r['End sample'])): r['Reason'] for r in csv.DictReader(f, delimiter=';') if r['Suggestion'] == 'remove'}


if __name__ == '__main__':
    if len(sys.argv) != 5: sys.exit(__doc__)
    from timeline import read_timeline
    from tracks import kind
    omf, folder, res, out = sys.argv[1:]
    if os.path.exists(out): sys.exit('refused: already exists: ' + out)
    W = read_results(res); T = read_timeline(omf); lost = sorted({c.wav for c in T} - set(W))
    if lost: sys.exit('refused: %d audio files of the OMF are not in the results, for example %s' % (len(lost), lost[0]))
    R = suggest(T, Audio(folder), {n: r['Copy group'] for n, r in W.items()}, kind); save(out, R, clips_with_wavs(omf)[1])
    pairs = defaultdict(list)
    for r in R: pairs[r.pair].append(r.suggestion)
    print(len(pairs), 'groups of identical channels;', sum('keep' not in p for p in pairs.values()), 'lose all,', sum('keep' in p for p in pairs.values()), 'keep one;', sum(r.suggestion == 'remove' for r in R), 'clips to remove')
