"""Scenes without a marker file: suggested from the recording names (User, 27 Dec 2026: "use this program without giving it markers").

- A moment is all dialogue of one place that plays at the same time (several recorders can cover one place).
- A new scene starts when a moment uses none of the recordings of the scene before it. The user can change this for every moment ("edits").
- Camera audio has no place in its name, so camera clips in a row count as one recording.
- One microphone in a file of its own (voice) counts like a camera, but only when there is no recorder and no camera; beside those it takes the scene that is running.
- The scene can stay the same all the time, whatever the takes are called (a podcast, a talk). Then another take in the same place is no new scene, and everything stays on DX (User, 30 Dec 2026).
  The picture says so (app/room.py: the same shots come back in the whole video). Without a video: the names know only one place, and the takes change less than once in five minutes; that is a guess, so it asks once.
  Another place in the name is still a new scene, but not when both play at the same time (two recorders in one room).
- Call recordings, phone videos, effects and unknown clips never start a scene; they take the scene that is running.
Measured on Episode against the user's own markers: 36 of the 37 changes between dialogue clips are found, 5 extra ones are suggested.
What names cannot show: a new scene in the same recording, and where dialogue is futzed. Nothing here moves or cuts a clip.
"""
import re
from bisect import bisect_right
from scenes import RATE, make_groups
from tracks import what


def place_of(rec):
    """'FG-B-E05HALL-001.WAV', '9FG-C-HALL-T001.WAV' and 'FG-A- HALL T01.wav' -> 'HALL'. '' when the name has no place."""
    r = re.sub(r'\.\w{3}$', '', rec); m = re.match(r'\d*FG-\s*[A-Z]\s*-?\s*(.*)$', r)
    return re.sub(r'[-\s]*T?\d+$', '', re.sub(r'^E\d\d', '', m[1] if m else r)).strip().upper()


def moments(groups):
    """groups: from scenes.make_groups() -> [dict(start, end, place, recs, groups)] in time order"""
    out = []; start = {'recorder', 'camera'}
    if not any(what(g) in start for g in groups): start = {'voice'}
    for g in groups:
        k = what(g)
        if k not in start: continue
        place, rec = ('camera', 'camera') if k != 'recorder' else (place_of(g['rec']), g['rec'])
        for m in reversed(out[-4:]):         # one place, or a camera beside a recorder: together when more than half of the shorter one overlaps
            both = min(m['end'], g['end']) - max(m['start'], g['start'])
            if (m['place'] == place or 'camera' in (m['place'], place)) and both * 2 > min(m['end'] - m['start'], g['end'] - g['start']):
                if m['place'] == 'camera' != place: m['place'] = place; m['recs'].clear()
                if place != 'camera' or m['place'] == 'camera': m['recs'].add(rec)
                m['groups'].append(g); m['end'] = max(m['end'], g['end']); break
        else: out.append(dict(start=g['start'], end=g['end'], place=place, recs={rec}, groups=[g]))
    return out


LONG = 5 * 60 * RATE          # without a video: takes that change less often than this belong to one long talk


def _rooms(M):
    """{place: one name for all places that play at the same time}"""
    of = {m['place']: m['place'] for m in M}
    for i, a in enumerate(M):
        for b in M[i + 1:]:
            if b['start'] >= a['end']: break
            if a['place'] != b['place'] and 2 * (min(a['end'], b['end']) - b['start']) > min(a['end'] - a['start'], b['end'] - b['start']): x, y = of[a['place']], of[b['place']]; of = {p: x if r == y else r for p, r in of.items()}
    return of


def assign(clips, edits=None, known=None, one=None):
    """edits: {start of a moment: True = a new scene starts here, False = same scene as before}
    one: does the whole video play in one place? True, False, or None = not known (no video)
    -> groups with scene, check, reason (as scenes.assign() gives them) and the moments with scene, new, suggested"""
    G = make_groups(clips, known); M = moments(G); edits = edits or {}; n = 0; recs = set(); before = None
    for g in G: g['check'] = False; g['reason'] = ''; g['length'] = g['end'] - g['start']
    stay = _rooms(M) if one is not False else {}; guess = False
    if one is None and M:
        new = 0; last = set()
        for m in M: new += not m['recs'] & last; last = m['recs'] if not m['recs'] & last else last | m['recs']
        guess = new > 1 and len(set(stay.values())) == 1 and max(m['end'] for m in M) - M[0]['start'] >= (new - 1) * LONG
        if not guess: stay = {}
    room = None
    for m in M:
        here = stay.get(m['place']) if any(what(g) == 'recorder' for g in m['groups']) and m['place'] else None          # cameras and single microphones have no place in the name
        other = not m['recs'] & recs; m['suggested'] = other and (not n or not stay or None not in (here, room) and here != room); room = here or room; m['new'] = not n or edits.get(m['start'], m['suggested'])
        if m['new']:
            if n and m['start'] not in edits and m['place'] == before:
                for g in m['groups']: g['check'] = True; g['reason'] = 'same place as the scene before, but another recording: maybe still the same scene'
            n += 1; recs = set()
        elif guess and other and m['start'] not in edits:
            guess = False
            for g in m['groups']: g['check'] = True; g['reason'] = 'other takes, but always the same place and few changes: all taken as one scene'
        recs |= m['recs']; before = m['place']; m['scene'] = n
        for g in m['groups']: g['scene'] = n
    at = [m['start'] for m in M]
    for g in G:
        if 'scene' not in g: i = bisect_right(at, g['start']); g['scene'] = M[i - 1]['scene'] if i else 1
    return G, M
