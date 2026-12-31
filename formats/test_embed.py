"""Tests for embed.py.   "C:\\Program Files\\Python313\\python.exe" test_embed.py [Small] [Aiff] [Hidden] [Real.test_one_second_handles] [Real.test_complete]
Every embedded file is read by the second reader of test_timeline.py and followed as the OMF specification says:
clip > recording > MobID > sound inside. The sound of every clip is compared with the WAV or AIFF on the disk, sample by sample. The tests turn the bytes of an AIFF around in their own way.
Aiff: small made-up AIFF files. Hidden: a real project with AIFF files (needs 4 GB). Real: Episode, with WAV files (needs 11 GB).
Everything goes to the temp folder and is removed at the end. The real files are only read."""
import array, io, os, shutil, struct, sys, time, unittest, wave
from unittest import mock
import embed as module
from embed import embed
from omf_container import load, names, write
from test_timeline import REAL, SMALL, Base, Raw
from timeline import OmfError, read_timeline, write_sorted

HIDDEN = r'D:\Projects\Film\Documentary\OMF\documentary.omf'
AUDIO = lambda omf: os.path.join(os.path.dirname(omf), 'Audio Files')


def chunks(d):
    p = 12; out = {}
    while p + 8 <= len(d): n = struct.unpack_from('<I', d, p + 4)[0]; out[d[p:p + 4]] = d[p + 8:p + 8 + n]; p += 8 + n + n % 2
    assert p == len(d) and struct.unpack_from('<I', d, 4)[0] == len(d) - 8, 'RIFF size'
    return out


def aiff_chunks(d):
    p = 12; out = {}
    while p + 8 <= len(d): n = struct.unpack_from('>I', d, p + 4)[0]; out[d[p:p + 4]] = d[p + 8:p + 8 + n]; p += 8 + n + n % 2
    return out


def turn(d, size):
    if size == 2: a = array.array('h', d); a.byteswap(); return a.tobytes()
    return bytes(x for i in range(0, len(d), 3) for x in (d[i + 2], d[i + 1], d[i]))


class Inside(Raw):
    """{(track, start, length): (source clip, recording)} and the sound by MobID"""
    def __init__(self, path):
        super().__init__(path); g = self.get; self.mob = {g(i, 'MOBJ:MobID'): i for i in self.arr(g(1, 'HEAD:Mobs'))}; self.sound = {}
        self.ob = {}
        for i in self.arr(g(1, 'HEAD:MediaData')):
            assert g(i, 'OOBJ:ObjClass') == b'WAVE'; m = g(i, 'MDAT:MobID'); assert m not in self.sound and m in self.mob; self.sound[m] = g(i, 'WAVE:AudioData')
        for s in self.arr(g(self.cm, 'MOBJ:Slots')):
            seg = self.one(g(s, 'MSLT:Segment')); name = next((v.d for (p, _), v in self.A[self.one(g(s, 'MSLT:TrackDesc'))].items() if self.N.get(p) == 'OMFI:TRKD:TrackName'), b'\0')[:-1].decode(); pos = 0
            if g(seg, 'OOBJ:ObjClass') == b'TCCP': continue
            for x in self.arr(g(seg, 'SEQU:Components')):
                kind = g(x, 'OOBJ:ObjClass'); n = self.one(g(x, 'CPNT:Length'))
                if kind == b'TRAN': pos -= n; continue
                if kind == b'NEST': self.ob[name, pos, n] = x
                pos += n
    def follow(self, nest):
        """-> MobID of the recording, first sample in it, length of the clip, time on the tape of sample 0"""
        g = self.get; sc = self.arr(g(nest, 'NEST:Slots'))[0]; n = self.one(g(sc, 'CPNT:Length')); at = self.one(g(sc, 'SCLP:StartTime')); lengths = set()
        inner = self.one(g(self.arr(g(self.mob[g(sc, 'SCLP:SourceID')], 'MOBJ:Slots'))[0], 'MSLT:Segment')); at += self.one(g(inner, 'SCLP:StartTime')); m = g(inner, 'SCLP:SourceID'); smob = self.mob[m]
        assert g(smob, 'OOBJ:ObjClass') == b'SMOB'; desc = self.one(g(smob, 'SMOB:MediaDescription')); have = {self.N[p] for p, _ in self.A[desc]}
        assert (g(desc, 'OOBJ:ObjClass'), g(desc, 'MDES:KitCodecID'), g(desc, 'MDES:KitCodecDesc')) == (b'WAVD', b'WAVE\0', b'WAVE Codec\0') and 'OMFI:AIFD:Summary' not in have; tape = self.one(g(self.arr(g(smob, 'MOBJ:Slots'))[0], 'MSLT:Segment'))
        lengths = {self.one(g(inner, 'CPNT:Length')), self.one(g(desc, 'MDFL:Length')), self.one(g(tape, 'CPNT:Length'))}; assert len(lengths) == 1 and g(desc, 'MDFL:IsOMFI') == b'\1'
        assert not any(self.N.get(p) == 'OMFI:MDES:Locator' for p, _ in self.A[desc])
        return m, at, n, self.one(g(tape, 'SCLP:StartTime')), lengths.pop(), g(desc, 'WAVD:Summary')
    def look(self, nest):
        """everything of a clip except its sound: gain, pan"""
        i = self.arr(self.get(nest, 'NEST:Slots'))[1:]; return [self.content(x) for x in i] + [self.N[p] for p, _ in self.A[nest]]


