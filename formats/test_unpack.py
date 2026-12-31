"""Tests for unpack.py.   "C:\\Program Files\\Python313\\python.exe" test_unpack.py [Small] [Real]
Small: the small test OMF, made embedded by embed() or, in the way of Premiere, by this file (sound inside as AIFF-C, names of outside files still there).
Real: an embedded OMF from Premiere, 0.9 GB (needs 4 GB of free space). It is only read.
The result is read by the second reader of test_timeline.py. The sound is compared byte by byte with what went in."""
import os, shutil, struct, sys, unittest, wave
from unittest import mock
import unpack as module
from embed import embed
from omf_container import load, names, toc, write
from test_copies import Follow, n4
from test_embed import AUDIO, Embed, Inside, aiff_chunks, make_aiff, normal_save
from test_timeline import SMALL, Base, Raw
from timeline import OmfError, _Omf, read_timeline
from unpack import sound_inside, unpack

REAL = r'D:\Projects\Podcast\Podcast episode\OMF\Podcast Edit V2.1 OMF\Podcast Edit V2.1.omf'


def read(p):
    with open(p, 'rb') as f: return f.read()


class Small(Embed):
    def setUp(self):
        super().setUp(); self.src = os.path.join(self.dir, 'src.omf'); self.to = os.path.join(self.dir, 'opened'); self.clips = read_timeline(SMALL)
    def premiere(self, name=lambda n: n[:-4] + '.1.aif', change=lambda o, media: None, sound=lambda n, d: d, kind=lambda i: b'AIFC', only=lambda i: True):
        """Like Premiere: AIFF-C inside, description of an AIFF, and the locators stay. -> {name of the recording: bytes}"""
        o = _Omf(SMALL); P = o.prop; put = {}; media = []; t = os.path.join(self.dir, 'x.aif')
        for i, (m, w) in enumerate(o.wavs().items()):
            d = o.ref(m, 'SMOB:MediaDescription'); new = name(w)
            if new: loc, = o.refs(d, 'MDES:Locator'); o.set(loc, 'MACL:FileName', new.encode() + b'\0'); o.set(m, 'MOBJ:Name', new.encode() + b'\0')
            if not only(i): continue
            make_aiff(os.path.join(AUDIO(SMALL), w), t, 'NONE'); put[new or w] = sound(w, read(t)); os.remove(t); k = kind(i); o.set(d, 'OOBJ:ObjClass', b'AIFD'); o.set(d, 'MDFL:IsOMFI', b'\0'); q = o.key(d, 'WAVD:Summary'); del o.F[d][q]; o.F[d][P['AIFD:Summary'], q[1]] = (b'FORM', None)
            media.append(o.add({o.key(m, 'OOBJ:ObjClass'): (k, None), (P['MDAT:MobID'], o.key(m, 'MOBJ:MobID')[1]): (o.get(m, 'MOBJ:MobID'), None), (P['AIFC:AudioData'], P['omfi:DataValue']): (put[new or w], None)}))
        o.F[1][P['HEAD:MediaData'], P['omfi:ObjRefArray']] = (b'', None); o.set_refs(1, 'HEAD:MediaData', media); change(o, media); write(self.src, o.F); return put
    def same(self, new, wav=lambda n: n, clips=None):
        """Every clip as in the small OMF, only with another file name"""
        clips = clips or self.clips; have = read_timeline(new); self.assertEqual([c._replace(wav=wav(c.wav)) for c in clips], have); a, b = Raw(SMALL), Raw(new); self.assertEqual((list(a.tracks), a.timecode), (list(b.tracks), b.timecode))
        self.assertEqual([[x[:3] for x in r] for r in a.tracks.values()], [[x[:3] for x in r] for r in b.tracks.values()]); self.assertEqual(self.check_omf(new), len(clips)); self.assertFalse(sound_inside(new)); f = Follow(new)
        for x in f.ob.values(): self.assertEqual((x['says']['MDFL:IsOMFI'], x['mobname']), (b'\1', x['file']))
        self.assertFalse(b.orphans() - a.orphans() if len(a.A) == len(b.A) else set())

    def test_from_embed(self):
        """Handles, all of it, and files that were cut: every clip plays the same samples."""
        for h in (None, 4801):
            embed(SMALL, AUDIO(SMALL), self.src, handle=h); said = []; self.assertTrue(sound_inside(self.src)); self.assertFalse(sound_inside(SMALL)); before = read(self.src)
            new, audio = unpack(self.src, self.to, lambda a, b: said.append((a, b))); self.assertEqual((new, audio), (os.path.join(self.to, 'src.omf'), os.path.join(self.to, 'Audio Files'))); self.assertEqual(sorted(os.listdir(self.to)), ['Audio Files', 'src.omf'])
            self.assertEqual(said, sorted(said)); self.assertEqual(said[-1][0], said[-1][1]); self.assertEqual(read(self.src), before); back = read_timeline(new); self.assertEqual({c.wav for c in self.clips}, set(os.listdir(audio))); inside = Inside(self.src)
            if h is None: self.same(new)
            self.assertEqual([c._replace(wav_start=0) for c in back], [c._replace(wav_start=0) for c in self.clips]); self.assertEqual(sorted(map(bytes, inside.sound.values())), sorted(read(os.path.join(audio, n)) for n in os.listdir(audio)))
            for a, b in zip(self.clips, back):
                got = []
                for c, d in ((a, AUDIO(SMALL)), (b, audio)):
                    with wave.open(os.path.join(d, c.wav)) as w: w.setpos(c.wav_start); got.append(w.readframes(c.end - c.start))
                self.assertEqual(len(got[0]), 3 * (a.end - a.start)); self.assertEqual(*got)
            again = os.path.join(self.dir, 'again.omf'); embed(new, audio, again); self.compare(new, audio, [again], None); os.remove(again); os.remove(self.src); shutil.rmtree(self.to)

    def test_like_premiere(self):
        put = self.premiere(); self.assertRaises(FileNotFoundError, lambda: read(os.path.join(self.dir, 'Audio Files'))); self.assertTrue(sound_inside(self.src)); os.mkdir(self.to)      # an empty folder is fine
        new, audio = unpack(self.src, self.to); self.same(new, lambda n: n[:-4] + '.1.aif'); self.assertEqual({n: read(os.path.join(audio, n)) for n in os.listdir(audio)}, put); normal_save(self, new, audio)
        embed(new, audio, os.path.join(self.dir, 'e.omf')); self.compare(new, audio, [os.path.join(self.dir, 'e.omf')], None)

    def test_names(self):
        """Names that Windows does not take, twice the same name, another end, folders"""
        odd = iter(['a:b?.wav', 'SONG.mp3', 'song.WAV', 'CON.aif', 'C:\\x\\y.aiff', '../../up.wav', 'Hébé’s cut', ' . ', 'x' * 300 + '.aif'])
        put = self.premiere(lambda n: next(odd)); new, audio = unpack(self.src, self.to); self.assertEqual(sorted(os.listdir(audio)), sorted(['a_b_.aif', 'SONG.aif', 'song (2).aif', '_CON.aif', 'y.aiff', 'up.aif', 'Hebes cut.aif', 'Untitled.aif' if os.path.exists(os.path.join(audio, 'Untitled.aif')) else 'Sound.aif', 'x' * 120 + '.aif']))
        self.assertEqual(sorted(put.values()), sorted(read(os.path.join(audio, n)) for n in os.listdir(audio))); old = {c.id: c.wav for c in read_timeline(self.src)}
        for c in read_timeline(new): self.assertEqual(read(os.path.join(audio, c.wav)), put[old[c.id]])

    def test_without_names_and_definitions(self):
        """No locators, and the OMF does not even know the words for them"""
        def change(o, media):
            for m in o.mobs.values():
                d = o.key(m, 'SMOB:MediaDescription') and o.ref(m, 'SMOB:MediaDescription')
                if d and (k := o.key(d, 'MDES:Locator')):
                    for x in o.refs(d, 'MDES:Locator'): o.drop(x)
                    del o.F[o.F[d].pop(k)[1]]
            for n in ('MACL:FileName', 'MACL:VName', 'MACL:DirID', 'MDES:Locator'): del o.F[o.prop[n]]
        put = self.premiere(change=change); self.assertRaisesRegex(OmfError, 'taken out first', read_timeline, self.src); new, audio = unpack(self.src, self.to); self.same(new, lambda n: n[:-4] + '.1.aif'); self.assertEqual({n: read(os.path.join(audio, n)) for n in os.listdir(audio)}, put)

    def test_some_outside(self):
        """Some recordings have their file outside: it is copied, or the message says that it is missing"""
        put = self.premiere(only=lambda i: i % 2, name=lambda n: None); self.refused('4 recordings|5 recordings', self.src); have = os.path.join(self.dir, 'Audio Files'); shutil.copytree(AUDIO(SMALL), have)
        new, audio = unpack(self.src, self.to); clips = {c.id: c for c in read_timeline(new)}; self.assertEqual(len(os.listdir(audio)), 9)
        for c in self.clips: n = clips[c.id].wav; self.assertEqual((read(os.path.join(audio, n)), n[-4:]), (put[c.wav], '.aif') if c.wav in put else (read(os.path.join(have, c.wav)), '.wav'))

    def test_sound_in_pieces(self):
        """The container may store one value in several pieces."""
        put = self.premiere(); real = toc
        def cut(d):
            out = []; E, *rest = real(d)
            for x in E:
                if x[3] == 'o' and x[5] > 100_000: out += [x[:5] + (5,) + x[6:], x[:3] + ('oc', x[4] + 5, 70_000) + x[6:], x[:3] + ('oc', x[4] + 70_005, x[5] - 70_005) + x[6:]]
                else: out.append(x)
            return (out, *rest)
        import omf_container
        with mock.patch.object(module, 'toc', cut), mock.patch.object(omf_container, 'toc', cut): new, audio = unpack(self.src, self.to)
        self.same(new, lambda n: n[:-4] + '.1.aif'); self.assertEqual({n: read(os.path.join(audio, n)) for n in os.listdir(audio)}, put)

    def refused(self, text, src=None, before=None):
        for there in (False, True):
            if there: os.mkdir(self.to)
            self.assertRaisesRegex(OmfError, text, unpack, src or self.src, self.to); self.assertEqual(os.path.isdir(self.to) and os.listdir(self.to), there and [])
            if there: os.rmdir(self.to)
    def test_refuses(self):
        self.refused('no sound inside', SMALL); self.premiere(kind=lambda i: b'SD2M' if i == 3 else b'AIFC'); self.refused(r'not known yet \(SD2M\)'); self.assertTrue(sound_inside(self.src))
        self.premiere(sound=lambda n, d: b'' if n == 'S1_FX.wav' else d); self.refused('S1_FX.1.aif" inside this OMF is empty'); self.premiere(sound=lambda n, d: bytes(5000) if n == 'S1_FX.wav' else d); self.refused('of a kind that is not known')
        self.premiere(); d = read(self.src)
        for n, text in ((0, 'empty'), (100, 'not an OMF file'), (len(d) // 2, 'not an OMF file'), (len(d) - 1, 'not an OMF file')):
            with open(self.src, 'wb') as f: f.write(d[:n])
            self.refused(text)
        with open(self.src, 'wb') as f: f.write(d[len(d) // 2:])       # the table is there, but half of the sound is not
        self.refused('not an OMF file|not complete')
    def test_folder_and_space(self):
        self.premiere(); os.mkdir(self.to); mine = os.path.join(self.to, 'mine.txt'); open(mine, 'x').close(); self.assertRaisesRegex(OmfError, 'not empty', unpack, self.src, self.to); self.assertEqual(os.listdir(self.to), ['mine.txt']); os.remove(mine); os.rmdir(self.to)
        with mock.patch.object(module.shutil, 'disk_usage', lambda p: mock.Mock(free=10_000_000)): self.refused('not enough free space')
    def test_stops_in_the_middle(self):
        self.premiere(); n = 0
        def say(a, b):
            nonlocal n; n += 1
            if n == 5: raise KeyboardInterrupt
        self.assertRaises(KeyboardInterrupt, unpack, self.src, self.to, say); self.assertFalse(os.path.exists(self.to))
    def test_own_check(self):
        """Wrong sound on the disk, or a wrong name in the OMF, is found."""
        self.premiere(); right = module._play; real = module._pieces; calls = []
        def wrong(data, sound): calls.append(1); return (x[:-1] + b'\1' if len(calls) == 4 else x for x in real(data, sound))
        with mock.patch.object(module, '_pieces', wrong): self.assertRaisesRegex(OmfError, 'own check', unpack, self.src, self.to)
        with mock.patch.object(module, '_play', lambda o, m, n: right(o, m, 'x' + n)): self.refused('own check')


class Real(Embed):
    def test_premiere(self):
        self.assertTrue(sound_inside(REAL)); to = os.path.join(self.dir, 'to'); new, audio = unpack(REAL, to); old, now = read_timeline(REAL), read_timeline(new); self.assertEqual(old, now); a = Raw(REAL); b = Raw(new); g = a.get
        self.assertEqual([[x[:3] for x in r] for r in a.tracks.values()], [[x[:3] for x in r] for r in b.tracks.values()]); self.assertEqual((list(a.tracks), a.timecode), (list(b.tracks), b.timecode)); self.assertEqual(self.check_omf(new), 54)
        mob = {g(i, 'MOBJ:MobID'): g(i, 'MOBJ:Name')[:-1].decode() for i in a.arr(g(1, 'HEAD:Mobs')) if g(i, 'OOBJ:ObjClass') == b'SMOB'}; seen = set()
        for i in a.arr(g(1, 'HEAD:MediaData')): n = mob[g(i, 'MDAT:MobID')]; seen.add(n); self.assertTrue(read(os.path.join(audio, n)) == g(i, 'AIFC:AudioData'), n)
        self.assertEqual((seen, len(seen)), (set(os.listdir(audio)), 54)); self.assertEqual({c.wav for c in now}, seen); f = Follow(new)
        for c in now: x = f.ob[c.track, c.start, c.end - c.start]; k = aiff_chunks(read(os.path.join(audio, x['file']))); self.assertEqual((x['file'], x['start']), (c.wav, c.wav_start)); self.assertLessEqual(c.wav_start + c.end - c.start, struct.unpack_from('>I', k[b'COMM'], 2)[0])
        del a, b, f; normal_save(self, new, audio); out = os.path.join(self.dir, 'e.omf'); embed(new, audio, out, handle=80080); self.compare(new, audio, [out], 80080)      # and saved again as an embedded OMF


if __name__ == '__main__': unittest.main()
