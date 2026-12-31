"""Tests for aaf_writer.py.   "C:\\Program Files\\Python313\\python.exe" test_aaf_writer.py [Made] [Made_23976] [Made_24] [Made_2997] [Made_2997_drop] [Made_30] [Rates] [Refused] [Small] [Real] [Hidden] [Podcast]
Made..., Rates, Refused: OMFs built here, with beeps, so every place, fade, volume and sample is known without reading them with our own code.
Small: the small test OMF. Real, Hidden: Episode and Documentary, only read (5 GB free needed). Podcast: a real one at 29.97, only read.
Rates: also the other parts (read_timeline, write_sorted, embed, unpack, use_copies) at every rate.
Every AAF is followed by a second reader (Seen, below): clip > recording > sound inside, and the samples are compared with the audio file on the disk.
Everything goes to the temp folder and is removed at the end.

    test_aaf_writer.py make "<folder>"      the small AAF with beeps for the user (test 17)
    test_aaf_writer.py make "<folder>" 2997    the same at another rate: 23976, 24, 2997, 2997_drop or 30"""
import ctypes, math, os, random, shutil, struct, sys, tempfile, unittest
from collections import defaultdict
from fractions import Fraction
from typing import NamedTuple
from unittest import mock
import aaf_writer as module
from aaf_writer import aaf2, grid, read_aaf, write_aaf
from copies import use_copies
from embed import embed
from omf_container import write
from test_embed import AUDIO, HIDDEN, aiff_chunks, chunks, turn
from test_timeline import REAL, SMALL, Base
from timeline import OmfError, _Omf, _read, read_timeline, write_sorted
from unpack import unpack

STAMP = 172_800_000


class C(NamedTuple):
    """One clip of a made-up OMF. Times in frames, at in samples."""
    track: str
    name: str
    wav: str
    start: float
    end: float
    at: int = 0
    into: float = 0
    off: float = 0
    over: bool = False                          # fades over from the clip before it
    gain: Fraction = Fraction(1)
    points: tuple = ()                          # (part of the clip, volume)
    def samples(self, F):
        """start, end, fade in, fade out in samples. Every place in time goes to its nearest sample, F = samples in a frame."""
        a, b, x, y = (round(t * F) for t in (self.start, self.end, self.start + self.into, self.end - self.off)); return a, b, x - a, b - y


class Clock(NamedTuple):
    """The time code of a made-up OMF"""
    fps: Fraction = Fraction(25)
    drop: bool = False
    start: int = 0
    F = property(lambda s: 48000 / s.fps)                                               # samples in a frame
    unit = property(lambda s: 1 if s.F.denominator > 1 else int(s.F))                   # what the tracks of the AAF count as one


def tone(pitch, seconds, level=.2):
    """samples from -1 to 1: half a second tone, half a second silence"""
    out = []
    for i in range(int(seconds * 48000)): k = i % 48000; out.append(level * max(0, min(1, k / 480, (24000 - k) / 480)) * math.sin(2 * math.pi * pitch * i / 48000))
    return out


