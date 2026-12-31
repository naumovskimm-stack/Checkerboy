"""Chooses a template track for every clip, after scenes.assign() chose its scene. Nothing here moves or cuts a clip.

The user's rules used here
- scenes take turns: first DX, next DX B, and so on. A scene without any clip is skipped (User, 27 Dec 2026)
- futzed clips go to DX C; all microphones of one moment stay together
- the boom is always on the top track (User, 27 Dec 2026). Several recorders at the same time: all their booms first, then the other microphones of each recorder. A boom also goes before a recording without a boom, and before camera and call sound
- tracks 1 and 2 of DX, DX B and DX C are only for booms; a recorder can have two. Everything else starts at track 3, also when there is no boom (User, 27 Dec 2026). Our reading: a third boom at the same time goes on track 3
- one microphone has its own track for the whole episode: number 3 is always Dx 3, Dx B3 or DX C3 (User, 27 Dec 2026: "so that the same mic is everytime on its own channel"). Only the scene decides between DX, DX B and DX C
- when that track is busy (somebody else plays there at the same time), the clip goes to the same number on DX C
- more microphones than tracks: extra tracks below, in sync
- effects: a clip moves to another track only when it would overlap
- foley (only when the user marks a clip as foley, 30 Dec 2026) goes on the FOL tracks of the template in the same way; without FOL tracks it goes with the effects
- the file must fit on the template (User, 27 Dec 2026: no new "FX 6S_L", "FX 6S_R" and "Audio 1_L"). So the two sides of a stereo effect go on two free mono FX tracks of the template, left on FX 2m or 4m and right on the next one; clips of an unknown kind too. Only when these are all busy: new tracks, FX 6S and up
- body cam with dialogue goes to dialogue tracks, body cam without it to FX tracks, interviews to dialogue tracks "in a different DX group from the body cam sound", music to the MX or MUS tracks (User, 27 Dec 2026)
  Our reading: body cam on DX and interviews on DX B in every scene, from track 3 on; futzed ones on DX C. Whether there is dialogue comes from listening/speech.py; when it is not sure, the clip goes to dialogue with "please check". One recording stays on one track (or pair) as long as it is free.
  The music tracks of TEMP 2.0 are stereo and an OMF has only mono tracks, so the two sides are called MUS S1_L and MUS S1_R.
- "music files should should almost always be stereo, the MUS or MX tracks in the template are stereo" (User, 27 Dec 2026). So both sides stay, also when they sound the same (music_pairs(), app/work.py), and two mono clips of one recording with the same start and end are taken as left and right. Music with only one side is listed as "please check"
Suggestions (NOTES are only written in the "why" of a clip; everything else is listed as "please check")
- boom = first microphone that is not one of the recorder's two mix channels, unless the user names another one
- microphone = place of its track in the recording, because the editor's file has no microphone names
- camera audio is dialogue; call recordings and phone videos go to DX C (that is where they are in the finished finished episode)
- mix channels go below the microphones
- a clip without a known name that shares its source tracks only with music is music too
Dialogue after the last scene marker stays on its own track, and so do clips of an unknown kind when no FX track of the template is free. Effects do not depend on scenes.
"""
import re
import pro_tools
from bisect import bisect_left
from collections import Counter, defaultdict, namedtuple
from scenes import recording

Place = namedtuple('Place', 'clip track kind check reason')
NOTES = {'call or phone video, so suggested for DX C', 'camera audio, suggested as dialogue', 'stereo effect: left and right on two mono tracks', 'stereo effect: no free FX tracks in the template',
         'body cam with dialogue', 'body cam without dialogue', 'interview', 'music', 'on the same tracks as other music, so taken as music', 'two mono clips taken as left and right',
         'one microphone in a file of its own', 'finished mix or stem of the editor', 'camera sound without dialogue', 'sound of a video', 'on several tracks at the same time, so taken as a recorder'}      # nothing to decide for the user (27 Dec 2026: "do i really have to go through each take?")

MARKED = 'you marked it as '          # the user's own choice in the list of clips: nothing left to ask
ONCE = ' (as in its first clip)'          # what is a question for a whole recording is asked at its first clip only
EDITOR = 'Editor '          # Editor MIX, Editor DX STEM, Editor FX STEM, Editor MX STEM
BOOMS = 2           # tracks at the top of DX, DX B and DX C that are only for booms


