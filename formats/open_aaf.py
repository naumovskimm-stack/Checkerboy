"""Opens an AAF from a video editor: makes a small OMF of it that plays outside sound files. From there everything works as with an OMF.

open_aaf(src, folder, say=None, notes=None) -> (new OMF, folder with its sound files)
    src      an AAF with the sound inside, or with sound files beside it. Only read.
    folder   an empty folder, or one that is not there yet. In it comes the OMF with the same name as src, and mostly a folder "Audio Files".
    say      say(done, total) is called with a number of bytes, for a loading bar
    notes    a list. It gets plain sentences about what could not be kept, for the user. Mostly none.
Raises OmfError with a plain message when something does not fit; then folder is as empty as before.

Sound inside: the bytes come out as they are, AIFF or WAV. Only sound without a head of its own (PCM, also in MXF files) gets the head of a WAV around it.
Sound outside: a file is looked for by its name only, beside the AAF and in the folders there ("AAF Media", "Audio Files", any other), two folders deep at most.
The path in the AAF is that of the computer of the editor and is never opened. When all files are in one folder and have plain names, they are used
where they are. Else they are copied to "Audio Files". Files of other kinds (mp3, stereo, 44100 Hz) stay as they are: copies.py is for them.

What comes over: every clip with its place, length, name, start in the recording, volume (still or moving) and fades, the track names, and the time code.
Places go to the nearest sample, counted from the start of the timeline, so nothing adds up. Clips that are switched off are silence.
    Stereo: a track with a stereo clip becomes two tracks, "Name_L" and "Name_R" (more sides: "Name_1", "Name_2" ...). A mono clip on it is on both.
            When both sides of a whole track are the same sound, it stays one track.
    Fades:  an OMF fade from here is a straight line, so other curves become a straight line of the same length.
NOT kept: pan, and other effects (then there is a note). Refused: several timelines, tracks that start at another place than 0, sound of an unknown kind.

How the editors build it. Premiere: one slot per recording, volume around a clip, pan around a whole track. Resolve: tracks count in frames or in
samples, stereo is an "Audio Channel Combiner" with two clips, a clip that is off is a Selector with silence chosen, the time of a volume point can be
before or after the clip. Avid: written from the AAF specification, there was no file to try.
MXF: only made-up files were tried."""
import os, shutil, struct, time, unicodedata, urllib.parse
from collections import defaultdict
from contextlib import nullcontext
from fractions import Fraction
from typing import NamedTuple
from aaf_writer import AMPLITUDE, COMBINER, GAIN, _Memory
from omf_container import write
from safe_names import safe_file
from timeline import OmfError, REFLIST, _Omf, _read, _some
from unpack import BLOCK, _file, _name, _put

HZ = 48000
PAN = '9d2ea893-0968-11d3-8a38-0050040ef7d2'
STEP = '5b6c85a5-0ede-11d3-80a9-006008143e6f'          # a value stays until the next point
STRAIGHT = '5b6c85a4-0ede-11d3-80a9-006008143e6f'
DEEP = 20                                              # more recordings behind each other than this is a circle
MANY = 100_000                                         # files that are looked at, at most
FAULT = 'The AAF was read, but the result did not pass its own check, so it is not used. This is a fault in the program.'


def _strange(what): return OmfError('This AAF is built in a way that is not known yet, so it cannot be opened (%s).' % what)


# sound files

class _Sound(NamedTuple):
    """What the head of a sound file says"""
    kind: str                      # '.wav', '.aif', '.mxf', or '' when it is not known
    channels: int = 0
    rate: int = HZ
    bits: int = 16
    frames: int = 0
    head: bytes = b''              # of an AIFF: its class and COMM
    data: tuple = ()               # of an MXF: the places of the sound


