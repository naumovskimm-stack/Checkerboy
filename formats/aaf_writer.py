"""Saves the clips of an OMF as one AAF with the sound inside, every clip on a chosen track, mono or stereo.

write_aaf(src, audio_folder, out, tracks, clips, fps, handle=None, say=None, copies=None, leave_out=(), apart=False) -> [out]
    src           the OMF that read_timeline has read. Only read. Clip gain and fades come from it.
    audio_folder  the folder with its audio files, WAV or AIFF, 16 or 24 bit. Only read.
    tracks        [("MUS S1", 2), ("FX 1m ", 1)]: every track name exactly, top to bottom, 1 = mono, 2 = stereo.
                  Tracks that get no clip are left out of the file.
    clips         [{"track": "MUS S1", "left": clip, "right": clip}, {"track": "FX 1m ", "clip": clip}], clip = a Clip or its id.
                  For one mono clip on a stereo track give the same clip as left and right.
    fps           frames in a second, exactly as in the OMF: 24, 25, 30, Fraction(24000, 1001) for 23.976 or Fraction(30000, 1001) for 29.97
    leave_out     ids of the clips that must not be in the AAF. Every other clip must be in clips, once.
    handle, say, copies, apart   as in embed()
Raises OmfError with a plain message when something does not fit; then no file is written.

This file does not decide which clips are a pair or where a clip goes. Left and right must start and end together, with the
same fades and the same volume, because an AAF has only one of these for a stereo clip.
Places, lengths, fades, clip gain, names and time stamps stay as they are in the OMF. Fades between two tracks and beside
left-out clips work as in write_sorted (see timeline.py). NOT in the AAF: pan. The sides of a stereo clip are left and right.
The tracks of an AAF count in frames when a frame is a whole number of samples (2000, 1920, 1600, and 2002 at 23.976) and every clip and
fade in the file lies on a whole frame. The start inside a recording may be off the frame: then up to one frame at the start of the
recording is left out. Else all tracks count in samples: when one clip or fade is beside the frames, and always at 29.97, where a frame is
1601.6 samples. So no place is ever rounded. Only the time code counts frames, as always. Drop frame changes only its mark, not any place.

grid(clips, fps) -> what the tracks will count as one, in samples: the samples in a frame, or 1. clips = the Clips that go into the AAF
(without the left-out ones), fps as for write_aaf. For the size of the file before it is saved.

How it is stored: as Premiere does it, see AAF_STEREO.md. pyaaf2 (vendor) writes a small AAF with an empty place for every sound.
_lay then writes the real file with the sounds, as AIFF-C. pyaaf2 needs hours for that and makes damaged files when they are big.
Up to 2 GB the file has the normal type (version 3). Above that it is version 4 with sectors of 512 bytes, as Premiere does it.

Opened in Pro Tools by the user (27 Dec 2026): small files with this kind of sound entries, clips with gain, and a stereo track.
30 Dec 2026: a small 29.97 file, its tracks count in samples, opens too ("AAF test 18"). Its first clip starts at the right time, 01:00:01:20.
NOT tried there: 23.976, 29.97 drop frame, tracks that count in samples at the other rates, fades made by us, a full size file from here, a file over 2 GB, apart.
"""
import array, io, mmap, os, shutil, struct, sys, tempfile, urllib.parse
from collections import defaultdict
from fractions import Fraction
from itertools import chain
from embed import BLOCK, _file, _turn, joined
from timeline import OmfError, _Omf, _check, _read, _some

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'vendor'))
import aaf2                                                             # noqa: E402
import aaf2.file as library                                             # noqa: E402
from aaf2.auid import AUID                                              # noqa: E402
from aaf2.mobid import MobID                                            # noqa: E402
from aaf2.rational import AAFRational                                   # noqa: E402

BIG = 2_000_000_000                             # from here the file is of the type for big files
STRING = AUID('01100200-0000-0000-060e-2b3401040101')
CONTAINER_AAF = AUID('4313b571-d8ba-11d2-809b-006008143e6f')
AIFC = AUID('4b1c1a45-03f2-11d4-80fb-006008143e6f')
TAGS, RATIONAL = '05060800-0000-0000-060e-2b3401040101', '03010100-0000-0000-060e-2b3401040101'
COMBINER, GAIN, DISSOLVE = '6b46dd7a-132d-4856-ab21-8b751d8462ec', '9d2ea894-0968-11d3-8a38-0050040ef7d2', '0c3bea41-fc05-11d2-8a29-0050040ef7d2'
LEVEL, AMPLITUDE, LINEAR = 'e4962320-2267-11d3-8a4c-0050040ef7d2', 'e4962321-2267-11d3-8a4c-0050040ef7d2', '5b6c85a4-0ede-11d3-80a9-006008143e6f'
OUTSIDE = AUID('0e24dd54-66cd-4f1a-b0a0-670ac3a7a0b3')
OLD_ID = 'urn:smpte:umid:060a2b34.01010101.01010f00.13000000.060e2b34.7f7f2a80.%08x.%04xbf08'
MASTER_ID = 'urn:smpte:umid:060a2b34.01010105.01010d12.13%06x.28375000.%08x.%04xc2f2.%08x'
RATES = Fraction(24000, 1001), Fraction(24), Fraction(25), Fraction(30000, 1001), Fraction(30)
EMPTY = 4096                                    # bytes that keep the place of a sound; smaller streams are stored in another way
FAULT = 'The new AAF did not pass its own check, so it was not saved. This is a fault in the program.'


