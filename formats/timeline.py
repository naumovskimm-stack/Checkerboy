"""Reads the clips of an OMF timeline and writes a new OMF with every clip on a chosen track.

read_timeline(path) -> list of Clip, always in the same order (track by track, top to bottom, then by time)
write_sorted(src, out, placement, track_order, leave_out=()) -> list of the track names that were written
    placement    {clip id: target track name}
    leave_out    clip ids that must not be in the new OMF. Every clip is in placement or in leave_out, never in both or in none.
    track_order  all track names, top to bottom. Tracks that get no clip are left out of the file.
Both raise OmfError with a plain message when something does not fit; then no file is written.

All times are whole samples counted from the session start. Clips are never moved in time, cut or changed:
the whole clip object (NEST: sound, gain, pan) goes to its new track. The sorting decides WHERE a clip goes, not this file.

Fades. A fade (TRAN) lies over the end of what is before it and the start of what is after it.
  silence + clip = fade in, clip + silence = fade out, clip + clip = crossfade.
  Both sides of a crossfade on one target track: it stays a crossfade.
  Sides on different tracks: the left clip gets a fade out and the right clip a fade in, over the same samples and with a
  copy of the same fade. Both clips keep their full length, so no sound is lost.
  One side left out: the other side keeps its full length and gets its own fade in the same way.

Leaving out. The time of a left-out clip becomes silence and nothing else moves. Its recording also leaves the list of
recordings in the OMF, unless a clip that stays uses it too. The audio files on the disk are never touched.
"""
import os, struct, tempfile
from collections import defaultdict
from typing import NamedTuple, Optional
from omf_container import load, names, write

REFLIST = (31, 32)


class OmfError(ValueError):
    pass


class Clip(NamedTuple):
    id: str                        # "3:17" = track slot 3, component 17 in the source file
    track: str                     # exact, also with a space at the end
    start: int
    end: int                       # start and end include the fades
    name: str
    wav: str                       # file name of the recording, of any kind: WAV, AIFF, mp3 ... use_copies in copies.py replaces what Pro Tools cannot use
    wav_start: int                 # where the clip starts in the recording, counted in the sample rate of the timeline, not of the file
    fade_in: int = 0               # length of the fade at the start, 0 = none
    fade_out: int = 0
    fade_in_with: Optional[str] = None    # id of the clip that shares this fade (crossfade), else None
    fade_out_with: Optional[str] = None


