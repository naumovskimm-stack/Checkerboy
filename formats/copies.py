"""Makes an OMF play mono WAV copies of sound files that cannot be used directly: mp3, m4a, flac, stereo WAV, 32 bit float and so on.

use_copies(src, out, copies) -> {file name of a copy: its full path}, for the copies that the new OMF plays. embed(..., copies=) takes it as it is.
    src     an OMF with its audio files outside. Only read.
    out     the new OMF
    copies  {file name in the OMF, as read_timeline gives it: [full path of the WAV of channel 1, of channel 2, ...]}
            The WAVs are mono, 16 or 24 bit, with the sample rate of the timeline.
Raises OmfError with a plain message when something does not fit; then no file is written.

Only the name of the file, its description and the links to it change. Clips keep their id, place, length, start inside the recording, gain, pan,
fades and name. All other recordings stay as they are, byte by byte.

Channel (OMF Interchange Specification 2.1, class TRKD): the SourceTrackID of a clip names a slot of the recording (SMOB), and the PhysicalTrack of that
slot is the channel; 1 = left and 2 = right. A file with several channels is only taken when its slots name every channel once.
The new OMF gets one recording for each channel that is played, built like all recordings that we know from real projects: one slot, one mono file.
A master clip (MMOB) with several of these slots is divided in the same way. Slots that no clip plays go.

Start inside the recording (class SCLP, "edit units determined by the Source Clip object's context"): it is counted in the edit rate of the track that holds
the clip, never in the sample rate of the file. So a start on a track of 48000 Hz fits a copy of 48000 Hz as it is, also when the original has 44100 Hz.
Refused: a start other than 0 further down that is counted in another rate, and an Origin other than 0.

Tested only with made-up OMFs. We have no real OMF with mp3 or stereo files in it, and Pro Tools has not opened one from here."""
import hashlib, os, struct, tempfile
from collections import defaultdict
from embed import _wav
from omf_container import write
from timeline import OmfError, _Omf, _read, _some

SOUND = 'omfi:data:Sound'
FAULT = 'The new OMF did not pass its own check, so it was not saved. This is a fault in the program.'
number = lambda n: struct.pack('<i', n)


def _unclear(w): return OmfError('The OMF does not say clearly which channel of "%s" a clip plays, so its WAV copies cannot be used.' % w)
def _strange(w): return OmfError('The OMF describes "%s" in a way that is not known yet, so its WAV copies cannot be used.' % w)
def _counting(w): return OmfError('The OMF counts the start inside "%s" in a way that is not known yet, so its WAV copies cannot be used.' % w)


def _track(o, slot, n, w):
    """TrackID, PhysicalTrack or Origin of a slot"""
    k = o.key(slot, 'MSLT:TrackDesc')
    if not k or not o.key(o.ref(slot, 'MSLT:TrackDesc'), 'TRKD:' + n): raise _unclear(w)
    return o.int(o.ref(slot, 'MSLT:TrackDesc'), 'TRKD:' + n)


def _origin(o, slot):
    d = o.ref(slot, 'MSLT:TrackDesc') if o.key(slot, 'MSLT:TrackDesc') else None
    return o.int(d, 'TRKD:Origin') if d and o.key(d, 'TRKD:Origin') else 0


def _kind(o, i): return o.text(o.ref(i, 'CPNT:DataKind'), 'DDEF:DataKindID')


def _tree(o, i):
    """The object and everything below it, without shared definitions and without following clips to their recordings."""
    out = []; todo = [i]
    while todo:
        x = todo.pop()
        if x not in out and o.cls(x) not in ('DDEF', 'EDEF'): out.append(x); todo += o.links(x)
    return out


def _keep(o, mob, slots):
    """Only these slots of a recording stay."""
    if gone := [s for s in o.refs(mob, 'MOBJ:Slots') if s not in slots]:
        for s in gone:
            for x in _tree(o, s): o.drop(x)
        o.relink(mob, 'MOBJ:Slots', slots)


def _twin(o, mob, slot, mark):
    """A second recording with only this slot and its own number. The number always comes out the same for the same file. -> recording, slot"""
    old = o.get(mob, 'MOBJ:MobID'); new = o.copy(mob, True); at = o.refs(mob, 'MOBJ:Slots').index(slot); s = o.refs(new, 'MOBJ:Slots')[at]; _keep(o, new, [s])
    while (key := old[:4] + hashlib.sha256(old + mark.encode()).digest()[:len(old) - 4]) in o.mobs: mark += '+'
    o.set(new, 'MOBJ:MobID', key); o.mobs[key] = new
    for n in ('HEAD:Mobs', 'HEAD:PrimaryMobs'):
        if o.key(1, n) and mob in (have := o.refs(1, n)): o.relink(1, n, have + [new])
    return new, s


