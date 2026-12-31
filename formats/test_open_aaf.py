"""Tests for open_aaf.py.   "C:\\Program Files\\Python313\\python.exe" test_open_aaf.py [Ours] [Editors] [Sounds] [Refused]
Ours:    what write_aaf saves comes back the same, at every rate, and goes through all other parts again.
Editors: AAFs built here in the way of Premiere, Resolve and Avid. In every sound a sample says its own number and channel, so a wrong place is seen at once.
Sounds:  inside or outside, in other folders, with other names, stereo, 44100 Hz, without a head, MXF.
Refused: everything that must stop with a plain message, and leaves nothing behind.
Everything goes to the temp folder and is removed at the end. No real project is used here: 20 real AAFs (Premiere, Resolve, our own) were compared
with another reader on 30 Dec 2026, the sounds of the linked ones were not opened."""
import os, shutil, struct, unittest, uuid
from fractions import Fraction
from unittest import mock
import open_aaf as module
from aaf_writer import AMPLITUDE, AUID, OLD_ID, AAFRational, _gain, _Skeleton, aaf2, fixes, write_aaf
from copies import use_copies
from embed import embed
from omf_container import write
from open_aaf import open_aaf
from test_aaf_writer import CLIPS, TRACKS, Clock, Maker, Rates as _Rates, With, disk
from test_timeline import Base
from timeline import OmfError, _Omf, _read, read_timeline, write_sorted
from unpack import unpack

CLOCKS = _Rates.all_; del _Rates
N = 200_000                                     # samples in a made-up sound


def data(channels=1, n=N, first=0):
    """24 bit samples that say: number * 8 + channel"""
    return b''.join((i * 8 + c).to_bytes(3, 'little') for i in range(first, first + n) for c in range(1, channels + 1))


DATA = {1: data(), 2: data(2)}


def wav(channels=1, hz=48000, snd=None):
    d = DATA[channels] if snd is None else snd; return b'RIFF' + struct.pack('<I', 36 + len(d)) + b'WAVEfmt ' + struct.pack('<IHHIIHH', 16, 1, channels, hz, hz * 3 * channels, 3 * channels, 24) + b'data' + struct.pack('<I', len(d)) + d


def mxf(channels=1, compressed=False, parts=1, ber=4):
    """The least that an MXF with one track of PCM has"""
    piece = lambda key, d: bytes.fromhex(key) + (bytes([128 + ber]) + len(d).to_bytes(ber, 'big')) + d; tag = lambda t, v: struct.pack('>HH', t, len(v)) + v
    about = tag(0x3d03, struct.pack('>II', 48000, 1)) + tag(0x3d07, struct.pack('>I', channels)) + tag(0x3d01, struct.pack('>I', 24)) + tag(0x3d0a, struct.pack('>H', 3 * channels)) + (tag(0x3d06, bytes.fromhex('060e2b34040101010402020203020000')) if compressed else b'')
    d = DATA[channels]; cut = len(d) // parts // 6 * 6; sound = [d[i * cut:(i + 1) * cut if i < parts - 1 else None] for i in range(parts)]
    return piece('060e2b34020501010d01020101020400', bytes(120)) + piece('060e2b34010101020301021001000000', bytes(99)) + piece('060e2b34025301010d01010101014800', about) + b''.join(piece('060e2b34010201010d01030116010101', s) for s in sound) + piece('060e2b34020501010d01020101040400', bytes(88))