class Embed(Base):
    last = (None, None)
    def disk(self, path):
        """-> chunks of a WAV; of an AIFF the same, as if it were a WAV"""
        if self.last[0] != path:
            self.last = (None, None)
            with open(path, 'rb') as f: d = f.read()
            if d[:4] == b'FORM':
                c = aiff_chunks(d); del d; ch, n, bits = struct.unpack_from('>hIh', c[b'COMM']); size = bits // 8; first = 8 + struct.unpack_from('>I', c[b'SSND'])[0]; snd = c[b'SSND'][first:first + n * size]; self.assertEqual((ch, c[b'COMM'][8:18]), (1, bytes.fromhex('400ebb80000000000000')))
                c = {b'fmt ': struct.pack('<HHIIHH', 1, 1, 48000, 48000 * size, size, bits), b'data': snd if c[b'COMM'][18:22] == b'sowt' else turn(snd, size)}
            else: c = chunks(d)
            self.last = path, c
        return self.last[1]
    def compare(self, src, folder, files, handle):
        """Every clip exactly once in the files, with its own sound. -> clips, bytes"""
        clips = {(c.track, c.start, c.end - c.start): c for c in read_timeline(src)}; seen = set(); size = 0; old = Raw(src); tapes = {}; orig = {}
        for s in old.arr(old.get(old.cm, 'MOBJ:Slots')):
            seg = old.one(old.get(s, 'MSLT:Segment')); pos = 0
            if old.get(seg, 'OOBJ:ObjClass') == b'TCCP': continue
            name = old.get(old.one(old.get(s, 'MSLT:TrackDesc')), 'TRKD:TrackName')[:-1].decode()
            for x in old.arr(old.get(seg, 'SEQU:Components')):
                n = old.one(old.get(x, 'CPNT:Length')); k = old.get(x, 'OOBJ:ObjClass')
                if k == b'TRAN': pos -= n; continue
                if k == b'NEST': orig[name, pos, n] = x
                pos += n
        mobs = {old.get(i, 'MOBJ:MobID'): i for i in old.arr(old.get(1, 'HEAD:Mobs'))}
        for path in files:
            new = Inside(path); size += os.path.getsize(path); self.assertFalse(seen & set(new.ob)); seen |= set(new.ob); played = set(); self.assertEqual(new.timecode, old.timecode); span = {}
            for key, nest in new.ob.items(): m = new.follow(nest)[0]; a, b = span.get(m, (clips[key].wav_start, 0)); span[m] = min(a, clips[key].wav_start), max(b, clips[key].wav_start + key[2])
            for key, nest in new.ob.items():
                c = clips[key]; m, at, n, tape, length, summary = new.follow(nest); played.add(m); inside = new.sound[m]; part = chunks(inside); self.assertEqual(n, key[2])
                self.assertEqual(Inside.look(new, nest), Inside.look(old, orig[key]), key)
                disk = self.disk(os.path.join(folder, c.wav))
                with wave.open(io.BytesIO(inside)) as w: self.assertEqual((w.getnchannels(), w.getframerate(), w.getnframes()), (1, 48000, length)); b = w.getsampwidth(); snd = w.readframes(length)
                self.assertEqual(part[b'fmt '], disk[b'fmt ']); self.assertEqual(summary, b'RIFF\x1c\0\0\0WAVEfmt \x10\0\0\0' + disk[b'fmt '])
                cut = c.wav_start - at; real = disk[b'data']; have = len(real) // b; self.assertGreaterEqual(cut, 0); self.assertGreaterEqual(at, 0)
                self.assertEqual(snd, real[cut * b:(cut + length) * b].ljust(length * b, b'\0'), key)          # so the clip plays what it played before
                self.assertLessEqual(at + n, length)
                if handle is None: self.assertEqual((cut, length), (0, max(have, c.wav_start + n)))
                else: a, z = span[m]; self.assertEqual((cut, cut + length), (max(0, a - handle), max(z, min(have, z + handle))), key)      # from the first to the last use, with handles
                g = old.get; sc = old.arr(g(orig[key], 'NEST:Slots'))[0]; mm = mobs[g(sc, 'SCLP:SourceID')]; sm = mobs[g(old.one(g(old.arr(g(mm, 'MOBJ:Slots'))[0], 'MSLT:Segment')), 'SCLP:SourceID')]
                self.assertEqual(tape, cut + old.one(g(old.one(g(old.arr(g(sm, 'MOBJ:Slots'))[0], 'MSLT:Segment')), 'SCLP:StartTime')))      # time on the tape
                if b'bext' in disk: x, y = disk[b'bext'], part[b'bext']; self.assertEqual((x[:338], struct.unpack_from('<Q', x, 338)[0] + cut, x[346:]), (y[:338], struct.unpack_from('<Q', y, 338)[0], y[346:]))
                else: self.assertNotIn(b'bext', part)
            self.assertEqual(played, set(new.sound)); self.assertLessEqual(os.path.getsize(path), module.LIMIT)
        self.assertEqual(seen, set(clips)); return len(seen), size