def sound(path, samples, bits, stamp=None):
    """WAV or AIFF by the ending of the name"""
    top = 2 ** (bits - 1) - 1; order = 'big' if path.endswith('.aif') else 'little'; d = b''.join(round(v * top).to_bytes(bits // 8, order, signed=True) for v in samples)
    piece = lambda name, x: name + struct.pack('<I' if order == 'little' else '>I', len(x)) + x + bytes(len(x) % 2)
    if order == 'big': body = b'AIFF' + piece(b'COMM', struct.pack('>hIh', 1, len(samples), bits) + bytes.fromhex('400ebb80000000000000')) + piece(b'SSND', bytes(8) + d)
    else: body = b'WAVE' + piece(b'fmt ', struct.pack('<HHIIHH', 1, 1, 48000, 6000 * bits, bits // 8, bits)) + (piece(b'bext', struct.pack('<338xQ256x', stamp)) if stamp else b'') + piece(b'data', d)
    with open(path, 'wb') as f: f.write((b'FORM' + struct.pack('>I', len(body)) if order == 'big' else b'RIFF' + struct.pack('<I', len(body))) + body)


class Maker:
    """Builds an OMF with the clips of a list. Copies the objects of the small test OMF and changes them."""
    def __init__(self, out, clips, length, curve=((0, 0), (1, 1)), other=False, clock=Clock()):
        F = clock.F; o = self.o = _Omf(SMALL); all_, nest, _ = _read(o); self.nest = nest[all_[0].id]; sc = o.refs(self.nest, 'NEST:Slots')[0]; self.master = o.mobs[o.get(sc, 'SCLP:SourceID')]
        self.source = o.mobs[o.get(o.ref(o.refs(self.master, 'MOBJ:Slots')[0], 'MSLT:Segment'), 'SCLP:SourceID')]; self.no = 0; self.curve = curve; self.other = other
        gain = o.refs(self.nest, 'NEST:Slots')[1]; self.kind = o.ref(gain, 'CPNT:DataKind'); self.dissolve = o.copy(o.ref(gain, 'EFFE:EffectKind'), False); o.set(self.dissolve, 'EDEF:EffectID', b'omfi:effect:SimpleMonoAudioDissolve\0')
        self.sources = {}; mobs = []; rows = defaultdict(list)
        for c in clips:
            if c.wav not in self.sources:
                m = self.sources[c.wav] = o.copy(self.source, True); mobs.append(m); o.set(m, 'MOBJ:MobID', self.id()); desc = o.ref(m, 'SMOB:MediaDescription')
                for l in o.refs(desc, 'MDES:Locator'): o.set(l, 'MACL:FileName', c.wav.encode() + b'\0')
            rows[c.track].append(c)
        old = list(o.audio_slots()); slot0, seq0 = old[0][1:]; keep = [s for s in o.refs(o.timeline, 'MOBJ:Slots') if s not in {x[1] for x in old}]; slots = []; total = round(length * F)
        for s in keep:
            t = o.ref(s, 'MSLT:Segment')
            if o.cls(t) == 'TCCP':
                o.set(s, 'MSLT:EditRate', struct.pack('<ii', *clock.fps.as_integer_ratio())); o.set(t, 'TCCP:FPS', struct.pack('<H', round(clock.fps))); o.set(t, 'TCCP:Drop', bytes([clock.drop]))
                o.set(t, 'TCCP:Start', struct.pack('<i', clock.start)); o.set(t, 'CPNT:Length', struct.pack('<i', length))
        for no, (track, row) in enumerate(rows.items(), 1):
            pos = 0; parts = []
            for c in row:
                start, end, into, off = c.samples(F)
                if not c.over:
                    if start + into > pos: parts.append(self.new(b'FILL', start + into - pos))
                if into: parts.append(self.fade(into))
                x, m = self.clip(c, end - start); parts.append(x); mobs.append(m); pos = end - off
                if off and not any(d.over and d.start < c.end for d in row if d.start > c.start): parts.append(self.fade(off))
            if total > pos: parts.append(self.new(b'FILL', total - pos))
            desc = o.copy(o.ref(slot0, 'MSLT:TrackDesc'), False); o.set(desc, 'TRKD:TrackName', track.encode() + b'\0'); o.set(desc, 'TRKD:TrackID', struct.pack('<I', no + 1)); o.set(desc, 'TRKD:PhysicalTrack', struct.pack('<I', no))
            seq = o.copy(seq0, False); o.relink(seq, 'SEQU:Components', parts); o.set(seq, 'CPNT:Length', struct.pack('<i', total)); slot = o.copy(slot0, False); o.relink(slot, 'MSLT:Segment', [seq]); o.relink(slot, 'MSLT:TrackDesc', [desc]); slots.append(slot)
        o.relink(o.timeline, 'MOBJ:Slots', keep + slots); o.relink(1, 'HEAD:Mobs', [o.timeline] + mobs); o.relink(1, 'HEAD:PrimaryMobs', [i for i in [o.timeline] + mobs if o.cls(i) != 'SMOB']); write(out, o.F)

    def id(self): self.no += 1; return struct.pack('<III', 1, 2, self.no)
    def new(self, cls, n=None, **links):
        """object of a class with a length and links {name with _ for the colon: list of objects}"""
        o = self.o; t = lambda name: o.prop[name]; f = {o.key(self.nest, 'OOBJ:ObjClass'): (cls, None)}
        if n is not None: f[o.key(self.nest, 'CPNT:Length')] = (struct.pack('<i', n), None); links['CPNT_DataKind'] = [self.kind]
        for k, v in links.items(): f[t(k.replace('_', ':')), t('omfi:ObjRefArray' if k in ('VVAL_PointList', 'EFFE_EffectSlots') else 'omfi:ObjRef')] = (b'', None)
        i = o.add(f)
        for k, v in links.items(): o.set_refs(i, k.replace('_', ':'), v)
        return i
    def put(self, i, name, kind, b): self.o.F[i][self.o.prop[name], self.o.prop[kind]] = (b, None)
    def moving(self, n, points, no):
        ps = []; pair = lambda v: struct.pack('<ii', Fraction(v).limit_denominator(10 ** 8).numerator, Fraction(v).limit_denominator(10 ** 8).denominator)
        for t, v in points: p = self.new(b'CTLP', CTLP_DataKind=[self.kind]); self.put(p, 'CTLP:Time', 'omfi:Rational', pair(t)); self.put(p, 'CTLP:Value', 'omfi:DataValue', pair(v)); ps.append(p)
        v = self.new(b'VVAL', n, VVAL_PointList=ps); self.put(v, 'VVAL:Interpolation', 'omfi:InterpKind', b'\2\0'); s = self.new(b'ESLT', ESLT_ArgValue=[v]); self.put(s, 'ESLT:ArgID', 'omfi:ArgIDType', struct.pack('<i', no)); return s
    def fade(self, n):
        e = self.new(b'EFFE', n, EFFE_EffectKind=[self.dissolve], EFFE_EffectSlots=[self.moving(n, self.curve, -3)]); t = self.new(b'TRAN', n, TRAN_Effect=[e]); self.put(t, 'TRAN:CutPoint', 'omfi:Position32', struct.pack('<i', n // 2)); return t
    def clip(self, c, n):
        o = self.o; m = o.copy(self.master, True); o.set(m, 'MOBJ:MobID', self.id()); o.set(m, 'MOBJ:Name', c.name.encode() + b'\0'); inner = o.ref(o.refs(m, 'MOBJ:Slots')[0], 'MSLT:Segment')
        o.set(inner, 'SCLP:SourceID', o.get(self.sources[c.wav], 'MOBJ:MobID')); o.set(inner, 'SCLP:StartTime', struct.pack('<i', 0)); x = o.copy(self.nest, True); sc, gain = o.refs(x, 'NEST:Slots')[:2]
        for i in o.below([x]):
            if o.key(i, 'CPNT:Length') and i not in o.mobs.values(): o.set(i, 'CPNT:Length', struct.pack('<i', n))
        o.set(sc, 'SCLP:SourceID', o.get(m, 'MOBJ:MobID')); o.set(sc, 'SCLP:StartTime', struct.pack('<i', c.at))
        for s in o.refs(gain, 'EFFE:EffectSlots'):
            if o.int(s, 'ESLT:ArgID') == 1: o.set(o.ref(s, 'ESLT:ArgValue'), 'CVAL:Value', struct.pack('<ii', *Fraction(c.gain).as_integer_ratio()))
        if c.points: o.relink(gain, 'EFFE:EffectSlots', o.refs(gain, 'EFFE:EffectSlots') + [self.moving(n, c.points, 2)])
        if self.other: o.set(o.ref(gain, 'EFFE:EffectKind'), 'EDEF:EffectID', b'omfi:effect:Reverb\0')
        return x, m


class Seen:
    """The second reader. tracks = {name: (sides, [(start, end, fade in, fade out, crossfade in, out, volume, [(clip name, samples as in a WAV, bytes in a sample)])])}, times in samples
    pick(number) says of which clips the samples are read. sounds = {ID: samples in the sound}, tape = {ID: time stamp of its first sample}."""
    def __init__(self, path, pick=lambda no: True):
        self.tracks = {}; self.sounds = {}; self.tape = {}; no = 0; f = self.f = aaf2.open(path, 'r'); mobs = {m.mob_id: m for m in f.content.mobs}; data = {e.mob_id: e for e in f.content.essencedata}
        self.ids = [str(m)[-17:] for m in mobs]; comp, = [m for m in mobs.values() if type(m).__name__ == 'CompositionMob']; self.name = comp.name; used = {comp.mob_id}; self.play = {}
        for s in comp.slots:
            if type(s.segment).__name__ == 'Timecode': self.clock = Fraction(str(s.edit_rate)), bool(s.segment.drop), s.segment.start, s.segment.fps, s.segment.length; continue
            F = 48000 / Fraction(str(s.edit_rate)); assert F.denominator == 1; F = self.unit = int(F)
            x = s.get('TimelineMobAttributeList'); sides = {a.name: a.value for a in x.value}['_TRACK_FORMAT'] if x else 1; pos = 0; row = []; parts = list(s.segment.components); kinds = [type(p).__name__ for p in parts]
            for j, p in enumerate(parts):
                if kinds[j] == 'Transition': pos -= p.length; continue
                if kinds[j] != 'Filler':
                    gain = None; q = p
                    if type(q).__name__ == 'OperationGroup' and q.operation.name == 'Mono Audio Gain':
                        gain = [(round(Fraction(str(a['Time'].value)) * p.length * F), float(Fraction(str(a['Value'].value)))) for a in q['Parameters'].value[0]['PointList'].value]; q, = q['InputSegments'].value
                    both = [q] if type(q).__name__ == 'SourceClip' else list(q['InputSegments'].value); assert len(both) == sides; l = []
                    for c in both:
                        m = mobs[c.mob_id]; seq = next(iter(m.slots)).segment; inner, = seq.components; assert {x.edit_rate for x in (next(iter(m.slots)), next(iter(mobs[inner.mob_id].slots)))} == {48000}; file = mobs[inner.mob_id]; tape = next(iter(file.slots)).segment; src = mobs[tape.mob_id]; used |= {m.mob_id, file.mob_id, src.mob_id}
                        assert inner.start == 0; self.tape[file.mob_id] = tape.start; d = data[file.mob_id].open('r'); head = d.read(74); size, = struct.unpack_from('>I', head, 4); ch, n, bits = struct.unpack_from('>hIh', head, 20)
                        assert head[:4] + head[8:16] + head[58:62] == b'FORMAIFCCOMMSSND' and (ch, head[28:38]) == (1, bytes.fromhex('400ebb80000000000000')) and head[38:42] == b'NONE' and size + 8 == d.dir.byte_size, head
                        bits //= 8; assert struct.unpack_from('>III', head, 62) == (n * bits + 8, 0, 0) and n == inner.length == tape.length == file.descriptor['Length'].value == seq.length; self.sounds[file.mob_id] = n; at = c.start * F
                        assert at >= 0 and at + c.length * F <= n and c.length == p.length; self.play.setdefault(file.mob_id, []).append((at, at + c.length * F))
                        if pick(no): d.seek(74 + at * bits); snd = d.read(c.length * F * bits); assert len(snd) == c.length * F * bits; snd = turn(snd, bits)
                        else: snd = None
                        l.append((m.name, snd, bits))
                    no += 1; i = j and kinds[j - 1] == 'Transition'; o = j + 1 < len(parts) and kinds[j + 1] == 'Transition'
                    row.append((pos * F, (pos + p.length) * F, parts[j - 1].length * F if i else 0, parts[j + 1].length * F if o else 0, bool(i and kinds[j - 2] != 'Filler'), bool(o and kinds[j + 2] != 'Filler'), gain, l))
                pos += p.length
            assert pos == s.segment.length; self.tracks[s.name] = sides, row
        assert used == set(mobs) and set(self.sounds) == set(data), 'something in the file is not used'
    def close(self): self.f.close(); return self


def disk(path, at, n):
    """samples of an audio file as in a WAV, with silence after its end"""
    with open(path, 'rb') as f: d = f.read()
    if d[:4] == b'FORM': c = aiff_chunks(d); size = struct.unpack_from('>h', c[b'COMM'], 6)[0] // 8; snd = c[b'SSND'][8:]; snd = snd if c[b'COMM'][18:22] == b'sowt' else turn(snd[at * size:(at + n) * size], size)
    else: c = chunks(d); size = struct.unpack_from('<H', c[b'fmt '], 14)[0] // 8; snd = c[b'data'][at * size:(at + n) * size]
    return snd.ljust(n * size, b'\0'), size


def windows(src, dst):
    """Windows' own reader of this kind of file copies it to a new one."""
    from aaf_tests2 import windows_copy
    windows_copy(src, dst)


H = Fraction(1, 2)
MUSIC = dict(start=50, end=150, into=10, off=25)
CLIPS = [C('A1', 'Song L', 'Music L.wav', **MUSIC, points=((0, 1), (.25, H), (1, H))), C('A2', 'Song R', 'Music R.wav', **MUSIC, points=((0, 1), (.25, H), (1, H))),
         C('A3', 'Voice one', 'Voice.aif', 10, 60, 1920, off=8), C('A3', 'Voice two', 'Voice.aif', 52, 110, 9600, into=8, over=True, gain=Fraction(3, 2)), C('A3', 'Voice one', 'Voice.aif', 120, 140, 100, into=2),
         C('A4', 'Room', 'Room.wav', 0, 40, gain=H, points=((0, 1), (1, 2))), C('A4', 'Door', 'Door.wav', 200, 202), C('A4', 'Room', 'Room.wav', 210, 230, 48000, off=20)]
TRACKS = [('Dx 1', 1), ('Empty', 1), ('MUS S1', 2), ('Dx 2', 1), ('FX 1m ', 1)]


class With(Base):
    clips = CLIPS; clock = Clock()
    @classmethod
    def setUpClass(cls):
        d = tempfile.TemporaryDirectory(); cls.addClassCleanup(d.cleanup); cls.audio = os.path.join(d.name, 'audio'); os.mkdir(cls.audio); cls.src = os.path.join(d.name, 'made.omf'); p = lambda n: os.path.join(cls.audio, n)
        sound(p('Music L.wav'), tone(440, 5), 24, STAMP); sound(p('Music R.wav'), tone(990, 5), 24); sound(p('Voice.aif'), tone(300, 3), 16); sound(p('Room.wav'), tone(120, 2.5), 16); sound(p('Door.wav'), tone(200, .01), 24); Maker(cls.src, cls.clips, 300, clock=cls.clock); cls.fps = cls.clock.fps
    def setUp(self):
        super().setUp(); self.out = os.path.join(self.dir, 'new.aaf'); self.ids = [c.id for c in read_timeline(self.src)]
    def plan(self, **other):
        i = self.ids; p = [dict(track='MUS S1', left=i[0], right=i[1]), dict(track='Dx 1', clip=i[2]), dict(track='Dx 1', clip=i[3]), dict(track='Dx 2', clip=i[4]), dict(track='FX 1m ', clip=i[5]), dict(track='FX 1m ', clip=i[6]), dict(track='FX 1m ', clip=i[7])]
        for k, t in other.items(): p[int(k[1:])]['track'] = t
        return p


class Made(With):
    def compare(self, path, want, handle=None, pick=lambda no: True):
        """want = {track: (sides, [(clips of the sides, fade in, fade out, crossfade in, out)])}"""
        F = self.clock.F; s = Seen(path); self.assertEqual(s.unit, self.clock.unit); self.assertEqual({t: (n, len(r)) for t, (n, r) in s.tracks.items()}, {t: (n, len(r)) for t, (n, r) in want.items()}); self.assertEqual(list(s.tracks), list(want)); self.assertEqual(len(set(s.ids)), len(s.ids))
        for t, (_, row) in want.items():
            for (both, *fades), (start, end, into, off, x, y, gain, parts) in zip(row, s.tracks[t][1]):
                c = both[0]; a, b, *f = c.samples(F); n = b - a; self.assertEqual([bool(v) for v in f], [bool(v) for v in fades[:2]]); self.assertEqual((start, end, [into, off, x, y]), (a, b, f + fades[2:]), c)
                level = [(round(a * n), float(c.gain) * float(v)) for a, v in c.points] or ([(0, float(c.gain)), (n, float(c.gain))] if c.gain != 1 else None); self.assertEqual(gain, level)
                for c, (name, snd, size) in zip(both, parts): self.assertEqual((name, snd, size), (c.name, *disk(os.path.join(self.audio, c.wav), c.at, n)), c)
        for m, uses in s.play.items():
            if handle is not None: self.assertLess(min(a for a, _ in uses), handle + self.clock.unit); self.assertLessEqual(s.sounds[m] - max(b for _, b in uses), max(handle, 2048))
        s.close(); return s

    def want(self):
        c = CLIPS; return {'Dx 1': (1, [((c[2],), 0, 8, False, True), ((c[3],), 8, 0, True, False)]), 'MUS S1': (2, [((c[0], c[1]), 10, 25, False, False)]), 'Dx 2': (1, [((c[4],), 2, 0, False, False)]),
                           'FX 1m ': (1, [((c[5],), 0, 0, False, False), ((c[6],), 0, 0, False, False), ((c[7],), 0, 20, False, False)])}

    def test_everything(self):
        said = []; self.assertEqual(write_aaf(self.src, self.audio, self.out, TRACKS, self.plan(), self.fps, say=lambda a, b: said.append((a, b))), [self.out]); self.assertEqual(os.listdir(self.dir), ['new.aaf'])
        s = self.compare(self.out, self.want()); self.assertEqual(s.name, 'new'); self.assertEqual(s.clock, (*self.clock, round(self.fps), 300)); u = self.clock.unit      # below: the part of a frame of each sound, the stamp of Music L
        self.assertEqual(sorted(s.tape.values()), sorted(part + STAMP * (wav == 'Music L.wav') for wav, part in {(c.wav, c.at % u) for c in CLIPS}))
        self.assertEqual(said[-1], (1, 1)); self.assertEqual(said[:-1], sorted(said[:-1])); self.assertEqual(said[-2][0], said[-2][1])
        with self.assertRaisesRegex(OmfError, 'already exists'): write_aaf(self.src, self.audio, self.out, TRACKS, self.plan(), self.fps)

    def test_handles(self):
        size = []
        for h in (0, 1, 5000, 48000):
            out = self.out + str(h); write_aaf(self.src, self.audio, out, TRACKS, self.plan(), self.fps, handle=h); self.compare(out, self.want(), h); size.append(os.path.getsize(out))
        self.assertEqual(size, sorted(size)); self.assertLess(size[0], size[-1])

    def test_crossfade_on_two_tracks(self):
        want = self.want(); c = CLIPS; want['Dx 1'] = 1, [((c[2],), 0, 8, False, False)]; want['Dx 2'] = 1, [((c[3],), 8, 0, False, False), ((c[4],), 2, 0, False, False)]
        write_aaf(self.src, self.audio, self.out, TRACKS, self.plan(_2='Dx 2'), self.fps); self.compare(self.out, want)

    def test_left_out_and_one_clip_on_both_sides(self):
        i = self.ids; plan = [dict(track='MUS S1', left=i[2], right=i[2])]; write_aaf(self.src, self.audio, self.out, TRACKS, plan, self.fps, leave_out=[x for x in i if x != i[2]])
        s = self.compare(self.out, {'MUS S1': (2, [((CLIPS[2], CLIPS[2]), 0, 8, False, False)])}); self.assertEqual(len(s.sounds), 1)

    def test_copies(self):
        """a replaced audio file is read from its new place"""
        folder = os.path.join(self.dir, 'other'); os.mkdir(folder); copy = os.path.join(folder, 'x.wav'); shutil.copyfile(os.path.join(self.audio, 'Room.wav'), copy); d = os.path.join(self.dir, 'less'); shutil.copytree(self.audio, d, ignore=lambda *_: ['Room.wav'])
        with self.assertRaisesRegex(OmfError, 'missing: Room.wav'): write_aaf(self.src, d, self.out, TRACKS, self.plan(), self.fps)
        write_aaf(self.src, d, self.out, TRACKS, self.plan(), self.fps, copies={'Room.wav': copy}); self.compare(self.out, self.want())

    def test_windows_reads_it(self):
        for name, big in (('normal', module.BIG), ('big', 1000)):      # big: the type for files over 2 GB, on a small file
            with self.subTest(name), mock.patch.object(module, 'BIG', big):
                a, b = (os.path.join(self.dir, name + x) for x in ('.aaf', ' copy.aaf')); write_aaf(self.src, self.audio, a, TRACKS, self.plan(), self.fps)
                with open(a, 'rb') as f: self.assertEqual(f.read(28)[26], 4 if big == 1000 else 3)
                self.compare(a, self.want()); windows(a, b); self.compare(b, self.want())

    def test_damage_is_seen(self):
        """a wrong byte anywhere in the new file, and nothing is saved"""
        real = module._lay; r = random.Random(5)
        for k in range(25):
            def lay(small, out, *a):
                x = real(small, out, *a); n = os.path.getsize(out); at = {0: 80, 1: n - 700, 2: 48}.get(k, r.randrange(512, n))
                with open(out, 'r+b') as f: f.seek(at); b = f.read(1); f.seek(at); f.write(bytes([b[0] ^ 1]))
                return x
            with mock.patch.object(module, '_lay', lay), self.assertRaises((OmfError, struct.error, IndexError)): write_aaf(self.src, self.audio, self.out, TRACKS, self.plan(), self.fps)
            self.assertEqual(os.listdir(self.dir), [])


class Made_23976(Made): clock = Clock(Fraction(24000, 1001), start=86400)
class Made_24(Made): clock = Clock(Fraction(24), start=86400)
class Made_2997(Made): clock = Clock(Fraction(30000, 1001), start=108000)
class Made_2997_drop(Made): clock = Clock(Fraction(30000, 1001), True, 107892)
class Made_30(Made): clock = Clock(Fraction(30), start=108000)


class Rates(With):
    all_ = [x.clock for x in (Made_23976, Made_24, Made, Made_2997, Made_2997_drop, Made_30)]
    def each(self):
        for no, k in enumerate(self.all_):
            with self.subTest(k): src = os.path.join(self.dir, 'src %d.omf' % no); Maker(src, CLIPS, 300, clock=k); yield k, src, os.path.join(self.dir, 'out %d' % no)
    def omf(self, path, k, names=None):
        """an OMF still has every clip of CLIPS where it was, and the same time code"""
        got = read_timeline(path); self.assertEqual([(c.name, c.start, c.end, c.fade_in, c.fade_out, c.wav_start) for c in got], [(c.name, *c.samples(k.F), c.at) for c in CLIPS])
        if names: self.assertEqual([c.wav for c in got], [names(c.wav) for c in CLIPS])
        self.clock_of(path, k)
    def clock_of(self, path, k):
        o = _Omf(path); (s, t), = [(s, t) for s in o.refs(o.timeline, 'MOBJ:Slots') for t in [o.ref(s, 'MSLT:Segment')] if o.cls(t) == 'TCCP']
        self.assertEqual((Fraction(*struct.unpack('<ii', o.get(s, 'MSLT:EditRate'))), o.int(t, 'TCCP:Start'), o.get(t, 'TCCP:Drop'), o.get(t, 'TCCP:FPS')), (k.fps, k.start, bytes([k.drop]), struct.pack('<H', round(k.fps)))); self.check_omf(path)

    def test_the_other_parts(self):
        """read, sort, put the sound inside, take it out, use WAV copies: at every rate, with a handle of 25 frames up to a whole sample"""
        for k, src, out in self.each():
            self.omf(src, k, str); os.mkdir(out); p = lambda n: os.path.join(out, n); clips = read_timeline(src); write_sorted(src, p('sorted.omf'), {c.id: c.track for c in clips}, ['A1', 'A2', 'A3', 'A4']); self.omf(p('sorted.omf'), k, str)
            h = math.ceil(25 * k.F); files = embed(p('sorted.omf'), self.audio, p('inside.omf'), handle=h); self.assertEqual(files, [p('inside.omf')]); new, audio = unpack(files[0], p('taken out'))
            self.clock_of(files[0], k); self.clock_of(new, k); back = read_timeline(new); self.assertEqual(len(back), len(clips))
            for c, x in zip(clips, back): self.assertEqual((x.start, x.end, x.fade_in, x.fade_out), c[2:4] + c[7:9]); self.assertEqual(disk(os.path.join(audio, x.wav), x.wav_start, x.end - x.start)[0], self.sound_of(c), c)
            shutil.copyfile(os.path.join(self.audio, 'Room.wav'), p('Room_ch1.wav')); use_copies(src, p('copies.omf'), {'Room.wav': [p('Room_ch1.wav')]}); self.omf(p('copies.omf'), k, lambda n: 'Room_ch1.wav' if n == 'Room.wav' else n)

    def sound_of(self, c): return disk(os.path.join(self.audio, c.wav), c.wav_start, c.end - c.start)[0]

    def test_any_sample(self):
        """every rate: clips and fades on any sample, up to a whole frame beside the frames, stay on that sample. Also with a handle that is no whole number of samples or frames."""
        r = random.Random(7)
        for k in self.all_:
            clips = []; pos = 0
            for no in range(40): a = pos + r.randrange(1, 3000); b = a + r.randrange(6000, 20000); f = lambda n: Fraction(n) / k.F; clips.append(C('A', 'Clip %d' % no, r.choice(['Room.wav', 'Voice.aif']), f(a), f(b), r.randrange(60000), into=f(r.randrange(2000)), off=f(r.randrange(2000)))); pos = b
            src = os.path.join(self.dir, 'any.omf'); Maker(src, clips, math.ceil(pos / k.F), clock=k); got = read_timeline(src); self.assertGreater(sum(c.start % k.F != 0 for c in got), 30); self.assertEqual(grid(got, k.fps), 1)
            for h in (None, 0, 25 * k.F, Fraction(1, 3)):
                write_aaf(src, self.audio, self.out, [('Dx 1', 1)], [dict(track='Dx 1', clip=c) for c in got], k.fps, handle=h); s = Seen(self.out).close(); row = s.tracks['Dx 1'][1]; self.assertEqual((len(row), s.unit, s.clock[:4]), (40, 1, (*k, round(k.fps))))
                for c, x in zip(got, row): self.assertEqual((x[:4], x[7][0][:2]), ((c.start, c.end, c.fade_in, c.fade_out), (c.name, self.sound_of(c))))
                if h is not None:
                    for m, uses in s.play.items(): self.assertGreaterEqual(min(a for a, _ in uses), min(h, min(c.wav_start for c in got)) if h else 0)
                os.remove(self.out)
            os.remove(src)

    def test_one_place_beside_the_frames(self):
        """one start, end or fade that is one sample beside the frames: all tracks count in samples and nothing moves, also the stereo pair and the crossfade. Without that clip they count in frames."""
        for k in self.all_:
            one = Fraction(1) / k.F
            for no, off in enumerate((dict(start=CLIPS[4].start + one, into=CLIPS[4].into - one), dict(end=CLIPS[4].end + one), dict(into=CLIPS[4].into + one), dict(off=one))):
                with self.subTest(k, off=off):
                    list_ = list(CLIPS); list_[4] = list_[4]._replace(**off); src = os.path.join(self.dir, 'one.omf'); Maker(src, list_, 300, clock=k); got = read_timeline(src); self.assertEqual(grid(got, k.fps), 1); rest = got[:4] + got[5:]; self.assertEqual(grid(rest, k.fps), k.unit)
                    write_aaf(src, self.audio, self.out, TRACKS, self.plan(), k.fps, handle=5000); s = Seen(self.out).close(); self.assertEqual(s.unit, 1); self.assertEqual(s.clock, (*k, round(k.fps), 300)); rows = {t: r for t, (_, r) in s.tracks.items()}
                    for t, i, both in (('MUS S1', 0, (0, 1)), ('Dx 1', 0, (2,)), ('Dx 1', 1, (3,)), ('Dx 2', 0, (4,)), ('FX 1m ', 0, (5,)), ('FX 1m ', 1, (6,)), ('FX 1m ', 2, (7,))):
                        x = rows[t][i]; c = got[both[0]]; self.assertEqual(x[:4], (c.start, c.end, c.fade_in, c.fade_out)); self.assertEqual([y[1] for y in x[7]], [self.sound_of(got[j]) for j in both])
                    self.assertTrue(rows['Dx 1'][0][5] and rows['Dx 1'][1][4]); os.remove(self.out)
                    if no == 0: write_aaf(src, self.audio, self.out, TRACKS, [p for p in self.plan() if p['track'] != 'Dx 2'], k.fps, leave_out=[got[4].id]); self.assertEqual(Seen(self.out).close().unit, k.unit); os.remove(self.out)
                    os.remove(src)

    def test_grid(self):
        clips = read_timeline(self.src); self.assertEqual([grid([], f) for f in (Fraction(24000, 1001), Fraction(2397, 100), 24, Fraction(2500, 100), 25, Fraction(30000, 1001), Fraction(2997, 100), 30, 50)], [2002, 2002, 2000, 1920, 1920, 1, 1, 1600, 1]); self.assertEqual((grid(clips, 25), grid(clips, 24)), (1920, 1))

    def test_written_another_way(self):
        """2997/100, 2997 drop and so on give the same AAF as 30000/1001"""
        for own, real in ((Fraction(2997, 100), self.all_[3].fps), (Fraction(2397, 100), self.all_[0].fps), (Fraction(23976, 1000), self.all_[0].fps), (Fraction(2398, 100), self.all_[0].fps)):
            class Odd(Clock): F = 48000 / real
            src = os.path.join(self.dir, 'odd.omf'); Maker(src, CLIPS, 300, clock=Odd(own)); write_aaf(src, self.audio, self.out, TRACKS, self.plan(), own); s = Seen(self.out).close(); self.assertEqual(s.clock, (real, False, 0, round(real), 300))
            c = CLIPS[3]; self.assertEqual(s.tracks['Dx 1'][1][1][:2], c.samples(Odd.F)[:2]); os.remove(src); os.remove(self.out)

    def test_refused(self):
        for k, text in ((Clock(Fraction(50)), 'only be made at 48000 Hz with 23.976, 24, 25, 29.97 or 30'), (Clock(Fraction(60000, 1001)), 'only be made')):
            src = os.path.join(self.dir, 'src.omf'); Maker(src, CLIPS, 100 * 3, clock=k)
            with self.assertRaisesRegex(OmfError, text): write_aaf(src, self.audio, self.out, TRACKS, self.plan(), k.fps)
        src = os.path.join(self.dir, '30.omf'); Maker(src, CLIPS, 300, clock=self.all_[3])
        with self.assertRaisesRegex(OmfError, 'has 29.97 frames in a second, not 30'): write_aaf(src, self.audio, self.out, TRACKS, self.plan(), 30)
        self.assertFalse(os.path.exists(self.out))


class Refused(With):
    def no(self, text, plan=None, tracks=TRACKS, src=None, fps=25, **k):
        with self.assertRaisesRegex(OmfError, text): write_aaf(src or self.src, k.pop('audio', self.audio), self.out, tracks, self.plan() if plan is None else plan, fps, **k)
        self.assertFalse(os.path.exists(self.out)); self.assertFalse([x for x in os.listdir(self.dir) if x.startswith('aaf ')])

    def test_the_plan(self):
        p = self.plan(); i = self.ids; self.no('no target track', p[:-1]); self.no('placed twice', p + p[-1:]); self.no('not in the track list', self.plan(_2='Nope')); self.no('not in this OMF', p + [dict(track='Dx 1', clip='99:1')])
        self.no('left and a right', p[1:] + [dict(track='MUS S1', clip=i[0])]); self.no('exactly one sound', p[1:] + [dict(track='Dx 1', left=i[0], right=i[1])]); self.no('left and a right', p[1:] + [dict(track='MUS S1', left=i[0], right=None)])
        self.no('same place', p[2:] + [dict(track='MUS S1', left=i[0], right=i[2])], leave_out=[i[1]]); self.no('overlaps', self.plan(_3='FX 1m ', _1='FX 1m ')); self.no('cannot be left out', leave_out=[i[0]]); self.no('nothing to write', [], leave_out=i)
        self.no('mono .1. or stereo', tracks=[(t, 6) for t, _ in TRACKS]); self.no('shorter than nothing', handle=-1); self.no('appear twice', tracks=TRACKS + TRACKS[:1]); self.no('written safely', self.plan(_1='Döner', _2='Döner'), TRACKS + [('Döner', 1)])

    def test_the_clock(self): self.no('25 frames in a second, not 24', fps=24); self.no('25 frames', fps=29.97)

    def test_the_omf(self):
        for text, clips, more in (('curve', [C('A', 'x', 'Room.wav', 1, 9, into=2)], dict(curve=((0, 0), (.5, .9), (1, 1)))),
                                  ('effect', [C('A', 'x', 'Room.wav', 1, 9)], dict(other=True)), ('too short', [C('A', 'x', 'Room.wav', 1, 200)], {}), ('volume', [C('A', 'x', 'Room.wav', 1, 9, gain=Fraction(5000))], {})):
            src = os.path.join(self.dir, 'src.omf'); Maker(src, clips, 300, **more); self.no(text, [dict(track='Dx 1', clip=read_timeline(src)[0])], src=src); os.remove(src)

    def test_pairs(self):
        """left and right with another volume, or with a crossfade that only one of them has"""
        src = os.path.join(self.dir, 'src.omf'); a = C('A', 'x', 'Room.wav', 1, 9); Maker(src, [a, a._replace(track='B', gain=H)], 300); i = read_timeline(src); self.no('same place', [dict(track='MUS S1', left=i[0], right=i[1])], src=src)
        a = a._replace(off=2); b = C('A', 'y', 'Door.wav', 7, 12, into=2, over=True); Maker(src, [a, b, a._replace(track='B'), b._replace(track='C', over=False)], 300); i = read_timeline(src)
        self.no('not a pair', [dict(track='MUS S1', left=i[0], right=i[2]), dict(track='MUS S1', left=i[1], right=i[3])], src=src)

    def test_no_space(self):
        with mock.patch.object(module.shutil, 'disk_usage', return_value=mock.Mock(free=1000)): self.no('not enough free space')

    def test_stopped(self):
        def stop(*_): raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt): write_aaf(self.src, self.audio, self.out, TRACKS, self.plan(), self.fps, say=stop)
        self.assertEqual(os.listdir(self.dir), [])


class Small(Base):
    src = SMALL; handle = None; fps = 25; unit = 1920; some = 10 ** 6; every_pair = False
    def test_all_clips(self):
        """every clip on a mono track of its own name; the samples of up to 'some' clips are compared here, all others by the check of the writer"""
        clips = read_timeline(self.src); out = os.path.join(self.dir, 'x.aaf'); tracks = list(dict.fromkeys(c.track for c in clips)); r = random.Random(1); pick = set(r.sample(range(len(clips)), min(self.some, len(clips))))
        write_aaf(self.src, AUDIO(self.src), out, [(t, 1) for t in tracks], [dict(track=c.track, clip=c) for c in clips], self.fps, handle=self.handle); s = Seen(out, pick.__contains__).close(); self.assertEqual(s.unit, self.unit); no = 0; by = defaultdict(list)
        for c in clips: by[c.track].append(c)
        self.assertEqual(list(s.tracks), list(by)); self.assertEqual(len(set(s.ids)), len(s.ids))
        for t, row in by.items():
            self.assertEqual(len(row), len(s.tracks[t][1]))
            for c, x in zip(row, s.tracks[t][1]):
                self.assertEqual(x[:6], (c.start, c.end, c.fade_in, c.fade_out, bool(c.fade_in_with), bool(c.fade_out_with))); (name, snd, size), = x[7]; self.assertEqual(name, c.name)
                if no in pick: self.assertEqual((snd, size), disk(os.path.join(AUDIO(self.src), c.wav), c.wav_start, c.end - c.start), c)
                no += 1
        print(type(self).__name__, len(clips), 'clips', len(pick), 'with samples', round(os.path.getsize(out) / 1e6), 'MB')


class Real(Small): src = REAL; handle = 48000; some = 60
class Hidden(Small): src = HIDDEN; handle = 48000; some = 60
class Podcast(Small): src = r'D:\Projects\Podcast\Podcast episode\OMF\Podcast Edit V2.omf'; fps = Fraction(30000, 1001); unit = 1; handle = 40040; some = 60


def make(folder, rate=None):
    """Test 17: what our writer makes of an OMF with beeps, for the user to open in Pro Tools"""
    clock = globals()['Made_' + rate].clock if rate else Clock(); fast = dict(start=50, end=200, into=25, off=50)
    clips = [C('A1', 'Song L', 'Song L.wav', **fast), C('A2', 'Song R', 'Song R.wav', **fast), C('A3', 'High', 'High.wav', 250, 350, off=25), C('A3', 'Low', 'Low.wav', 325, 425, into=25, over=True), C('A4', 'Quiet', 'Quiet.wav', 450, 550, gain=Fraction(1, 4)),
             C('A4', 'Up', 'Quiet.wav', 575, 675, points=((0, Fraction(1, 10)), (1, 1)))]
    with tempfile.TemporaryDirectory() as d:
        for name, pitch in (('Song L', 440), ('Song R', 990), ('High', 880), ('Low', 330), ('Quiet', 660)): sound(os.path.join(d, name + '.wav'), tone(pitch, 7, .1), 24)
        src = os.path.join(d, 'x.omf'); Maker(src, clips, 750, clock=clock); i = read_timeline(src); out = os.path.join(folder, 'AAF test 17 our writer.aaf' if not rate else 'AAF test %s.aaf' % rate.replace('_', ' '))
        write_aaf(src, d, out, [('MUS S1', 2), ('FX 1m ', 1), ('FX 2m ', 1)], [dict(track='MUS S1', left=i[0], right=i[1]), *(dict(track='FX 1m ', clip=c) for c in i[2:4]), *(dict(track='FX 2m ', clip=c) for c in i[4:])], clock.fps); print(out, os.path.getsize(out))


if __name__ == '__main__': make(*sys.argv[2:]) if sys.argv[1:2] == ['make'] else unittest.main()