class Aaf:
    """Builds an AAF. Lengths and starts count as the track does."""
    def __init__(self, path, clock=Clock(), name='Cut one', usage='Usage_TopLevel'):
        f = self.f = aaf2.open(path, 'w', extensions=False); c = self.c = f.create; k = self.k = object.__new__(_Skeleton); k.f, k.c, k.ids = f, c, set(); fixes(f); k.define(); self.no = 0; self.top = self.timeline(name, usage)
        if clock: s = self.top.create_timeline_slot(AAFRational(clock.fps)); s.segment = c.Timecode(round(clock.fps), drop=clock.drop, length=1000); s.segment.start = clock.start
    def __enter__(self): return self
    def __exit__(self, *_): self.f.close()
    def add(self, m): m['MobID'].value = self.k.new_id(OLD_ID); self.f.content.mobs.append(m); return m
    def timeline(self, name, usage='Usage_TopLevel'):
        m = self.add(self.c.CompositionMob(name))
        if usage: m.usage = usage
        return m
    def slot(self, m, rate, no=None, channel=None, name=None):
        s = m.create_timeline_slot(AAFRational(rate), no)
        if name: s.name = name
        if channel: s['PhysicalTrackNumber'].value = channel
        return s
    def track(self, name, rate, *parts, mob=None, whole=False):
        """whole: parts is the one segment of the track, else they come in a Sequence"""
        s = self.slot(mob or self.top, rate, name=name); s.segment = parts[0] if whole else self.row(*parts); return s
    def row(self, *parts):
        q = self.c.Sequence('sound', sum(-p.length if type(p).__name__ == 'Transition' else p.length for p in parts)); q.components.extend(parts); return q
    def gap(self, n): return self.c.Filler('sound', n)
    def file(self, inside=None, outside=None, channels=1, rate=48000, origin=0, kind='WAVEDescriptor', tape=None):
        """The recording. outside: its address"""
        m = self.add(self.c.SourceMob())
        for i in range(1, channels + 1):
            if inside is not None and i == 1: e, s = m.create_essence(rate, 'sound'); e.open('w').write(inside)
            else: s = self.slot(m, rate, i); s.segment = self.c.SourceClip(media_kind='sound')
            s.segment.length = int(N * Fraction(rate) / 48000); s.segment.start = 0
            if origin: s['Origin'].value = origin
            if channels > 1: s['PhysicalTrackNumber'].value = i
            if tape: s.segment.mob = tape; s.segment.slot = tape.slot_at(1)
        d = m.descriptor = getattr(self.c, kind)(); d['SampleRate'].value = 48000; d['Length'].value = N; d['ContainerFormat'].value = self.k.container
        if kind == 'WAVEDescriptor': d['Summary'].value = bytearray(wav(channels, snd=b''))
        if kind == 'PCMDescriptor': d['Channels'].value, d['QuantizationBits'].value, d['AudioSamplingRate'].value, d['BlockAlign'].value, d['AverageBPS'].value = channels, 24, 48000, 3 * channels, 144000 * channels
        if outside: l = self.c.NetworkLocator(); l['URLString'].value = outside; d['Locator'].value = [l]
        return m
    def tape(self):
        m = self.add(self.c.SourceMob('Import')); s = self.slot(m, 48000, 1); s.segment = self.c.SourceClip(media_kind='sound'); s.segment.length = 10 ** 7; d = m.descriptor = self.c.ImportDescriptor(); return m
    def master(self, name, file, channels=1, rate=48000, start=0):
        m = self.add(self.c.MasterMob(name))
        for i in range(1, channels + 1): s = self.slot(m, rate, i, i if channels > 1 else None); s.segment = file.create_source_clip(i, start, int(N * Fraction(rate) / 48000), 'sound')
        return m
    def play(self, m, n, at=0, slot=1): return m.create_source_clip(slot, at, n, 'sound')
    def group(self, op, n, *inputs, points=None, value=None, step=None):
        g = self.c.OperationGroup(op, n, 'sound'); g['InputSegments'].value = list(inputs)
        if points: g['Parameters'].value = [self.k.varying(AMPLITUDE, [(Fraction(t).as_integer_ratio(), Fraction(v).as_integer_ratio()) for t, v in points])]
        if step: g['Parameters'].value[0]['Interpolation'].value = step
        if value is not None: g['Parameters'].value = [self.c.ConstantValue(self.f.dictionary.lookup_parameterdef(AUID(AMPLITUDE)), AAFRational(value))]
        return g
    def gain(self, x, points=None, value=None, step=None, n=None): return self.group(self.k.gain, n or x.length, x, points=points, value=value, step=step)
    def both(self, n, *x): return self.group(self.k.combiner, n, *x)
    def fade(self, n, cut=0): return self.k.fade(n, cut)
    def other(self, name, auid=None):
        d = self.f.dictionary; op = self.c.OperationDef(auid or str(uuid.uuid4()), name, name); d.register_def(op); op.media_kind, op.number_inputs, op['IsTimeWarp'].value = 'sound', 1, False; return op
    def selector(self, on, off): s = self.c.Selector(); s.media_kind = 'sound'; s.length = on.length; s['Selected'].value = on; s['Alternates'].value = [off]; return s