class Small(Embed):
    def test_complete(self):
        said = []; self.assertEqual(embed(SMALL, AUDIO(SMALL), self.out, say=lambda a, b: said.append((a, b))), [self.out]); self.assertEqual(os.listdir(self.dir), ['new.omf'])
        self.compare(SMALL, AUDIO(SMALL), [self.out], None); self.assertEqual(self.check_omf(self.out), 9); self.assertEqual(said, sorted(said[:-1]) + said[-1:]); self.assertEqual(said[-1], (1, 1))

    def test_handles(self):
        for h in (0, 1, 4801):
            out = self.out + str(h); embed(SMALL, AUDIO(SMALL), out, handle=h); self.compare(SMALL, AUDIO(SMALL), [out], h); self.assertEqual(self.check_omf(out), 9)

    def test_split_keeps_left_and_right_together(self):
        clips = read_timeline(SMALL); tracks = list(dict.fromkeys(c.track for c in clips)); new = dict(zip(tracks, ['Dx 1', 'M_L', 'Dx 3', 'M_R', 'Dx 5', 'Dx 6', 'FX 1m ']))
        src = os.path.join(self.dir, 'src.omf'); write_sorted(SMALL, src, {c.id: new[c.track] for c in clips}, list(new.values()))
        files = embed(src, AUDIO(SMALL), self.out, limit=6_500_000); self.assertGreater(len(files), 1); self.assertEqual([os.path.basename(f) for f in files], ['new %d of %d.omf' % (i + 1, len(files)) for i in range(len(files))])
        self.compare(src, AUDIO(SMALL), files, None); self.assertEqual({len({'M_L', 'M_R'} & set(Raw(f).tracks)) for f in files}, {0, 2})
        for f in files: self.assertLessEqual(os.path.getsize(f), 6_500_000); self.check_omf(f)

    def test_split_keeps_only_left_and_right_together(self):
        """A mono track M does not belong to M_L and M_R."""
        clips = read_timeline(SMALL); tracks = list(dict.fromkeys(c.track for c in clips)); new = dict(zip(tracks, ['M_L', 'M_R', 'M', 'D4', 'D5', 'D6', 'D7'])); src = os.path.join(self.dir, 'src.omf'); write_sorted(SMALL, src, {c.id: new[c.track] for c in clips}, list(new.values()))
        size = {w: os.path.getsize(os.path.join(AUDIO(SMALL), w)) for w in {c.wav for c in clips}}; both = sum(size[w] for w in {c.wav for c in clips if new[c.track] in ('M_L', 'M_R')}); limit = both + os.path.getsize(src) + 50_000
        self.compare(src, AUDIO(SMALL), files := embed(src, AUDIO(SMALL), self.out, limit=limit), None); self.assertEqual(list(Raw(files[0]).tracks), ['M_L', 'M_R'])

    def folder(self):
        d = os.path.join(self.dir, 'audio'); shutil.copytree(AUDIO(SMALL), d); return d
    def cut_wav(self, folder, seconds):
        """Makes the WAV of the clip that ends last in its file end this long before the end of the clip."""
        c = next(c for c in read_timeline(SMALL)); p = os.path.join(folder, c.wav)
        with wave.open(p) as w: q = w.getparams(); d = w.readframes(c.wav_start + c.end - c.start - int(seconds * 48000))
        with wave.open(p, 'wb') as w: w.setparams(q); w.writeframes(d)
    def test_short_wav_gets_silence(self):
        for h in (None, 100): f = self.folder(); self.cut_wav(f, 0.5); embed(SMALL, f, self.out, handle=h); self.compare(SMALL, f, [self.out], h); shutil.rmtree(f); os.remove(self.out)

    def refused(self, text, folder=None, **k):
        before = os.listdir(self.dir)
        with self.assertRaisesRegex(OmfError, text): embed(SMALL, folder or AUDIO(SMALL), self.out, **k)
        self.assertEqual(os.listdir(self.dir), before)
    def test_refuses(self):
        f = self.folder(); self.cut_wav(f, 1.5); self.refused('too short', f)
        os.remove(os.path.join(f, 'S1_FX.wav')); self.refused('1 audio files are missing.*S1_FX', f)
        self.refused('alone is too big', limit=500_000); self.refused('cannot be shorter', handle=-1)
        with mock.patch.object(module.shutil, 'disk_usage', return_value=mock.Mock(free=1000)): self.refused('not enough free space')
        open(self.out, 'w').close(); self.refused('already exists')
    def test_refuses_other_files(self):
        for name, kind in (('stereo', dict(ch=2)), ('rate', dict(hz=44100)), ('text', None)):
            f = self.folder(); p = os.path.join(f, 'S1_FX.wav')
            if kind is None: open(p, 'w').write('no sound')
            else:
                with wave.open(p, 'wb') as w: w.setnchannels(kind.get('ch', 1)); w.setsampwidth(3); w.setframerate(kind.get('hz', 48000)); w.writeframes(bytes(600000 * 6))
            self.refused({'stereo': 'Only mono', 'rate': 'another sample rate', 'text': 'not a WAV'}[name], f); shutil.rmtree(f)

    def test_own_check_finds_wrong_sound(self):
        parts = module._Sound.parts; calls = []
        def wrong(s):
            calls.append(s); first = len(calls) <= 9
            for i, p in enumerate(parts(s)): yield p[:-1] + bytes([p[-1] ^ 1]) if first and len(calls) == 5 and i == 1 else p
        with mock.patch.object(module._Sound, 'parts', wrong): self.refused('own check')