class _Omf:
    """The objects of one OMF: F = {id: {(property, type): (bytes, id of reference list or None)}}"""

    def __init__(self, path, data=None):
        """data: the bytes of the file, when they are already there (unpack.py leaves the sound out of them)"""
        if data is None:
            with open(path, 'rb') as f: data = f.read()
        try: raw = load(data)
        except Exception as e: raise OmfError('This is not an OMF file that can be read: %s (%s)' % (path, e))
        self.name = {k: v[1].replace('OMFI:', '') for k, v in names(raw).items()}
        self.prop = {v: k for k, v in self.name.items()}
        self.F = {i: {k: (v.d, v.ref) for k, v in o.items()} for i, o in raw.items()}
        self.mobs = {self.get(i, 'MOBJ:MobID'): i for i in self.refs(1, 'HEAD:Mobs')}
        cm = [i for i in self.mobs.values() if self.cls(i) == 'CMOB']
        if len(cm) != 1: raise OmfError('Expected one timeline in the OMF, found %d.' % len(cm))
        self.timeline = cm[0]

    def key(self, i, n):
        p = self.prop.get(n)
        return next((k for k in self.F[i] if k[0] == p), None)

    def get(self, i, n):
        k = self.key(i, n)
        if k is None: raise OmfError('Object %d (%s) in the OMF has no %s.' % (i, self.cls(i) if n != 'OOBJ:ObjClass' else '?', n))
        return self.F[i][k][0]

    def cls(self, i): return self.get(i, 'OOBJ:ObjClass').decode('latin-1')
    def int(self, i, n): return struct.unpack('<i', self.get(i, n))[0]
    def ref(self, i, n): return struct.unpack('<I', self.get(i, n))[0]

    def refs(self, i, n):
        b = self.get(i, n); return list(struct.unpack_from('<%dI' % ((len(b) - 2) // 4), b, 2))

    def text(self, i, n):
        b = self.get(i, n).split(b'\0')[0]
        try: return b.decode('utf-8')
        except UnicodeDecodeError: return b.decode('latin-1')

    def audio_slots(self):
        """-> (slot number, slot, sequence) of every audio track. The time code track is skipped, anything unknown is refused."""
        for n, slot in enumerate(self.refs(self.timeline, 'MOBJ:Slots')):
            seg = self.ref(slot, 'MSLT:Segment'); kind = self.cls(seg)
            if kind == 'TCCP': continue
            data = self.text(self.ref(seg, 'CPNT:DataKind'), 'DDEF:DataKindID')
            if kind != 'SEQU' or data != 'omfi:data:Sound': raise OmfError('Track %d in the OMF is of a kind that is not known yet (%s, %s).' % (n + 1, kind, data))
            yield n, slot, seg

    def source(self, nest):
        """-> clip name, WAV name, start inside the WAV"""
        sc = self.refs(nest, 'NEST:Slots')[0]
        if self.cls(sc) != 'SCLP': raise OmfError('A clip in the OMF is built in a way that is not known yet (NEST with %s).' % self.cls(sc))
        name = None; start = 0
        while True:
            start += self.int(sc, 'SCLP:StartTime'); mob = self.mobs.get(self.get(sc, 'SCLP:SourceID'))
            if mob is None: raise OmfError('A clip in the OMF points to a recording that is not in the file%s.' % (': ' + name if name else ''))
            if name is None: name = self.text(mob, 'MOBJ:Name')
            if self.cls(mob) == 'SMOB': break
            slots = self.refs(mob, 'MOBJ:Slots'); want = self.int(sc, 'SCLP:SourceTrackID')
            if len(slots) > 1: slots = [s for s in slots if self.int(self.ref(s, 'MSLT:TrackDesc'), 'TRKD:TrackID') == want]
            sc = self.ref(slots[0], 'MSLT:Segment') if slots else None
            if sc is None or self.cls(sc) != 'SCLP': raise OmfError('The recording of clip "%s" is built in a way that is not known yet.' % name)
        desc = self.ref(mob, 'SMOB:MediaDescription') if self.key(mob, 'SMOB:MediaDescription') else None; locs = self.refs(desc, 'MDES:Locator') if desc and self.key(desc, 'MDES:Locator') else []
        for loc in locs:
            if self.key(loc, 'MACL:FileName'): return name, self.text(loc, 'MACL:FileName'), start
        if self.key(1, 'HEAD:MediaData') and self.get(mob, 'MOBJ:MobID') in [self.get(d, 'MDAT:MobID') for d in self.refs(1, 'HEAD:MediaData')]:
            raise OmfError('The sound of clip "%s" is inside the OMF. It has to be taken out first (unpack in unpack.py).' % name)
        if locs: raise OmfError('The OMF names the sound file of clip "%s" in a way that is not known yet (%s).' % (name, ', '.join(self.cls(x) for x in locs)))
        raise OmfError('The OMF does not say which sound file clip "%s" plays.' % name)

    # building new objects
    def add(self, props):
        i = max(self.F) + 1 if not hasattr(self, 'next') else self.next
        self.next = i + 1; self.F[i] = props; return i

    def is_ref(self, k): return self.name.get(k[1], '') in ('omfi:ObjRef', 'omfi:ObjRefArray')

    def set_refs(self, i, n, targets):
        """Points a link of a NEW object to other objects, with its own reference list."""
        k = self.key(i, n); b = struct.pack('<%dI' % len(targets), *targets)
        if self.name[k[1]] == 'omfi:ObjRefArray':
            if len(targets) > 65535: raise OmfError('Too many clips on one track.')
            b = struct.pack('<H', len(targets)) + b
        self.F[i][k] = (b, self.add({REFLIST: (b''.join(struct.pack('<II', x, x) for x in targets), None)}))

    def relink(self, i, n, targets):
        """set_refs for an object that already has its own reference list."""
        del self.F[self.F[i][self.key(i, n)][1]]; self.set_refs(i, n, targets)

    def set(self, i, n, b):
        k = self.key(i, n)
        if k: self.F[i][k] = (b, None)

    def copy(self, i, deep):
        """New object with the same content. deep = also everything below it, except shared definitions."""
        j = self.add(dict(self.F[i]))
        for k, (b, r) in list(self.F[j].items()):
            if not self.is_ref(k): continue
            t = list(struct.unpack('<I', b)) if self.name[k[1]] == 'omfi:ObjRef' else list(struct.unpack_from('<%dI' % ((len(b) - 2) // 4), b, 2))
            if deep: t = [x if self.cls(x) in ('DDEF', 'EDEF') else self.copy(x, True) for x in t]
            self.set_refs(j, self.name[k[0]], t)
        return j

    def links(self, i):
        for k, (b, r) in self.F[i].items():
            if self.is_ref(k): yield from struct.unpack('<I', b) if self.name[k[1]] == 'omfi:ObjRef' else struct.unpack_from('<%dI' % ((len(b) - 2) // 4), b, 2)

    def below(self, roots):
        """All objects that these objects need, themselves included, also the recordings that their clips play. Without the shared definitions."""
        seen = set(); todo = list(roots)
        while todo:
            i = todo.pop()
            if i in seen or self.cls(i) in ('DDEF', 'EDEF'): continue
            seen.add(i); todo += self.links(i); k = self.key(i, 'SCLP:SourceID')
            if k and self.F[i][k][0] in self.mobs: todo.append(self.mobs[self.F[i][k][0]])
        return seen

    def wavs(self):
        """{object id of a recording: WAV file name}, for everything in the list of recordings"""
        return {m: self.text(l, 'MACL:FileName') for m in self.mobs.values() if self.key(m, 'SMOB:MediaDescription')
                for l in (self.refs(self.ref(m, 'SMOB:MediaDescription'), 'MDES:Locator') if self.key(self.ref(m, 'SMOB:MediaDescription'), 'MDES:Locator') else ()) if self.key(l, 'MACL:FileName')}

    def remove(self, roots):
        """Takes objects that are no longer on the timeline out of the file, with everything that only they needed.
        Premiere leaves a second, unused copy of every clip in the file (nothing points to it). It uses the sound of the clip, so it goes too."""
        gone = self.below(roots); live = self.below([m for m in self.mobs.values() if m not in gone]); gone -= live; users = defaultdict(list)
        for i in self.F:
            if i != 1 and i not in live and i not in gone and i not in self.name:
                for x in self.links(i): users[x].append(i)
        todo = list(gone)
        while todo:
            more = self.below(users[todo.pop()]) - live - gone; gone |= more; todo += more
        for n in ('HEAD:Mobs', 'HEAD:PrimaryMobs'):
            if self.key(1, n): self.relink(1, n, [m for m in self.refs(1, n) if m not in gone])
        for i in gone: self.drop(i)

    def drop(self, i):
        for b, r in self.F.pop(i).values():
            if r is not None: del self.F[r]


def _read(o):
    """-> clips, {clip id: NEST object}, {(clip id, 'in' or 'out'): TRAN object}"""
    clips = []; nest = {}; tran = {}
    for n, slot, seq in o.audio_slots():
        track = o.text(o.ref(slot, 'MSLT:TrackDesc'), 'TRKD:TrackName'); pos = 0; row = []; before = None; fade = None
        if struct.unpack('<ii', o.get(slot, 'MSLT:EditRate'))[1] != 1: raise OmfError('Track "%s" does not count in samples.' % track)
        for j, x in enumerate(o.refs(seq, 'SEQU:Components')):
            kind = o.cls(x); size = o.int(x, 'CPNT:Length')
            if size < 0: raise OmfError('Track "%s" holds a piece with an unknown length.' % track)
            if kind == 'TRAN':
                if before is None or fade: raise OmfError('Track "%s" has a fade that does not touch a clip or silence on both sides.' % track)
                fade = (x, size, before); pos -= size
                if before == 'clip': row[-1]['fade_out'] = size; tran[row[-1]['id'], 'out'] = x
                continue
            if kind == 'NEST':
                c = dict(id='%d:%d' % (n, j), track=track, start=pos, end=pos + size); c['name'], c['wav'], c['wav_start'] = o.source(x)
                nest[c['id']] = x
                if fade:
                    c['fade_in'] = fade[1]; tran[c['id'], 'in'] = fade[0]
                    if fade[2] == 'clip': c['fade_in_with'] = row[-1]['id']; row[-1]['fade_out_with'] = c['id']
                row.append(c); before = 'clip'
            elif kind == 'FILL': before = 'silence'
            else: raise OmfError('Track "%s" holds a piece of a kind that is not known yet (%s).' % (track, kind))
            fade = None; pos += size
        if fade: raise OmfError('Track "%s" ends in the middle of a fade.' % track)
        clips += [Clip(**c) for c in row]
    return clips, nest, tran


def read_timeline(path):
    return _read(_Omf(path))[0]


def _some(items):
    items = list(items); return ', '.join(map(str, items[:5])) + (' and %d more' % (len(items) - 5) if len(items) > 5 else '')


def _check(clips, placement, track_order, leave_out):
    """-> {track name: its clips in time order}, or raises"""
    ids = {c.id for c in clips}
    lost = [c.id for c in clips if c.id not in placement and c.id not in leave_out]; both = [c.id for c in clips if c.id in placement and c.id in leave_out]
    extra = [i for i in (*placement, *sorted(leave_out - set(placement), key=str)) if i not in ids]
    if lost: raise OmfError('%d clips have no target track: %s' % (len(lost), _some(lost)))
    if extra: raise OmfError('%d clip ids are not in this OMF: %s' % (len(extra), _some(extra)))
    if both: raise OmfError('%d clips have a target track and are also left out: %s' % (len(both), _some(both)))
    twice = sorted({t for t in track_order if track_order.count(t) > 1})
    if twice: raise OmfError('Track names appear twice in the track list: %s' % _some(map(repr, twice)))
    unknown = sorted(set(placement.values()) - set(track_order))
    if unknown: raise OmfError('Target tracks are not in the track list: %s' % _some(map(repr, unknown)))
    for t in track_order:
        if not t or not t.isascii() or not t.isprintable(): raise OmfError('This track name cannot be written safely: %r' % t)
    rows = defaultdict(list); clash = []
    for c in sorted((c for c in clips if c.id in placement), key=lambda c: (c.start, c.end)): rows[placement[c.id]].append(c)
    for t in track_order:
        open_ = []
        for c in rows.get(t, ()):
            open_ = [p for p in open_ if p.end > c.start]
            clash += ['%s and %s on %r at sample %d' % (p.id, c.id, t, c.start) for p in open_ if p.fade_out_with != c.id]
            open_.append(c)
    if clash: raise OmfError('%d overlaps on one track: %s' % (len(clash), _some(clash)))
    return {t: rows[t] for t in track_order if rows.get(t)}


def write_sorted(src, out, placement, track_order, leave_out=()):
    if os.path.exists(out): raise OmfError('The output already exists: %s' % out)
    track_order = list(track_order); leave_out = set(leave_out); o = _Omf(src); clips, nest, tran = _read(o); rows = _check(clips, placement, track_order, leave_out)
    if not rows: raise OmfError('Every clip is left out, so there is nothing to write.' if clips else 'There are no clips in this OMF.')
    wavs = o.wavs()
    old = list(o.audio_slots()); slot0, seq0 = old[0][1:]; desc0 = o.ref(slot0, 'MSLT:TrackDesc')
    if len({(o.get(s, 'MSLT:EditRate'), o.int(o.ref(s, 'MSLT:TrackDesc'), 'TRKD:Origin')) for _, s, _ in old}) > 1: raise OmfError('The tracks of this OMF do not share one sample rate and start.')
    total = max(o.int(q, 'CPNT:Length') for _, _, q in old)
    pieces = [x for _, _, q in old for x in o.refs(q, 'SEQU:Components')]; used = {*nest.values(), *tran.values()}; unused = [x for x in pieces if x not in used]
    audio = {s for _, s, _ in old}; kept = [s for s in o.refs(o.timeline, 'MOBJ:Slots') if s not in audio]
    first_id = 1 + max([o.int(o.ref(s, 'MSLT:TrackDesc'), 'TRKD:TrackID') for s in kept], default=0)
    class_key, kind_key, length_key = (o.key(seq0, n) for n in ('OOBJ:ObjClass', 'CPNT:DataKind', 'CPNT:Length')); sound = o.ref(seq0, 'CPNT:DataKind')

    def silence(n):
        i = o.add({class_key: (b'FILL', None), kind_key: (b'', None), length_key: (struct.pack('<i', n), None)})
        o.set_refs(i, 'CPNT:DataKind', [sound]); return i

    slots = []; placed = set()
    for number, (track, row) in enumerate(rows.items()):
        parts = []; pos = 0; here = {c.id for c in row}      # pos = where the next piece starts
        for c in row:
            if c.fade_in_with not in here:        # else the crossfade is already there
                gap = c.start + c.fade_in - pos
                if gap: parts.append(silence(gap))
                if c.fade_in: parts.append(tran[c.id, 'in'] if c.fade_in_with is None else o.copy(tran[c.id, 'in'], True))
            parts.append(nest[c.id]); pos = c.end - c.fade_out
            if c.fade_out: parts.append(tran[c.id, 'out'])
        if total > pos: parts.append(silence(total - pos))
        placed.update(parts); desc = o.copy(desc0, False); o.set(desc, 'TRKD:TrackName', track.encode('ascii') + b'\0')
        o.set(desc, 'TRKD:TrackID', struct.pack('<I', first_id + number)); o.set(desc, 'TRKD:PhysicalTrack', struct.pack('<I', number + 1))
        seq = o.copy(seq0, False); o.relink(seq, 'SEQU:Components', parts); o.set(seq, 'CPNT:Length', struct.pack('<i', total))
        slot = o.copy(slot0, False); o.relink(slot, 'MSLT:Segment', [seq]); o.relink(slot, 'MSLT:TrackDesc', [desc]); slots.append(slot)
    o.relink(o.timeline, 'MOBJ:Slots', kept + slots)
    for _, s, q in old:
        d = o.ref(s, 'MSLT:TrackDesc')
        for x in (s, q, d): o.drop(x)      # their pieces live on in the new tracks
    for x in unused: o.drop(x)
    if leave_out: o.remove(used - placed)      # left-out clips and the fades that no clip needs any more

    fd, tmp = tempfile.mkstemp(suffix='.part', dir=os.path.dirname(os.path.abspath(out))); os.close(fd)
    try:
        write(tmp, o.F); _verify(tmp, clips, nest, placement, wavs)
        if os.path.exists(out): raise OmfError('The output already exists: %s' % out)
        os.rename(tmp, out)
    finally:
        if os.path.exists(tmp): os.remove(tmp)
    return list(rows)


def _verify(path, clips, nest, placement, wavs):
    """Reads the new file again before it gets its real name. Clip objects keep their number, so every clip can be found.
    The clips in the file must be exactly the placed ones, and only recordings of left-out clips may be missing."""
    def facts(clips, nest, track):
        at = {c.id: track(c) for c in clips}
        def partner(c, other): return nest[other] if other and at.get(other) == at[c.id] else None      # a left-out partner has no track
        return {nest[c.id]: (at[c.id],) + c[2:9] + (partner(c, c.fade_in_with), partner(c, c.fade_out_with)) for c in clips}
    o = _Omf(path); new, new_nest, _ = _read(o); stay = [c for c in clips if c.id in placement]; have = o.wavs()
    may_go = {c.wav for c in clips if c.id not in placement} - {c.wav for c in stay}
    if (facts(new, new_nest, lambda c: c.track) != facts(stay, nest, lambda c: placement[c.id]) or len(new) != len(stay)
            or any(x not in o.F for i in o.F if i not in o.name for x in o.links(i))       # a link to something that is gone
            or not have.items() <= wavs.items() or not {w for m, w in wavs.items() if m not in have} <= may_go):
        raise OmfError('The new OMF did not pass its own check, so it was not saved. This is a fault in the program.')