def noted(why): return why in NOTES or why.endswith(ONCE) or why.startswith(MARKED)
def what(group): return group.get('kind') or kind(group['rec'])          # recognize.py knows more than the name alone


def suggested_boom(rec):
    """First microphone, or None = no boom, only LAVs (User, 27 Dec 2026: the monitor room)"""
    return None if 'MONITOR ROOM' in rec.upper() else 0


def booms(boom, rec):
    """The booms of a recorder: numbers of its microphones, from 0, first boom first. boom: {recorder: number, [number, number] or None = no boom}; not in there = suggested_boom()"""
    b = boom[rec] if rec in boom else suggested_boom(rec); return () if b is None else (b,) if isinstance(b, int) else tuple(b)


def template_names(path):
    """Track names exactly as in the template, with a space at the end where there is one. path: the Pro Tools template itself (.ptxt, .ptx) or a text export of it."""
    if pro_tools.is_pro_tools(path): return pro_tools.track_names(path)
    with open(path, encoding='utf-8', errors='replace') as f:
        return [l.split('\t', 1)[1].rstrip('\r\n') for l in f if l.startswith('TRACK NAME:')]


def track_name(group, i, template):
    """i-th track (from 0) of a group. Past the template's own tracks the number simply goes on."""
    rx = {'DX': r'DX \d+$', 'DX B': r'DX B\d+$', 'DX C': r'DX C\d+$', 'FX m': r'FX \d+m ?$', 'FOL': r'FOL \d+ ?$'}[group]
    own = [t for t in template if re.match(rx, t, re.I)]
    if i < len(own): return own[i]
    return {'DX': 'DX %d', 'DX B': 'DX B%d', 'DX C': 'DX C%d', 'FX m': 'FX %dm', 'FOL': 'FOL %d'}[group] % (i + 1)


def past_template(track, template):
    """(group, number from 1) of a DX or DX B track that the template does not have, else None. DX C is not in every template and stays as it is."""
    m = re.match(r'DX (B?)(\d+)$', track, re.I)
    if not m or track in template or not all(any(re.match(rx, t, re.I) for t in template) for rx in (r'DX \d+$', r'DX B\d+$')): return None
    return 'DX B' if m[1] else 'DX', int(m[2])


def share(places, template):
    """One set of extra tracks instead of two: DX B9 becomes DX 9 when the template has neither, so a microphone keeps its number. places: [(track, scene, start, end)] -> [track], in the same order.
    When somebody of another scene plays on that DX track at the same time, the whole scene keeps its own DX B tracks."""
    past = [past_template(t, template) for t, *_ in places]; used = defaultdict(list); wants = defaultdict(list); out = [t for t, *_ in places]
    for i, (p, (t, scene, a, b)) in enumerate(zip(past, places)):
        if p and p[0] == 'DX': used[p[1]].append((a, b))
        elif p and not any(re.match(r'DX %d$' % p[1], x, re.I) for x in template): wants[scene].append(i)
    for scene in sorted(wants):
        l = wants[scene]
        if any(a < y and x < b for i in l for _, _, a, b in [places[i]] for x, y in used[past[i][1]]): continue
        for i in l: used[past[i][1]].append(places[i][2:]); out[i] = 'DX %d' % past[i][1]
    return out


def duplicates(names, template):
    """The names that Pro Tools gives to copies of the last DX track: DX 8.dup1, DX 8.dup2 ... The user duplicates that track first, and then Match Tracks finds the copies, with their routing (User, 30 Dec 2026: "the extra mics aaf opens and lands on the correct tracks").
    Every DX, DX B and DX C track that the template does not have gets one: the extra mics first, then DX C. A template with DX C tracks of its own gets copies of its last DX C. -> {name: new name}"""
    have = {re.sub(r' \(Stereo\)$', '', t).lower() for t in template}; last = {k: max((t for t in template if re.match(rx, t, re.I)), key=_order, default=None) for k, rx in (('', r'DX \d+$'), ('C', r'DX C\d+$'))}; out = {}; n = Counter()
    for t in order_of(names, template):
        m = re.match(r'DX (B|C)?\d+$', t, re.I); base = m and t.lower() not in have and ((m[1] or '').upper() == 'C' and last['C'] or last[''])
        if not base: continue
        while True:
            n[base] += 1; out[t] = '%s.dup%d' % (base, n[base])
            if out[t].lower() not in have: break
    return out