# what the OMF says

def _known(fps): return next((f for f in RATES if abs(f - Fraction(fps)) < Fraction(1, 100)), None)      # some programs write 29.97 as 2997/100, or 23.976 as 2397/100


def grid(clips, fps, rate=48000):
    fps = _known(fps)
    if not fps or rate % fps: return 1
    frame = int(rate / fps); return 1 if any(x % frame for c in clips for x in (c.start, c.end, c.fade_in, c.fade_out)) else frame


def _clock(o):
    """-> samples in a second, frames in a second, first frame, drop frame"""
    rates = {struct.unpack('<ii', o.get(s, 'MSLT:EditRate')) for _, s, _ in o.audio_slots()}
    if len(rates) != 1: raise OmfError('The tracks of this OMF do not share one sample rate.')
    (up, down), = rates
    for s in o.refs(o.timeline, 'MOBJ:Slots'):
        seg = o.ref(s, 'MSLT:Segment')
        if o.cls(seg) == 'TCCP':
            return up // down, Fraction(*struct.unpack('<ii', o.get(s, 'MSLT:EditRate'))), o.int(seg, 'TCCP:Start'), any(o.get(seg, 'TCCP:Drop'))
    raise OmfError('This OMF has no time code, so the start of the session is not known.')


def _args(o, effect): return {o.int(s, 'ESLT:ArgID'): o.ref(s, 'ESLT:ArgValue') for s in o.refs(effect, 'EFFE:EffectSlots')}
def _pair(o, i, n): return Fraction(*struct.unpack('<ii', o.get(i, n)))
def _points(o, v): return sorted(((_pair(o, p, 'CTLP:Time'), _pair(o, p, 'CTLP:Value')) for p in o.refs(v, 'VVAL:PointList')), key=lambda p: p[0])


def _digits(gain): return 8 if max(v for _, v in gain) < 20 else 6          # decimals of the volume, so that it fits in 32 bits


def _gain(o, nest, name, size):
    """-> ((sample, volume), ...) from the first to the last sample of the clip, None when nothing changes the volume. 1 = as recorded."""
    still, moving = Fraction(1), []
    for e in o.refs(nest, 'NEST:Slots')[1:]:
        if o.cls(e) != 'EFFE' or o.text(o.ref(e, 'EFFE:EffectKind'), 'EDEF:EffectID') != 'omfi:effect:MonoAudioGain': raise OmfError('Clip "%s" has an effect that is not known yet, so it cannot go into an AAF.' % name)
        for no, v in _args(o, e).items():
            if no == 1 and o.cls(v) == 'CVAL': still *= _pair(o, v, 'CVAL:Value')
            elif no == 2 and o.cls(v) == 'VVAL' and not moving:
                moving = _points(o, v)
                if o.get(v, 'VVAL:Interpolation') != b'\2\0' and len({y for _, y in moving}) > 1: raise OmfError('The volume of clip "%s" moves in a way that is not known yet, so it cannot go into an AAF.' % name)
            elif no > 0: raise OmfError('Clip "%s" has an effect that is not known yet, so it cannot go into an AAF.' % name)

    def at(t):
        before = [p for p in moving if p[0] <= t]; after = [p for p in moving if p[0] > t]
        if not before or not after: return (before[-1] if before else after[0])[1]
        (a, x), (b, y) = before[-1], after[0]; return x + (y - x) * (t - a) / (b - a)
    points = [(0, at(0)), *((round(t * size), v) for t, v in moving if 0 < t < 1), (size, at(1))] if moving else [(0, Fraction(1)), (size, Fraction(1))]
    points = tuple((t, round(v * still, 8)) for t, v in points); points = tuple((t, round(v, _digits(points))) for t, v in points)
    if len({v for _, v in points}) == 1: points = points[0], points[-1]
    if any(not 0 <= v < 1000 for _, v in points): raise OmfError('The volume of clip "%s" cannot be written.' % name)
    return None if {v for _, v in points} == {1} else points


def _linear(o, tran, name):
    v = _args(o, o.ref(tran, 'TRAN:Effect')).get(-3)
    if v is None or o.cls(v) != 'VVAL' or o.get(v, 'VVAL:Interpolation') != b'\2\0' or _points(o, v) != [(0, 0), (1, 1)]: raise OmfError('A fade of clip "%s" has a curve that is not known yet, so it cannot go into an AAF.' % name)