def _one(o, slot):
    """The only slot of a recording has number 1, as in real projects."""
    for n in ('TrackID', 'PhysicalTrack'): o.set(o.ref(slot, 'MSLT:TrackDesc'), 'TRKD:' + n, number(1))


def _links(o):
    """-> {MobID: the clips that play it}, {clip that is a whole slot of a recording: (recording, slot)}"""
    uses = defaultdict(list)
    for i in o.F:
        if o.key(i, 'SCLP:SourceID'): uses[o.get(i, 'SCLP:SourceID')].append(i)
    return uses, {o.ref(s, 'MSLT:Segment'): (m, s) for m in o.mobs.values() if m != o.timeline for s in o.refs(m, 'MOBJ:Slots')}


def _channels(o, w, mobs, n):
    """-> {(recording, slot): channel}. n = number of copies"""
    out = {}
    for m in mobs:
        slots = o.refs(m, 'MOBJ:Slots'); kinds = [_kind(o, o.ref(s, 'MSLT:Segment')) for s in slots]; slots = [s for s, k in zip(slots, kinds) if k == SOUND]
        if 'omfi:data:StereoSound' in kinds: raise _unclear(w)
        if not slots: raise _strange(w)
        if len(slots) > n: raise OmfError('The OMF uses %d channels of "%s", but there are WAV copies of only %d.' % (len(slots), w, n))
        ch = [1] if n == 1 else [_track(o, s, 'PhysicalTrack', w) for s in slots]
        if len(set(ch)) < len(ch) or n > 1 and len({_track(o, s, 'TrackID', w) for s in slots}) < len(slots): raise _unclear(w)
        out.update({(m, s): c for s, c in zip(slots, ch)})
    if set(out.values()) != set(range(1, n + 1)): raise _unclear(w)
    return out


def _slot(o, mob, clip, channel, w):
    """The slot of the recording that this clip plays"""
    slots = [s for m, s in channel if m == mob]
    if _kind(o, clip) != SOUND: raise _unclear(w)
    if len(slots) > 1 or max(channel.values()) > 1: slots = [s for s in slots if _track(o, s, 'TrackID', w) == o.int(clip, 'SCLP:SourceTrackID')]
    if len(slots) != 1: raise _unclear(w)
    return slots[0]


def _divide(o, mobs):
    """A master clip with several slots that play these recordings becomes one master clip for each slot that is used."""
    uses, owner = _links(o); ids = {o.get(m, 'MOBJ:MobID') for m in mobs}
    for x in dict.fromkeys(owner[i][0] for k in ids for i in uses[k] if i in owner):
        slots = o.refs(x, 'MOBJ:Slots'); inner = {s: o.ref(s, 'MSLT:Segment') for s in slots}; name = o.text(x, 'MOBJ:Name') if o.key(x, 'MOBJ:Name') else ''
        if o.cls(x) != 'MMOB': raise _strange(name)
        if len(slots) == 1: continue
        ours = [s for s in slots if o.key(inner[s], 'SCLP:SourceID') and o.get(inner[s], 'SCLP:SourceID') in ids]; others = [s for s in slots if s not in ours]
        number_of = {s: _track(o, s, 'TrackID', name) for s in slots}; players = defaultdict(list)
        if len(set(number_of.values())) < len(slots): raise _unclear(name)
        for i in uses[o.get(x, 'MOBJ:MobID')]: players[o.int(i, 'SCLP:SourceTrackID')].append(i)
        used = [s for s in ours if players[number_of[s]]] or ([] if others else ours[:1]); stay = others or used[:1]
        for s in used:
            if s in stay: new, own = x, s
            else: new, own = _twin(o, x, s, 'slot %d' % number_of[s])
            _one(o, own) if not others or new != x else None
            for i in players[number_of[s]]: o.set(i, 'SCLP:SourceID', o.get(new, 'MOBJ:MobID')); o.set(i, 'SCLP:SourceTrackID', number(1))
        _keep(o, x, stay)