class Open(Base):
    def setUp(self):
        super().setUp(); self.folder = os.path.join(self.dir, 'from the editor'); os.mkdir(self.folder); self.src = os.path.join(self.folder, 'Cut.aaf'); self.to = os.path.join(self.dir, 'opened')
    def put(self, name, d):
        p = os.path.join(self.folder, name); os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'wb') as f: f.write(d)
        return p
    def open(self, notes=(), check=True):
        """-> {track: [Clip]}. Every clip plays the sample that its wav_start says, on every channel of its file."""
        got = []; new, self.home = open_aaf(self.src, self.to, notes=got); self.new = new; self.assertEqual((os.path.basename(new), len(got)), ('Cut.omf', len(notes)), got)
        for text, note in zip(notes, got): self.assertRegex(note, text)
        self.clips = read_timeline(new); self.assertEqual(self.check_omf(new), len(self.clips)); out = {}
        for c in self.clips:
            out.setdefault(c.track, []).append(c)
            if check: d = self.sound(os.path.join(self.home, c.wav), c.wav_start); self.assertEqual(d, c.wav_start * 8 + 1, c)
        return out
    def sound(self, path, at):
        with open(path, 'rb') as f: h = f.read(44); size, = struct.unpack_from('<H', h, 32); f.seek(44 + at * size); return int.from_bytes(f.read(3), 'little')
    def places(self, tracks): return {t: [(c.name, c.start, c.end, c.wav_start, c.fade_in, c.fade_out) for c in r] for t, r in tracks.items()}
    def volume(self, clip):
        o = _Omf(self.new); all_, nest, _ = _read(o); return _gain(o, nest[clip.id], clip.name, clip.end - clip.start)
    def channel(self, clip):
        """which channel of its file a clip plays in the OMF"""
        o = _Omf(self.new); _, nest, _ = _read(o); m = o.mobs[o.get(o.refs(nest[clip.id], 'NEST:Slots')[0], 'SCLP:SourceID')]; s = o.ref(o.refs(m, 'MOBJ:Slots')[0], 'MSLT:Segment'); no = o.int(s, 'SCLP:SourceTrackID')
        return next(o.int(o.ref(x, 'MSLT:TrackDesc'), 'TRKD:PhysicalTrack') for x in o.refs(o.mobs[o.get(s, 'SCLP:SourceID')], 'MOBJ:Slots') if o.int(o.ref(x, 'MSLT:TrackDesc'), 'TRKD:TrackID') == no)
    def clock(self):
        o = _Omf(self.new); return [(Fraction(*struct.unpack('<ii', o.get(s, 'MSLT:EditRate'))), o.int(t, 'TCCP:Start'), o.get(t, 'TCCP:Drop') == b'\1', struct.unpack('<H', o.get(t, 'TCCP:FPS'))[0]) for s in o.refs(o.timeline, 'MOBJ:Slots') for t in [o.ref(s, 'MSLT:Segment')] if o.cls(t) == 'TCCP']


