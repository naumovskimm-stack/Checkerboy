"""Finds the same microphone on other tracks, by the sound itself (User, 27 Dec 2026: "the same mic is everytime on its own channel").

The editor sometimes puts a take, or one microphone of it, on other tracks, and the names of the clips do not show it. But the WAVs of the editor hold
more sound than their clips play (10 seconds before and after on Episode). So two clips from about the same time of one recording share a piece of sound,
and when that piece is the same, sample for sample, they are the same microphone. No match proves nothing.
Only moments on unusual tracks are looked up (tracks.unusual()), so this takes seconds. Only reads the WAVs."""
from collections import defaultdict
from functools import lru_cache
from tracks import unusual
SIZE, FAR = 96, 144000         # samples that must be equal; how far into the file to look for a piece with sound


def _piece(d, block):
    """The first piece that is not silent and not simple, or None"""
    for at in range(0, min(len(d) // block - SIZE, FAR), SIZE):
        x = d[at * block:(at + SIZE) * block]
        if len(set(x)) > 40: return x


def _inside(x, d, block):
    at = d.find(x)
    while at > 0 and at % block: at = d.find(x, at + 1)
    return at >= 0


def same_sound(groups, wav_of, audio, out=(), say=lambda i, n: None):
    """wav_of: clip -> name of its WAV. audio: listening/remove_list.Audio. out: clips that get no microphone number; they can still show that two others are the same.
    -> {clip: {clips with the same sound}}, for tracks.numbers()"""
    odd = {id(g) for g in unusual(groups, out)}; found = defaultdict(set); done = 0
    @lru_cache(48)
    def sound(w):
        try: return audio.raw(w, 0, audio.length(w)), audio.head(w)[0]
        except (OSError, ValueError): return b'', 1      # a damaged file is reported elsewhere
    @lru_cache(None)
    def piece(w): return _piece(*sound(w))
    def same(a, b):
        v, w = wav_of(a), wav_of(b)
        if v == w: return True
        block = sound(v)[1]
        if block != sound(w)[1]: return False
        return any(x and _inside(x, sound(f)[0], block) for x, f in ((piece(v), w), (piece(w), v)))
    for g in (g for g in groups if id(g) in odd):
        own = sorted(g['clips']); need = {c.track for c in own if c not in out}
        for n, a in enumerate(own):
            for b in own[n + 1:]:
                if a.track != b.track and same(a, b): found[a].add(b); found[b].add(a)
        others = [x for x in groups if x['rec'] == g['rec'] and x is not g]
        for x in sorted(others, key=lambda x: (id(x) in odd, abs(x['start'] - g['start']))):       # the moments on normal tracks first; stop when every microphone is known
            if not need: break
            for a in own:
                for b in x['clips']:
                    if a.track in need or a in out:
                        if same(a, b): found[a].add(b); found[b].add(a); id(x) in odd or b in out or need.discard(a.track)
        done += 1; say(done, len(odd))
    return dict(found)