def kind(name):
    """What the name of a clip or recording says: recorder, camera, call, effect, bodycam, interview, music or unknown"""
    if re.search(r'sound effect', name, re.I): return 'effect'
    if re.match(r'\d*FG-', name) and re.search(r'\.wav(-\d+)?$', name, re.I): return 'recorder'
    if re.search(r'_[A-Z]*CANON|_[A-Z]*BANON', name): return 'camera'
    if re.match(r'VIDEO_', name) or re.search(r'Recording\.mp4', name): return 'call'
    if re.search(r'axon[ _-]?body|body[ _-]?(cam|worn)|(?<![a-z])bwc(?![a-z])', name, re.I): return 'bodycam'
    if re.search(r'(?<![a-z])interview', name, re.I): return 'interview'
    if re.search(r'(?<![a-z])(wh?oosh|sfx)', name, re.I): return 'effect'
    if re.search(r'(?<![a-z])(music|musical|soundtrack)(?![a-z])', name, re.I): return 'music'
    return 'unknown'


def kinds(clips):
    """{recording: kind}. Like kind(), but an unknown recording is music when all its tracks also hold music, and nothing else that is known. clips: anything with .name and .track"""
    of = defaultdict(set)
    for c in clips: of[recording(c.name)].add(c.track)
    out = {rec: kind(rec) for rec in of}; on = defaultdict(set)
    for rec, tracks in of.items():
        for t in tracks: on[t].add(out[rec])
    return {rec: 'music' if k == 'unknown' and all(on[t] - {'unknown'} == {'music'} for t in of[rec]) else k for rec, k in out.items()}


def series(rec):
    """Recording name without its take number: takes of one recorder have the same microphones."""
    return re.sub(r'[-\s]*T?\d+\.wav$', '', rec, flags=re.I) if re.search(r'\.wav$', rec, re.I) else re.sub(r'(?<=\w)[-_\s]*T?\d+(\.\w{2,4})?$', '', rec, flags=re.I)


def futz_ranges(starts, ends):
    """-> [(start, end)], [starts without an end]"""
    starts, ends = sorted(starts), sorted(ends); ok = []; alone = []
    for i, s in enumerate(starts):
        j = bisect_left(ends, s + 1); e = ends[j] if j < len(ends) else None
        if e is None or (i + 1 < len(starts) and starts[i + 1] < e): alone.append(s)
        else: ok.append((s, e))
    return ok, alone


def _order(track):
    m = re.search(r'\d+', track); return (int(m[0]) if m else 0, track)


def _base(sets):
    """The tracks a recorder normally uses, microphone 1 first. () = no clear answer. sets: [(recording, source tracks)] of all its moments.
    That is the most common set of the largest size that is used at least three times; a moment with more tracks is an exception."""
    size = Counter(len(t) for _, t in sets); often = [n for n, k in size.items() if k > 2]; full = max(often) if often else next(iter(size)) if len(size) == 1 else 0; used = defaultdict(set)
    for rec, t in sets: used[rec].update(t)
    if not full or full == 1 and any(len(t) > 1 for t in used.values()): return ()       # one microphone at a time, on several tracks: every track is another microphone
    return Counter(t for _, t in sets if len(t) == full).most_common(1)[0][0]


def _recorders(groups, out):
    """-> {recorder: ([(number of the group, recording, source tracks)], base)}"""
    all_ = defaultdict(list)
    for i, g in enumerate(groups):
        t = tuple(sorted({c.track for c in g['clips'] if c not in out}, key=_order))
        if t and what(g) == 'recorder': all_[series(g['rec'])].append((i, g['rec'], t))
    return {s: (l, _base([x[1:] for x in l])) for s, l in all_.items()}