class Ours(With):
    """write_aaf and back"""
    def test_every_rate(self):
        for no, k in enumerate(CLOCKS):
            with self.subTest(k):
                p = lambda n: os.path.join(self.dir, '%d %s' % (no, n)); src = p('src.omf'); Maker(src, CLIPS, 300, clock=k); self.ids = [c.id for c in read_timeline(src)]; plan = self.plan(); write_aaf(src, self.audio, p('a.aaf'), TRACKS, plan, k.fps); said = []
                notes = []; new, home = open_aaf(p('a.aaf'), p('opened'), lambda a, b: said.append((a, b)), notes); self.assertEqual((notes, os.listdir(p('opened'))), ([], ['%d a.omf' % no, 'Audio Files'])); self.assertEqual(said, sorted(said)); self.assertEqual(*said[-1]); self.clock_is(new, k); self.same(src, new, home)
                back = read_timeline(new); own = {c.id: c.track for c in back}; order = list(dict.fromkeys(own.values())); self.assertEqual(order, ['Dx 1', 'MUS S1_L', 'MUS S1_R', 'Dx 2', 'FX 1m '])          # and now everything that the program does with an OMF
                write_sorted(new, p('sorted.omf'), own, order); self.same(src, p('sorted.omf'), home); embed(p('sorted.omf'), home, p('inside.omf')); again, audio = unpack(p('inside.omf'), p('out')); self.same(src, again, audio)
                by = {}; [by.setdefault(c.track, []).append(c.id) for c in back]; plan = [dict(track='MUS S1', left=by['MUS S1_L'][0], right=by['MUS S1_R'][0])] + [dict(track=t, clip=i) for t, l in by.items() if 'MUS' not in t for i in l]
                write_aaf(new, home, p('b.aaf'), TRACKS, plan, k.fps); new, home = open_aaf(p('b.aaf'), p('opened again')); self.same(src, new, home); self.clock_is(new, k)
    def same(self, src, new, home):
        """every clip of the first OMF: its place, fades, volume and samples"""
        self.check_omf(new); (o, a), (q, b) = (lambda x: (x, _read(x)))(_Omf(src)), (lambda x: (x, _read(x)))(_Omf(new)); key = lambda c: (c.start, c.name, c.end); one, two = sorted(a[0], key=key), sorted(b[0], key=key); self.assertEqual(len(one), len(two))
        for c, d in zip(one, two):
            self.assertEqual((c.name, c.start, c.end, c.fade_in, c.fade_out, bool(c.fade_in_with), bool(c.fade_out_with)), (d.name, d.start, d.end, d.fade_in, d.fade_out, bool(d.fade_in_with), bool(d.fade_out_with))); n = c.end - c.start
            self.assertEqual(disk(os.path.join(self.audio, c.wav), c.wav_start, n), disk(os.path.join(home, d.wav), d.wav_start, n), c); x, y = _gain(o, a[1][c.id], c.name, n), _gain(q, b[1][d.id], d.name, n); self.assertEqual([p for p, _ in x or ()], [p for p, _ in y or ()])
            for (_, v), (_, w) in zip(x or (), y or ()): self.assertAlmostEqual(float(v), float(w), 6)
    def clock_is(self, path, k): x = type('x', (Open,), {})(); x.new = path; self.assertEqual(x.clock(), [(k.fps, k.start, k.drop, round(k.fps))])


