"""Adds short clips on new tracks to an OMF, for the CHECK tracks: a piece of a clip that is there, once more, at the same place in time.

add_clips(src, out, pieces) -> [id of the new clip in out, for every piece in the same order]
    src     an OMF with its audio files outside, also one from unpack, use_copies or open_aaf. Only read.
    out     the new OMF. write_sorted, embed, use_copies and write_aaf take it like any other.
    pieces  [(clip id in src, start, end, clip name, name of the new track)]. start, end: samples on the timeline, inside that clip.
Raises OmfError with a plain message when something does not fit; then no file is written.

The clips of src keep their id, track, place and everything else. The new tracks come after them, in the order in which pieces names them.
A new clip plays the same samples of the same sound file at the same moment, as loud as the old clip is there. It has no fades, also where the old one has.
Pieces on one new track may touch, but not overlap.

How: the clip object is copied and gets another start and length. The points of a moving volume are cut to the piece. The name of a clip is the name of its
master clip (MMOB), so there is a copy of the master clip for every new name; it points to the same recording (SMOB), so no sound is there twice."""
import hashlib, os, struct, tempfile
from collections import defaultdict
from fractions import Fraction
from omf_container import write
from timeline import Clip, OmfError, _Omf, _read, _some

FAULT = 'The new OMF did not pass its own check, so it was not saved. This is a fault in the program.'
number = lambda n: struct.pack('<i', n)
MOST = 2 ** 31 - 1


def _pair(b): return Fraction(*struct.unpack('<ii', b))


def _fit(y):
    """The volume as two whole numbers of 32 bits. A loud one has a big number above the line, so then the one below gets smaller."""
    if y.denominator > MOST: y = y.limit_denominator(10 ** 6)
    return y if abs(y.numerator) <= MOST else y.limit_denominator(max(1, int(MOST / abs(y))))


def _cut(o, v, size, off, n):
    """Cuts a volume line of a clip with size samples to the n samples from off on. Its points say a time from 0 to 1."""
    old = o.refs(v, 'VVAL:PointList'); line = sorted(((_pair(o.get(p, 'CTLP:Time')), _pair(o.get(p, 'CTLP:Value'))) for p in old), key=lambda p: p[0]); a, b = Fraction(off, size), Fraction(off + n, size)
    if not line or len({y for _, y in line}) == 1: return               # it does not move
    steps = o.get(v, 'VVAL:Interpolation') == b'\1\0'

    def at(t):
        before = [p for p in line if p[0] <= t]; after = [p for p in line if p[0] > t]
        if not before or not after: return (before[-1] if before else after[0])[1]
        (s, x), (e, y) = before[-1], after[0]; return x if steps else x + (y - x) * (t - s) / (e - s)
    new = []
    for t, y in [(a, at(a)), *(p for p in line if a < p[0] < b), (b, at(b))]:
        p = o.copy(old[0], False); t = ((t - a) / (b - a)).limit_denominator(MOST)
        o.set(p, 'CTLP:Time', struct.pack('<ii', *t.as_integer_ratio())); o.set(p, 'CTLP:Value', struct.pack('<ii', *_fit(y).as_integer_ratio())); new.append(p)
    o.relink(v, 'VVAL:PointList', new)
    for p in old: o.drop(p)


def _piece(o, nest, c, start, end):
    """A copy of the clip object that plays only from start to end -> the copy, the object in it that plays the recording"""
    x = o.copy(nest, True); size, n = c.end - c.start, end - start; todo = [x]; sc = o.refs(x, 'NEST:Slots')[0]
    while todo:
        i = todo.pop()
        if o.cls(i) in ('DDEF', 'EDEF'): continue
        todo += o.links(i)
        if o.key(i, 'CPNT:Length'):
            if o.int(i, 'CPNT:Length') != size: raise OmfError('Clip "%s" is built in a way that is not known yet, so it cannot be shown on a CHECK track.' % c.name)
            o.set(i, 'CPNT:Length', number(n))
        if o.cls(i) == 'VVAL': _cut(o, i, size, start - c.start, n); todo = [j for j in todo if j in o.F]
    o.set(sc, 'SCLP:StartTime', number(o.int(sc, 'SCLP:StartTime') + start - c.start)); return x, sc


def _master(o, sc, name, made):
    """The clip plays a master clip with this name: the one that it has, or a copy with its own number. The number always comes out the same."""
    old = o.get(sc, 'SCLP:SourceID'); m = o.mobs[old]
    if o.text(m, 'MOBJ:Name') == name: return
    if o.cls(m) != 'MMOB': raise OmfError('Clip "%s" is built in a way that is not known yet, so it cannot be shown on a CHECK track.' % o.text(m, 'MOBJ:Name'))
    if (old, name) not in made:
        mark = 'name ' + name; new = o.copy(m, True)
        while (key := old[:4] + hashlib.sha256(old + mark.encode()).digest()[:len(old) - 4]) in o.mobs: mark += '+'
        o.set(new, 'MOBJ:MobID', key); o.set(new, 'MOBJ:Name', name.encode() + b'\0'); o.mobs[key] = new; made[old, name] = key, new
    o.set(sc, 'SCLP:SourceID', made[old, name][0])