def _place(all_, nest, tran, o, tracks, clips, leave_out):
    """-> [(track, 1 or 2, [(left, right or None, gain)] in time order)], everything checked"""
    by = {c.id: c for c in all_}; sides = dict(tracks); order = [t for t, _ in tracks]; placement = {}; other = {}; seen = set(); gain = {}
    if any(n not in (1, 2) for _, n in tracks): raise OmfError('A track can only be mono (1) or stereo (2).')
    key = lambda c: getattr(c, 'id', c)
    for e in clips:
        t = e.get('track'); pair = [key(e[k]) for k in (('clip',) if 'clip' in e else ('left', 'right')) if e.get(k) is not None]; two = sides.get(t) == 2
        if gone := [i for i in pair if i not in by]: raise OmfError('%d clip ids are not in this OMF: %s' % (len(gone), _some(gone)))
        if t not in sides: raise OmfError('Target tracks are not in the track list: %r' % (t,))
        if len(pair) != 1 + two or set(e) != ({'track', 'left', 'right'} if two else {'track', 'clip'}): raise OmfError('Track %r is %s, so a clip on it needs %s.' % (t, 'stereo' if two else 'mono', 'a left and a right side' if two else 'exactly one sound'))
        if twice := set(pair) & seen: raise OmfError('Clips are placed twice: %s' % _some(sorted(twice)))
        seen |= set(pair); a = by[pair[0]]; b = by[pair[-1]]
        for c in {a, b}: gain[c.id] = _gain(o, nest[c.id], c.name, c.end - c.start)
        if a[2:4] + a[7:9] != b[2:4] + b[7:9] or gain[a.id] != gain[b.id]: raise OmfError('The left and right side of a stereo clip do not have the same place, fades and volume: %s and %s' % (a.name, b.name))
        placement[a.id] = t; other[a.id] = b.id
    wrong = [i for i in leave_out if i not in by] + [i for i in seen if i in leave_out]
    if wrong: raise OmfError('These clips cannot be left out, they are placed or not in this OMF: %s' % _some(wrong))
    if lost := [c.id for c in all_ if c.id not in seen and c.id not in leave_out]: raise OmfError('%d clips have no target track: %s' % (len(lost), _some(lost)))
    rows = _check([c for c in all_ if c.id in placement], placement, order, set())
    if not rows: raise OmfError('Every clip is left out, so there is nothing to write.' if all_ else 'There are no clips in this OMF.')
    for t, row in rows.items():
        for a in row:
            for c in {a, by[other[a.id]]}:
                for side in ('in', 'out'):
                    if (c.id, side) in tran: _linear(o, tran[c.id, side], c.name)
            if placement.get(a.fade_in_with) == t and by[other[a.id]].fade_in_with != other[a.fade_in_with]: raise OmfError('The left and right side of a stereo clip fade over from clips that are not a pair: %s' % a.name)
    return [(t, sides[t], [(a, by[other[a.id]] if sides[t] == 2 else None, gain[a.id]) for a in row]) for t, row in rows.items()]