class Editors(Open):
    def test_premiere(self):
        """volume around the clip, pan around the whole track, a crossfade, the file named by an address of another computer"""
        for k in CLOCKS:
            with self.subTest(k), Aaf(self.src, k) as a:
                m = a.master('Voice.wav', a.file(wav())); F = k.F; r = lambda x: round(x * F)
                a.track('Audio 1', k.fps, a.group(a.other('Mono Audio Pan', module.PAN), 50, a.row(a.gap(3), a.fade(2), a.gain(a.play(m, 20, 7), value=Fraction(1, 2)), a.fade(4, 2), a.gain(a.play(m, 12, 30), points=((0, 1), (Fraction(1, 4), 2), (1, 2))), a.gap(21))), whole=True)
            t = self.open(); self.assertEqual(self.places(t), {'Audio 1': [('Voice.wav', r(1), r(21), r(7), r(3) - r(1), r(21) - r(17)), ('Voice.wav', r(17), r(29), r(30), r(21) - r(17), 0)]}); one, two = self.clips; self.assertEqual((one.fade_out_with, two.fade_in_with), (two.id, one.id)); self.assertEqual(self.clock(), [(k.fps, k.start, k.drop, round(k.fps))])
            self.assertEqual({float(v) for _, v in self.volume(one)}, {.5}); n = two.end - two.start; v = [(p, float(x)) for p, x in self.volume(two)]; self.assertEqual((v[0], v[-1]), ((0, 1), (n, 2))); self.assertEqual(v[1], (r(20) - r(17), 2)); shutil.rmtree(self.to); os.remove(self.src)

    def test_resolve(self):
        """tracks count in samples, stereo is a combiner, a clip can be off, points lie beside the clip, a clip is one sample short"""
        k = Clock(Fraction(30000, 1001), start=108000)
        with Aaf(self.src, k) as a:
            m = a.master('Song', a.file(wav(2), channels=2), 2); two = lambda n, at, inner=None: a.both(n, a.play(m, inner or n, at), a.play(m, inner or n, at, 2))
            a.track('Music', 48000, a.gap(1000), a.gain(two(5001, 777, 5000)), a.fade(400, 400), a.gap(900), a.selector(a.gap(3000), two(3000, 5)), a.selector(two(2000, 9000), a.gap(2000)), a.gain(two(4000, 60000), points=((Fraction(-1, 2), 0), (Fraction(1, 2), 1), (Fraction(3, 2), 1))))
            a.track('Mono', 48000, a.gap(10), a.both(600, a.play(m, 600, 44), a.play(m, 600, 44)))
        t = self.open(); row = [('Song', 1000, 6001, 777, 0, 400), ('Song', 9501, 11501, 9000, 0, 0), ('Song', 11501, 15501, 60000, 0, 0)]; self.assertEqual(self.places(t), {'Music_L': row, 'Music_R': row, 'Mono': [('Song', 10, 610, 44, 0, 0)]})
        self.assertEqual([self.channel(c) for c in t['Music_L'] + t['Music_R'] + t['Mono']], [1, 1, 1, 2, 2, 2, 1]); self.assertEqual([(p, float(v)) for p, v in self.volume(t['Music_L'][2])], [(0, .5), (2000, 1), (4000, 1)]); self.assertEqual(self.clock(), [(k.fps, 108000, False, 30)]); self.assertEqual(len(os.listdir(self.home)), 1)

    def test_avid(self):
        """fades in the clip itself, a recording that counts in frames and starts later, a tape behind it, recordings behind each other, a step in the volume, one volume in another"""
        with Aaf(self.src) as a:
            f = a.file(wav(), rate=25, origin=2, tape=a.tape()); m = a.master('Take 1', f, rate=25, start=3); again = a.add(a.c.MasterMob('Sub clip')); s = a.slot(again, 25, 1); s.segment = m.create_source_clip(1, 4, 60, 'sound'); x = a.play(again, 20, 5); x['FadeInLength'].value = 2; x['FadeOutLength'].value = 3
            step = a.c.InterpolationDef(module.STEP, 'ConstantInterp', 'x'); a.f.dictionary.register_def(step); a.track('V', 25, a.gap(2), x, a.gap(1), a.gain(a.gain(a.play(m, 10), value=Fraction(1, 2)), points=((0, 1), (Fraction(1, 2), Fraction(1, 4)), (1, Fraction(1, 4))), step=step))
        t = self.open(); self.assertEqual(self.places(t), {'V': [('Sub clip', 2 * 1920, 22 * 1920, 14 * 1920, 2 * 1920, 3 * 1920), ('Take 1', 23 * 1920, 33 * 1920, 5 * 1920, 0, 0)]})
        self.assertEqual([(p, float(v)) for p, v in self.volume(self.clips[1])], [(0, .5), (9599, .5), (9600, .125), (19200, .125)])

    def test_fades_at_the_ends(self):
        with Aaf(self.src) as a: m = a.master('x', a.file(wav())); a.track('A', 25, a.fade(2), a.play(m, 9, 1), a.fade(3)); a.track('A', 25, a.play(m, 5)); a.track('', 25, a.play(m, 5)); a.track('Empty', 25, a.gap(4)); a.track('Never', 25, whole=True, *[a.gap(4)])
        t = self.open(); self.assertEqual(self.places(t), {'A': [('x', 0, 9 * 1920, 1920, 3840, 5760)], 'A (2)': [('x', 0, 9600, 0, 0, 0)], 'Audio 3': [('x', 0, 9600, 0, 0, 0)]})

    def test_notes(self):
        with Aaf(self.src, None) as a:
            m = a.master('x', a.file(wav())); eq = a.other('Reverb'); curve = a.c.InterpolationDef('5b6c85a6-0ede-11d3-80a9-006008143e6f', 'LogInterp', 'x'); a.f.dictionary.register_def(curve)
            a.track('A', 25, a.group(eq, 9, a.play(m, 9)), a.group(eq, 9, a.play(m, 9)), a.group(a.other('Speed'), 9, a.play(m, 18)), a.gain(a.play(m, 9), points=((0, 0), (1, 1)), step=curve))
        t = self.open(('no timecode', r'not kept: Reverb \(2 times\), Speed', '1 clips play faster', 'volume of 1 clips')); self.assertEqual([c.end for c in t['A']], [9 * 1920 * i for i in (1, 2, 3, 4)]); self.assertEqual(self.clock(), [(25, 0, False, 25)])

    def test_mono_and_stereo_on_one_track(self):
        with Aaf(self.src) as a: m = a.master('S', a.file(wav(2), channels=2), 2); o = a.master('M', a.file(wav())); a.track('A', 25, a.play(o, 5), a.both(5, a.play(m, 5), a.play(m, 5, 0, 2)))
        t = self.open(); self.assertEqual([[(c.name, self.channel(c)) for c in t[n]] for n in ('A_L', 'A_R')], [[('M', 1), ('S', 1)], [('M', 1), ('S', 2)]])

    def test_the_timeline_that_is_on_top(self):
        with Aaf(self.src, usage=None) as a: m = a.master('x', a.file(wav())); inner = a.timeline('Inside', None); a.track('I', 25, a.gap(2), a.play(m, 50, 4), mob=inner); a.track('A', 25, a.c.SourceClip(3, 20, inner.mob_id, 1, 'sound'))
        t = self.open(); self.assertEqual([c[1:5] for c in t['A']], [('A', 0, 38400, 'Inside')]); self.assertEqual(self.clips[0].wav_start, 5 * 1920)