def _check(clips, pieces):
    """-> {new track: [(start, end, number of the piece)] in time order}, or raises"""
    if not pieces: raise OmfError('There are no clips to add.')
    by = {c.id: c for c in clips}; rows = defaultdict(list); have = {c.track for c in clips}
    if lost := [i for i, *_ in pieces if i not in by]: raise OmfError('%d clip ids are not in this OMF: %s' % (len(lost), _some(lost)))
    for no, (i, start, end, name, track) in enumerate(pieces):
        c = by[i]
        if any(type(t) is not int for t in (start, end)) or not c.start <= start < end <= c.end: raise OmfError('This piece is not inside its clip: %s to %s, and clip %s "%s" is from %d to %d.' % (start, end, i, c.name, c.start, c.end))
        if not name or not name.isprintable(): raise OmfError('This clip name cannot be written safely: %r' % name)
        if not track or not track.isascii() or not track.isprintable(): raise OmfError('This track name cannot be written safely: %r' % track)
        if track in have: raise OmfError('There is already a track with this name in the OMF: %r' % track)
        rows[track].append((start, end, no))
    for r in rows.values(): r.sort()
    if clash := ['%r at sample %d' % (t, b[0]) for t, r in rows.items() for a, b in zip(r, r[1:]) if b[0] < a[1]]: raise OmfError('%d overlaps on one track: %s' % (len(clash), _some(clash)))
    return rows


def add_clips(src, out, pieces):
    if os.path.exists(out): raise OmfError('The output already exists: %s' % out)
    pieces = [tuple(p) for p in pieces]; o = _Omf(src); clips, nest, _ = _read(o); old = {i: dict(x) for i, x in o.F.items()}; before = o.wavs()
    audio = list(o.audio_slots()); names = {o.text(o.ref(s, 'MSLT:TrackDesc'), 'TRKD:TrackName') for _, s, _ in audio}; rows = _check(clips, pieces); by = {c.id: c for c in clips}
    if both := sorted(names & set(rows)): raise OmfError('There is already a track with this name in the OMF: %s' % _some(map(repr, both)))
    if len({(o.get(s, 'MSLT:EditRate'), o.int(o.ref(s, 'MSLT:TrackDesc'), 'TRKD:Origin')) for _, s, _ in audio}) > 1: raise OmfError('The tracks of this OMF do not share one sample rate and start.')
    slot0, seq0 = audio[0][1:]; total = max(o.int(q, 'CPNT:Length') for _, _, q in audio); made = {}; slots = o.refs(o.timeline, 'MOBJ:Slots'); fields = [o.key(seq0, n) for n in ('OOBJ:ObjClass', 'CPNT:DataKind', 'CPNT:Length')]; sound = o.ref(seq0, 'CPNT:DataKind')
    descs = [o.ref(s, 'MSLT:TrackDesc') for s in slots if o.key(s, 'MSLT:TrackDesc')]; first = 1 + max(o.int(d, 'TRKD:TrackID') for d in descs if o.key(d, 'TRKD:TrackID')); ids = [None] * len(pieces); want = []; new = []

    def silence(n):
        i = o.add({k: (v, None) for k, v in zip(fields, (b'FILL', b'', number(n)))}); o.set_refs(i, 'CPNT:DataKind', [sound]); return i

    for k, (track, row) in enumerate(rows.items()):
        parts = []; pos = 0
        for start, end, no in row:
            c = by[pieces[no][0]]; name = pieces[no][3]
            if start > pos: parts.append(silence(start - pos))
            x, sc = _piece(o, nest[c.id], c, start, end); _master(o, sc, name, made); ids[no] = '%d:%d' % (len(slots) + k, len(parts)); parts.append(x); pos = end
            want.append(Clip(ids[no], track, start, end, name, c.wav, c.wav_start + start - c.start))
        if total > pos: parts.append(silence(total - pos))
        desc = o.copy(o.ref(slot0, 'MSLT:TrackDesc'), False); o.set(desc, 'TRKD:TrackName', track.encode('ascii') + b'\0'); o.set(desc, 'TRKD:TrackID', number(first + k)); o.set(desc, 'TRKD:PhysicalTrack', number(len(audio) + k + 1))
        seq = o.copy(seq0, False); o.relink(seq, 'SEQU:Components', parts); o.set(seq, 'CPNT:Length', number(total)); slot = o.copy(slot0, False); o.relink(slot, 'MSLT:Segment', [seq]); o.relink(slot, 'MSLT:TrackDesc', [desc]); new.append(slot)
    o.relink(o.timeline, 'MOBJ:Slots', slots + new); more = [m for _, m in made.values()]
    for n in ('HEAD:Mobs', 'HEAD:PrimaryMobs'):
        if more and o.key(1, n): o.relink(1, n, o.refs(1, n) + more)

    fd, tmp = tempfile.mkstemp(suffix='.part', dir=os.path.dirname(os.path.abspath(out))); os.close(fd)
    try:
        write(tmp, o.F); again = _Omf(tmp); lists = {r for i in (1, o.timeline) for _, r in old[i].values() if r is not None}
        if (_read(again)[0] != clips + want or again.wavs() != before or {i: x for i, x in again.F.items() if i != 1} != {i: x for i, x in o.F.items() if i != 1}
                or any(again.F.get(i) != x for i, x in old.items() if i not in lists and i not in (1, o.timeline)) or any(x not in again.F for i in again.F if i not in again.name for x in again.links(i))): raise OmfError(FAULT)
        if os.path.exists(out): raise OmfError('The output already exists: %s' % out)
        os.rename(tmp, out)
    finally:
        if os.path.exists(tmp): os.remove(tmp)
    return ids