def unusual(groups, out=()):
    """The moments whose sound can tell something: on other tracks than their recorder normally uses, in a recording that uses more than one set of tracks. mics.same_sound() listens to these.
    A full set of microphones that is completely on other tracks is clear without it: its order counts."""
    found = []
    for l, base in _recorders(groups, out).values():
        sets = defaultdict(set)
        for _, rec, t in l: sets[rec].add(t)
        found += [groups[i] for i, rec, t in l if len(sets[rec]) > 1 and not set(t) <= set(base) and (len(t) != len(base) or set(t) & set(base))]
    return found


def numbers(groups, out=(), same=None):
    """Which microphone every source track is, from 0: a {source track: number} for each group. One microphone has one number in the whole file. Clips in "out" do not count.
    1. On the normal tracks of its recorder: the place among those tracks. Microphones that are missing in a take leave their number free.
    2. On other tracks: the same sound as a clip that has a number (same: from mics.same_sound()).
    3. No such sound, but a full set of microphones: the order inside the take counts, the editor put the whole take on other tracks.
    4. Otherwise what is known about that track in the same recording counts.
    5. Otherwise the track itself is a microphone of its own. Two of these can share a number only when they are never in the same recording."""
    same = same or {}; out = set(out); res = [None] * len(groups)
    for i, g in enumerate(groups): res[i] = {t: n for n, t in enumerate(sorted({c.track for c in g['clips'] if c not in out}, key=_order))}
    for l, base in _recorders(groups, out).values():
        at = {c: (i, c.track) for i, *_ in l for c in groups[i]['clips']}; label = {(i, t): t for i, _, ts in l if set(ts) <= set(base) for t in ts}
        links = defaultdict(Counter)
        for c, k in at.items(): links[k].update(at[x] for x in same.get(c, ()) if x in at and at[x] != k)
        rest = sorted(set(at.values()) - set(label))      # also clips that are left out: they can show that two others are the same
        def spread():
            again = True
            while again:
                again = False
                for k in rest:
                    if k in label: continue
                    votes = Counter()
                    for x, n in links[k].items():
                        if x in label: votes[label[x]] += n
                    if votes: label[k] = min(votes, key=lambda t: (-votes[t], _order(t))); again = True
        spread()
        for i, _, ts in l:
            if len(ts) == len(base) and not any((i, t) in label for t in ts): label.update({(i, t): b for t, b in zip(ts, base)}); spread()
        rec_of = {i: rec for i, rec, _ in l}; stay = {(i, t) for i, _, ts in l for t in ts}; rest.sort(key=lambda k: (_order(k[1]), k[0])); weak = set()      # weak: a guess for a clip that is left out, no proof for others
        def guess(k, own):
            votes = Counter(b for x, b in label.items() if x[1] == k[1] and rec_of[x[0]] == rec_of[k[0]] and x not in weak); taken = {label.get((k[0], c.track)) for c in groups[k[0]]['clips']}
            b = min((b for b in votes if b not in taken), key=lambda b: (-votes[b], _order(b)), default=k[1] if own else None)
            if b is None: return False
            label[k] = b; k in stay or weak.add(k); spread(); return True
        while any(k not in label and guess(k, False) for k in rest) or any(k not in label and k in stay and guess(k, True) for k in rest): pass
        number = {t: n for n, t in enumerate(base)}; recs = defaultdict(set)
        for i, rec, ts in l:
            for t in ts: recs[label[i, t]].add(rec)      # only microphones that stay in
        for t in sorted(set(recs) - set(base), key=_order):
            busy = {n for x, n in number.items() if x in base or recs[x] & recs[t]}; number[t] = next(n for n in range(len(busy) + 1) if n not in busy)
        for i, _, ts in l: res[i] = {t: number[label[i, t]] for t in ts}
    return res


def _sides(clips):
    """Clips that belong together: the left and right side with the same start and end, or one clip alone. -> [[clip] or [left, right]]"""
    by = defaultdict(list)
    for c in clips: by[(re.sub(r'_[LR]$', '', c.track), c.start, c.end)].append(c)
    return [sorted(l, key=lambda c: c.track) for l in by.values()]


