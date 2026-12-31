"""Does the whole video play in one place? (User, 30 Dec 2026: "the scene doesnt change throughout the whole video, you should be able to recognize that somehow")
In a podcast or a talk the same few shots come back from the first to the last minute; in a film or an episode most shots are only in one part of it.
60 small pictures from the whole video are compared with each other. It does not matter which program or recorder the names come from, and the video does not have to be in sync.
Measured: three cuts of a podcast 40 to 43 of 45 pairs of parts have a shot in common, an episode with 30 scenes 11, a body cam film 2."""
import math
from concurrent.futures import ThreadPoolExecutor
from video import Pictures, videos

PARTS, EACH, LIKE = 10, 6, .15          # the video in ten parts, pictures from each one, how different two pictures of one shot may be (0 = the same, 1 = nothing in common)
SHARE, BACK = .6, .35                   # one place: so many pairs of parts have a shot in common, and so many pictures come back in another part


def _flat(p):
    """A picture without its brightness and contrast, or None for a black or empty one"""
    m = sum(p) / len(p); z = [x - m for x in p]; s = math.sqrt(math.sumprod(z, z)); return [x / s for x in z] if s > 8 * math.sqrt(len(p)) else None


def same_room(parts):
    """parts: for each part of the video a list of small pictures (bytes). -> True, False, or None when there is too little to see"""
    P = [[z for p in l if (z := _flat(p))] for l in parts]; full = [i for i, l in enumerate(P) if l]
    if len(full) < .7 * len(P) or sum(map(len, P)) < 2 * len(P): return None
    like = lambda a, b: 1 - math.sumprod(a, b) < LIKE; pairs = [(a, b) for a in full for b in full if a < b]
    both = sum(any(like(x, y) for x in P[a] for y in P[b]) for a, b in pairs); back = [any(like(x, y) for b in full if b != a for y in P[b]) for a in full for x in P[a]]
    return both >= SHARE * len(pairs) and sum(back) >= BACK * len(back)


def look(path, say=lambda part: None):
    """The pictures of a video, for same_room(). Three readers at a time, because a video for the web needs a moment for each picture."""
    n = PARTS * EACH; done = []
    def some(k):
        p = Pictures(path); out = {}
        try:
            for i in range(k, n, 3):
                if x := p.get(int(p.count * (i + .5) / n), (32, 18)): out[i] = x.tobytes()
                done.append(i); say(len(done) / n)
        finally: p.close()
        return out
    with ThreadPoolExecutor(3) as pool: got = {i: x for d in pool.map(some, range(3)) for i, x in d.items()}
    return [[got[i] for i in range(k * EACH, k * EACH + EACH) if i in got] for k in range(PARTS)]


def one_room(omf, say=lambda part: None):
    """Looks at the newest video of the session. -> True, False, or None = no video, or it cannot be read; then only the names count"""
    try: l = videos(omf)[0]; return same_room(look(l[0], say)) if l else None
    except Exception: return None          # the sorting never stops because of a video