def _describe(o, mob, w, wav, length, hz):
    """The recording is this mono WAV from now on."""
    d = o.ref(mob, 'SMOB:MediaDescription'); summary = o.prop.get('WAVD:Summary'); value = o.prop.get('omfi:DataValue'); locs = o.refs(d, 'MDES:Locator'); name = os.path.basename(wav.path).encode() + b'\0'
    if not summary or not value or any(not o.key(d, n) for n in ('MDFL:SampleRate', 'MDFL:Length')): raise _strange(w)
    for k, (b, r) in list(o.F[d].items()):       # what only the old kind of file needs
        if o.name[k[0]].split(':')[0] not in ('OOBJ', 'MDES', 'MDFL'):
            if r is not None: del o.F[r]
            del o.F[d][k]
    o.set(d, 'OOBJ:ObjClass', b'WAVD'); o.set(d, 'MDES:KitCodecID', b'WAVE\0'); o.set(d, 'MDES:KitCodecDesc', b'WAVE Codec\0'); o.set(d, 'MDFL:SampleRate', struct.pack('<ii', hz, 1)); o.set(d, 'MDFL:Length', number(length))
    o.F[d][summary, value] = (b'RIFF' + number(28) + b'WAVEfmt ' + number(16) + wav.fmt, None)
    loc = next(x for x in locs if o.key(x, 'MACL:FileName')); o.set(loc, 'MACL:FileName', name); o.set(mob, 'MOBJ:Name', name)       # a recording has the name of its file
    if len(locs) > 1:
        for x in locs: o.drop(x) if x != loc else None
        o.relink(d, 'MDES:Locator', [loc])


def _last(o, nest):
    """-> recording and the last link to it, for the check at the end"""
    sc = o.refs(nest, 'NEST:Slots')[0]
    while o.cls(m := o.mobs[o.get(sc, 'SCLP:SourceID')]) != 'SMOB':
        slots = o.refs(m, 'MOBJ:Slots'); sc = o.ref(slots[0] if len(slots) == 1 else next(s for s in slots if _track(o, s, 'TrackID', '') == o.int(sc, 'SCLP:SourceTrackID')), 'MSLT:Segment')
    return m, sc


def _replace(o, w, wavs, hz, mobs, channel, uses, owner):
    """The recordings of one file"""
    n = len(wavs)
    for m in mobs:
        play = defaultdict(list); slots = [s for x, s in channel if x == m]
        for i in uses[o.get(m, 'MOBJ:MobID')]: play[_slot(o, m, i, channel, w)].append(i)
        play = {s: play[s] for s in slots if play[s]} or {slots[0]: []}; first = next(iter(play)); new = {s: _twin(o, m, s, 'channel %d' % channel[m, s]) if s != first else (m, s) for s in play}
        _keep(o, m, [first])
        for s, clips in play.items():
            mob, slot = new[s]; wav = wavs[channel[m, s] - 1]; seg = o.ref(slot, 'MSLT:Segment'); end = 0; inner = []
            if _origin(o, slot): raise _counting(w)
            for i in clips:
                if i in owner:
                    x, xs = owner[i]; start = o.int(i, 'SCLP:StartTime'); inner.append((i, start, xs)); players = uses[o.get(x, 'MOBJ:MobID')]
                    if _origin(o, xs) or start and struct.unpack('<ii', o.get(xs, 'MSLT:EditRate')) != (hz, 1): raise _counting(w)
                    if any(p in owner for p in players): raise _strange(w)
                    end = max([end] + [start + o.int(p, 'SCLP:StartTime') + o.int(p, 'CPNT:Length') for p in players if len(o.refs(x, 'MOBJ:Slots')) == 1 or o.int(p, 'SCLP:SourceTrackID') == _track(o, xs, 'TrackID', w)])
                else: end = max(end, o.int(i, 'SCLP:StartTime') + o.int(i, 'CPNT:Length'))
                o.set(i, 'SCLP:SourceID', o.get(mob, 'MOBJ:MobID'))
                if n > 1: o.set(i, 'SCLP:SourceTrackID', number(1))
            if n > 1: _one(o, slot)
            if end > wav.n + hz: raise OmfError('This WAV copy is %.1f seconds too short for its clip: %s' % ((end - wav.n) / hz, wav.path))
            length = max(wav.n, end)
            if length >= 2 ** 31: raise OmfError('This WAV copy is too long for an OMF: %s' % wav.path)
            for i, start, xs in inner: o.set(i, 'CPNT:Length', number(length - start)); o.set(xs, 'MSLT:EditRate', struct.pack('<ii', hz, 1))
            up, down = struct.unpack('<ii', o.get(slot, 'MSLT:EditRate'))
            if (up, down) != (hz, 1):                     # the time on the tape, which is counted in the rate of this slot
                if up <= 0 or down <= 0: raise _counting(w)
                if o.key(seg, 'SCLP:StartTime'):
                    tape = round(o.int(seg, 'SCLP:StartTime') * hz * down / up)
                    if not -2 ** 31 <= tape < 2 ** 31: raise _counting(w)
                    o.set(seg, 'SCLP:StartTime', number(tape))
                o.set(slot, 'MSLT:EditRate', struct.pack('<ii', hz, 1))
            o.set(seg, 'CPNT:Length', number(length)); _describe(o, mob, w, wav, length, hz)