def music_pairs(clips):
    """Like _sides(), for the music clips of one recording: mono clips with the same start and end are left and right too, from the top track down. An odd number of them tells nothing, so these stay alone."""
    out = []; alone = defaultdict(list)
    for l in _sides(clips):
        if len(l) > 1: out.append(l)
        else: alone[l[0].start, l[0].end].append(l[0])
    for l in alone.values():
        l.sort(key=lambda c: _order(c.track)); n = 1 if len(l) % 2 else 2; out += [l[i:i + n] for i in range(0, len(l), n)]
    return out


def _music_why(g, l):
    why = [g['why']] if g.get('why') else ['music'] if g.get('kind') or kind(g['rec']) == 'music' else ['on the same tracks as other music, so taken as music']
    if len(l) == 1 and not why[0].startswith(MARKED): why.append('music with only one side, but music is nearly always stereo')
    elif len(l) > 1 and l[0].track[-2:] != '_L': why.append('two mono clips taken as left and right')
    return why


def _music_slots(template, n):
    """The n-th place for music, from 0: (two track names for a stereo sound, one for a mono sound). First the MX or MUS tracks of the template, then new ones."""
    own = [t for t in template if re.match(r'(MX|MUS|MUSIC)(?![A-Z])', t, re.I) and not re.search('STEM', t, re.I)]; wide = [t[:-9] for t in own if t.endswith(' (Stereo)')]; mono = [t for t in own if not t.endswith(' (Stereo)')]
    pairs = [(t + '_L', t + '_R') for t in wide] + list(zip(mono[::2], mono[1::2])); new = lambda word: [x for x in (word % i for i in range(1, len(own) + n + 2)) if x not in wide + mono]
    return pairs[n] if n < len(pairs) else tuple(new('MUS S%d')[n - len(pairs)] + e for e in ('_L', '_R')), (mono[n] if n < len(mono) else new('MUS %dm')[n - len(mono)],)


def _stem(to, n):
    """The two tracks for a finished mix or stem of the editor, always new ones (User, 30 Dec 2026: "i want the editors finished mixes to go on new tracks"), so never the template's own MIX or DX STEM. When it is busy: a second one"""
    return tuple('%s%s%s%s' % (EDITOR, to, ' %d' % (n + 1) if n else '', e) for e in ('_L', '_R'))


def _voices(groups):
    """{one microphone in a file of its own, without its take number: its place, from 0}. Voices that ever play at the same time get another place, so everybody keeps one track in the whole file"""
    of = defaultdict(list); top = {}; row = {}
    for g in groups: s = series(g['rec']); of[s].append(g); top[s] = min([top.get(s, (10 ** 9, ''))] + [_order(c.track) for c in g['clips']])
    for s in sorted(of, key=lambda s: (top[s], s)):
        taken = {row[x] for x in row if any(a['start'] < b['end'] and b['start'] < a['end'] for a in of[s] for b in of[x])}; row[s] = next(n for n in range(len(row) + 1) if n not in taken)
    return row


def _clash(a, b):
    """Two clips at the same time. An overlap on one source track is the editor's crossfade, not a clash."""
    return a.track != b.track and a.start < b.end and b.start < a.end


def _teams(groups):
    """Recorders that work together, such as three in one big room: they play at the same time for at least half of the time of one of them. -> [[recorder]], from the top source track down"""
    time = Counter(); both = Counter(); team = {}; top = {}; G = sorted(groups, key=lambda g: g['start']); now = []
    for g in G:
        s = series(g['rec']); time[s] += g['end'] - g['start']; team.setdefault(s, {s}); top[s] = min([_order(c.track) for c in g['clips']] + [top.get(s, (10 ** 9, ''))]); now = [x for x in now if x['end'] > g['start']]
        for x in now:
            if series(x['rec']) != s: both[frozenset((s, series(x['rec'])))] += min(g['end'], x['end']) - g['start']
        now.append(g)
    for pair, t in both.items():
        a, b = pair
        if t * 2 >= min(time[a], time[b]) and team[a] is not team[b]:
            team[a] |= team[b]
            for s in team[b]: team[s] = team[a]
    return [sorted(t, key=lambda s: (top[s], s)) for t in {id(t): t for t in team.values()}.values()]