def _look(f, size):
    """f: an open file or stream -> _Sound"""
    f.seek(0); h = bytes(f.read(16)); at = 12
    if h[:4] == b'\x06\x0e\x2b\x34': return _mxf(f, size)
    wav = h[:4] in (b'RIFF', b'RF64') and h[8:12] == b'WAVE'; order = '<' if wav else '>'; fmt = comm = None; data = 0
    if not wav and not (h[:4] == b'FORM' and h[8:12] in (b'AIFF', b'AIFC')): return _Sound('')
    while at + 8 <= size:
        f.seek(at); name, n = struct.unpack(order + '4sI', bytes(f.read(8))); at += 8
        if name == b'fmt ': fmt = bytes(f.read(min(n, 16)))
        elif name == b'COMM': comm = bytes(f.read(min(n, 300)))
        elif name in (b'data', b'SSND'):
            data = min(n, size - at)
            if fmt: break
        at += n + n % 2
    if wav and fmt and len(fmt) == 16:
        _, ch, hz, _, frame, bits = struct.unpack('<HHIIHH', fmt)
        if ch and hz and frame: return _Sound('.wav', ch, hz, bits, data // frame)
    if comm and len(comm) >= 18:
        ch, n, bits, power, number = struct.unpack('>hIhHQ', comm[:18]); hz = round(number * 2.0 ** (power - 16446)) if 0 < power < 16446 else 0
        if ch > 0 and hz: return _Sound('.aif', ch, hz, bits, n, h[8:12] + b'COMM' + struct.pack('>I', len(comm)) + comm + bytes(len(comm) % 2))
    return _Sound('')


def _mxf(f, size):
    """An MXF is a row of pieces: a key of 16 bytes, a length, and the bytes. Taken: one stream of plain PCM."""
    at = 0; ch = bits = hz = frame = 0; places = defaultdict(list)
    while at + 17 <= size:
        f.seek(at); h = bytes(f.read(25)); key = h[:16]; n = h[16]; at += 17
        if key[:4] != b'\x06\x0e\x2b\x34': raise OmfError('damaged')
        if n > 127: more = n - 128; n = int.from_bytes(h[17:17 + more], 'big'); at += more
        if key[4:7] == b'\1\2\1' and key[8:12] == b'\x0d\1\3\1' and key[12] in (6, 0x16):
            if at + n > size: raise OmfError('its end is missing')
            places[key[12:]].append((at, n))
        elif key[4:6] == b'\2\x53' and key[8:14] == b'\x0d\1\1\1\1\1' and key[14] in (0x47, 0x48):
            f.seek(at); d = bytes(f.read(min(n, 65536))); p = 0
            while p + 4 <= len(d):
                tag, k = struct.unpack_from('>HH', d, p); v = d[p + 4:p + 4 + k]; p += 4 + k; x = int.from_bytes(v[:4], 'big')
                if tag == 0x3d03: hz = round(Fraction(x, int.from_bytes(v[4:8], 'big') or 1))
                elif tag == 0x3d07: ch = x
                elif tag == 0x3d01: bits = x
                elif tag == 0x3d0a: frame = int.from_bytes(v, 'big')
                elif tag == 0x3d06 and v[8:12] == b'\4\2\2\2': raise OmfError('its sound is compressed')
        at += n
    if len(places) != 1 or not ch or not hz or bits not in (16, 24, 32) or frame != ch * bits // 8 or any(k[0] == 6 for k in places): raise OmfError('not one stream of plain PCM')
    data, = places.values(); return _Sound('.mxf', ch, hz, bits, sum(n for _, n in data) // frame, data=tuple(data))


def _wav_head(s, size):
    if size + 36 >= 2 ** 32: raise OmfError('A sound in this AAF is larger than 4 GB, so it cannot be opened.')
    frame = s.channels * s.bits // 8; return b'RIFF' + struct.pack('<I', 36 + size + size % 2) + b'WAVEfmt ' + struct.pack('<IHHIIHH', 16, 1, s.channels, s.rate, s.rate * frame, frame, s.bits) + b'data' + struct.pack('<I', size)


def _bytes(open_, places, head=None):
    """The bytes at these places in a file or stream, with the head of a WAV before them"""
    if head: yield head
    with open_() as f:
        for at, n in places:
            f.seek(at)
            while n:
                d = bytes(f.read(min(BLOCK, n)))
                if not d: raise OmfError('A sound cannot be read to its end.')
                yield d; n -= len(d)
    if head and sum(n for _, n in places) % 2: yield b'\0'


class _Take(NamedTuple):
    """One recording"""
    sound: _Sound
    name: str                      # a name for the file
    path: str                      # of the outside file, '' when the sound is inside
    pieces: object                 # gives the bytes of the file to write
    size: int


_same = lambda name: unicodedata.normalize('NFC', name).casefold()


def _beside(src):
    """{file name: [paths]} of what is in the folder of the AAF and two folders deep below it. No file is opened."""
    out = defaultdict(list); rows = [os.path.dirname(os.path.abspath(src))]; count = 0
    for deep in range(3):
        below = []
        for d in rows:
            try: found = sorted(os.scandir(d), key=lambda e: e.name)
            except OSError: continue
            for e in found:
                count += 1
                if count > MANY: return out
                try:
                    if e.is_dir(follow_symlinks=False): below.append(e.path)
                    elif e.is_file(): out[_same(e.name)].append(e.path)
                except OSError: pass
        rows = below
    return out


# what the AAF says

_kind = lambda s: type(s).__name__
_get = lambda x, n, other=None: other if x.get(n) is None or x[n].value is None else x[n].value
_real = lambda v: Fraction(v.numerator, v.denominator) if getattr(v, 'denominator', 1) and hasattr(v, 'numerator') else Fraction(v) if isinstance(v, (int, float)) else Fraction(0)
_rate = lambda slot: _real(slot.edit_rate)


class _Leaf(NamedTuple):
    """What a clip plays"""
    take: object                   # number of the recording
    name: str
    channel: int
    at: Fraction                   # seconds from the start of the recording


class _Lost(Exception):
    """The sound of a clip is not there"""


class _Aaf:
    def __init__(self, src, f):
        self.src = src; self.f = f; self.mobs = {m.mob_id: m for m in f.content.mobs}; self.inside = {e.mob_id: e for e in f.content.essencedata}
        self.takes = {}; self.lost = set(); self.gone = {}; self.files = None

    # which sound

    def media(self, mob, name):
        """-> _Take, None when this is only a step on the way to the sound (a tape, or a file that is not there)"""
        i = mob.mob_id
        if i not in self.takes: self.takes[i] = self.take(mob, name)
        return self.takes[i]

    def take(self, mob, name):
        desc = mob.descriptor; own = name or mob.name or 'Sound'; e = self.inside.get(mob.mob_id)
        if e is not None:
            open_ = lambda: nullcontext(e.open('r'))          # a stream of pyaaf2 cannot be used with "with"
            with open_() as s: size = s.dir.byte_size; look = self.known(own, s, size)
            if look.kind in ('.wav', '.aif'): return _Take(look, own, '', lambda: _bytes(open_, [(0, size)]), size)
            if look.kind == '.mxf': return self.pcm(look, own, '', open_, look.data)
            look = self.described(desc)
            if look is None: raise OmfError('The sound of "%s" inside this AAF is of a kind that is not known yet.' % own)
            size -= size % (look.channels * look.bits // 8); return self.pcm(look, own, '', open_, [(0, size)])
        names = self.names(desc)
        for text in names:
            if p := self.find(text): break
        else:
            if names: self.gone[mob.mob_id] = names[0].replace('\\', '/').split('/')[-1]
            return None
        try:
            size = os.path.getsize(p)
            with open(p, 'rb') as s: look = self.known(p, s, size)
        except OSError as x: raise OmfError('This sound file cannot be read: %s (%s)' % (p, x.strerror or x))
        if look.kind == '.mxf': return self.pcm(look, os.path.basename(p), p, lambda: open(p, 'rb'), look.data)
        if not look.kind: look = look._replace(channels=int(_get(desc, 'Channels', 1)) or 1)          # mp3 and so on: copies.py finds out
        return _Take(look, os.path.basename(p), p, lambda: _file(p), size)

    def known(self, name, s, size):
        try: return _look(s, size)
        except (OmfError, struct.error, IndexError) as x: raise OmfError('This sound file is of a kind that is not known yet or is damaged, so the AAF cannot be opened: %s (%s)' % (name, x))

    def pcm(self, look, name, path, open_, places):
        n = sum(k for _, k in places); head = _wav_head(look, n); frame = look.channels * look.bits // 8
        return _Take(look._replace(kind='.wav', frames=n // frame, data=()), name[:-4] if name.lower().endswith('.mxf') else name, path, lambda: _bytes(open_, places, head), len(head) + n + n % 2)

    def described(self, desc):
        """Sound without a head: the descriptor says what it is"""
        if _kind(desc) != 'PCMDescriptor': return None
        ch, bits, hz = int(_get(desc, 'Channels', 0)), int(_get(desc, 'QuantizationBits', 0)), round(_real(_get(desc, 'AudioSamplingRate', 0)))
        return _Sound('', ch, hz, bits) if ch > 0 and bits in (16, 24, 32) and hz > 0 and int(_get(desc, 'BlockAlign', ch * bits // 8)) == ch * bits // 8 else None

    def names(self, desc):
        """The names or addresses of the outside file"""
        if desc is None: return []
        out = [str(t) for l in _get(desc, 'Locator', []) for t in (_get(l, 'URLString'), _get(l, 'Name')) if t]
        for d in _get(desc, 'FileDescriptors', []): out += self.names(d)
        return out

    def find(self, text):
        if self.files is None: self.files = _beside(self.src)
        for t in (text, urllib.parse.unquote(text)):
            parts = [p for p in t.replace('\\', '/').split('/') if p]; found = self.files.get(_same(parts[-1]), []) if parts else []
            if found: return next((p for p in found if len(parts) > 1 and _same(os.path.basename(os.path.dirname(p))) == _same(parts[-2])), found[0])

    # from a clip to its recording

    def follow(self, mob_id, slot_id, at, size, rate, name=None, side=None, deep=0):
        """at, size: seconds. rate: of the track of the clip -> _Leaf, None = silence"""
        if mob_id is None or not mob_id.int: return None
        mob = self.mobs.get(mob_id); label = name or 'without a name'
        if mob is None or deep > DEEP: raise _Lost(label)
        slots = list(mob.slots); slot = next((s for s in slots if s.slot_id == slot_id), None)
        if slot is None: slot = next(iter(slots), None) if len(slots) == 1 else None
        if slot is None: raise _strange('clip "%s" plays a track that is not there' % label)
        file = _kind(mob) == 'SourceMob'; mine = _rate(slot) if slot.get('EditRate') is not None else rate; at += Fraction(int(_get(slot, 'Origin', 0))) / mine; number = _get(slot, 'PhysicalTrackNumber')
        if file:
            if take := self.media(mob, name):
                sound = [s for s in slots if s.media_kind == slot.media_kind]; ch = number or (sound.index(slot) + 1 if len(sound) > 1 else side) or 1
                return _Leaf(mob.mob_id, name or mob.name or os.path.splitext(take.name)[0], ch if ch <= take.sound.channels or not take.sound.kind else 1, at)
        else: name = name or mob.name; side = number or side
        try: leaf = self.through(slot.segment, mine, at, size, name, side, deep + 1)
        except _Lost as x: raise _Lost(self.gone.get(mob.mob_id) or str(x))          # the nearest file has the best name
        if leaf is None and file: raise _Lost(self.gone.get(mob.mob_id) or label)
        return leaf

    def through(self, s, rate, at, size, name, side, deep):
        """The piece of a recording's own track that plays at this time"""
        kind = _kind(s); go = lambda x, t=at: self.through(x, rate, t, size, name, side, deep)
        if kind == 'SourceClip': return self.follow(s.mob_id, s.slot_id, at + Fraction(s.start) / rate, size, rate, name, side, deep)
        if kind == 'Sequence':
            parts = list(s.components); pos = Fraction(0)
            for i, x in enumerate(parts):
                n = Fraction(x.length) / rate
                if _kind(x) == 'Transition': raise _strange('there is a fade inside the recording "%s"' % name)
                if len(parts) == 1 or at < pos + n or i == len(parts) - 1:
                    if i < len(parts) - 1 and at + size > pos + n + 1 / rate: raise _strange('the recording "%s" is made of several pieces' % name)
                    return go(x, at - pos)
                pos += n
            return None
        if kind == 'OperationGroup':
            x = _get(s, 'Rendering') or next(iter(s.segments), None)
            if str(s.operation.auid) not in (GAIN, PAN, COMBINER): self.effect(s, name)
            return go(x) if x is not None else None
        if kind == 'Selector': return go(s['Selected'].value)
        if kind == 'EssenceGroup':          # the same sound in several forms: the first one that is there
            first = None
            for x in _get(s, 'Choices', []):
                try: return go(x)
                except _Lost as e: first = first or e
            raise first or _Lost(name)
        if kind == 'NestedScope': return go(list(s['Slots'].value)[-1])
        if kind in ('Filler', 'ScopeReference'): return None
        raise _strange('%s in the recording "%s"' % (kind, name))

    # the timeline

    def effect(self, s, name=None):
        self.effects[s.operation.name or 'without a name'] += 1

    def walk(self, s, rate):
        """-> [the pieces of side 1, of side 2 ...], one side when it is mono. Piece: ('gap', length), ('fade', length) or ('clip', length, _Leaf, volumes)"""
        kind = _kind(s)
        if kind == 'Sequence':
            rows = [[]]
            for x in s.components:
                new = [[('fade', x.length)]] if _kind(x) == 'Transition' else self.walk(x, rate); n = max(len(rows), len(new)); rows, new = _widen(rows, n), _widen(new, n)
                for a, b in zip(rows, new): a += b
            return rows
        n = s.length
        if n is None or n < 0: raise _strange('a piece without a length')
        if kind == 'SourceClip':
            try: leaf = self.follow(s.mob_id, s.slot_id, Fraction(s.start or 0) / rate, Fraction(n) / rate, rate)
            except _Lost as x: self.lost.add(str(x)); leaf = None
            if leaf is None or not n: return [[('gap', n)]]
            into, off = (int(_get(s, k, 0)) for k in ('FadeInLength', 'FadeOutLength')); row = [('clip', n, leaf, ())]
            if into > 0: row = [('gap', into), ('fade', into)] + row          # the silence and the fade take no time together
            if off > 0: row += [('fade', off), ('gap', off)]
            return [row]
        if kind == 'OperationGroup':
            what = str(s.operation.auid); inputs = list(s.segments)
            if what == COMBINER and inputs: return [_fit(r, n, rate) for x in inputs for r in self.walk(x, rate)]
            if what not in (GAIN, PAN):
                self.effect(s); done = _get(s, 'Rendering')
                if done is not None: inputs = [done]
            if not inputs: return [[('gap', n)]]
            if what not in (GAIN, PAN) and inputs[0].length != n: self.speed += 1
            rows = [_fit(r, n, rate) for r in self.walk(inputs[0], rate)]
            return [_louder(r, n, self.volume(s)) for r in rows] if what == GAIN else rows
        if kind == 'Selector': return [_fit(r, n, rate) for r in self.walk(s['Selected'].value, rate)]
        if kind == 'EssenceGroup':
            before = set(self.lost); after = None
            for x in _get(s, 'Choices', []):
                self.lost = set(before); rows = self.walk(x, rate)
                if self.lost == before: return [_fit(r, n, rate) for r in rows]
                after = after or self.lost
            self.lost = after or before; return [[('gap', n)]]
        if kind == 'NestedScope': return [_fit(r, n, rate) for r in self.walk(list(s['Slots'].value)[-1], rate)]
        if kind in ('Filler', 'ScopeReference'): return [[('gap', n)]]
        raise _strange(kind)

    def volume(self, s):
        """-> [(part of the length, volume)], moves in steps"""
        params = list(s.parameters); p = next((p for p in params if str(p.auid) == AMPLITUDE), params[0] if len(params) == 1 else None)
        if p is None: return [(Fraction(0), Fraction(1))], False
        if _kind(p) != 'VaryingValue': return [(Fraction(0), _real(p.value))], False
        points = sorted(((_real(x['Time'].value), _real(x['Value'].value)) for x in _get(p, 'PointList', [])), key=lambda x: x[0]); how = str(p['Interpolation'].value.auid) if p.get('Interpolation') is not None else STRAIGHT
        if how not in (STEP, STRAIGHT) and len({v for _, v in points}) > 1: self.curves += 1
        return points or [(Fraction(0), Fraction(1))], how == STEP

    def timeline(self):
        """-> name, tracks [(name, samples in one unit, sides)], (rate, frames in a second, first frame, drop frame) or None"""
        self.effects = defaultdict(int); self.speed = self.curves = 0; content = [m for m in self.mobs.values() if _kind(m) == 'CompositionMob']; sound = lambda m: [s for s in m.slots if _kind(s) == 'TimelineMobSlot' and s.media_kind in ('Sound', 'LegacySound')]
        used = {x.mob_id for m in content for s in m.slots for x in _clips(s.segment)}; tops = [m for m in content if m.usage == 'Usage_TopLevel'] or [m for m in content if m.mob_id not in used]
        if not tops: raise OmfError('There is no timeline in this AAF.')
        if len(tops) > 1: tops = [m for m in tops if sound(m)]
        if len(tops) > 1: raise OmfError('There are %d timelines in this AAF, so it is not clear which one to open: %s. Please export only one.' % (len(tops), _some(m.name or 'without a name' for m in tops)))
        if not tops: raise OmfError('There are no sound clips in this AAF.')
        top, = tops; tracks = []; code = None; rates = []
        for s in top.slots:
            if _kind(s) != 'TimelineMobSlot': continue
            rate = _rate(s); seg = s.segment
            if rate <= 0: raise _strange('a track without a rate')
            if rate < 200: rates.append(rate)
            if _kind(seg) == 'Sequence' and s.media_kind == 'Timecode': seg = next((x for x in seg.components if _kind(x) == 'Timecode'), seg)
            if _kind(seg) == 'Timecode' and code is None: code = rate, int(seg.fps), int(seg.start), bool(seg.drop)
        for s in sound(top):
            if _get(s, 'Origin', 0): raise _strange('track "%s" does not start at 0' % s.name)
            rows = self.walk(s.segment, _rate(s)); clips = [[p for p in r if p[0] != 'gap'] for r in rows]
            if any(p[0] == 'clip' for r in rows for p in r): tracks.append((s.name or '', HZ / _rate(s), rows[:1] if all(c == clips[0] for c in clips) and all(r == rows[0] for r in rows) else rows))
        if self.lost:
            l = sorted(self.lost); raise OmfError('The sound of %d recordings is not inside this AAF, and their files are not beside it: %s' % (len(l), _some(l)))
        if not tracks: raise OmfError('There are no sound clips in this AAF.')
        if code:
            rate, fps, start, drop = code
            if not 0 < fps < 200: raise _strange('its time code')
            if round(rate) != fps: rate = next((r for r in rates if round(r) == fps), Fraction(fps))          # a time code track may count in samples
            code = rate, fps, start, drop
        elif rates: code = rates[0], round(rates[0]), 0, False; self.said = 'This AAF has no timecode, so the times start at 00:00:00:00. The sorting is not changed by this.'
        return top.name or os.path.splitext(os.path.basename(self.src))[0], tracks, code

    said = ''

    def notes(self):
        out = [self.said] if self.said else []
        if self.effects: out.append('Effects of the video editor that are not kept: %s. The clips play without them.' % _some('%s (%d times)' % x if x[1] > 1 else x[0] for x in sorted(self.effects.items())))
        if self.speed: out.append('%d clips play faster or slower in the video editor. They come over at their normal speed, so please check them.' % self.speed)
        if self.curves: out.append('The volume of %d clips moves along a curve in the video editor. Here it moves in straight lines between the same points.' % self.curves)
        return out


def _clips(s):
    """All clips below a piece"""
    todo = [s]
    while todo:
        x = todo.pop(); kind = _kind(x)
        if kind == 'SourceClip': yield x
        elif kind == 'Sequence': todo += list(x.components)
        elif kind == 'OperationGroup': todo += list(x.segments)
        elif kind == 'NestedScope': todo += list(x['Slots'].value)
        elif kind == 'Selector': todo.append(x['Selected'].value)


_long = lambda row: sum(-p[1] if p[0] == 'fade' else p[1] for p in row)


def _widen(rows, n):
    if len(rows) == n: return rows
    return [list(rows[0]) for _ in range(n)] if len(rows) == 1 else rows + [[('gap', _long(rows[0]))] for _ in range(n - len(rows))]


def _fit(row, n, rate):
    """Exactly this long. In Resolve the clip in a group is sometimes one sample shorter than the group: then it gets that sample, else its fade would lie on silence."""
    more = n - _long(row)
    if 0 < more <= 2 * rate / HZ and row and row[-1][0] == 'clip': return row[:-1] + [('clip', row[-1][1] + more) + row[-1][2:]]
    if more > 0: return row + [('gap', more)]
    row = list(row)
    while more < 0:
        p = row.pop() if row else None
        if p is None or p[0] == 'fade' or row and row[-1][0] == 'fade' and p[1] + more < row[-1][1]: raise _strange('a piece that is cut inside a fade')
        more += p[1]
        if more > 0: row.append((p[0], more) + p[2:])
    return row


def _louder(row, n, volume):
    """The volume of a group for every clip in it: (start of the group seen from the start of the clip, its length, points, steps)"""
    pos = 0; out = []
    for p in row:
        if p[0] == 'fade': pos -= p[1]
        elif p[0] == 'clip': out.append(p[:3] + (p[3] + ((-pos, n) + volume,),)); pos += p[1]; continue
        else: pos += p[1]
        out.append(p)
    return out


def _gain(volumes, start, K, a, b):
    """-> [(sample in the clip, volume)] from its first to its last sample, one point when it does not move. start: of the clip in units, a, b: in samples"""
    still = Fraction(1); moving = []; size = b - a; limit = lambda v: min(max(v, Fraction(0)), Fraction(999))
    for off, n, points, steps in volumes:
        if len({v for _, v in points}) == 1: still *= points[0][1]; continue
        l = []
        for t, v in points:
            t = round((start + off + t * n) * K) - a
            if steps and l and v != l[-1][1] and t - 1 > l[-1][0]: l.append((t - 1, l[-1][1]))
            l.append((t if not l else max(t, l[-1][0] + 1), v))
        moving.append(l)

    def at(l, t):
        before = [p for p in l if p[0] <= t]; after = [p for p in l if p[0] > t]
        if not before or not after: return (before[-1] if before else after[0])[1]
        (x, v), (y, w) = before[-1], after[0]; return v + (w - v) * (t - x) / (y - x)
    if not moving: return [(0, limit(still))]
    times = sorted({0, size, *(t for l in moving for t, _ in l if 0 < t < size)})
    if len(moving) > 1: times = sorted({*times, *(x + (y - x) * i // 8 for x, y in zip(times, times[1:]) for i in range(1, 8))})          # two lines times each other are a curve
    points = [(t, limit(still * _product(at(l, t) for l in moving))) for t in times]
    return points if len({v for _, v in points}) > 1 else [(0, points[0][1])]


def _product(values):
    out = Fraction(1)
    for v in values: out *= v
    return out


def _lay(row, K):
    """-> [('gap', a, b), ('fade', a, b) or ('clip', a, b, _Leaf, volume)] in samples from the start of the timeline"""
    out = []; pos = 0; S = lambda u: round(u * K)
    for p in row:
        if not p[1]: continue
        if p[0] == 'fade':
            if not out: out.append(('gap', 0, S(p[1]))); pos = p[1]          # a fade right at the start of the track
            if out[-1][0] == 'fade': raise _strange('two fades that touch each other')
            out.append(('fade', S(pos - p[1]), S(pos))); pos -= p[1]; continue
        a, b = S(pos), S(pos + p[1])
        if p[0] == 'gap':
            if out and out[-1][0] == 'gap': out[-1] = ('gap', out[-1][1], b)
            else: out.append(('gap', a, b))
        elif b > a: out.append(('clip', a, b, p[2], _gain(p[3], pos, K, a, b)))
        pos += p[1]
    return out


# the new OMF

NAMES = '''OOBJ:ObjClass omfi:ClassID HEAD:Version omfi:VersionType HEAD:ByteOrder omfi:Int16 HEAD:LastModified omfi:TimeStamp ATTB:Kind ATTB:Name ATTB:IntAttribute
ATTB:StringAttribute ATTB:ObjAttribute ATTR:AttrRefs CLSD:ParentClass CLSD:Class CPNT:DataKind CPNT:Length DDEF:DataKindID DOSL:PathName ECCP:FilmKind
ECCP:CodeFormat ECCP:Start MACL:DirID MACL:FileName MACL:VName MDES:Locator MDFL:IsOMFI MDFL:SampleRate MDFL:Length MOBJ:MobID MOBJ:LastModified MOBJ:Name MOBJ:Slots
MOBJ:CreationTime MOBJ:UserAttributes CMOB:DefFadeLength CMOB:DefFadeType CMOB:DefFadeEditUnit MSLT:Segment MSLT:EditRate MSLT:TrackDesc SCLP:SourceID
SCLP:FadeInLength SCLP:FadeInType SCLP:FadeOutLength SCLP:FadeOutType SCLP:SourceTrackID SCLP:StartTime SEQU:Components TCCP:FPS TCCP:Start TCCP:Drop TRAN:CutPoint
TRAN:Effect TXTL:Name UNXL:PathName HEAD:ToolkitVersion ECCP:Header HEAD:PrimaryMobs EFFE:EffectKind EFFE:EffectSlots EFFE:BypassOverride EFFE:FinalRendering
EFFE:WorkingRendering ESLT:ArgID ESLT:ArgValue EDEF:EffectID EDEF:EffectName EDEF:EffectDescription EDEF:Bypass EDEF:IsTimeWarp CVAL:Value VVAL:Interpolation
VVAL:PointList CTLP:Time CTLP:DataKind CTLP:Value CTLP:EditHint NEST:Slots SREF:RelativeScope SREF:RelativeSlot SLCT:Selected SLCT:Alternates HEAD:DefinitionObjects
HEAD:Mobs ERAT:InputSegment ERAT:InputEditRate ERAT:InputOffset ERAT:ResultOffset MDAT:MobID MDFM:FilmFormat MDFM:FrameRate MDFM:PerforationsPerFrame
MDFM:FilmAspectRatio MDFM:Manufacturer MDFM:Model MGRP:Choices MGRP:StillFrame MDTP:FormFactor MDTP:VideoSignal MDTP:TapeFormat MDTP:Length MDTP:Manufacturer
MDTP:Model SMOB:MediaDescription TRKD:Origin TRKD:TrackID TRKD:TrackName TRKD:PhysicalTrack DIDD:Compression DIDD:StoredHeight DIDD:StoredWidth DIDD:SampledHeight
DIDD:SampledWidth DIDD:SampledXOffset DIDD:SampledYOffset DIDD:DisplayHeight DIDD:DisplayWidth DIDD:DisplayXOffset DIDD:DisplayYOffset DIDD:FrameLayout
DIDD:AlphaTransparency DIDD:VideoLineMap DIDD:ImageAspectRatio DIDD:ClientFillStart DIDD:ClientFillEnd WINL:PathName WINL:Shortcut HEAD:ClassDictionary
HEAD:MediaData HEAD:IdentificationList IDAT:ImageData MDES:KitCodecID MDES:KitCodecDesc DIDD:ImageAlignmentFactor DIDD:Gamma IDNT:CompanyName IDNT:ProductName
IDNT:ProductVersion IDNT:ProductVersionString IDNT:ProductID IDNT:Date IDNT:ToolkitVersion IDNT:Platform IDNT:IDByteOrder NETL:URLString PDWN:InputSegment
PDWN:PulldownKind PDWN:PhaseFrame PDWN:PulldownDirection TIFD:IsUniform TIFD:IsContiguous TIFD:TrailingLines TIFD:LeadingLines TIFD:JPEGTableID TIFD:Summary
TIFF:ImageData AIFD:Summary AIFC:AudioData WAVD:Summary WAVE:AudioData TIFD:FP16QTables RGBA:PixelLayout RGBA:PixelStructure RGBA:Palette RGBA:PaletteLayout
RGBA:PaletteStructure CDCI:ComponentWidth CDCI:HorizontalSubsampling CDCI:ColorSiting CDCI:BlackReferenceLevel CDCI:WhiteReferenceLevel CDCI:ColorRange
CDCI:PaddingBits CDCI:VerticalSubsampling DIDD:DIDResolutionID DIDD:DIDCompressMethod DIDD:FirstFrameOffset JPEG:FrameIndex JPEG:FrameIndexExt
JPED:OffsetToFrameIndexes DIDD:FrameIndexByteOrder ObjID omfi:NoType omfi:AttrKind omfi:Boolean omfi:Int8 omfi:EdgeType omfi:FilmType omfi:JPEGTableIDType omfi:Int32
omfi:ObjRefArray omfi:ObjRef omfi:String omfi:UID omfi:UInt8 omfi:UInt32 omfi:UInt16 omfi:Position32 omfi:Length32 omfi:Position64 omfi:Length64 omfi:UniqueName
omfi:FadeType omfi:InterpKind omfi:ArgIDType omfi:EditHintType omfi:DataValue omfi:TapeCaseType omfi:VideoSignalType omfi:TapeFormatType omfi:CompCodeArray
omfi:CompSizeArray omfi:ColorSitingType omfi:Rational omfi:LayoutType omfi:Position32Array omfi:DirectionCode omfi:ColorSpace omfi:Int32Array omfi:Int64
omfi:ProductVersion omfi:Position64Array omfi:PulldownKindType omfi:PhaseFrameType omfi:PulldownDirectionType'''.split()
KINDS = 'NoDatakind Char UInt8 UInt16 UInt32 Int8 Int16 Int32 Rational Boolean String ColorSpace Color Distance Point DirectionCode Polynomial Matte Picture Sound PictureWithMatte StereoSound Timecode Edgecode'.split()
TYPES = {k: v for v, l in {
    'ObjRef': 'CLSD:ParentClass CPNT:DataKind CTLP:DataKind EFFE:EffectKind ESLT:ArgValue MSLT:Segment MSLT:TrackDesc SMOB:MediaDescription TRAN:Effect',
    'ObjRefArray': 'EFFE:EffectSlots HEAD:ClassDictionary HEAD:DefinitionObjects HEAD:IdentificationList HEAD:Mobs HEAD:PrimaryMobs MDES:Locator MOBJ:Slots NEST:Slots SEQU:Components VVAL:PointList',
    'String': 'EDEF:EffectDescription EDEF:EffectName IDNT:CompanyName IDNT:Platform IDNT:ProductName IDNT:ProductVersionString MACL:FileName MACL:VName MDES:KitCodecDesc MDES:KitCodecID MOBJ:Name TRKD:TrackName',
    'UniqueName': 'DDEF:DataKindID EDEF:EffectID', 'ClassID': 'CLSD:Class OOBJ:ObjClass', 'DataValue': 'AIFD:Summary CTLP:Value CVAL:Value WAVD:Summary', 'Rational': 'CTLP:Time MDFL:SampleRate MSLT:EditRate',
    'Length32': 'CPNT:Length MDFL:Length', 'Position32': 'SCLP:StartTime TCCP:Start TRAN:CutPoint TRKD:Origin', 'UInt32': 'SCLP:SourceTrackID SREF:RelativeScope SREF:RelativeSlot TRKD:PhysicalTrack TRKD:TrackID',
    'ArgIDType': 'EDEF:Bypass EFFE:BypassOverride ESLT:ArgID', 'Int32': 'IDNT:ProductID MACL:DirID', 'UInt16': 'TCCP:FPS', 'Boolean': 'EDEF:IsTimeWarp MDFL:IsOMFI TCCP:Drop',
    'TimeStamp': 'HEAD:LastModified IDNT:Date MOBJ:CreationTime MOBJ:LastModified', 'UID': 'MOBJ:MobID SCLP:SourceID', 'InterpKind': 'VVAL:Interpolation', 'EditHintType': 'CTLP:EditHint',
    'ProductVersion': 'IDNT:ProductVersion IDNT:ToolkitVersion', 'VersionType': 'HEAD:Version', 'Int32Array': 'HEAD:ToolkitVersion', 'Int16': 'HEAD:ByteOrder IDNT:IDByteOrder'}.items() for k in l.split()}
PACK = {'Length32': '<i', 'Position32': '<i', 'UInt32': '<I', 'ArgIDType': '<i', 'Int32': '<i', 'UInt16': '<H', 'Boolean': '<B'}


def _two(v):
    """A number as two whole numbers of 32 bits"""
    v = Fraction(v); v = v.limit_denominator(min(10 ** 8, int((2 ** 31 - 1) / max(v, 1)))) if max(abs(v.numerator), v.denominator) >= 2 ** 31 else v; return struct.pack('<ii', v.numerator, v.denominator)


class _New(_Omf):
    """An OMF from nothing, with the same objects as those of Premiere that Pro Tools takes"""
    def __init__(self):
        self.name = dict(enumerate(NAMES, 65536)); self.prop = {v: k for k, v in self.name.items()}; self.now = struct.pack('<IB', int(time.time()), 0); self.id = os.urandom(3) + b'\1' + self.now[:4]; self.count = 0
        self.F = {i: {((23 if n.startswith('omfi:') else 24), 21): ((b'' if n.startswith('omfi:') else b'OMFI:') + n.encode() + b'\0', None)} for i, n in self.name.items()}
        self.F[1] = {(2, 19): (b'', None), (3, 19): (b'\0\0\1\0', None), (4, 19): (bytes(8), None), (5, 19): (bytes(8), None), (6, 19): (bytes(4), None)}; self.next = 65536 + len(NAMES)
        self.kinds = {k: self.new('DDEF', DDEF_DataKindID='omfi:data:' + k) for k in KINDS}
        self.effects = [self.new('EDEF', EDEF_EffectID='omfi:effect:' + i, EDEF_EffectName=n, EDEF_EffectDescription=t, EDEF_Bypass=-1, EDEF_IsTimeWarp=0) for i, n, t in (
            ('MonoAudioGain', 'Mono Audio Gain', 'Changes the volume of a mono audio stream using a multiplier'), ('SimpleMonoAudioDissolve', 'Simple Mono Audio Dissolve', 'Combines two mono audio streams using a simple linear equation'))]
        me = self.new('IDNT', IDNT_CompanyName='Checkerboy', IDNT_ProductName='Checkerboy', IDNT_ProductVersion=struct.pack('<HHHHH', 1, 0, 0, 0, 1), IDNT_ProductVersionString='1.0', IDNT_ProductID=551, IDNT_Date=self.now,
                      IDNT_ToolkitVersion=struct.pack('<HHHHH', 2, 0, 0, 1, 0), IDNT_Platform='Windows', IDNT_IDByteOrder=b'II')
        base = self.new('CLSD', CLSD_Class=b'CDCI'); video = self.new('CLSD', CLSD_Class=b'JPED', CLSD_ParentClass=base)
        self.fill(1, OOBJ_ObjClass=b'HEAD', HEAD_Version=b'\2\0', HEAD_ByteOrder=b'II', HEAD_LastModified=self.now, HEAD_ToolkitVersion=struct.pack('<iii', 2, 2, 0), HEAD_DefinitionObjects=[*self.kinds.values(), *self.effects], HEAD_IdentificationList=[me], HEAD_ClassDictionary=[base, video])

    def new(self, cls, n=None, kind='Sound', **fields):
        """An object of a class. n: its length, for everything that lies on a track."""
        if n is not None: fields.update(CPNT_DataKind=self.kinds[kind], CPNT_Length=n)
        i = self.add({}); self.fill(i, OOBJ_ObjClass=cls.encode(), **fields); return i

    def fill(self, i, **fields):
        for k, v in fields.items():
            k = k.replace('_', ':', 1); t = TYPES[k]; key = self.prop[k], self.prop['omfi:' + t]; self.F[i][key] = (b'', None)
            if t in ('ObjRef', 'ObjRefArray'): self.set_refs(i, k, v if isinstance(v, list) else [v])
            else: self.F[i][key] = (v if isinstance(v, bytes) else v.encode('utf-8', 'replace') + b'\0' if isinstance(v, str) else _two(v) if t in ('Rational', 'DataValue') else struct.pack(PACK[t], v), None)

    def mob(self, cls, name, slots, **fields):
        self.count += 1; i = self.id + struct.pack('<I', self.count); m = self.new(cls, MOBJ_MobID=i, MOBJ_LastModified=self.now, MOBJ_Name=name, MOBJ_Slots=slots, MOBJ_CreationTime=self.now, **fields); return m, i

    def slot(self, segment, rate, no, side, **fields):
        return self.new('MSLT', MSLT_Segment=segment, MSLT_EditRate=rate, MSLT_TrackDesc=self.new('TRKD', TRKD_Origin=0, TRKD_TrackID=no, TRKD_PhysicalTrack=side, **fields))

    def play(self, n, i, no, at): return self.new('SCLP', n, SCLP_SourceID=i, SCLP_SourceTrackID=no, SCLP_StartTime=at)
    def arg(self, no, value): return self.new('ESLT', ESLT_ArgID=no, ESLT_ArgValue=value)
    def effect(self, n, which, args): return self.new('EFFE', n, EFFE_EffectKind=self.effects[which], EFFE_EffectSlots=args, EFFE_BypassOverride=-1)

    def line(self, n, points):
        r = self.kinds['Rational']; return self.new('VVAL', n, 'Rational', VVAL_Interpolation=b'\2\0', VVAL_PointList=[self.new('CTLP', CTLP_Time=Fraction(t), CTLP_EditHint=b'\0\0', CTLP_DataKind=r, CTLP_Value=v) for t, v in points])

    def recording(self, name, s):
        """-> the ID of the recording that plays this file, how long it is"""
        long = min(s.frames, 2 ** 31 - 1) or 1; n = min(s.frames * HZ // s.rate, 2 ** 31 - 1) or 1; loc = self.new('MACL', MACL_DirID=757, MACL_FileName=name, MACL_VName='M-2'); frame = s.channels * s.bits // 8; both = dict(MDES_Locator=[loc], MDFL_IsOMFI=1, MDFL_SampleRate=s.rate, MDFL_Length=long)
        if s.kind == '.aif': body = s.head + b'SSND' + bytes(12); d = self.new('AIFD', MDES_KitCodecID='AIFC', MDES_KitCodecDesc='AIFC Codec', AIFD_Summary=b'FORM' + struct.pack('>I', len(body)) + body, **both)
        else: d = self.new('WAVD', MDES_KitCodecID='WAVE', MDES_KitCodecDesc='WAVE Codec', WAVD_Summary=b'RIFF' + struct.pack('<I', 28) + b'WAVEfmt ' + struct.pack('<IHHIIHH', 16, 1, s.channels, s.rate, s.rate * frame, frame, s.bits), **both)
        m, i = self.mob('SMOB', name, [self.slot(self.play(n, bytes(12), 0, 0), HZ, c, c) for c in range(1, s.channels + 1)], SMOB_MediaDescription=d); self.all.append(m); return i, n

    def fade(self, n): return self.new('TRAN', n, TRAN_CutPoint=n // 2, TRAN_Effect=self.effect(n, 1, [self.arg(-3, self.line(n, [(0, 0), (1, 1)]))]))

    def clip(self, n, i, at, gain):
        args = [self.arg(-1, self.new('SREF', n, SREF_RelativeScope=0, SREF_RelativeSlot=1)), self.arg(1, self.new('CVAL', n, 'Rational', CVAL_Value=gain[0][1] if len(gain) == 1 else 1))]
        if len(gain) > 1: args.append(self.arg(2, self.line(n, [(Fraction(t, n), v) for t, v in gain])))
        return self.new('NEST', n, NEST_Slots=[self.play(n, i, 1, at), self.effect(n, 0, args)])

    def build(self, name, code, tracks, files):
        """tracks [(name, pieces)], files {number of the recording: (file name, _Sound)} -> what _read must say: [everything of a Clip from its track to its fades]"""
        self.all = []; made = {}; masters = {}; heads = []; slots = []; out = []; total = max(p[2] for _, row in tracks for p in row); no = 1; ids = {}
        if code: rate, fps, start, drop = code; n = -(-total * rate // HZ); slots.append(self.slot(self.new('TCCP', int(n), 'Timecode', TCCP_FPS=fps, TCCP_Start=start, TCCP_Drop=int(drop)), rate, 1, 1)); no = 2
        for side, (track, row) in enumerate(tracks, 1):
            parts = []; here = []
            if row[-1][0] == 'fade': row = row + [('gap', row[-1][1], total)]          # a fade out right at the end of the track
            elif row[-1][2] < total: row = row[:-1] + [('gap', row[-1][1], total)] if row[-1][0] == 'gap' else row + [('gap', row[-1][2], total)]
            for j, p in enumerate(row):
                kind, a, b = p[:3]; n = b - a
                if n <= 0: raise _strange('a piece without a length on track "%s"' % track)
                if kind == 'gap': parts.append(self.new('FILL', n)); continue
                if kind == 'fade': parts.append(self.fade(n)); continue
                leaf, gain = p[3:]; file, sound = files[leaf.take]; key = leaf.name, file, leaf.channel; at = round(leaf.at * HZ)
                if at < 0: raise _strange('clip "%s" starts before its recording' % leaf.name)
                if at + n >= 2 ** 31: raise _strange('the recording of clip "%s" is too long' % leaf.name)
                if file not in made: made[file] = self.recording(file, sound)
                if key not in masters: i, long = made[file]; m, masters[key] = self.mob('MMOB', leaf.name, [self.slot(self.play(long, i, leaf.channel, 0), HZ, 1, 1)]); self.all.append(m); heads.append(m)
                parts.append(self.clip(n, masters[key], at, gain)); into, off = (row[k][2] - row[k][1] if 0 <= k < len(row) and row[k][0] == 'fade' else 0 for k in (j - 1, j + 1)); here.append((track, a, b, leaf.name, file, at, into, off))
            slots.append(self.slot(self.new('SEQU', total, SEQU_Components=parts), HZ, no, side, TRKD_TrackName=track)); no += 1; out += here
        top, _ = self.mob('CMOB', name, slots); self.fill(1, HEAD_Mobs=[top, *self.all], HEAD_PrimaryMobs=[top, *heads]); return out


def _tracks(rows):
    """-> [(name, pieces)], every side a track of its own, and every name only once"""
    out = []; taken = set()
    for no, (name, K, sides) in enumerate(rows, 1):
        name = ''.join(c for c in name if c >= ' ') or 'Audio %d' % no; ends = [''] if len(sides) == 1 else ['_L', '_R'] if len(sides) == 2 else ['_%d' % i for i in range(1, len(sides) + 1)]; base = name; i = 1
        while any((base + e).lower() in taken for e in ends): i += 1; base = '%s (%d)' % (name, i)
        for e, row in zip(ends, sides):
            taken.add((base + e).lower())
            if any(p[0] == 'clip' for p in row): out.append((base + e, _lay(row, K)))
    return out


def _where(takes, used):
    """-> {recording: file name}, {file name: _Take to write}, the folder when the files can stay where they are"""
    outside = {t.path for i, t in takes.items() if i in used}; homes = {os.path.dirname(p) for p in outside}
    if len(homes) == 1 and '' not in outside and all(takes[i].pieces is not None and safe_file(p) == p and not p.lower().endswith('.mxf') for i in used for p in [takes[i].path]): return {i: os.path.basename(takes[i].path) for i in used}, {}, homes.pop()
    names = {}; files = {}; taken = set(); old = {}
    for i in used:
        t = takes[i]
        if t.path and t.path in old: names[i] = old[t.path]; continue
        end = t.sound.kind or os.path.splitext(t.name)[1].lower(); names[i] = _name(t.name if t.path or t.name else 'Sound', end, taken); files[names[i]] = t
        if t.path: old[t.path] = names[i]
    return names, files, None


def open_aaf(src, folder, say=None, notes=None):
    new = os.path.join(folder, os.path.splitext(os.path.basename(src))[0] + '.omf'); audio = os.path.join(folder, 'Audio Files'); there = os.path.isdir(folder)
    if there and os.listdir(folder): raise OmfError('This folder is not empty: %s' % folder)
    with open(src, 'rb') as raw:
        try: f = _Memory(raw)
        except Exception as e: raise OmfError('This is not an AAF file that can be read. It may be damaged or not complete, so please export it again: %s (%s)' % (src, str(e) or type(e).__name__))
        with f:
            try:
                a = _Aaf(src, f); name, rows, code = a.timeline(); tracks = _tracks(rows); used = list(dict.fromkeys(p[3].take for _, row in tracks for p in row if p[0] == 'clip')); names, files, home = _where(a.takes, used)
                sounds = {i: (names[i], a.takes[i].sound) for i in used}
                for i in used:          # a file of an unknown kind has at least the channels that are played
                    n, s = sounds[i]
                    if not s.kind: sounds[i] = n, s._replace(channels=max([s.channels] + [p[3].channel for _, row in tracks for p in row if p[0] == 'clip' and names[p[3].take] == n]))
                o = _New(); plan = o.build(name, code, tracks, sounds)
            except (OmfError, MemoryError, OSError): raise
            except Exception as e: raise _strange('%s: %s' % (type(e).__name__, e)) from e
            total = sum(t.size for t in files.values()); need = total + 2 * sum(len(v[0]) + 40 for x in o.F.values() for v in x.values()) + 1_000_000; near = os.path.abspath(folder); done = 0
            while not os.path.isdir(near): near = os.path.dirname(near)
            if (free := shutil.disk_usage(near).free) < need: raise OmfError('There is not enough free space on the disk %s to open this AAF: it needs %.1f GB and %.1f GB is free.' % (os.path.splitdrive(near)[0], need / 1e9, free / 1e9))

            def count(n):
                nonlocal done
                done += n
                if say: say(min(done, 2 * total), 2 * total)
            try:
                os.makedirs(folder if home else audio, exist_ok=True)
                for n, t in files.items(): _put(os.path.join(audio, n), t.pieces, count)
                write(new, o.F); again = _Omf(new)
                if {i: x for i, x in again.F.items() if i != 1} != {i: x for i, x in o.F.items() if i != 1} or [c[1:9] for c in _read(again)[0]] != plan: raise OmfError(FAULT)
            except BaseException:
                shutil.rmtree(audio, True)
                if os.path.exists(new): os.remove(new)
                if not there and os.path.isdir(folder): os.rmdir(folder)
                raise
    if notes is not None: notes += a.notes()
    return new, home or audio
