"""Decides which scene every clip belongs to. The user's rule of 27 Dec 2026. Nothing here moves or cuts a clip.

Times are whole samples counted from the session start. Scene 1 runs up to the first "scene" marker; every marker starts the next scene.

1. Clips of the same recording that overlap in time form one group (all microphones of that moment). A group always gets one scene.
2. "Home" is the scene that holds most of the group's length.
3. A group further than 15 s from every marker stays home.
4. Otherwise its recording name is compared with the OTHER groups in the scenes before and after the marker:
   a group that crosses markers is compared with the scenes it touches, any other group with home and the scenes across a marker within 15 s.
   One scene matches: it goes there. Several or none: home, and "please check".
Readings that the user did not spell out (each one ends in "please check"):
5. The group itself is no proof. When two groups would each move only because of the other, the longer one stays and the shorter one joins it.
6. A move that leaves a scene without any clip is done, but listed.
7. The scene after the last marker has no end yet, so it is no proof: home.
"""
import re
from bisect import bisect_right
from collections import defaultdict, namedtuple

Clip = namedtuple('Clip', 'track start end name')
RATE = 48000
NEAR = 15 * RATE


def recording(name):
    """Recording name without the -01, -02 that Pro Tools adds to clip names, and without the track and number that DaVinci Resolve writes around it in an AAF: A3-0030_NAME_A01, and without the side that Premiere writes behind it: NAME.wav_L and NAME.wav_R are one recording."""
    if m := re.fullmatch(r'A\d+-\d{4,}_(.+)_A\d+', name): name = m[1]
    return re.sub(r'(\.[A-Za-z0-9]{2,4})(_[LR])?(-\d+)?$', r'\1', name)


def make_groups(clips, known=None):
    """known: from recognize.py; then every group also has kind, why and to"""
    by = defaultdict(list)
    for c in clips: by[known.rec(c.name) if known else recording(c.name)].append(c)
    out = []
    for rec in sorted(by):
        end = None
        for c in sorted(by[rec], key=lambda c: (c.start, c.end, c.track)):
            if end is None or c.start >= end:
                out.append(dict(rec=rec, clips=[], start=c.start, end=c.end)); end = c.end
                if known: i = known.info[rec]; out[-1].update(kind=i.kind, why=i.why, to=i.to)
            out[-1]['clips'].append(c); end = max(end, c.end); out[-1]['end'] = end
    return sorted(out, key=lambda g: (g['start'], g['rec']))


def assign(clips, markers, last_scene_open=False, known=None):
    """-> list of groups with: scene, home, check (True/False), reason, parts {scene: samples}"""
    marks = sorted(set(markers)); lo = [float('-inf')] + marks; hi = marks + [float('inf')]   # scene n = index n-1
    n = len(marks) + 1; name = lambda s: 'scene %d' % (s + 1)
    part = lambda g, s: max(0, min(g['end'], hi[s]) - max(g['start'], lo[s]))
    G = make_groups(clips, known); at = defaultdict(list)
    for i, g in enumerate(G):
        g['id'] = i; g['length'] = g['end'] - g['start']
        first = bisect_right(marks, g['start']); last = max(first, bisect_right(marks, g['end'] - 1)); touch = list(range(first, last + 1))
        g['h'] = max(touch, key=lambda s: (part(g, s), -s)); g['parts'] = {s + 1: part(g, s) for s in touch}
        cand = list(touch)
        if len(touch) == 1:
            if first > 0 and g['start'] - marks[first - 1] <= NEAR: cand.insert(0, first - 1)
            if last < n - 1 and marks[last] - g['end'] <= NEAR: cand.append(last + 1)
        g['cand'] = cand; g['near'] = len(cand) > 1; at[(g['rec'], g['h'])].append(i)
    for g in G:
        g['proof'] = {s: [G[i] for i in at[(g['rec'], s)] if i != g['id']] for s in g['cand']}
        g['match'] = [s for s in g['cand'] if g['proof'][s]]
        g['open'] = last_scene_open and g['near'] and n - 1 in g['cand']
        g['t'] = g['match'][0] if g['near'] and not g['open'] and len(g['match']) == 1 else g['h']
    for g in G:
        h, t = g['h'], g['t']; g['check'] = False
        if not g['near']: g['reason'] = 'more than 15 s from a marker'
        elif g['open']: g['check'] = True; g['reason'] = 'the next scene has no end marker yet, so its recordings are not known'
        elif len(g['match']) != 1:
            g['check'] = True
            g['reason'] = ('same recording is also used in ' + ' and '.join(map(name, g['match'])) if g['match'] else 'recording is not used in any other clip of the scenes around the marker') + '; most of its length is in ' + name(h)
        else:
            g['reason'] = 'same recording is used in %s only' % name(t)
            proof = g['proof'][t]
            if t != h and all(p['t'] != t for p in proof):       # the proof itself wants to leave
                g['check'] = True
                if all(p['t'] == h for p in proof) and (g['length'], -g['start']) > (sum(p['length'] for p in proof), -proof[0]['start']):
                    g['reason'] = 'only a shorter piece in %s has the same recording; the longer piece keeps its scene' % name(t); t = h
                elif all(p['t'] == h for p in proof): g['check'] = False
                else: g['reason'] += ', but that piece may belong to another scene'
        g['s'] = t
    used = {g['s'] for g in G}
    for g in G:
        if g['s'] != g['h'] and g['h'] not in used: g['check'] = True; g['reason'] += '; %s then has no clip of its own' % name(g['h'])
        g['scene'] = g['s'] + 1; g['home'] = g['h'] + 1
    return G


def across(g, c, markers):
    """'' = clip lies fully inside its scene, 'part' = sticks out over a marker, 'whole' = completely on the other side"""
    m = sorted(set(markers)); s = g['scene'] - 1
    a = m[s - 1] if s > 0 else float('-inf'); b = m[s] if s < len(m) else float('inf')
    if c.start >= a and c.end <= b: return ''
    return 'part' if min(c.end, b) > max(c.start, a) else 'whole'


def outside(g, c, markers):
    """Samples of the clip that lie outside its scene."""
    m = sorted(set(markers)); s = g['scene'] - 1
    a = m[s - 1] if s > 0 else float('-inf'); b = m[s] if s < len(m) else float('inf')
    return c.end - c.start - max(0, min(c.end, b) - max(c.start, a))