def _lanes(groups, size, boom):
    """{(recorder, microphone number): track inside the group, from 0}, the same for the whole file: first the boom of every recorder of a team (then their second booms), then from track 3 on the rest of each"""
    lane = {}
    for team in _teams(groups):
        have = {s: [n for n in booms(boom, s) if n < size[s]] for s in team}; top = [(s, have[s][i]) for i in range(BOOMS) for s in team if i < len(have[s])]
        rest = [(s, n) for s in sorted(team, key=lambda s: not have[s]) for n in range(size[s]) if (s, n) not in top]; lane.update({k: i for i, k in enumerate(top)}); lane.update({k: i for i, k in enumerate(rest, max(BOOMS, len(top)))})
    return lane


def sides(groups, last_scene):
    """{scene: 'DX' or 'DX B'} for the scenes that have clips; scenes without a clip do not take a turn."""
    return {s: ('DX', 'DX B')[i % 2] for i, s in enumerate(sorted({g['scene'] for g in groups if g['scene'] <= last_scene}))}


def place(groups, last_scene, template, futz=(), futz_alone=(), mix=(), boom=None, left_out=(), same=None, speech=None):
    """groups: from scenes.assign(). last_scene: last scene that has an end marker.
    mix: clips that are recorder mix channels. boom: as for booms().
    left_out: clips that stay out of the new file (identical channels); they get no Place. same: clips with the same sound, from mics.same_sound().
    speech: {body-cam clip: ('yes', 'no' or 'unsure', reason)}, from listening/speech.py; not in there = unsure.
    -> one Place for every other clip, in timeline order."""
    kind_of = kinds(c for g in groups for c in g['clips']); left_out, mix, boom, speech = set(left_out), set(mix), boom or {}, speech or {}; every = numbers(groups, left_out | mix, same); groups = [dict(g, clips=[c for c in g['clips'] if c not in left_out], mics=m) for g, m in zip(groups, every)]; groups = [g for g in groups if g['clips']]; every = [g['mics'] for g in groups]
    side = sides(groups, last_scene); out = []; on = defaultdict(list); effects = []; fixed = []; units = defaultdict(list)
    def put(c, track, k, why): on[track].append(c); out.append(Place(c, track, k, not all(map(noted, why)), '; '.join(why)))
    size = defaultdict(lambda: 1); mixes = Counter()
    for g, m in zip(groups, every):
        if what(g) == 'recorder': s = series(g['rec']); size[s] = max([size[s]] + [n + 1 for n in m.values()]); mixes[s] = max(mixes[s], len({c.track for c in g['clips'] if c in mix}))
    full = {s: size[s] + mixes[s] for s in size}; lanes = _lanes([g for g in groups if what(g) == 'recorder'], full, boom); voices = {b: _voices([g for g in groups if what(g) == 'voice' and (g.get('to') == 'boom') == b]) for b in (True, False)}; asked = set()
    for g, mics in zip(groups, every):
        k = g.get('kind') or kind_of[g['rec']]; say = [g['why']] if g.get('why') else []
        if say and not noted(say[0]) and k != 'unknown':          # a guess about a whole recording: one question, not one for every clip
            if g['rec'] in asked: say = [say[0] + ONCE]
            asked.add(g['rec'])
        if k in ('effect', 'video', 'foley'): effects.append((g['start'], g['rec'], k, say, g['clips'])); continue
        if k == 'stem':
            to = g['to']; why = ['finished mix or stem of the editor']
            for l in music_pairs(g['clips']):
                fixed.append((l, k, 'STEM ' + to, why + ['only one side of a stereo mix'] * (len(l) == 1), g['rec']))
            continue
        if k == 'music': fixed += [(l, k, 'MUS', _music_why(dict(g, why=say and say[0]), l), g['rec']) for l in music_pairs(g['clips'])]; continue
        if k in ('bodycam', 'interview'):
            for l in _sides(g['clips']):
                a, b = l[0].start, l[0].end; heard = [speech.get(c, ('unsure', 'not listened to')) for c in l]; says = {x[0] for x in heard}
                why = ['interview'] if k == 'interview' else ['body cam with dialogue'] if 'yes' in says else ['body cam without dialogue'] if says == {'no'} else ['not sure if there is dialogue: ' + next(x[1] for x in heard if x[0] not in ('yes', 'no'))]
                if why == ['body cam without dialogue']: effects.append((a, g['rec'], k, why, l)); continue
                inside = sum(max(0, min(b, e) - max(a, s)) for s, e in futz)
                if 0 < inside < b - a: why.append('only partly between "futz" and "futz end"')
                if any(a <= s < b for s in futz_alone): why.append('has a "futz" marker without a "futz end"')
                fixed.append((l, k, 'DX C' if inside * 2 >= b - a else 'DX' if k == 'bodycam' else 'DX B', why, g['rec']))
            continue
        if g['scene'] > last_scene:
            for c in g['clips']: put(c, c.track, k, ['after the last scene marker', 'stays on its own track'])
            continue
        if k == 'unknown': effects.append((g['start'], g['rec'], k, ['kind of clip not known'], g['clips'])); continue
        inside = sum(max(0, min(g['end'], e) - max(g['start'], s)) for s, e in futz); why = []
        group = 'DX C' if inside * 2 >= g['length'] else side[g['scene']]
        if 0 < inside < g['length']: why.append('only partly between "futz" and "futz end"')
        if any(g['start'] <= s < g['end'] for s in futz_alone): why.append('has a "futz" marker without a "futz end"')
        if k == 'call':
            if group != 'DX C': why.append('call or phone video, so suggested for DX C')
            group = 'DX C'
        if k == 'camera': why.append('camera audio, suggested as dialogue')
        if k == 'voice':
            why += say or ['one microphone in a file of its own']
            for l in _sides(g['clips']): fixed.append((l, k, group, why, ('boom ' * (g.get('to') == 'boom') + 'voice', series(g['rec']))))
            continue
        why += say; s = series(g['rec']); lane = dict(mics)
        if k == 'recorder':
            if any(n >= size[s] for n in booms(boom, s)): why.append('boom not found: this recorder has only %d microphones' % size[s])
            m = sorted({c.track for c in g['clips']} - set(mics), key=_order); lane = {t: lanes[s, n] for t, n in (*mics.items(), *((t, size[s] + i) for i, t in enumerate(m)))}
        else: s = g['rec']; lane = {t: BOOMS + n for t, n in mics.items()}
        for t in sorted(lane, key=_order):       # takes of one recorder in one scene stay together; a clip that would lie on another one of the same microphone starts a second row
            new = [(c, lane[t], k, why) for c in g['clips'] if c.track == t]; rows = units[(g['scene'], group, k, s)]
            fits = next((r for r in rows if not any(i == lane[t] and _clash(c, x) for c, *_ in new for x, i, *_ in r)), None)
            if fits is None: fits = []; rows.append(fits)
            fits += new
    def free(rows, group, off=0): return not any(_clash(c, x) for c, i, *_ in rows for x in on[track_name(group, i + off, template)])
    def first(u): (scene, group, k, s), n, rows = u; return (k != 'recorder', n > 0, k != 'recorder' or not booms(boom, s), scene, min(c.start for c, *_ in rows), min(_order(c.track) for c, *_ in rows), s)
    for (scene, group, k, s), n, rows in sorted(((key, n, r) for key, l in units.items() for n, r in enumerate(l)), key=first):       # recorders first, those with a boom before the others, so nothing else can take the top track
        off = 0; to = group; more = []
        if not free(rows, group) and k == 'recorder':
            to = next((x for x in ('DX C', 'DX', 'DX B') if x != group and free(rows, x)), None)
            if to: more = ['%s was busy: %s' % (group, 'this microphone plays twice at the same time' if n else 'somebody else plays there at the same time')]
        if not to or k != 'recorder' and not free(rows, group):      # no place with the same number, or not a recorder: below everything that plays at the same time, all microphones in sync and in order
            to = group; low = min(i for _, i, *_ in rows); more = ['placed lower: other clips are on these tracks at the same time'] * (k == 'recorder')
            while any(_clash(c, x) for c, *_ in rows for i in range(low + off, low + off + 40) for x in on[track_name(group, i, template)]): off += 1
        for c, i, k, why in rows: put(c, track_name(to, i + off, template), k, why + more)
    home = {}
    for l, k, group, why, rec in sorted(fixed, key=lambda f: (f[0][0].start, str(f[4]), _order(f[0][0].track))):       # after the recorders, so these never push a microphone away
        own = isinstance(rec, tuple); first_ = 0 if own and rec[0] != 'voice' else BOOMS
        def slot(n): return _music_slots(template, n)[len(l) == 1] if group == 'MUS' else _stem(group[5:], n) if group.startswith('STEM ') else [track_name(group, first_ + n + i, template) for i in range(len(l))] if own else [track_name(group, BOOMS + n * len(l) + i, template) for i in range(len(l))]
        ok = lambda n: not any(_clash(c, x) for c, t in zip(l, slot(n)) for x in on[t]); key = (rec, own or group, len(l)); n = home.get(key, voices[rec[0] != 'voice'][rec[1]] if own else None)
        if n is None or not ok(n):
            n = 0
            while not ok(n): n += 1
        home.setdefault(key, n)
        for c, t in zip(l, slot(n)): put(c, t, k, why)
    count = {f: sum(bool(re.match(rx, t, re.I)) for t in template) for f, rx in (('FX m', r'FX \d+m ?$'), ('FOL', r'FOL \d+ ?$'))}; busy = lambda c, t: any(_clash(c, x) for x in on[t])
    for _, _, k, why, clips in sorted(effects, key=lambda e: e[:2]):
        fam = 'FOL' if k == 'foley' and count['FOL'] else 'FX m'; own = count[fam]; fx = lambda n: track_name(fam, n, template); alone = []; first = (*range(1, own - 1, 2), *range(0, own - 1, 2)) if fam == 'FX m' else (*range(0, own - 1, 2), *range(own, own + 80, 2))
        pairs = defaultdict(list)
        for c in clips: pairs[re.sub(r'_[LR]$', '', c.track)].append(c)
        for name in sorted(pairs, key=_order):
            l = pairs[name]
            if {c.track[-2:] for c in l} != {'_L', '_R'}: alone += l; continue         # one channel left = mono
            side_of = lambda c, n: fx(n + (c.track[-1] == 'R')); n = next((n for n in first if not any(busy(c, side_of(c, n)) for c in l)), None)
            if n is not None:
                for c in l: put(c, side_of(c, n), k, why + ['stereo effect: left and right on two mono tracks'])
            elif k == 'unknown':
                for c in l: put(c, c.track, k, why + ['stays on its own track'])
            else:
                n = 6
                while any(busy(c, 'FX %dS%s' % (n, c.track[-2:])) for c in l): n += 1
                for c in l: put(c, 'FX %dS%s' % (n, c.track[-2:]), k, why + ['stereo effect: no free FX tracks in the template'])
        for c in sorted(alone, key=lambda c: (c.start, _order(c.track))):
            n = 0
            while busy(c, fx(n)): n += 1
            if k == 'unknown' and n >= own: put(c, c.track, k, why + ['stays on its own track'])
            else: put(c, fx(n), k, why)
    return sorted(out, key=lambda p: (p.clip.start, _order(p.clip.track), p.clip.end))


def order_of(names, template):
    """Track list from top to bottom: template order, extra tracks right below their own group, the mixes of the editor, and unsorted tracks last."""
    def key(t):
        if m := re.match(r'(.+)\.dup(\d+)$', t): return *key(m[1]), int(m[2])          # right below the track that it is a copy of
        for i, rx in enumerate((r'DX (\d+)$', r'DX B(\d+)$', r'DX C(\d+)$', r'FOL (\d+) ?$', r'FX (\d+)m ?$', r'FX (\d+)S(_[LR])?$', r'(?:MX|MUS|MUSIC)(?![A-Z])\D*(\d+)')):
            m = re.match(rx, t, re.I)
            if m: return (i, int(m[1]), t)
        if m := re.match(EDITOR + r'(MIX|DX STEM|FX STEM|MX STEM)(?: (\d+))?(?:_[LR])?$', t): return (8, ('MIX', 'DX STEM', 'FX STEM', 'MX STEM').index(m[1]), int(m[2] or 1), t)
        return (9, *_order(t))
    return sorted(set(names), key=key)
