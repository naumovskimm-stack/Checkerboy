"""Tests for copies.py and embed(copies=).   "C:\\Program Files\\Python313\\python.exe" test_copies.py [Copies] [Refuses] [Real]
We have no real OMF with mp3 or stereo files in it. All OMFs here are the small test OMF or Episode, changed by these tests: made up after the OMF specification.
The result is read by the second reader of test_timeline.py, which follows clip > slot > recording > slot > file by TrackID in its own way."""
import os, random, shutil, struct, time, unittest, wave
from omf_container import write
from embed import embed
from copies import _tree, use_copies
from test_embed import AUDIO, Embed, normal_save
from test_timeline import REAL, SMALL, Base, Raw
from timeline import OmfError, _Omf, _read, read_timeline, write_sorted

n4 = lambda n: struct.pack('<i', n)


class Follow(Raw):
    """{(track, start, length): (NEST object, file, start in it, channel, everything that the OMF says about the recording)}"""
    def __init__(self, path):
        super().__init__(path); g = self.get; self.mob = {g(i, 'MOBJ:MobID'): i for i in self.arr(g(1, 'HEAD:Mobs'))}; self.ob = {}; assert len(self.mob) == len(self.arr(g(1, 'HEAD:Mobs')))
        for s in self.arr(g(self.cm, 'MOBJ:Slots')):
            seg = self.one(g(s, 'MSLT:Segment')); name = g(self.one(g(s, 'MSLT:TrackDesc')), 'TRKD:TrackName')[:-1].decode(); pos = 0
            if g(seg, 'OOBJ:ObjClass') == b'TCCP': continue
            for x in self.arr(g(seg, 'SEQU:Components')):
                kind = g(x, 'OOBJ:ObjClass'); n = self.one(g(x, 'CPNT:Length')); pos -= n if kind == b'TRAN' else 0
                if kind == b'NEST': self.ob[name, pos, n] = self.follow(x)
                pos += n if kind != b'TRAN' else 0
    def slot(self, sc):
        """The slot of the recording that a clip names by its TrackID"""
        g = self.get; mob = self.mob[g(sc, 'SCLP:SourceID')]; want = self.one(g(sc, 'SCLP:SourceTrackID'))
        return mob, next(s for s in self.arr(g(mob, 'MOBJ:Slots')) if self.one(g(self.one(g(s, 'MSLT:TrackDesc')), 'TRKD:TrackID')) == want)
    def follow(self, nest):
        g = self.get; sc = self.arr(g(nest, 'NEST:Slots'))[0]; at = self.one(g(sc, 'SCLP:StartTime')); master, s = self.slot(sc); inner = self.one(g(s, 'MSLT:Segment')); at += self.one(g(inner, 'SCLP:StartTime'))
        mob, s2 = self.slot(inner); d = self.one(g(mob, 'SMOB:MediaDescription')); tape = self.one(g(s2, 'MSLT:Segment')); loc, = self.arr(g(d, 'MDES:Locator')); rate = lambda i, n: struct.unpack('<ii', g(i, n))
        return dict(nest=nest, name=g(master, 'MOBJ:Name'), file=g(loc, 'MACL:FileName')[:-1].decode(), start=at, channel=self.one(g(self.one(g(s2, 'MSLT:TrackDesc')), 'TRKD:PhysicalTrack')), mob=g(mob, 'MOBJ:MobID'), mobname=g(mob, 'MOBJ:Name')[:-1].decode(),
            slots=(len(self.arr(g(master, 'MOBJ:Slots'))), len(self.arr(g(mob, 'MOBJ:Slots')))), rates={rate(s, 'MSLT:EditRate'), rate(s2, 'MSLT:EditRate'), rate(d, 'MDFL:SampleRate')}, lengths=[self.one(g(i, n)) for i, n in ((inner, 'CPNT:Length'), (tape, 'CPNT:Length'), (d, 'MDFL:Length'))],
            tape=self.one(g(tape, 'SCLP:StartTime')), kind=g(d, 'OOBJ:ObjClass'), says={self.N[p][5:]: v.d for (p, t), v in self.A[d].items() if 'Locator' not in self.N[p]}, look=[self.content(x) for x in self.arr(g(nest, 'NEST:Slots'))[1:]] + [self.N[p] for p, _ in self.A[nest]])