class Sounds(Open):
    def cut(self, *files, channels=1, **k):
        """one clip for every file"""
        with Aaf(self.src) as a:
            for i, f in enumerate(files):
                m = a.master('Clip %d' % i, a.file(channels=channels, **k, **f), channels); a.track('T%d' % i, 25, a.play(m, 9, 2, channels))

    def test_beside(self):
        """used where they are: found by name in every folder that is near, also with signs from an address and another way to write an accent"""
        self.put('AAF Media/One two.wav', wav()); self.put('AAF Media/Three.WAV', wav()); self.cut(dict(outside='file:///C:/Users/someone/AAF%20Media/One%20two.wav'), dict(outside='D:\\other\\three.wav')); before = sorted(os.listdir(self.folder))
        self.open(); self.assertEqual((self.home, os.listdir(self.to), sorted(os.listdir(self.folder))), (os.path.join(self.folder, 'AAF Media'), ['Cut.omf'], before)); self.assertEqual([c.wav for c in self.clips], ['One two.wav', 'Three.WAV'])

    def test_copied(self):
        """an odd name, or files in several folders: they go to a folder of their own. Two files with one name: the folder decides."""
        self.put('Café/Größe.wav', wav()); self.put('A/x.wav', wav()); self.put('B/x.wav', wav(snd=data(n=99_000))); self.cut(dict(outside='file:///Z:/Cafe%CC%81/Gro%CC%88%C3%9Fe.wav'), dict(outside='file:///Z:/B/x.wav'), dict(outside='file:///Z:/A/x.wav'))
        self.open(); self.assertEqual(self.home, os.path.join(self.to, 'Audio Files')); self.assertEqual([c.wav for c in self.clips], ['Grosse.wav', 'x.wav', 'x (2).wav']); self.assertEqual([os.path.getsize(os.path.join(self.home, c.wav)) for c in self.clips], [44 + 3 * N, 44 + 297_000, 44 + 3 * N])

    def test_missing(self):
        self.put('a.wav', wav()); self.cut(dict(outside='file:///Z:/a.wav'), dict(outside='file:///Z:/Lost%20one.wav')); os.rename(self.src, self.src + 'x'); os.rename(self.src + 'x', self.src)
        with self.assertRaisesRegex(OmfError, 'sound of 1 recordings .* not beside it: Lost(%20| )one.wav'): open_aaf(self.src, self.to)
        self.assertFalse(os.path.exists(self.to))

    def test_stereo_and_44100(self):
        """such files stay as they are and use_copies takes the OMF"""
        self.put('Two.wav', wav(2)); self.put('Slow.wav', wav(hz=44100))
        with Aaf(self.src) as a:
            m, s = a.master('Two', a.file(outside='file:///Two.wav', channels=2), 2), a.master('Slow', a.file(outside='file:///Slow.wav')); a.track('S', 25, a.both(9, a.play(m, 9, 2), a.play(m, 9, 2, 2))); a.track('T', 25, a.play(s, 9, 2))
        self.open(check=False); self.assertEqual([(c.wav, c.wav_start, self.channel(c)) for c in self.clips], [('Two.wav', 3840, 1), ('Two.wav', 3840, 2), ('Slow.wav', 3840, 1)]); d = os.path.join(self.dir, 'copies'); os.mkdir(d); put = lambda n: self.put(os.path.join(d, n), wav())
        out = os.path.join(self.dir, 'copies.omf'); use_copies(self.new, out, {'Two.wav': [put('Two_1.wav'), put('Two_2.wav')], 'Slow.wav': [put('Slow_1.wav')]}); self.check_omf(out); self.assertEqual([(c.wav, c.wav_start, c.start, c.end) for c in read_timeline(out)], [(n, 3840, 0, 9 * 1920) for n in ('Two_1.wav', 'Two_2.wav', 'Slow_1.wav')])

    def test_other_kinds(self):
        """an mp3 stays an mp3, with both channels when both are played"""
        self.put('Song.mp3', b'ID3' + bytes(5000)); self.cut(dict(outside='file:///Song.mp3'), channels=2); self.open(check=False); self.assertEqual([(c.wav, self.channel(c)) for c in self.clips], [('Song.mp3', 2)]); d = os.path.join(self.dir, 'c'); os.mkdir(d)
        use_copies(self.new, os.path.join(self.dir, 'c.omf'), {'Song.mp3': [self.put(os.path.join(d, 's%d.wav' % i), wav()) for i in (1, 2)]}); self.assertEqual([c.wav for c in read_timeline(os.path.join(self.dir, 'c.omf'))], ['s2.wav'])

    def test_without_a_head(self):
        """plain samples and MXF, inside and outside: the samples get the head of a WAV"""
        for n, (channels, d, kind) in enumerate(((1, DATA[1], 'PCMDescriptor'), (2, DATA[2], 'PCMDescriptor'), (1, mxf(), 'PCMDescriptor'), (2, mxf(2, parts=5, ber=8), 'PCMDescriptor'))):
            with self.subTest(n): self.cut(dict(inside=d), channels=channels, kind=kind); self.open(); f, = os.listdir(self.home); self.assertEqual(self.read(f), wav(channels)); shutil.rmtree(self.to); os.remove(self.src)
        self.put('A.mxf', mxf()); self.put('B.mxf', mxf(parts=3)); self.cut(dict(outside='file:///X/A.mxf'), dict(outside='file:///X/B.mxf')); self.open(); self.assertEqual([c.wav for c in self.clips], ['A.wav', 'B.wav']); self.assertEqual([self.read(c.wav) for c in self.clips], [wav(), wav()])
    def read(self, n):
        with open(os.path.join(self.home, n), 'rb') as f: return f.read()