def use_copies(src, out, copies):
    if os.path.exists(out): raise OmfError('The output already exists: %s' % out)
    copies = {w: [os.path.abspath(p) for p in ps] for w, ps in copies.items()}
    if not copies or not all(copies.values()): raise OmfError('There are no WAV copies to use.')
    o = _Omf(src); clips, nest, _ = _read(o); names = o.wavs(); files = {w: [m for m, x in names.items() if x == w] for w in copies}; old = {i: dict(x) for i, x in o.F.items()}
    if lost := sorted(w for w in copies if not files[w]): raise OmfError('%d sound files are not in this OMF: %s' % (len(lost), _some(lost)))
    paths = [p for ps in copies.values() for p in ps]; taken = {w.lower() for w in names.values()}
    for p in paths:
        if (n := os.path.basename(p).lower()) in taken: raise OmfError('Two sound files in the OMF would have the same name: %s' % os.path.basename(p))
        taken.add(n)
    if lost := [p for p in paths if not os.path.isfile(p)]: raise OmfError('%d WAV copies are missing: %s' % (len(lost), _some(lost)))
    rates = {struct.unpack('<ii', o.get(s, 'MSLT:EditRate')) for _, s, _ in o.audio_slots()}
    if len(rates) != 1: raise OmfError('The tracks of this OMF do not share one sample rate and start.')
    hz = rates.pop()[0]; wavs = {w: [_wav(p, hz) for p in ps] for w, ps in copies.items()}
    inside = {o.get(d, 'MDAT:MobID') for d in o.refs(1, 'HEAD:MediaData')} if o.key(1, 'HEAD:MediaData') else set()
    for w, mobs in files.items():
        if any(o.get(m, 'MOBJ:MobID') in inside for m in mobs): raise OmfError('The sound of "%s" is inside this OMF, so it cannot be replaced by WAV copies.' % w)
    channel = {w: _channels(o, w, mobs, len(copies[w])) for w, mobs in files.items()}
    want = [c._replace(wav=os.path.basename(copies[c.wav][channel[c.wav][m, _slot(o, m, sc, channel[c.wav], c.wav)] - 1])) if c.wav in copies else c for c in clips for m, sc in [_last(o, nest[c.id])]]

    ids = {o.get(m, 'MOBJ:MobID') for mobs in files.values() for m in mobs}; uses, owner = _links(o); near = [i for k in ids for i in uses[k]]; masters = {owner[i][0] for i in near if i in owner}
    may = {1, *near, *(p for x in masters for p in uses[o.get(x, 'MOBJ:MobID')]), *(i for m in (*masters, *(m for mobs in files.values() for m in mobs)) for i in _tree(o, m))}
    _divide(o, [m for mobs in files.values() for m in mobs])
    uses, owner = _links(o)
    for w, mobs in files.items(): _replace(o, w, wavs[w], hz, mobs, channel[w], uses, owner)

    fd, tmp = tempfile.mkstemp(suffix='.part', dir=os.path.dirname(os.path.abspath(out))); os.close(fd)
    try:
        write(tmp, o.F); new = _Omf(tmp); have = new.wavs(); where = {os.path.basename(p): p for p in paths}
        lists = lambda f, i: {r for _, r in f[i].values() if r is not None}
        same = set(old) - may - {r for i in may if i in old for r in lists(old, i)}
        if (_read(new)[0] != want or {i: x for i, x in new.F.items() if i != 1} != {i: x for i, x in o.F.items() if i != 1} or any(new.F.get(i) != old[i] for i in same)
                or any(x not in new.F for i in new.F if i not in new.name for x in new.links(i)) or any(have.get(m) != w for m, w in names.items() if w not in copies)
                or set(have.values()) - set(where) != set(names.values()) - set(copies)): raise OmfError(FAULT)
        if os.path.exists(out): raise OmfError('The output already exists: %s' % out)
        os.rename(tmp, out)
    finally:
        if os.path.exists(tmp): os.remove(tmp)
    return {w: where[w] for w in where if w in have.values()}