KINDS = ('aiff', 'offset', 'sound first', 'NONE', 'sowt', 'wav with the name .aif', 'aiff 16', 'sowt 16', 'NONE 16')

def make_aiff(wav, out, kind):
    """The sound of a WAV as an AIFF file."""
    with wave.open(wav) as w: d = w.readframes(w.getnframes()); size = w.getsampwidth()
    if '16' in kind and size == 3: d = b''.join(d[i + 1:i + 3] for i in range(0, len(d), 3)); size = 2
    if kind.startswith('wav'):
        with wave.open(out, 'wb') as w: w.setnchannels(1); w.setsampwidth(size); w.setframerate(48000); w.writeframes(d)
        return
    word = kind.split()[0]; c = word in ('NONE', 'sowt'); gap = b'gap' * 5 if kind == 'offset' else b''
    comm = struct.pack('>hIh', 1, len(d) // size, size * 8) + bytes.fromhex('400ebb80000000000000') + (word.encode() + b'\x0eNot Compressed\0' if c else b'')
    chunk = lambda n, x: n + struct.pack('>I', len(x)) + x + bytes(len(x) % 2)
    parts = [chunk(b'ANNO', b'odd'), chunk(b'COMM', comm), chunk(b'SSND', struct.pack('>II', len(gap), 0) + gap + (d if word == 'sowt' else turn(d, size)))]
    if kind == 'sound first': parts.reverse()
    body = (b'AIFC' if c else b'AIFF') + b''.join(parts)
    with open(out, 'wb') as f: f.write(b'FORM' + struct.pack('>I', len(body)) + body)


class Aiff(Embed):
    """The small test OMF, changed so that its recordings are AIFF files"""
    def setUp(self): super().setUp(); self.src = os.path.join(self.dir, 'src.omf'); self.audio = os.path.join(self.dir, 'audio')
    def make(self, which=lambda n: True):
        """The recordings with a number that fits become AIFF, described as the same program does it for a real project."""
        with open(SMALL, 'rb') as f: A = load(f.read())
        prop = {v[1].replace('OMFI:', ''): k for k, v in names(A).items()}; F = {i: {k: (v.d, v.ref) for k, v in o.items()} for i, o in A.items()}; os.mkdir(self.audio); done = {}; n = 0
        for i in F:
            if F[i].get((prop['OOBJ:ObjClass'], prop['omfi:ClassID']), (b'',))[0] != b'WAVD': continue
            loc = F[i][prop['MDES:Locator'], prop['omfi:ObjRefArray']][0]; key = prop['MACL:FileName'], prop['omfi:String']; loc = struct.unpack_from('<I', loc, 2)[0]; name = F[loc][key][0].rstrip(b'\0').decode()
            if name not in done:
                done[name] = new = name[:-4] + '.aif' if which(n) else name; full = os.path.join(AUDIO(SMALL), name)
                if new != name: make_aiff(full, os.path.join(self.audio, new), KINDS[n % len(KINDS)])
                else: shutil.copy(full, self.audio)
                n += 1
            if done[name] == name: continue
            F[loc][key] = (done[name].encode() + b'\0', None); old = prop['WAVD:Summary'], prop['omfi:DataValue']; del F[i][old]; F[i][prop['AIFD:Summary'], old[1]] = (b'FORM\0\0\0\4AIFC', None)
            for a, t, b in (('OOBJ:ObjClass', 'omfi:ClassID', b'AIFD'), ('MDES:KitCodecID', 'omfi:String', b'AIFC\0'), ('MDES:KitCodecDesc', 'omfi:String', b'AIFC Codec\0')): assert (prop[a], prop[t]) in F[i]; F[i][prop[a], prop[t]] = (b, None)
        write(self.src, F); self.assertEqual(len(read_timeline(self.src)), 9); return sorted(done.values())
    def test_complete_and_handles(self):
        files = self.make(); self.assertEqual({f[-4:] for f in files}, {'.aif'}); self.assertEqual(len(files), len(KINDS))
        for h in (None, 0, 1, 4801): out = self.out + str(h); self.assertEqual(embed(self.src, self.audio, out, handle=h), [out]); self.compare(self.src, self.audio, [out], h); self.assertEqual(self.check_omf(out), 9)
    def test_wav_and_aiff_together(self):
        self.assertEqual({f[-4:] for f in self.make(lambda n: n % 2)}, {'.aif', '.wav'})
        for h in (None, 4801): out = self.out + str(h); embed(self.src, self.audio, out, handle=h); self.compare(self.src, self.audio, [out], h); self.assertEqual(self.check_omf(out), 9)
    def test_split(self):
        self.make(); size = sum(map(os.path.getsize, embed(self.src, self.audio, self.out))); os.remove(self.out); files = embed(self.src, self.audio, self.out, limit=size * 2 // 3); self.assertGreater(len(files), 1)
        for f in files: self.assertLessEqual(os.path.getsize(f), size * 2 // 3)
        self.compare(self.src, self.audio, files, None)
    def test_same_as_from_wav(self):
        """The same sound as WAV without extra data and as AIFF gives the same file, except for the names."""
        self.make(); a = embed(self.src, self.audio, self.out)[0]; other = os.path.join(self.dir, 'wavs'); os.mkdir(other)
        for f in os.listdir(self.audio):
            c = self.disk(os.path.join(self.audio, f))
            with wave.open(os.path.join(other, f), 'wb') as w: w.setnchannels(1); w.setsampwidth(c[b'fmt '][12]); w.setframerate(48000); w.writeframes(c[b'data'])
        b = embed(self.src, other, self.out + 'b')[0]
        with open(a, 'rb') as x, open(b, 'rb') as y: self.assertEqual(x.read(), y.read())
    def test_normal_save(self):
        self.make(); normal_save(self, self.src, self.audio)
    def test_short_file_gets_silence(self):
        self.make(); c = read_timeline(self.src)[0]; p = os.path.join(self.audio, c.wav)
        for cut, fits in ((0.5, True), (1.5, False)):
            with open(p, 'rb') as f: d = f.read()
            comm = d.index(b'COMM') + 8; n = c.wav_start + c.end - c.start - int(cut * 48000)
            with open(p, 'wb') as f: f.write(d[:comm + 2] + struct.pack('>I', n) + d[comm + 6:])
            self.last = (None, None)
            if fits: embed(self.src, self.audio, self.out); self.compare(self.src, self.audio, [self.out], None); os.remove(self.out)
            else: self.assertRaisesRegex(OmfError, 'too short', embed, self.src, self.audio, self.out)
    def test_refuses(self):
        name = self.make()[0]; p = os.path.join(self.audio, name); before = os.listdir(self.dir)
        good = struct.pack('>hIh', 1, 10, 16) + bytes.fromhex('400ebb80000000000000')
        comm = {'compressed': (b'AIFC', good + b'ima4\0\0'), 'Only mono.*': (b'AIFF', b'\0\2' + good[2:]), 'Only mono': (b'AIFF', good[:6] + b'\0\x20' + good[8:]), '44100 instead': (b'AIFF', good[:8] + bytes.fromhex('400eac44000000000000')), 'not a WAV or AIFF': (b'AIFF', good[:9])}
        for text, (kind, c) in comm.items():
            with open(p, 'wb') as f: f.write(b'FORM\0\0\0\0' + kind + b'COMM' + struct.pack('>I', len(c)) + c + bytes(len(c) % 2) + b'SSND\0\0\0\x1c' + bytes(28))
            with self.assertRaisesRegex(OmfError, text): embed(self.src, self.audio, self.out)
            self.assertEqual(os.listdir(self.dir), before)


def normal_save(test, src, folder):
    """write_sorted with the audio outside: every clip keeps its recording, and every recording keeps its description and the name of its file."""
    clips = read_timeline(src); own = {c.id: c.track for c in clips}; order = list(dict.fromkeys(c.track for c in clips)); new = {t: 'New %d' % i for i, t in enumerate(order)}
    write_sorted(src, test.out, {i: new[t] for i, t in own.items()}, list(new.values())); old = Raw(src); out = Raw(test.out)
    test.assertEqual(out.media(), old.media()); test.assertEqual({c: (new[v[0]], *v[1:]) for c, v in old.clips().items()}, out.clips()); back = read_timeline(test.out)
    test.assertEqual([(new[c.track], c.start, c.end, c.name, c.wav, c.wav_start) for c in clips], [(c.track, c.start, c.end, c.name, c.wav, c.wav_start) for c in back])
    for c in back: test.assertTrue(os.path.isfile(os.path.join(folder, c.wav)), c.wav)
    test.assertEqual(test.check_omf(test.out), len(clips))


class Hidden(Embed):
    def run_hidden(self, handle, src=HIDDEN):
        a = time.time(); files = embed(src, AUDIO(HIDDEN), self.out, handle=handle); b = time.time(); n, size = self.compare(src, AUDIO(HIDDEN), files, handle)
        for f in files: self.check_omf(f) if handle is not None else None
        self.assertEqual(n, 78); print('\ndocumentary, handles %s: %d clips, %d files, %s bytes, written in %d s, compared in %d s' % (handle, n, len(files), [os.path.getsize(f) for f in files], b - a, time.time() - b))
    def test_25_frames(self): self.run_hidden(48000)      # 25 frames a second
    def test_complete(self):
        with self.assertRaisesRegex(OmfError, 'Audio 1_L" and "Audio 1_R" stay together'): embed(HIDDEN, AUDIO(HIDDEN), self.out)      # 2.3 GB on this pair
        clips = read_timeline(HIDDEN); names = {}; new = {c.id: 'T%d_%s' % (names.setdefault((c.track[:7], c.wav.rsplit('.', 2)[0]), len(names)), c.track[-1] if '_' in c.track else 'M') for c in clips}
        src = os.path.join(self.dir, 'src.omf'); write_sorted(HIDDEN, src, new, list(dict.fromkeys(new.values()))); self.run_hidden(None, src)      # every recording on its own tracks
    def test_normal_save(self): normal_save(self, HIDDEN, AUDIO(HIDDEN))


class Real(Embed):
    def run_real(self, handle):
        a = time.time(); files = embed(REAL, AUDIO(REAL), self.out, handle=handle); b = time.time(); n, size = self.compare(REAL, AUDIO(REAL), files, handle)
        self.assertEqual(n, 2610); print('\nhandles %s: %d clips, %d files, %.2f GB, written in %d s, compared in %d s' % (handle, n, len(files), size / 1e9, b - a, time.time() - b))
    def test_one_second_handles(self): self.run_real(48000)
    def test_complete(self): self.run_real(None)


if __name__ == '__main__':
    unittest.main()