class Refused(Open):
    def no(self, text, **k):
        with self.assertRaisesRegex(k.pop('error', OmfError), text): open_aaf(self.src, self.to, **k)
        self.assertFalse(os.path.exists(self.to))
    def one(self, d=None, **k):
        with Aaf(self.src) as a: m = a.master('x', a.file(wav() if d is None else d, **k)); a.track('A', 25, a.play(m, 9))

    def test_the_file(self):
        self.no('', error=FileNotFoundError); self.put('Cut.aaf', b'no'); self.no('not an AAF file that can be read.*export it again'); self.one()
        with open(self.src, 'rb') as f: d = f.read()
        for cut in (1000, 30_000, len(d) // 2): self.put('Cut.aaf', d[:cut]); self.no('')
        self.put('Cut.aaf', d); self.open()

    def test_the_folder(self):
        self.one(); os.mkdir(self.to); p = self.put(os.path.join(self.to, 'mine.txt'), b'x')
        with self.assertRaisesRegex(OmfError, 'not empty'): open_aaf(self.src, self.to)
        self.assertTrue(os.path.exists(p)); os.remove(p)
        with mock.patch.object(module, 'write', side_effect=OSError('full')), self.assertRaises(OSError): open_aaf(self.src, self.to)
        self.assertEqual(os.listdir(self.to), []); self.open()          # an empty folder stays, and is fine

    def test_stopped(self):
        def stop(*_): raise KeyboardInterrupt
        self.one(); self.no('', error=KeyboardInterrupt, say=stop)
        with mock.patch.object(module.shutil, 'disk_usage', return_value=mock.Mock(free=1000)): self.no('not enough free space')
        wrong = lambda p, F: write(p, {i: {k: tuple(b.replace(b'Cut one', b'Cut two') if isinstance(b, bytes) else b for b in v) for k, v in x.items()} for i, x in F.items()})
        with mock.patch.object(module, 'write', wrong): self.no('own check')

    def test_the_timeline(self):
        with Aaf(self.src) as a: m = a.master('x', a.file(wav())); a.track('A', 25, a.play(m, 9)); t = a.timeline('Cut two'); a.track('B', 25, a.play(m, 9), mob=t)
        self.no('2 timelines.*Cut one, Cut two'); os.remove(self.src)
        with Aaf(self.src) as a: a.track('A', 25, a.gap(5))
        self.no('no sound clips'); os.remove(self.src)
        with Aaf(self.src) as a: a.track('A', 25, a.play(a.master('x', a.file(wav())), 9))['Origin'].value = 5
        self.no('does not start at 0'); os.remove(self.src)
        with Aaf(self.src) as a: m = a.master('x', a.file(wav())); a.track('A', 25, a.play(m, 9), a.fade(5), a.play(m, 5), a.fade(5), a.play(m, 9))          # the fades touch: they still have a clip between them
        t = self.open(); self.assertEqual([(c.fade_in, c.fade_out) for c in t['A']], [(0, 9600), (9600, 9600), (9600, 0)])

    def test_sounds(self):
        for text, d in (('kind that is not known', b'what is this' * 9), ('compressed', mxf(compressed=True)), ('damaged', mxf()[:-150])): self.one(d); self.no(text); os.remove(self.src)


if __name__ == '__main__': unittest.main()
