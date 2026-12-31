"""Second set of small test AAFs: a ladder from an AAF that Pro Tools opens (Premiere's) to ours.

    python aaf_tests2.py make  "<copy of a Premiere AAF>" "<folder>"
    python aaf_tests2.py check "<folder>"
    python aaf_tests2.py split "<test 8>" "<folder>"       tests 9 to 12
    python aaf_tests2.py look  "<test 8>" "<folder>"       check them
    python aaf_tests2.py sounds "<test 8>" "<folder>"      tests 13 to 16
    python aaf_tests2.py hear   "<test 8>" "<folder>"      check them

Test 5  Premiere's structure, a few clips, all sounds and names replaced, file container by Windows
Test 6  the same as 5, but the file container by pyaaf2
Test 7  Premiere's definitions with our own timeline (that of test 1), container by pyaaf2
Test 8  our definitions (as in test 1) with Premiere's timeline of 5, container by pyaaf2
User, 27 Dec 2026: 5, 6 and 8 open in Pro Tools, 7 does not. So 9 to 12 are test 8 with ONE thing as in 7:
Test 9  no picture track, sound tracks count from 1
Test 10 clips lie directly on the track, no gain around them
Test 11 25 frames instead of 30
Test 12 our own entries behind the clips (sounds, sources, IDs)
User, 27 Dec 2026: 9, 10 and 11 open, 12 does not. So the fault is in add_sound():
Test 13 is 12 with sound entries made by us, but with everything as Premiere writes it
Test 14 is 12 with only the names and the file address as Premiere writes them
Test 15 all ours: simple timeline, 25 frames, plain clips, sound entries as in 13
Test 16 is 15 with the stereo track MUS S1 and the mono track "FX 1m " (see AAF_STEREO.md)
User, 27 Dec 2026: 13, 15 and 16 open, 14 does not. So our own files open, when the sound entries have the IDs and numbers of 13.
The real writer is aaf_writer.py. Test 17 is made by it (test_aaf_writer.py make).
The Premiere file is only read. Not the AAF writer of the app.
"""
import ctypes as C
import os
import shutil
import struct
import sys
import tempfile

import aaf_tests as T
import aaf2
from aaf2.cfb import CompoundFileBinary

NAMES = {5: 'AAF test 5 premiere style', 6: 'AAF test 6 other container',
         7: 'AAF test 7 simple timeline', 8: 'AAF test 8 own definitions'}
SPLIT = {9: 'AAF test 9 sound tracks only', 10: 'AAF test 10 plain clips',
         11: 'AAF test 11 25 frames', 12: 'AAF test 12 own sound entries'}
SOUNDS = {13: 'AAF test 13 sounds like premiere', 14: 'AAF test 14 names like premiere',
          15: 'AAF test 15 all ours', 16: 'AAF test 16 stereo music'}
OLD_ID = 'urn:smpte:umid:060a2b34.01010101.01010f00.13000000.060e2b34.7f7f2a80.%08x.%04xbf08'
MASTER_ID = 'urn:smpte:umid:060a2b34.01010105.01010d12.13%06x.28375000.%08x.%04xc2f2.8cc4ec52'
LEFT, RIGHT, EFFECT = (440, 8), (990, 8), (660, 8)
MUSIC = {'sounds': {'Music L': LEFT, 'Music R': RIGHT, 'Effect': EFFECT}, 'tracks': ['MUS S1', 'FX 1m '],
         'clips': [('MUS S1', 'Music L', 50, 100, 25), ('FX 1m ', 'Effect', 200, 75, 50)]}
COMBINER = '6b46dd7a-132d-4856-ab21-8b751d8462ec'
RATE, FPS, SPF = T.RATE, 30, T.RATE // 30
KEEP = (1, 2, 3, 14)                            # picture, Audio 1, Audio 2, timecode
PARTS = {2: 3, 3: 4}                            # how many pieces of a track stay
END = 292
PITCH = (440, 660, 880, 330, 550, 770)