def _recordings(plan, folder, copies, handle, frame, rate, apart):
    """-> {(file name, part of a frame): _Sound}, {clip id: its key in there}. With apart there is a third number in the key, for every used part that does not touch another one. The start of every clip is then a whole number of frames after the start of its sound."""
    uses = defaultdict(list); known = {}; out = {}; keys = {}
    for _, _, row in plan:
        for a, b, _ in row:
            for c in {a, b or a}: uses[c.wav, c.wav_start % frame].append(c)
    where = {w: copies.get(w) or os.path.join(folder, w) for w, _ in uses}
    if lost := sorted(w for w, p in where.items() if not os.path.isfile(p)): raise OmfError('%d audio files are missing: %s' % (len(lost), _some(lost)))
    for (w, part), l in uses.items():
        if w not in known: known[w] = _file(where[w], rate)
        s = known[w]; first = min(c.wav_start for c in l); last = max(c.wav_start + c.end - c.start for c in l)
        if first < 0: raise OmfError('A clip starts before the start of its audio file: %s' % w)
        if last > s.n + rate: raise OmfError('This audio file is %.1f seconds too short for its clip: %s' % ((last - s.n) / rate, w))
        for no, l in enumerate([[x[2] for x in g] for g in joined([(c.wav_start, c.wav_start + c.end - c.start, c) for c in l], -(-handle // frame) * frame, handle)] if apart else [l]):
            if apart: first = min(c.wav_start for c in l); last = max(c.wav_start + c.end - c.start for c in l)
            a, b = part, max(s.n, last); key = (w, part, no) if apart else (w, part)
            if handle is not None: a = max(part, first - -(-handle // frame) * frame); b = max(last, min(s.n, last + handle))
            b = max(b, a + -(-EMPTY // s.frame))     # a very short sound gets some silence, so that all are stored in one way
            if (b - a) * s.frame > 4_000_000_000: raise OmfError('This recording is too long for an AAF: %s' % w)
            out[key] = s._replace(a=a, b=b); keys.update((c.id, key) for c in l)
    return out, keys


# the sound, as AIFF-C

def _head(s, rate, n):
    """the bytes before the samples, n = 0: the short form for the description"""
    bits = s.frame * 8; k = rate.bit_length()
    body = struct.pack('>hIhHQ', 1, n, bits, 16382 + k, rate << (64 - k)) + b'NONE\x0eNot Compressed\0'
    comm = b'AIFCCOMM' + struct.pack('>I', len(body)) + body; size = n * s.frame
    if not n: return b'FORM' + struct.pack('>I', len(comm)) + comm
    return b'FORM' + struct.pack('>I', len(comm) + 16 + size + size % 2) + comm + b'SSND' + struct.pack('>III', size + 8, 0, 0)


def _size(s): n = (s.b - s.a) * s.frame; return 74 + n + n % 2


def _aifc(s, rate):
    yield _head(s, rate, s.b - s.a)
    end = min(s.b, s.n); left = max(0, end - s.a) * s.frame
    with open(s.path, 'rb') as f:
        f.seek(s.at + s.a * s.frame)
        while left:
            d = f.read(min(BLOCK - BLOCK % s.frame, left)); left -= len(d)
            if not d or len(d) % s.frame: raise OmfError('This audio file cannot be read to its end: %s' % s.path)
            yield d if s.turn else _turn(d, s.frame)      # AIFF-C has the highest byte first
    yield bytes((s.b - max(end, s.a)) * s.frame + (s.b - s.a) * s.frame % 2)


# the small AAF without the sound

def fixes(f):
    """Bring pyaaf2's empty file closer to a file from Avid's own library."""
    md = f.metadict
    # Avid's reader 1.1.6 (the one in Pro Tools) crashes on this one optional definition
    head = md.classdefs_by_name['Header']['Properties']
    for key in [k for k in head.references if head[k].property_name == 'PrimaryMob']:
        head.pop(key)
    for cls in ('TypeDefinitionEnumeration', 'TypeDefinitionRecord', 'TypeDefinitionExtendibleEnumeration'):
        for p in md.classdefs_by_name[cls]['Properties'].value:
            if p.property_name in ('ElementNames', 'MemberNames'):
                p.property_entries[11].data = STRING.bytes_le
                p._typedef_id = None
    for c in md.classdefs_by_auid.values():
        for p in c['Properties'].value:
            e = p.property_entries.get(14)
            if e is not None and bytes(e.data) == b'\0':
                del p.property_entries[14]
    ident = f.header['IdentificationList'].value[0]
    ident['CompanyName'].value, ident['ProductName'].value = 'Checkerboy', 'Checkerboy'
    ident['ProductVersionString'].value = '1.0'
    ident['Platform'].value = 'Windows'
    for key in ('ProductVersion', 'ToolkitVersion'):
        ident[key].value = {'major': 1, 'minor': 0, 'tertiary': 0, 'patchLevel': 0, 'type': 'VersionReleased'}


class _Memory(library.AAFFile):
    """An AAF that is read from bytes. On the disk the virus scanner of Windows holds a new AAF with many clips for almost a minute.
    Or from an open file (open_aaf.py): the library itself keeps a damaged file open, so nobody could replace it."""

    def __init__(self, data):
        self.mode, self.f = 'rb', data if hasattr(data, 'read') else io.BufferedReader(io.BytesIO(data)); self.cfb = library.CompoundFileBinary(self.f, 'rb'); self.weakref_table = []      # the rest is as in the library
        self.manager, self.create, self.is_open = library.AAFObjectManager(self), library.AAFFactory(self), True; self.read_reference_properties()
        self.metadict = library.MetaDictionary(self); self.metadict.dir = self.cfb.find('/MetaDictionary-1'); self.manager['/MetaDictionary-1'] = self.metadict
        self.root = self.manager.read_object('/'); self.metadict.read_properties()


class _Skeleton:
    """Everything of the AAF except the samples. A place for a sound starts with mark and its number."""

    def __init__(self, f, name, plan, sounds, keys, rate, fps, frame, start, drop, total, mark):
        """frame: how many samples the tracks count as one. total: length in samples"""
        self.f, self.c, self.rate, self.ids = f, f.create, rate, set()
        self.fps, self.count = AAFRational(fps), round(fps)       # the real rate, and how the time code counts
        self.frame = frame; unit = AAFRational(Fraction(rate, frame)); long = -(-total // frame); fixes(f); self.define(); files = {}
        for no, (key, s) in enumerate(sounds.items()): files[key] = self.recording(key[0], s, mark + struct.pack('<Q', no))
        self.masters = {}; self.files = files; self.sounds = sounds; self.keys = keys
        comp = self.c.CompositionMob(name); comp['MobID'].value = self.new_id(OLD_ID); comp.usage = 'Usage_TopLevel'; f.content.mobs.append(comp)
        for no, (track, sides, row) in enumerate(plan, 1):
            slot = self.slot(comp, unit, track, no); seq = slot.segment = self.c.Sequence('sound', long); seq.components.extend(self.row(row, long))
            if sides == 2: slot['TimelineMobAttributeList'].value = [self.c.TaggedValue('_TRACK_FORMAT', 2)]
        tc = self.c.Timecode(self.count, drop=drop, length=-(-total * fps // rate)); tc.start = start; self.slot(comp, self.fps, 'TC1', 1).segment = tc

    def define(self):
        f, c, d = self.f, self.c, self.f.dictionary; classes = f.metadict.classdefs_by_name
        classes['TimelineMobSlot'].register_propertydef('TimelineMobAttributeList', '107f8331-1914-4234-b2c4-5a3eb755b7ca', None, TAGS, True)
        classes['VaryingValue'].register_propertydef('Wal_Extrapolation', '8f2b8bae-b685-4939-b3a5-6373633b3e6c', None, '01030100-0000-0000-060e-2b3401040101', True)
        classes['VaryingValue'].register_propertydef('Wal_FieldCount', '2902558b-acfa-439e-a1cd-9fa1e8f891ef', None, '01010600-0000-0000-060e-2b3401040101', True)
        self.linear = c.InterpolationDef(LINEAR, 'LinearInterp', 'Linear keyframe interpolation'); d.register_def(self.linear)
        for auid, name in ((LEVEL, 'Level'), (AMPLITUDE, 'Amplitude multiplier')):
            p = c.ParameterDef(auid, name, name, AUID(RATIONAL)); p['DisplayUnits'].value = ' '; d.register_def(p)
        ops = []
        for auid, name, inputs, parameter in ((COMBINER, 'Audio Channel Combiner', 1, None), (GAIN, 'Mono Audio Gain', 1, AMPLITUDE), (DISSOLVE, 'Mono Audio Dissolve', 2, LEVEL)):
            op = c.OperationDef(auid, name, '' if parameter else name); d.register_def(op); ops.append(op); op.media_kind, op.number_inputs, op['IsTimeWarp'].value = 'sound', inputs, False
            if parameter: op['Bypass'].value = 0; op['ParametersDefined'].value = [d.lookup_parameterdef(AUID(parameter))]
            else: op['OperationCategory'].value = 'OperationCategory_Effect'
        self.combiner, self.gain, self.dissolve = ops
        self.codec = next((x for x in d['CodecDefinitions'].value if x.auid == AIFC), None) if d.get('CodecDefinitions') else None
        if not self.codec: self.codec = c.CodecDef(d, AIFC, 'AIFC Codec', 'Handles RIFF AIFC data.', 'AIFCDescriptor', ['DataDef_Sound']); d.register_def(self.codec)
        self.container = next(x for x in d['ContainerDefinitions'].value if x.auid == CONTAINER_AAF)

    def new_id(self, form):
        """Pro Tools keeps only the last 8 bytes of some IDs, so these are never the same twice."""
        r = lambda n: int.from_bytes(os.urandom(n), 'big')
        while True:
            i = form % ((r(4), r(2)) if form == OLD_ID else (r(3), r(4), r(2), r(4)))
            if i[-17:] not in self.ids: self.ids.add(i[-17:]); return MobID(i)

    def slot(self, mob, rate, name, number=None):
        s = mob.create_timeline_slot(rate); s.name = name
        if number is not None: s['PhysicalTrackNumber'].value = number
        return s

    def recording(self, wav, s, place):
        """where the sound came from, and the sound itself"""
        c, n = self.c, s.b - s.a
        src = c.SourceMob('Import' + wav); src['MobID'].value = self.new_id(OLD_ID); self.f.content.mobs.append(src); src.descriptor = c.ImportDescriptor()
        loc = c.NetworkLocator(); loc['URLString'].value = 'file:////Users/test/AAF%20Media/' + urllib.parse.quote(wav); src.descriptor['Locator'].value = [loc]
        a1 = src.create_empty_slot(self.rate, 'sound'); a1.name, a1.segment.length, a1['PhysicalTrackNumber'].value = 'A1', 12947040, 0
        tc = src.create_timecode_slot(self.fps, self.count, length=10368000); tc.name = 'TC1'; tc['PhysicalTrackNumber'].value = 1
        file = c.SourceMob(); file['MobID'].value = self.new_id(OLD_ID); self.f.content.mobs.append(file)
        data, slot = file.create_essence(self.rate, 'sound'); slot.name = 'Test'; slot['PhysicalTrackNumber'].value = 1
        stamp = struct.unpack_from('<Q', s.bext, 338)[0] if len(s.bext) >= 346 else 0      # time stamp of the first sample
        slot.segment = src.create_source_clip(a1.slot_id, (stamp if stamp < 2 ** 62 else 0) + s.a, n, 'sound')
        d = file.descriptor = c.AIFCDescriptor(); d['SampleRate'].value, d['Length'].value = self.rate, n
        d['ContainerFormat'].value, d['CodecDefinition'].value, d['Summary'].value = self.container, self.codec, bytearray(_head(s, self.rate, 0))
        data.open('w').write(place.ljust(EMPTY, b'\0')); return file

    def master(self, clip):
        """the clip name that Pro Tools shows"""
        key = self.keys[clip.id]; k = (clip.name, *key)
        if k not in self.masters:
            m = self.masters[k] = self.c.MasterMob(clip.name); m['MobID'].value = self.new_id(MASTER_ID); self.f.content.mobs.append(m)
            s = self.slot(m, self.rate, 'A Slot'); n = self.sounds[key].b - self.sounds[key].a; s.segment = self.c.Sequence('sound', n)
            s.segment.components.append(self.files[key].create_source_clip(1, 0, n, 'sound')); m['UserComments'].value = [self.c.TaggedValue(x, '') for x in ('Scene', 'Take')]
        return self.masters[k], self.sounds[key].a

    def varying(self, parameter, points):
        v = self.c.VaryingValue(); v['Definition'].value = AUID(parameter); v['Interpolation'].value = self.linear; l = []
        for time, value in points: p = self.c.ControlPoint(); p['Time'].value = AAFRational(*time); p['Value'].value = AAFRational(*value); l.append(p)
        v['PointList'].value = l; v['Wal_Extrapolation'].value = OUTSIDE; v['Wal_FieldCount'].value = 2; return v

    def clip(self, left, right, gain):
        n = (left.end - left.start) // self.frame; l = []
        for c in (left, right) if right else (left,): m, a = self.master(c); l.append(m.create_source_clip(1, (c.wav_start - a) // self.frame, n, 'sound'))
        x = l[0]                                # the start counts like the track, as Premiere does it
        if right: x = self.c.OperationGroup(self.combiner, n, 'sound'); x['InputSegments'].value = l
        if gain:
            size = left.end - left.start; d = 10 ** _digits(gain); g = self.c.OperationGroup(self.gain, n, 'sound'); g['InputSegments'].value = [x]
            g['Parameters'].value = [self.varying(AMPLITUDE, [((t, size), (round(v * d), d)) for t, v in gain])]
            g['Attributes'].value = [self.c.TaggedValue('_EFFECT_PLUGIN_NAME', 'Mono Audio Gain'), self.c.TaggedValue('_EFFECT_PLUGIN_CLASS', 'AAF Edit Protocol')]; x = g
        return x

    def fade(self, n, cut):
        g = self.c.OperationGroup(self.dissolve, n, 'DataDef_LegacySound'); g['InputSegments'].value = []
        g['Parameters'].value = [self.varying(LEVEL, [((0, 100000), (0, 10 ** 9)), ((100000, 100000), (0, 10 ** 9))])]      # zero twice, as Premiere writes it
        t = self.c.Transition('DataDef_LegacySound', n); t['OperationGroup'].value = g; t.cutpoint = cut; return t

    def row(self, row, total):
        """the pieces of one track, with the same rules as in write_sorted"""
        here = {a.id for a, _, _ in row}; pos = 0; out = []; silence = lambda n: self.c.Filler('sound', n)
        for a, b, gain in row:
            start, end, into, off = (x // self.frame for x in (a.start, a.end, a.fade_in, a.fade_out))
            if a.fade_in_with not in here:      # else the crossfade is already there
                if start + into > pos: out.append(silence(start + into - pos))
                if into: out.append(self.fade(into, 0))
            out.append(self.clip(a, b, gain)); pos = end - off
            if off: out.append(self.fade(off, off // 2 if a.fade_out_with in here else off))
        if total > pos: out.append(silence(total - pos))
        return out


def read_aaf(path):
    """What is in an AAF of ours, read from the file alone (a path, or its bytes). All times in samples.
    -> (rate, fps, first frame, drop, frames in a second as the time code counts, its length in frames), [(track, sides, [(start, end, fade in, fade out, faded from before, faded into next, gain,
        ((clip name, first bytes of the sound, start in the recording by its time stamp, length of the sound), ...one per side))])]"""
    kind = lambda x: type(x).__name__
    with _Memory(path) if isinstance(path, bytes) else aaf2.open(path, 'r') as f:
        comp, = f.content.toplevel(); clock = None; rows = []; known = {}
        for slot in comp.slots:
            seg = slot.segment; fps = slot.edit_rate
            if kind(seg) == 'Timecode': clock = Fraction(fps.numerator, fps.denominator), seg.start, bool(seg.drop), seg.fps, seg.length; continue
            mark = slot.get('TimelineMobAttributeList'); mark = {t.name: t.value for t in mark.value} if mark is not None else {}
            pos = 0; row = []; before = fade = None
            for x in seg.components:
                if kind(x) == 'Transition':
                    g = x['OperationGroup'].value; v, = g['Parameters'].value; n = x.length
                    if fade or before is None or g.length != n or str(g.operation.auid) != DISSOLVE or str(v['Interpolation'].value.auid) != LINEAR: raise ValueError('fade')
                    if before == 'clip': row[-1][3] = n
                    fade = n, before, x.cutpoint; pos -= n; continue
                y, gain = x, None
                if kind(y) == 'OperationGroup' and str(y.operation.auid) == GAIN:
                    v, = y['Parameters'].value; gain = tuple((p['Time'].value, p['Value'].value) for p in v['PointList'].value); inner, = y['InputSegments'].value
                    if inner.length != y.length or str(v['Interpolation'].value.auid) != LINEAR: raise ValueError('gain')
                    y = inner
                parts = [y]
                if kind(y) == 'OperationGroup':
                    parts = list(y['InputSegments'].value)
                    if str(y.operation.auid) != COMBINER or len(parts) != 2 or any(p.length != y.length for p in parts): raise ValueError('pair')
                now = 'silence' if kind(y) == 'Filler' else 'clip'
                if now == 'clip':
                    if len(parts) != mark.get('_TRACK_FORMAT', 1): raise ValueError('mono clip on a stereo track, or the other way round')
                    sides = []
                    for p in parts:
                        m = p.mob
                        if m.mob_id not in known:
                            s = m.slot_at(p['SourceMobSlotID'].value); inner, = s.segment.components; file = inner.mob; tape = file.slot_at(1).segment
                            if inner.start or not inner.length == file.descriptor['Length'].value == tape.length == s.segment.length or tape.mob is None: raise ValueError('recording')
                            known[m.mob_id] = m.name, bytes(file.essence.open('r').read(64)), tape.start, inner.length, s.edit_rate
                        name, first, tape, n, rate = known[m.mob_id]; sides.append((name, first, (p.start, tape), n))
                    row.append([pos, pos + x.length, 0, 0, False, False, gain, sides])
                if fade:
                    if min(fade[0], x.length) != fade[0] or fade[2] != {('silence', 'clip'): 0, ('clip', 'silence'): fade[0], ('clip', 'clip'): fade[0] // 2}[fade[1], now]: raise ValueError('fade')
                    if now == 'clip': row[-1][2] = fade[0]
                    if (fade[1], now) == ('clip', 'clip'): row[-1][4] = row[-2][5] = True
                before, fade = now, None; pos += x.length
            if fade or pos != seg.length: raise ValueError('length')
            rows.append((slot.name, slot['PhysicalTrackNumber'].value, mark.get('_TRACK_FORMAT', 1), row, Fraction(fps.numerator, fps.denominator)))
    if [n for _, n, *_ in rows] != list(range(1, len(rows) + 1)): raise ValueError('track numbers')
    rate, = {int(x[4]) for x in known.values()}; out = []
    for t, _, sides, row, unit in rows:
        frame = Fraction(rate) / unit
        if frame.denominator != 1: raise ValueError('a track that does not count in whole samples')
        frame = int(frame)
        out.append((t, sides, [(*(v * frame for v in r[:4]), r[4], r[5], r[6] and tuple((round(Fraction(a.numerator, a.denominator) * (r[1] - r[0]) * frame), round(Fraction(b.numerator, b.denominator), 8)) for a, b in r[6]),
                                tuple((name, first, at * frame + tape, n) for name, first, (at, tape), n in r[7])) for r in row]))
    return (rate, *clock), out


# the real file

def _chain(fat, i):
    while i < 0xfffffffa: yield i; i = fat[i]


def _parts(d):
    """-> directory, small streams, their table, {number in the directory: bytes} of the other streams"""
    u = lambda at: struct.unpack_from('<I', d, at)[0]; size = 512; sector = lambda i: d[(i + 1) * size:(i + 2) * size]
    if len(d) % size or u(68) < 0xfffffffa and u(72) == 0 or struct.unpack_from('<H', d, 30)[0] != 9: raise OmfError(FAULT)
    table = list(struct.unpack_from('<109I', d, 76)); i = u(68)
    for _ in range(u(72)): x = struct.unpack('<128I', sector(i)); table += x[:127]; i = x[127]
    fat = array.array('I', b''.join(sector(i) for i in table if i < 0xfffffffa)); get = lambda i: b''.join(map(sector, _chain(fat, i)))
    entries = bytearray(get(u(48))); streams = {}; small = b''
    for at in range(0, len(entries), 128):
        kind = entries[at + 66]; first, n = struct.unpack_from('<IQ', entries, at + 116)
        if kind == 5: small = get(first)[:n]
        elif kind == 2 and n >= 4096: streams[at] = get(first)[:n]
    return entries, small, get(u(60)) if u(64) else b'', streams


def _lay(small, out, sounds, mark, rate, say):
    """Writes the real file: everything from the small one (its bytes), with the sounds in their places. -> what every stream must hold, for the check"""
    entries, mini, minifat, streams = _parts(small); sounds = list(sounds.values()); todo = []; used = set()
    for at, x in streams.items():
        no = struct.unpack_from('<Q', x, len(mark))[0] if x.startswith(mark) else None
        if no is not None: used.add(no)
        todo.append((at, x if no is None else sounds[no]))
    if used != set(range(len(sounds))) or len(todo) != len(sounds) + sum(isinstance(x, bytes) for _, x in todo): raise OmfError(FAULT)
    sectors = lambda n: -(-n // 512); runs = []; pos = 0       # runs: where every piece starts, in sectors, and how long it is
    def place(n):
        nonlocal pos
        runs.append((pos, sectors(n))); pos += sectors(n); return runs[-1][0]
    todo.sort(key=lambda x: not isinstance(x[1], bytes))      # the sounds go to the end
    length = lambda x: len(x) if isinstance(x, bytes) else _size(x)
    dir_at = place(len(entries)); minifat_at = place(len(minifat)) if minifat else 0xfffffffe; mini_at = place(len(mini)) if mini else 0xfffffffe
    struct.pack_into('<IQ', entries, 116, mini_at, len(mini))
    for at, x in todo: struct.pack_into('<IQ', entries, at + 116, place(length(x)), length(x))
    data = pos; fats = difats = 0
    while (new := (-(-(data + fats + difats) // 128), max(0, -(-(fats - 109) // 127)))) != (fats, difats): fats, difats = new
    total = (1 + data + fats + difats) * 512; big = total >= BIG
    head = bytearray(small[:76]) + b'\xff' * 436; struct.pack_into('<H', head, 26, 4 if big else 3)
    list_ = list(range(data, data + fats)); struct.pack_into('<IIIIIIIIII', head, 40, 0, fats, dir_at, 0, 4096, minifat_at, sectors(len(minifat)), data + fats if difats else 0xfffffffe, difats, 0)
    struct.pack_into('<%dI' % min(109, fats), head, 76, *list_[:109])
    with open(out, 'wb') as f:
        f.write(head)
        for x in chain((bytes(entries), minifat, mini), (x for _, x in todo)):
            for part in (x,) if isinstance(x, bytes) else _aifc(x, rate):
                f.write(part)
                if x is not part: say(len(part))
            f.write(bytes(-f.tell() % 512))
        if f.tell() != (1 + data) * 512: raise OmfError(FAULT)
        for at, n in runs:
            if n: array.array('I', range(at + 1, at + n)).tofile(f); f.write(b'\xfe\xff\xff\xff')
        f.write(b'\xfd\xff\xff\xff' * fats + b'\xfc\xff\xff\xff' * difats); f.write(b'\xff' * ((1 + data + fats) * 512 - f.tell()))
        for i in range(difats):
            x = list_[109 + 127 * i:109 + 127 * (i + 1)]; f.write(struct.pack('<127I', *x, *[0xffffffff] * (127 - len(x))) + struct.pack('<I', data + fats + i + 1 if i + 1 < difats else 0xfffffffe))
        if f.tell() != total: raise OmfError(FAULT)
    return {at: x for at, x in todo}, entries, mini, minifat


def _look(path, want, rate, say):
    """Reads the finished file again, on its own way through the tables, and compares every byte with what must be there."""
    todo, entries, mini, minifat = want; bad = OmfError(FAULT)
    with open(path, 'rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as d:
        u = lambda at: struct.unpack_from('<I', d, at)[0]; count = len(d) // 512 - 1; seen = bytearray(count); table = [x for x in struct.unpack_from('<109I', d, 76) if x != 0xffffffff]; i = u(68)
        if len(d) % 512 or struct.unpack_from('<HHH', d, 26) != (4 if len(d) >= BIG else 3, 0xfffe, 9): raise bad
        for _ in range(u(72)): x = struct.unpack_from('<128I', d, (i + 1) * 512); seen[i] += 1; table += [y for y in x[:127] if y != 0xffffffff]; i = x[127]
        if i != 0xfffffffe or len(table) != u(44): raise bad
        fat = array.array('I')
        for i in table: fat.frombytes(d[(i + 1) * 512:(i + 2) * 512]); seen[i] += 1

        def runs(i, n):
            """the stretches of the file that hold one stream"""
            while n:
                first = i; k = 1; most = -(-n // 512)
                if i >= count: raise bad
                while k < most and fat[i] == i + 1: i += 1; k += 1
                if any(seen[first:first + k]): raise bad
                seen[first:first + k] = b'\1' * k; size = min(n, k * 512); at = (first + 1) * 512; yield at, size; n -= size; i = fat[i]
                if n == 0 and (i != 0xfffffffe or any(d[at + size:at + k * 512])): raise bad

        def same(i, parts, n):
            parts = iter(parts); have = b''; got = 0
            for at, size in runs(i, n):
                while size:
                    if not have: have = next(parts, None)
                    if have is None: raise bad
                    if not have: continue
                    k = min(size, len(have))
                    if d[at:at + k] != have[:k]: raise bad
                    have = have[k:]; at += k; size -= k; got += k
            if got != n or have or any(len(x) for x in parts): raise bad
        same(u(48), [bytes(entries)], len(entries)); same(u(60), [minifat], len(minifat))
        for at in range(0, len(entries), 128):
            first, n = struct.unpack_from('<IQ', entries, at + 116)
            if entries[at + 66] == 5: same(first, [mini], n)
            elif at in todo:
                x = todo[at]
                if isinstance(x, bytes): same(first, [x], n)
                else:
                    def told():
                        for part in _aifc(x, rate): say(len(part)); yield part
                    same(first, told(), n)
        if any(x != 1 for x in seen): raise bad


def write_aaf(src, audio_folder, out, tracks, clips, fps, handle=None, say=None, copies=None, leave_out=(), apart=False):
    if handle is not None and handle < 0: raise OmfError('The handles cannot be shorter than nothing.')
    if handle is not None: handle = -int(-handle // 1)       # whole samples, never less than asked
    if os.path.exists(out): raise OmfError('The output already exists: %s' % out)
    o = _Omf(src); all_, nest, tran = _read(o); rate, own, start, drop = _clock(o); fps = Fraction(fps)
    if fps != own: raise OmfError('The OMF has %.5g frames in a second, not %.5g.' % (own, fps))
    fps = _known(own)
    if not fps or rate != 48000: raise OmfError('An AAF can only be made at 48000 Hz with 23.976, 24, 25, 29.97 or 30 frames in a second. This one has %d Hz and %.5g frames.' % (rate, own))
    plan = _place(all_, nest, tran, o, [tuple(t) for t in tracks], list(clips), set(leave_out)); frame = grid([c for _, _, row in plan for a, b, _ in row for c in (a, b or a)], fps, rate); sounds, keys = _recordings(plan, audio_folder, copies or {}, handle, frame, rate, apart and handle is not None)
    total = max(o.int(q, 'CPNT:Length') for _, _, q in o.audio_slots())
    home = os.path.dirname(os.path.abspath(out)); size = sum(map(_size, sounds.values())); space = size + size // 100 + 20_000 * (len(all_) + 100)
    if (free := shutil.disk_usage(home).free) < space: raise OmfError('There is not enough free space for the AAF: it needs %.1f GB and %.1f GB is free.' % (space / 1e9, free / 1e9))
    done = 0
    def count(n):
        nonlocal done
        done += n
        if say: say(min(done, 2 * size), 2 * size)
    with tempfile.TemporaryDirectory(prefix='aaf ', dir=home) as work:
        big = os.path.join(work, 'big'); mark = os.urandom(16)
        f = aaf2.open(None, 'w', sector_size=512, extensions=False)
        _Skeleton(f, os.path.splitext(os.path.basename(out))[0], plan, sounds, keys, rate, fps, frame, start, drop, total, mark); f.save(); f.manager.remove_temp(); f.cfb.close(); small = f.f.getvalue().ljust(f.f.tell(), b'\0')      # the library stops at the place where the file must end
        want = []; number = {k: mark + struct.pack('<Q', i) for i, k in enumerate(sounds)}
        for t, sides, row in plan:
            here = {a.id for a, _, _ in row}; l = []
            for a, b, gain in row:
                l.append((*a[2:4], a.fade_in, a.fade_out, a.fade_in_with in here, a.fade_out_with in here, gain, tuple(_side(c, sounds, number, keys, frame) for c in ((a, b) if b else (a,)))))
            want.append((t, sides, l))
        if read_aaf(small) != ((rate, fps, start, drop, round(fps), -(-total * fps // rate)), want): raise OmfError(FAULT)
        _look(big, _lay(small, big, sounds, mark, rate, count), rate, count)
        if os.path.exists(out): raise OmfError('The output already exists: %s' % out)
        os.rename(big, out)
    if say: say(1, 1)
    return [out]


def _side(c, sounds, number, keys, frame):
    k = keys[c.id]; s = sounds[k]
    if c.wav_start < s.a or c.wav_start + c.end - c.start > s.b or (c.wav_start - s.a) % frame: raise OmfError(FAULT)
    stamp = struct.unpack_from('<Q', s.bext, 338)[0] if len(s.bext) >= 346 else 0
    return c.name, number[k].ljust(64, b'\0'), (stamp if stamp < 2 ** 62 else 0) + c.wav_start, s.b - s.a