class Made(Embed):
    """Changes the small test OMF. Recordings are numbered as their clips are in read_timeline."""
    def setUp(self):
        super().setUp(); self.src = os.path.join(self.dir, 'src.omf'); self.new = os.path.join(self.dir, 'copies.omf'); self.audio = os.path.join(self.dir, 'audio'); self.extra = os.path.join(self.dir, 'extra'); os.mkdir(self.extra)
        o = self.o = _Omf(SMALL); self.sc = []; self.master = []; self.inner = []; self.smob = []; self.desc = []
        clips, nest, _ = _read(o); self.nest = [nest[c.id] for c in clips]
        for x in self.nest:
            sc = o.refs(x, 'NEST:Slots')[0]; m = o.mobs[o.get(sc, 'SCLP:SourceID')]; inner = o.ref(o.refs(m, 'MOBJ:Slots')[0], 'MSLT:Segment'); s = o.mobs[o.get(inner, 'SCLP:SourceID')]
            self.sc.append(sc); self.master.append(m); self.inner.append(inner); self.smob.append(s); self.desc.append(o.ref(s, 'SMOB:MediaDescription'))
    def slot(self, mob, i=0): return self.o.refs(mob, 'MOBJ:Slots')[i]
    def track(self, slot, **k):
        for n, v in k.items(): self.o.set(self.o.ref(slot, 'MSLT:TrackDesc'), 'TRKD:' + n, n4(v))
    def file(self, i, name):
        o = self.o; loc = o.refs(self.desc[i], 'MDES:Locator')[0]
        for a, b in ((loc, 'MACL:FileName'), (self.smob[i], 'MOBJ:Name')): o.set(a, b, name.encode() + b'\0')
    def second(self, mob, track, physical=None):
        """A second slot like the first"""
        s = self.o.copy(self.slot(mob), True); self.o.relink(mob, 'MOBJ:Slots', self.o.refs(mob, 'MOBJ:Slots') + [s]); self.track(s, TrackID=track, PhysicalTrack=physical or track); return s
    def stereo(self, a=0, b=1, name='song.mp3', tracks=(1, 2), physical=(1, 2), clean=True):
        """Clip a plays the left side and clip b the right side of one file: one master clip and one recording with two slots each."""
        self.file(a, name); s = self.second(self.smob[a], tracks[1], physical[1]); self.track(self.slot(self.smob[a]), TrackID=tracks[0], PhysicalTrack=physical[0]); m = self.second(self.master[a], tracks[1]); self.track(self.slot(self.master[a]), TrackID=tracks[0])
        inner = self.o.ref(m, 'MSLT:Segment'); o = self.o
        for i, t in ((self.inner[a], tracks[0]), (inner, tracks[1]), (self.sc[a], tracks[0]), (self.sc[b], tracks[1])): o.set(i, 'SCLP:SourceTrackID', n4(t))
        o.set(self.sc[b], 'SCLP:SourceID', o.get(self.master[a], 'MOBJ:MobID'))
        if clean:           # the old recording of clip b goes
            for x in (self.master[b], self.smob[b]):
                for n in ('HEAD:Mobs', 'HEAD:PrimaryMobs'): o.relink(1, n, [y for y in o.refs(1, n) if y != x])
                for y in _tree(o, x): o.drop(y)
        return m, s
    def save(self): write(self.src, self.o.F); self.clips = read_timeline(self.src); return self.clips
    def wav(self, name, seed=0, n=2_000_000, hz=48000, ch=1, size=3):
        p = os.path.join(self.extra, name)
        with wave.open(p, 'wb') as w: w.setnchannels(ch); w.setsampwidth(size); w.setframerate(hz); w.writeframes(random.Random(name + str(seed)).randbytes(n * size * ch))
        return p
    def check(self, copies, channel, left=0):
        """Uses the copies and compares everything. channel = {number of the clip: (file, channel)}"""
        with open(self.src, 'rb') as f: before = f.read()
        back = use_copies(self.src, self.new, copies); old, new = Follow_loose(self.src), Follow(self.new); clips = read_timeline(self.new)
        with open(self.src, 'rb') as f: self.assertEqual(f.read(), before)
        self.assertEqual(len(clips), len(self.clips)); new.media()
        for i, (a, b) in enumerate(zip(self.clips, clips)):
            key = a.track, a.start, a.end - a.start; x, y = old.ob[key], new.ob[key]
            self.assertEqual((x['look'], x['name'], x['start'], x['nest']), (y['look'], y['name'], y['start'], y['nest']))
            if i not in channel: self.assertEqual(a, b); self.assertEqual(old.content(x['nest']), new.content(y['nest'])); self.assertEqual(x, y); continue
            w, ch = channel[i]; path = copies[w][ch - 1]; self.assertEqual(a.wav, w); self.assertEqual(b, a._replace(wav=os.path.basename(path)))
            with wave.open(path) as f: n = max(f.getnframes(), max(c.wav_start + c.end - c.start for j, c in enumerate(self.clips) if channel.get(j) == (w, ch))); size = f.getsampwidth()
            self.assertEqual((y['file'], y['mobname'], y['channel'], y['slots'], y['rates'], y['lengths'], y['kind']), (b.wav, b.wav, 1, (1, 1), {(48000, 1)}, [n] * 3, b'WAVD'))
            wavd = [z['says'] for z in Follow(SMALL).ob.values()][0]; self.assertEqual(set(y['says']), set(wavd)); self.assertEqual({k: v for k, v in y['says'].items() if k not in ('MDFL:Length', 'WAVD:Summary')}, {k: v for k, v in wavd.items() if k not in ('MDFL:Length', 'WAVD:Summary')})
            self.assertEqual(y['says']['WAVD:Summary'], b'RIFF\x1c\0\0\0WAVEfmt \x10\0\0\0' + struct.pack('<HHIIHH', 1, 1, 48000, 48000 * size, size, size * 8)); self.assertEqual(back[b.wav], os.path.abspath(path))
        self.assertEqual({i for i in new.orphans() if new.get(i, 'OOBJ:ObjClass') != b'DDEF'}, old.orphans()); self.assertEqual(self.check_omf(self.new), len(clips))      # a definition may stay without a user
        self.assertEqual({c.wav for c in clips} & set(copies), set()); self.assertEqual(set(back), {os.path.basename(copies[w][c - 1]) for w, c in channel.values()})
        listed = set(_Omf(self.new).wavs().values()); self.assertEqual(listed & set(copies), set()); self.assertEqual(listed - set(back), set(_Omf(self.src).wavs().values()) - set(copies))
        self.go_on(clips, back); return new
    def go_on(self, clips, back):
        """The other steps take the new OMF: sort, sort with a clip left out, embed with the copies in their own folder."""
        if not os.path.isdir(self.audio): shutil.copytree(AUDIO(SMALL), self.audio)
        both = os.path.join(self.dir, 'both'); shutil.copytree(self.audio, both)
        for w, p in back.items(): shutil.copy(p, both); self.assertFalse(os.path.exists(os.path.join(self.audio, w)))
        for h in (None, 0, 4801): embed(self.new, self.audio, self.out, handle=h, copies=back); self.compare(self.new, both, [self.out], h); self.check_omf(self.out); os.remove(self.out)
        normal_save(self, self.new, both); embed(self.out, self.audio, self.out + 'e', copies=back); self.compare(self.out, both, [self.out + 'e'], None); os.remove(self.out); os.remove(self.out + 'e')
        for c in clips: write_sorted(self.new, self.out, {x.id: x.track for x in clips if x != c}, list(dict.fromkeys(x.track for x in clips)), leave_out=[c.id]); self.assertEqual(len(read_timeline(self.out)), len(clips) - 1); os.remove(self.out)
        size = os.path.getsize(self.new) + sum(os.path.getsize(os.path.join(both, w)) for w in {c.wav for c in clips}); files = embed(self.new, self.audio, self.out, limit=size * 3 // 4, copies=back); self.assertGreater(len(files), 1); self.compare(self.new, both, files, None)
        for f in files: os.remove(f)
        with self.assertRaisesRegex(OmfError, r'audio files are missing'): embed(self.new, self.audio, self.out)
        with self.assertRaisesRegex(OmfError, r'1 WAV copies are missing'): embed(self.new, self.audio, self.out, copies={**back, next(iter(back)): os.path.join(self.dir, 'none.wav')})


class Follow_loose(Follow):
    """For the made-up OMF: one recording may have several places for its file, and a clip may name a slot that is not there when there is only one"""
    def slot(self, sc):
        mob = self.mob[self.get(sc, 'SCLP:SourceID')]; s = self.arr(self.get(mob, 'MOBJ:Slots')); return (mob, s[0]) if len(s) == 1 else super().slot(sc)


class Copies(Made):
    def pair(self, n='song_mp3_1234abcd'): return [self.wav(n + '_ch1.wav'), self.wav(n + '_ch2.wav')]
    def test_mono_mp3(self): self.file(0, 'voice.mp3'); self.save(); self.check({'voice.mp3': [self.wav('voice_ch1.wav')]}, {0: ('voice.mp3', 1)})
    def test_16_bit_copy(self): self.file(3, 'voice.m4a'); self.save(); self.check({'voice.m4a': [self.wav('voice_ch1.wav', size=2)]}, {3: ('voice.m4a', 1)})
    def test_stereo_left_and_right(self): self.stereo(); self.save(); self.check({'song.mp3': self.pair()}, {0: ('song.mp3', 1), 1: ('song.mp3', 2)})
    def test_channel_comes_from_physical_track(self):
        """Not from the TrackID or the order of the slots."""
        self.stereo(tracks=(7, 4), physical=(2, 1)); self.save(); self.check({'song.mp3': self.pair()}, {0: ('song.mp3', 2), 1: ('song.mp3', 1)})
    def test_only_the_right_channel_is_used(self):
        """The left slots go, so nothing points to a file that no clip plays."""
        self.stereo(); self.o.set(self.sc[0], 'SCLP:SourceTrackID', n4(2)); self.save(); new = self.check({'song.mp3': self.pair()}, {0: ('song.mp3', 2), 1: ('song.mp3', 2)}); self.assertEqual(len({y['mob'] for y in new.ob.values() if 'song' in y['file']}), 1)
    def test_two_recordings_of_one_stereo_file(self):
        """Left and right have a recording each, with the same file name and PhysicalTrack 1 and 2."""
        self.file(0, 'song.flac'); self.file(1, 'song.flac'); self.track(self.slot(self.smob[1]), PhysicalTrack=2); self.save(); self.check({'song.flac': self.pair()}, {0: ('song.flac', 1), 1: ('song.flac', 2)})
    def test_several_files_at_once(self):
        self.stereo(); self.file(4, 'voice.ogg'); self.stereo(5, 6, 'wide.wav'); self.save(); self.check({'song.mp3': self.pair(), 'voice.ogg': [self.wav('voice.wav')], 'wide.wav': self.pair('wide')}, {0: ('song.mp3', 1), 1: ('song.mp3', 2), 4: ('voice.ogg', 1), 5: ('wide.wav', 1), 6: ('wide.wav', 2)})
    def test_clip_that_starts_inside_a_master_clip(self):
        self.stereo(); self.o.set(self.inner[0], 'SCLP:StartTime', n4(4800)); self.save(); self.copies = {'song.mp3': self.pair()}; use_copies(self.src, self.new, self.copies)
        a, b = read_timeline(self.src), read_timeline(self.new); self.assertEqual([c.wav_start for c in a], [c.wav_start for c in b]); self.assertEqual(b[0].wav, 'song_mp3_1234abcd_ch1.wav')
    def test_44100_file_on_a_48000_track(self):
        """The start is counted in the rate of the track (OMF 2.1, SCLP:StartTime), so it stays. The rates of the recording become those of the copy, and the time on the tape stays the same moment."""
        for slots in ((44100, 48000), (44100, 44100), (48000, 48000)):
            with self.subTest(slots):
                self.setUp(); o = self.o; m, s = self.stereo(); o.set(self.desc[0], 'MDFL:SampleRate', struct.pack('<ii', 44100, 1))
                for x, hz in ((self.slot(self.smob[0]), slots[0]), (s, slots[0]), (self.slot(self.master[0]), slots[1]), (m, slots[1])): o.set(x, 'MSLT:EditRate', struct.pack('<ii', hz, 1))
                o.set(o.ref(s, 'MSLT:Segment'), 'SCLP:StartTime', n4(44100 * 60)); clips = self.save(); self.assertGreater(clips[1].wav_start, 0); new = self.check({'song.mp3': self.pair()}, {0: ('song.mp3', 1), 1: ('song.mp3', 2)}); c = clips[1]
                self.assertEqual(new.ob[c.track, c.start, c.end - c.start]['tape'], 48000 * 60 if slots[0] == 44100 else 44100 * 60)
    def test_other_descriptions(self):
        """The file is known by its name; the kind of its description does not matter. What belongs to the old kind goes."""
        for kind in (b'AIFD', b'MDFL', b'TIFD', b'ABCD'):
            with self.subTest(kind):
                self.setUp(); o = self.o; self.file(0, 'voice.wma'); d = self.desc[0]; o.set(d, 'OOBJ:ObjClass', kind); k = o.key(d, 'WAVD:Summary'); v = o.F[d].pop(k)
                if kind == b'AIFD': o.F[d][o.prop['AIFD:Summary'], k[1]] = v
                self.assertEqual(self.save()[0].wav, 'voice.wma'); self.check({'voice.wma': [self.wav('voice.wav')]}, {0: ('voice.wma', 1)})
    def test_recording_that_no_clip_plays(self):
        """It gets the first copy, so the list of recordings names no mp3 any more."""
        self.stereo(clean=False); self.file(1, 'unused.mp3'); self.save(); use_copies(self.src, self.new, {'song.mp3': self.pair(), 'unused.mp3': [self.wav('unused.wav')]}); self.assertIn('unused.wav', _Omf(self.new).wavs().values()); self.assertEqual(self.check_omf(self.new), 9)
    def test_copy_half_a_second_short(self):
        self.stereo(); c = self.save(); end = c[1].wav_start + c[1].end - c[1].start; self.check({'song.mp3': [self.wav('a.wav'), self.wav('b.wav', n=end - 24000)]}, {0: ('song.mp3', 1), 1: ('song.mp3', 2)})
    def test_picture_in_a_movie(self):
        """A movie file has a picture slot too; only the sound is used."""
        self.stereo(name='scene.mov'); self.picture(self.second(self.smob[0], 3, 1)); self.save()
        use_copies(self.src, self.new, {'scene.mov': self.pair()}); self.assertEqual([c.wav[-7:] for c in read_timeline(self.new)][:2], ['ch1.wav', 'ch2.wav'])
    def picture(self, slot):
        o = self.o; seg = o.ref(slot, 'MSLT:Segment'); d = o.copy(o.ref(seg, 'CPNT:DataKind'), False); o.F[d][o.key(d, 'DDEF:DataKindID')] = (b'omfi:data:Picture\0', None); o.relink(seg, 'CPNT:DataKind', [d])
    def test_picture_in_the_master_clip_too(self):
        self.stereo(name='scene.mov'); self.picture(self.second(self.smob[0], 3, 1)); m = self.second(self.master[0], 3, 1); self.o.set(self.o.ref(m, 'MSLT:Segment'), 'SCLP:SourceTrackID', n4(3)); self.picture(m); self.save(); self.check({'scene.mov': self.pair()}, {0: ('scene.mov', 1), 1: ('scene.mov', 2)})
    def test_master_clip_with_an_mp3_and_a_wav(self):
        """Only the slot of the mp3 moves to a master clip of its own."""
        o = self.o; self.file(0, 'song.mp3'); m = self.second(self.master[0], 2); o.set(o.ref(m, 'MSLT:Segment'), 'SCLP:SourceID', o.get(self.smob[1], 'MOBJ:MobID')); o.set(self.sc[1], 'SCLP:SourceTrackID', n4(2)); o.set(self.sc[1], 'SCLP:SourceID', o.get(self.master[0], 'MOBJ:MobID'))
        a = self.save(); self.assertNotEqual(a[1].wav, 'song.mp3'); back = use_copies(self.src, self.new, {'song.mp3': [self.wav('song.wav')]}); b = read_timeline(self.new); self.assertEqual(b, [a[0]._replace(wav='song.wav')] + a[1:]); self.assertEqual(self.check_omf(self.new), 9)
        f = Follow(self.new); self.assertEqual([f.ob[c.track, c.start, c.end - c.start]['file'] for c in b], [c.wav for c in b])
    def test_twice_the_same(self):
        self.stereo(); self.save(); p = {'song.mp3': self.pair()}; use_copies(self.src, self.new, p); use_copies(self.src, self.out, p)
        with open(self.new, 'rb') as a, open(self.out, 'rb') as b: self.assertEqual(a.read(), b.read())


class Refuses(Made):
    def refused(self, text, copies):
        self.save(); before = sorted(os.listdir(self.dir))
        with self.assertRaisesRegex(OmfError, text): use_copies(self.src, self.new, copies)
        self.assertEqual(sorted(os.listdir(self.dir)), before)
    def two(self): return {'song.mp3': [self.wav('a.wav'), self.wav('b.wav')]}
    CHANNEL = 'does not say clearly which channel of "song.mp3" a clip plays'
    def test_one_slot_for_a_stereo_file(self): self.file(0, 'song.mp3'); self.refused(self.CHANNEL, self.two())
    def test_two_recordings_both_channel_1(self): self.file(0, 'song.mp3'); self.file(1, 'song.mp3'); self.refused(self.CHANNEL, self.two())
    def test_same_channel_twice(self): self.stereo(physical=(1, 1)); self.refused(self.CHANNEL, self.two())
    def test_channel_that_is_not_there(self): self.stereo(physical=(1, 3)); self.refused(self.CHANNEL, self.two())
    def test_no_channel_number(self): m, s = self.stereo(); d = self.o.ref(s, 'MSLT:TrackDesc'); del self.o.F[d][self.o.key(d, 'TRKD:PhysicalTrack')]; self.refused(self.CHANNEL, self.two())
    def test_link_to_a_slot_that_is_not_there(self): m, s = self.stereo(); self.o.set(self.o.ref(m, 'MSLT:Segment'), 'SCLP:SourceTrackID', n4(9)); self.refused(self.CHANNEL, self.two())
    def test_both_channels_in_one_slot(self):
        o = self.o; self.file(0, 'song.mp3'); seg = o.ref(self.slot(self.smob[0]), 'MSLT:Segment'); d = o.copy(o.ref(seg, 'CPNT:DataKind'), False); o.F[d][o.key(d, 'DDEF:DataKindID')] = (b'omfi:data:StereoSound\0', None); o.relink(seg, 'CPNT:DataKind', [d]); self.refused(self.CHANNEL, self.two())
    def test_too_few_copies(self): self.stereo(); self.refused('uses 2 channels of "song.mp3", but there are WAV copies of only 1', {'song.mp3': [self.wav('a.wav')]})
    def test_start_counted_in_another_rate(self): o = self.o; self.stereo(); o.set(self.slot(self.master[0]), 'MSLT:EditRate', struct.pack('<ii', 44100, 1)); o.set(self.inner[0], 'SCLP:StartTime', n4(100)); self.refused('counts the start inside "song.mp3" in a way', self.two())
    def test_origin(self):
        for where in ('master', 'smob'): self.setUp(); self.stereo(); self.track(self.slot(getattr(self, where)[0]), Origin=10); self.refused('counts the start inside "song.mp3" in a way', self.two())
    def test_timeline_of_another_rate(self):
        self.file(0, 'song.mp3')
        for _, s, _ in self.o.audio_slots(): self.o.set(s, 'MSLT:EditRate', struct.pack('<ii', 44100, 1))
        self.refused('another sample rate than the OMF', {'song.mp3': [self.wav('a.wav')]})
    def test_wrong_copies(self):
        self.file(0, 'song.mp3'); c = lambda p: {'song.mp3': [p]}
        self.refused('1.5 seconds too short', c(self.wav('short.wav', n=self.end(0) - 72000))); self.refused('Only mono', c(self.wav('two.wav', ch=2))); self.refused('Only mono', c(self.wav('32.wav', size=4))); self.refused('another sample rate', c(self.wav('44.wav', hz=44100)))
        self.refused('1 WAV copies are missing', c(os.path.join(self.dir, 'no.wav'))); self.refused('1 sound files are not in this OMF: other.mp3', {'other.mp3': [self.wav('a.wav')]}); self.refused('no WAV copies', {}); self.refused('no WAV copies', {'song.mp3': []})
        other = self.save()[1].wav; self.refused('would have the same name', c(self.wav(other.upper()))); os.mkdir(os.path.join(self.extra, 'x')); self.stereo(); self.refused('would have the same name', {'song.mp3': [self.wav('a.wav'), self.wav(os.path.join('x', 'A.wav'))]})
    def end(self, i): c = self.save()[i]; return c.wav_start + c.end - c.start
    def test_output_exists(self):
        self.file(0, 'song.mp3'); self.save(); open(self.new, 'w').close(); self.refused('already exists', {'song.mp3': [self.wav('a.wav')]}); self.assertEqual(os.path.getsize(self.new), 0)
    def test_sound_inside(self):
        """read_timeline says it plainly"""
        embed(SMALL, AUDIO(SMALL), self.out); self.assertRaisesRegex(OmfError, r'is inside the OMF. It has to be taken out first', read_timeline, self.out)
    def test_other_ways_to_name_a_file(self):
        o = self.o; loc = o.refs(self.desc[0], 'MDES:Locator')[0]; k = o.key(loc, 'MACL:FileName'); v = o.F[loc].pop(k); o.set(loc, 'OOBJ:ObjClass', b'WINL'); o.F[loc][o.prop['WINL:PathName'], k[1]] = v; write(self.src, o.F)
        self.assertRaisesRegex(OmfError, r'names the sound file of clip ".*" in a way that is not known yet \(WINL\)', read_timeline, self.src); o.relink(self.desc[0], 'MDES:Locator', []); o.drop(loc); write(self.src, o.F); self.assertRaisesRegex(OmfError, 'does not say which sound file clip', read_timeline, self.src)
    def test_own_check(self):
        """A mistake while writing is found."""
        from unittest import mock
        import copies; self.stereo(); right = copies._slot
        calls = []
        def wrong(o, m, i, ch, w): calls.append(i); s = right(o, m, i, ch, w); return next(x for _, x in ch if x != s) if len(calls) == 1 else s
        with mock.patch.object(copies, '_slot', wrong): self.refused('own check', self.two())


class Real(Base):
    def test_30_recordings_of_a_real_project(self):
        """Episode with 30 of its files called mp3. Only the OMF is used, not its sound."""
        o = _Omf(REAL); clips = read_timeline(REAL); src = os.path.join(self.dir, 'src.omf'); pick = {c.wav: c for c in clips if c.wav_start + c.end - c.start < 3_000_000}; pick = dict(list(pick.items())[::len(pick) // 30][:30]); copies = {}
        for m, w in o.wavs().items():
            if w in pick:
                o.set(o.refs(o.ref(m, 'SMOB:MediaDescription'), 'MDES:Locator')[0], 'MACL:FileName', w[:-4].encode() + b'.mp3\0'); p = os.path.join(self.dir, 'copy %d.wav' % len(copies)); copies[w[:-4] + '.mp3'] = [p]
                with wave.open(p, 'wb') as f: f.setnchannels(1); f.setsampwidth(2); f.setframerate(48000); f.writeframes(bytes(6_000_000))
        write(src, o.F); a = time.time(); back = use_copies(src, self.out, copies); print('\n%d copies, %d clips, %.1f s' % (len(copies), len(clips), time.time() - a)); self.assertEqual(len(back), 30)
        self.assertEqual(read_timeline(self.out), [c._replace(wav=os.path.basename(copies[c.wav[:-4] + '.mp3'][0])) if c.wav in pick else c for c in clips]); x, y = Raw(REAL), Raw(self.out)
        self.assertEqual([[p[:3] for p in r] for r in x.tracks.values()], [[p[:3] for p in r] for r in y.tracks.values()]); self.assertEqual(x.timecode, y.timecode); self.assertEqual(len(x.media() - y.media()), 60); self.assertEqual(self.check_omf(self.out), len(clips))      # 30 files and their 30 master clips (length)


if __name__ == '__main__': unittest.main()