def kids(o):
    """all objects inside an object"""
    for p in o.properties():
        k = type(p).__name__
        for x in ([p.value] if k == 'StrongRefProperty' else p.value if k.startswith('StrongRef') else []):
            yield x
            yield from kids(x)


def clips_in(o):
    return [x for x in kids(o) if type(x).__name__ == 'SourceClip' and x['SourceID'].value.int]


def cut(path):
    """path is a scratch copy: keep a few clips, replace every sound, name, place and comment"""
    with aaf2.open(path, 'rw') as f:
        comp, = f.content.toplevel()
        comp['Slots'].value = [s for s in comp.slots if s.slot_id in KEEP]
        for s in comp.slots:
            seg = s.segment
            if s.slot_id == 1:
                scope = seg['Slots'].value
                first = scope[0]
                seg['Slots'].value = [first]
                clip = next(x for x in first.components if type(x).__name__ == 'SourceClip')
                first['Components'].value = [clip]
                clip.length = first.length = seg.length = END
            elif s.slot_id in PARTS:
                seg['Components'].value = list(seg.components)[:PARTS[s.slot_id]]
                seg.length = sum(x.length for x in seg.components)
                assert seg.length == END, seg.length
            else:
                seg.length = END
        comp.name = 'AAF test'
        used, todo = {}, [comp]                 # every mob the timeline still needs
        while todo:
            m = todo.pop()
            if m.mob_id not in used:
                used[m.mob_id] = m
                todo += [c.mob for c in clips_in(m)]
        need = {}
        for c in clips_in(comp):
            need[c.mob.mob_id] = max(need.get(c.mob.mob_id, 0), c.start + c.length)
        for key in [m.mob_id for m in f.content.mobs if m.mob_id not in used]:
            f.content.mobs.pop(key)
        for key in [e.mob_id for e in f.content.essencedata if e.mob_id not in used]:
            f.content.essencedata.pop(key)

        def rename(m, new):
            if m.get('Name') is not None and m.name:
                m.name = ('Import' if m.name.startswith('Import') else '') + new
            for x in kids(m):
                if x.get('URLString') is not None:
                    x['URLString'].value = 'file:////Users/test/AAF%20Media/' + new.replace(' ', '%20')
                if type(x).__name__ == 'TaggedValue' and x['Name'].value in ('Scene', 'Take', 'Comment'):
                    x['Value'].value = ''
        no = 0
        for master in sorted((m for m in used.values() if type(m).__name__ == 'MasterMob'), key=lambda m: str(m.mob_id)):
            inner = clips_in(master)[0]
            phys = inner.mob
            if type(phys.descriptor).__name__ == 'AIFCDescriptor':
                no += 1
                new = 'Tone %d.wav' % no
                secs = (need[master.mob_id] * SPF) // RATE + 2
                samples = T.beeps(PITCH[no - 1], secs)
                n = len(samples)
                whole, head = T.sound_file(samples, 'AIFC')
                assert bytes(phys.descriptor['Summary'].value) == head
                phys.essence['Data'].open('w').write(whole)
                inner.length = n
                master.slot_at(1).segment.length = n
                phys.descriptor['Length'].value = n
                clips_in(phys)[0].length = n
            else:
                new = 'Picture 1.mp4'
            todo = [master]
            while todo:
                m = todo.pop()
                rename(m, new)
                todo += [c.mob for c in clips_in(m)]


def windows_copy(src, dst):
    """let Windows' own library write the container anew, only live data goes over"""
    ole = C.OleDLL('ole32')
    ole.CoInitialize(None)
    guid = (C.c_ubyte * 16)(*bytes.fromhex('0b00000000000000c000000000000046'))     # IStorage

    def call(p, no, *args):
        table = C.cast(C.cast(p, C.POINTER(C.c_void_p))[0], C.POINTER(C.c_void_p))
        types = [C.c_void_p] + [type(a) for a in args]
        fn = C.WINFUNCTYPE(C.c_long, *types)(table[no])
        r = fn(p, *args)
        assert no == 2 or r == 0, hex(r & 0xffffffff)
    a, b = C.c_void_p(), C.c_void_p()
    ole.StgOpenStorage(C.c_wchar_p(src), None, 0x20, None, 0, C.byref(a))           # read, others may not write
    ole.StgCreateStorageEx(C.c_wchar_p(dst), 0x1012, 0, 0, None, None, guid, C.byref(b))
    call(a, 7, C.c_ulong(0), C.c_void_p(), C.c_void_p(), b)                         # CopyTo
    call(b, 9, C.c_ulong(0))                                                        # Commit
    call(b, 2), call(a, 2)
    with open(src, 'rb') as f:                  # the mark "this is an AAF" at the start
        mark = f.read(24)[8:]
    with open(dst, 'r+b') as f:
        f.seek(8), f.write(mark)
    wipe(dst)


def wipe(path):
    """Windows fills unused bytes with whatever was in memory. Set them to zero, no old names stay in the file."""
    with open(path, 'r+b') as f:
        x = CompoundFileBinary(f, 'rb')
        size, mini, chain = x.sector_size, x.mini_stream_sector_size, x.mini_stream_chain
        full, small = bytearray(b'\1' * (len(x.fat) * size)), bytearray(b'\1' * (len(chain) * size))
        for i, v in enumerate(x.fat):
            if v == 0xffffffff:
                full[i * size:(i + 1) * size] = bytes(size)
        for i in range(len(small) // mini):
            if i >= len(x.minifat) or x.minifat[i] == 0xffffffff:
                small[i * mini:(i + 1) * mini] = bytes(mini)
        for _, _, streams in x.walk():
            for e in streams:
                fat, unit, used = (x.minifat, mini, small) if e.byte_size < x.min_stream_max_size else (x.fat, size, full)
                if e.byte_size % unit:
                    at = e.sector_id
                    for _ in range(e.byte_size // unit):
                        at = fat[at]
                    used[at * unit + e.byte_size % unit:(at + 1) * unit] = bytes(unit - e.byte_size % unit)
        for i, sid in enumerate(chain):
            full[sid * size:(sid + 1) * size] = small[i * size:(i + 1) * size]
        f.seek(0)
        d = bytearray(f.read())
        for i in range((len(d) - size) // size):
            u = full[i * size:(i + 1) * size]
            if 0 in u:
                at = (i + 1) * size
                d[at:at + size] = bytes(b if k else 0 for b, k in zip(d[at:at + size], u))
        f.seek(0), f.write(d)


def live(path):
    """every storage and stream that the file really uses. pyaaf2 leaves removed objects in the file."""
    keep = {'/', '/referenced properties'}
    with aaf2.open(path, 'r') as f:
        for obj, _ in f.root.walk_references(topdown=True):
            at = obj.dir.path().rstrip('/')
            keep |= {at or '/', at + '/properties'}
            for p in obj.property_entries.values():
                if getattr(p, 'stream_name', None):
                    keep.add(at + '/' + p.stream_name)
                if getattr(p, 'index_name', None):
                    keep.add(at + '/' + p.index_name + ' index')
    return keep


def own_copy(src, dst, sounds=True):
    """the same live storages and streams, written by pyaaf2 (sounds=False: only the start of each sound)"""
    keep = live(src)
    with open(src, 'rb') as a, open(dst, 'wb+') as b:
        x, y = CompoundFileBinary(a, 'rb'), CompoundFileBinary(b, 'wb+', 512)
        y.root.class_id = x.root.class_id

        def go(frm, to):
            for e in list(frm.listdir()):
                old = frm.get(e) if isinstance(e, str) else e
                if old.path() not in keep:
                    continue
                if old.type == 'storage':
                    new = to.makedir(old.name, old.class_id)
                    go(old, new)
                else:
                    to.touch(old.name).open('w').write(old.open('r').read(-1 if sounds or old.byte_size < 200000 else 5000))
        go(x.root, y.root)
        y.close()
    T.close_header(dst, 512)


def make(real, folder):
    out = {k: os.path.abspath(os.path.join(folder, v + '.aaf')) for k, v in NAMES.items()}
    os.makedirs(folder, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix='aaf_tests2_')
    try:
        big, small = os.path.join(tmp, 'big.aaf'), os.path.join(tmp, 'small.aaf')
        own_copy(real, big, False)              # pyaaf2 damages Premiere's container when it edits it in place
        cut(big)
        own_copy(big, small)
        windows_copy(small, out[5])
        own_copy(out[5], out[6])
        shutil.copyfile(out[5], small)
        with aaf2.open(small, 'rw') as f:       # Premiere's definitions, our timeline
            for key in [m.mob_id for m in f.content.mobs]:
                f.content.mobs.pop(key)
            for key in [e.mob_id for e in f.content.essencedata]:
                f.content.essencedata.pop(key)
            T.fill(f, 'AAF test', T.ONE, 'AIFC')
        own_copy(small, out[7])
        with aaf2.open(small, 'w', sector_size=512, extensions=False) as f, aaf2.open(out[5], 'r') as old:
            T.fixes(f)
            for x in ('InterpolationDefinitions', 'ParameterDefinitions', 'OperationDefinitions'):
                f.dictionary[x].value = []      # the gain on the clips needs these
            ops = {x.operation.auid: x.operation for m in old.content.mobs for x in kids(m) if type(x).__name__ == 'OperationGroup'}
            pars = {d.auid: d for o in ops.values() for d in (o['ParametersDefined'].value if o.get('ParametersDefined') else [])}
            for x, defs in (('ParameterDefinitions', pars), ('OperationDefinitions', ops)):
                for d in defs.values():
                    f.dictionary[x].append(d.copy(root=f))
            for m in old.content.mobs:
                f.content.mobs.append(m.copy(root=f))
            for e in old.content.essencedata:
                f.content.essencedata.append(e.copy(root=f))
        T.close_header(small, 512)
        own_copy(small, out[8])
    finally:
        shutil.rmtree(tmp)
    for p in out.values():
        print('written', os.path.basename(p), os.path.getsize(p), 'bytes')


def timeline(path):
    """tracks, clips (track, name, place, length, start in the sound, gain), sounds: from the file alone"""
    tracks, clips, sounds = [], [], {}
    with aaf2.open(path, 'r') as f:
        comp, = f.content.toplevel()
        for s in comp.slots:
            tracks.append((s.slot_id, s.name, s['PhysicalTrackNumber'].value, str(s.edit_rate), type(s.segment).__name__, s.segment.length))
            if s.slot_id not in PARTS:
                continue
            at = 0
            for x in s.segment.components:
                if type(x).__name__ == 'OperationGroup':
                    c, = x['InputSegments'].value
                    gain = [(str(p.time), float(p.value)) for v in x['Parameters'].value for p in v['PointList'].value]
                    assert c.length == x.length and x.operation.name == 'Mono Audio Gain' and gain
                    clips.append((s.name, c.mob.name, at, c.length, c.start, gain))
                    inner = clips_in(c.mob)[0]
                    phys = inner.mob
                    data = T.samples_of(phys.essence.open('r').read(), 'AIFCDescriptor')
                    sounds[c.mob.name] = data
                    assert phys.descriptor['Length'].value == inner.length == len(data) >= (c.start + c.length) * SPF
                    assert clips_in(phys)[0].mob.name == 'Import' + c.mob.name
                at += x.length
            assert at == END
        mobs = sorted((str(m.mob_id), type(m).__name__, m.name or '') for m in f.content.mobs)
    return tracks, clips, sounds, mobs


def tree(path):
    out = {}
    with open(path, 'rb') as a:
        for root, _, streams in CompoundFileBinary(a, 'rb').walk():
            out[root.path()] = str(root.class_id)
            for e in streams:
                out[e.path()] = bytes(e.open('r').read())
    return out


def check(folder):
    p = {k: os.path.join(folder, v + '.aaf') for k, v in NAMES.items()}
    first = timeline(p[5])
    for name, got in first[2].items():
        no = int(name[5:-4])
        assert got == T.beeps(PITCH[no - 1], len(got) // RATE), name
    assert [t[1:3] for t in first[0]][1:] == [('Audio 1', 1), ('Audio 2', 2), ('TC1', 1)], first[0]
    for c in first[1]:
        print('   clip', *c, sep=' | ')
    print('ok', NAMES[5], '|', len(first[1]), 'clips', sum(map(len, first[2].values())), 'samples equal')
    for k in (6, 8):
        assert timeline(p[k]) == first
        print('ok', NAMES[k], '| same tracks, clips, gain and samples as 5')
    assert tree(p[5]) == tree(p[6])
    a, b = tree(p[7]), tree(p[5])                # 7 has Premiere's definitions, 8 has not
    assert all(a[k] == v for k, v in b.items() if k.startswith('/MetaDictionary'))
    print('ok 5 and 7 have the same class definitions')
    print('ok 5 and 6 hold byte for byte the same parts')
    tracks, clips, sounds, sector, kind = T.read_back(p[7])
    assert (tracks, clips, sector) == ([('Dx 1', 1)], T.ONE['clips'], 512) and sounds == {'Tone 1': T.beeps(440, 8)}
    print('ok', NAMES[7], '| same timeline and samples as test 1')


def used_only(f):
    """drop every mob and sound the timeline does not need"""
    comp, = f.content.toplevel()
    used, todo = set(), [comp]
    while todo:
        m = todo.pop()
        if m.mob_id not in used:
            used.add(m.mob_id)
            todo += [c.mob for c in clips_in(m)]
    for group in (f.content.mobs, f.content.essencedata):
        for key in [m.mob_id for m in group if m.mob_id not in used]:
            group.pop(key)


def no_picture(f):
    comp, = f.content.toplevel()
    comp['Slots'].value = [s for s in comp.slots if s.slot_id != 1]
    for no, s in enumerate(comp.slots, 1):
        s['SlotID'].value = no
    used_only(f)


def no_gain(f):
    comp, = f.content.toplevel()
    for s in comp.slots:
        if s.slot_id in PARTS:
            parts = list(s.segment.components)
            s.segment['Components'].value = [x['InputSegments'].value[0].copy(root=f) if type(x).__name__ == 'OperationGroup' else x
                                             for x in parts]


def frames_25(f):
    for m in f.content.mobs:
        for s in m.slots:
            if float(s.edit_rate) == 30:             # Premiere writes 300000000/10000000
                s.edit_rate = 25
            if type(s.segment).__name__ == 'Timecode':
                assert s.segment.fps == 30
                s.segment.fps = 25
        d = m.get('EssenceDescription')
        if d is not None and d.value.get('SampleRate') is not None and float(d.value['SampleRate'].value) == 30:
            d.value['SampleRate'].value = 25
    comp, = f.content.toplevel()
    for c in clips_in(comp):                    # the same place in the sound, now counted in 25 frames
        if c.mob.name.startswith('Tone'):
            c.start = c.start * 25 // 30


def new_id(form):
    r = lambda n: int.from_bytes(os.urandom(n), 'big')
    return aaf2.mobid.MobID(form % ((r(4), r(2)) if form == OLD_ID else (r(3), r(4), r(2))))


def premiere_sound(f, name, samples, kind='AIFC', all_of_it=True):
    """add_sound(), then every detail that Premiere writes differently"""
    master = T.add_sound(f, name, samples, kind)
    file = clips_in(master)[0].mob
    src = clips_in(file)[0].mob
    # names and the address of the sound file
    master.name, src.name = name + '.wav', 'Import' + name + '.wav'
    del file['Name']
    src.descriptor['Locator'].value[0]['URLString'].value = 'file:////Users/test/AAF%20Media/' + name.replace(' ', '%20') + '.wav'
    master.slot_at(1).name, file.slot_at(1).name = 'A Slot', 'Test'
    master['UserComments'].value = [f.create.TaggedValue(x, '') for x in ('Scene', 'Take')]
    if all_of_it:                               # IDs and numbers
        clips_in(file)[0].start = 2878752001
        a1, tc = src.slot_at(1), src.slot_at(2)
        a1.segment.length, a1['PhysicalTrackNumber'].value, tc.segment.length = 12947040, 0, 10368000
        data, = [e for e in f.content.essencedata if e.mob_id == file.mob_id]
        f.content.essencedata.pop(data.mob_id)
        for m, form in ((src, OLD_ID), (file, OLD_ID), (master, MASTER_ID)):
            f.content.mobs.pop(m.mob_id)
            m['MobID'].value = new_id(form)
            f.content.mobs.append(m)
        data['MobID'].value = file.mob_id
        f.content.essencedata.append(data)
        clips_in_all(master)[0]['SourceID'].value = file.mob_id
        clips_in_all(file)[0]['SourceID'].value = src.mob_id
    return master


def clips_in_all(m):
    return [x for x in kids(m) if type(x).__name__ == 'SourceClip']


def stereo(f, left, right):
    """turn the plain clips of sound 'left' into pairs, and mark their track as stereo"""
    f.metadict.classdefs_by_name['TimelineMobSlot'].register_propertydef(
        'TimelineMobAttributeList', '107f8331-1914-4234-b2c4-5a3eb755b7ca', None, '05060800-0000-0000-060e-2b3401040101', True)
    op = f.create.OperationDef(COMBINER, 'Audio Channel Combiner', 'Audio Channel Combiner')
    f.dictionary.register_def(op)
    op.media_kind, op.number_inputs = 'sound', 1
    op['IsTimeWarp'].value, op['OperationCategory'].value = False, 'OperationCategory_Effect'
    masters = {m.name: m for m in f.content.mobs if type(m).__name__ == 'MasterMob'}
    comp, = f.content.toplevel()
    for s in comp.slots:
        parts = [x for x in kids(s) if type(x).__name__ in ('SourceClip', 'Filler')]
        if not any(type(x).__name__ == 'SourceClip' and x.mob.name == left for x in parts):
            continue
        s['TimelineMobAttributeList'].value = [f.create.TaggedValue('_TRACK_FORMAT', 2)]
        new = []
        for x in parts:
            if type(x).__name__ == 'SourceClip':
                pair = f.create.OperationGroup(op, x.length, 'sound')
                pair['InputSegments'].value = [masters[n].create_source_clip(1, x.start, x.length, 'sound') for n in (left, right)]
                x = pair
            else:
                x = f.create.Filler('sound', x.length)
            new.append(x)
        s.segment['Components'].value = new


def sounds(eight, folder):
    tmp = tempfile.mkdtemp(prefix='aaf_tests2_')
    try:
        for no, name in SOUNDS.items():
            work, out = os.path.join(tmp, '%d.aaf' % no), os.path.join(folder, name + '.aaf')
            if no in (13, 14):
                shutil.copyfile(eight, work)
                with aaf2.open(work, 'rw', extensions=False) as f:
                    own_entries(f, lambda *a: premiere_sound(*a, all_of_it=no == 13), OLD_ID if no == 13 else None)
            else:
                with aaf2.open(work, 'w', sector_size=512, extensions=False) as f:
                    T.fixes(f)
                    T.fill(f, name, T.MANY if no == 15 else MUSIC, 'AIFC', premiere_sound)
                    if no == 16:
                        # the right side is not on the timeline yet, stereo() puts it there
                        stereo(f, 'Music L.wav', 'Music R.wav')
                    comp, = f.content.toplevel()
                    f.content.mobs.pop(comp.mob_id)
                    comp['MobID'].value = new_id(OLD_ID)
                    f.content.mobs.append(comp)
                T.close_header(work, 512)
            own_copy(work, out)
            print('written', os.path.basename(out), os.path.getsize(out), 'bytes')
    finally:
        shutil.rmtree(tmp)


def entry(m):
    """a sound with everything behind it, as plain values, without dates and IDs"""
    def plain(o):
        out = []
        for p in sorted(o.properties(), key=lambda p: p.name):
            k = type(p).__name__
            if p.name in ('MobID', 'SourceID', 'LastModified', 'CreationTime'):
                continue
            if k.startswith('StrongRef'):
                out.append((p.name, [plain(x) for x in ([p.value] if k == 'StrongRefProperty' else p.value)]))
            else:
                v = p.value
                out.append((p.name, str(v.auid) if hasattr(v, 'auid') else bytes(v) if p.name == 'Summary'
                            else float(v) if p.name in ('EditRate', 'SampleRate') else str(v)))
        return out
    file = clips_in(m)[0].mob
    return plain(m), plain(file), plain(clips_in(file)[0].mob), bytes(file.essence.open('r').read())


def hear(eight, folder):
    path = {no: os.path.join(folder, name + '.aaf') for no, name in SOUNDS.items()}
    masters = lambda f: {m.name: m for m in f.content.mobs if type(m).__name__ == 'MasterMob' and m.name.endswith('.wav')}
    a = simple(eight)
    for no in (13, 14):
        b = simple(path[no])
        assert b == dict(a, mobs=b['mobs']) and b['mobs'] == a['mobs'], SOUNDS[no]
    with aaf2.open(eight, 'r') as x, aaf2.open(path[13], 'r') as y:
        p, q = masters(x), masters(y)
        assert set(p) == set(q) and len(p) == 4
        for n in p:
            one, two = entry(p[n]), entry(q[n])
            if one != two:                      # Tone 3 has another start in Premiere's file
                diff = [(u, v) for k in range(3) for u, v in zip(one[k], two[k]) if u != v]
                assert one[3] == two[3] and len(diff) == 1 and '2946000001' in str(diff), (n, diff)
        print('ok', SOUNDS[13], '| sound entries equal to test 8 except IDs, dates and one start value')
    print('ok', SOUNDS[14], '| timeline and samples equal to test 8')
    tracks, clips, got, sector, kind = T.read_back(path[15])
    want = [(t, s + '.wav', *r) for t, s, *r in T.MANY['clips']]
    assert (tracks, sector) == ([(t, i) for i, t in enumerate(T.MANY['tracks'], 1)], 512)
    assert sorted(clips) == sorted(want), clips
    assert {k.replace('.wav', ''): v for k, v in got.items()} == {k: T.beeps(*v) for k, v in T.MANY['sounds'].items()}
    print('ok', SOUNDS[15], '|', len(clips), 'clips,', sum(map(len, got.values())), 'samples equal')
    with aaf2.open(path[16], 'r') as f:
        comp, = f.content.toplevel()
        out, checked = [], 0
        for s in comp.slots:
            mark = s.get('TimelineMobAttributeList')
            at = 0
            for x in getattr(s.segment, 'components', []):
                pair = x['InputSegments'].value if type(x).__name__ == 'OperationGroup' else [x] if type(x).__name__ == 'SourceClip' else []
                assert len(pair) != 2 or str(x.operation.auid) == COMBINER
                for c in pair:
                    out.append((s.name, bool(mark) and [(t.name, t.value) for t in mark.value], c.mob.name, at, c.length, c.start))
                    data = T.samples_of(clips_in(c.mob)[0].mob.essence.open('r').read(), 'AIFCDescriptor')
                    assert data == T.beeps(*MUSIC['sounds'][c.mob.name[:-4]])
                    checked += len(data)
                at += x.length
        two = [('_TRACK_FORMAT', 2)]
        assert out == [('MUS S1', two, 'Music L.wav', 50, 100, 25), ('MUS S1', two, 'Music R.wav', 50, 100, 25),
                       ('FX 1m ', False, 'Effect.wav', 200, 75, 50)], out
    print('ok', SOUNDS[16], '| one stereo clip, one mono clip,', checked, 'samples equal')
    for p in path.values():                     # every ID once, also in the 8 bytes Pro Tools keeps
        with aaf2.open(p, 'r') as f:
            ids = [str(m.mob_id) for m in f.content.mobs]
            assert len({i[-17:] for i in ids}) == len(ids) == len(set(ids))


def own_entries(f, add=None, form=None):
    comp, = f.content.toplevel()
    fps, T.FPS, new = T.FPS, FPS, {}
    try:
        for c in clips_in(comp):
            old = c.mob
            if not old.name.startswith('Tone'):
                continue
            if old.mob_id not in new:
                samples = T.samples_of(clips_in(old)[0].mob.essence.open('r').read(), 'AIFCDescriptor')
                new[old.mob_id] = (add or T.add_sound)(f, old.name[:-4], samples, 'AIFC')
            c['SourceID'].value = new[old.mob_id].mob_id
    finally:
        T.FPS = fps
    f.content.mobs.pop(comp.mob_id)
    comp['MobID'].value = new_id(form) if form else aaf2.mobid.MobID.new()
    f.content.mobs.append(comp)
    used_only(f)


def split(eight, folder):
    os.makedirs(folder, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix='aaf_tests2_')
    try:
        for no, change in ((9, no_picture), (10, no_gain), (11, frames_25), (12, own_entries)):
            work, out = os.path.join(tmp, '%d.aaf' % no), os.path.join(folder, SPLIT[no] + '.aaf')
            shutil.copyfile(eight, work)
            with aaf2.open(work, 'rw', extensions=False) as f:
                change(f)
            own_copy(work, out)
            print('written', os.path.basename(out), os.path.getsize(out), 'bytes')
    finally:
        shutil.rmtree(tmp)


def simple(path):
    """what is on the sound tracks, read from the file alone, for any of the tests"""
    out = {'clips': [], 'tracks': [], 'picture': 0, 'sounds': {}}
    with open(path, 'rb') as h:
        assert struct.unpack_from('<H', h.read(48), 26)[0] == 3
    with aaf2.open(path, 'r') as f:
        comp, = f.content.toplevel()
        out['mobs'] = len(list(f.content.mobs))
        out['fps'], = {float(s.edit_rate) for s in comp.slots}
        for s in comp.slots:
            kind = type(s.segment).__name__
            if kind == 'Timecode':
                assert s.segment.fps == out['fps'] and s.segment.start == 0
            elif kind == 'NestedScope':
                out['picture'] += 1
            else:
                out['tracks'].append((s.slot_id, s.name, s['PhysicalTrackNumber'].value))
                at = 0
                for x in s.segment.components:
                    group = type(x).__name__ == 'OperationGroup'
                    c = x['InputSegments'].value[0] if group else x
                    if type(c).__name__ == 'SourceClip':
                        gain = [(str(p.time), float(p.value)) for v in x['Parameters'].value for p in v['PointList'].value] if group else None
                        inner = clips_in(c.mob)[0]
                        name = c.mob.name.replace('.wav', '')
                        data = T.samples_of(inner.mob.essence.open('r').read(), 'AIFCDescriptor')
                        assert inner.length == len(data) == inner.mob.descriptor['Length'].value
                        assert (c.start + c.length) * RATE / out['fps'] <= len(data)
                        assert clips_in(inner.mob)[0].mob.descriptor['Locator'].value
                        out['sounds'][name] = data
                        out['clips'].append((s['PhysicalTrackNumber'].value, name, at, c.length, c.start, gain))
                    at += x.length
                assert at == s.segment.length == END
    return out


def look(eight, folder):
    a = simple(eight)
    assert (a['fps'], a['picture'], len(a['clips']), len(a['sounds'])) == (30, 1, 4, 4), a
    for name, got in a['sounds'].items():
        assert got == T.beeps(PITCH[int(name[5:]) - 1], len(got) // RATE), name
    for no, name in SPLIT.items():
        b = simple(os.path.join(folder, name + '.aaf'))
        want = dict(a)
        if no == 9:
            want.update(picture=0, tracks=[(i - 1, n, t) for i, n, t in a['tracks']], mobs=b['mobs'])
            assert b['mobs'] < a['mobs']
        if no == 10:
            want['clips'] = [c[:5] + (None,) for c in a['clips']]
        if no == 11:
            want.update(fps=25, clips=[c[:4] + (c[4] * 25 // 30, c[5]) for c in a['clips']])
        assert b == want, name
        print('ok', name, '|', len(b['clips']), 'clips', sum(map(len, b['sounds'].values())), 'samples equal to test 8, one change')


if __name__ == '__main__':
    {'make': make, 'check': check, 'split': split, 'look': look, 'sounds': sounds, 'hear': hear}[sys.argv[1]](*sys.argv[2:])
