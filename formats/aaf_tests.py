"""Make and check the small test AAFs (sound inside) that the user tries in Pro Tools.

    python aaf_tests.py make  "<folder>"     writes 4 files with self-made beeps
    python aaf_tests.py check "<folder>"     reads them back and compares everything

This is NOT the AAF writer of the app. It only finds out which kind of AAF Pro Tools opens.
Needs vendor/pyaaf2 1.7.1 (MIT). The vendor files are not changed, see fixes() in aaf_writer.py and close_header().
"""
import array
import io
import math
import os
import struct
import sys
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(HERE, 'vendor'))
import aaf2                                                             # noqa: E402
from aaf2.auid import AUID                                              # noqa: E402
from aaf_writer import CONTAINER_AAF, STRING, fixes                     # noqa: E402

RATE, FPS = 48000, 25
SPF = RATE // FPS                                                       # samples in one frame
CODEC = {'AIFC': AUID('4b1c1a45-03f2-11d4-80fb-006008143e6f'),
         'WAVE': AUID('820f09b1-eb9b-11d2-809f-006008143e6f')}

# sounds: name -> (pitch, seconds). clips: (track, sound, start on the timeline, length, start in the sound), frames
ONE = {'sounds': {'Tone 1': (440, 8)}, 'clips': [('Dx 1', 'Tone 1', 50, 100, 25)], 'tracks': ['Dx 1']}
MANY = {'sounds': {'Tone 1': (440, 8), 'Tone 2': (660, 8), 'Tone 3': (880, 8), 'Tone 4': (330, 8)},
        'clips': [('Dx 1', 'Tone 1', 50, 100, 25), ('Dx 2', 'Tone 2', 125, 75, 50), ('Dx 1', 'Tone 1', 200, 50, 130),
                  ('Phone 1', 'Tone 3', 250, 50, 10), ('AX A M1', 'Tone 4', 0, 150, 40)],
        'tracks': ['Dx 1', 'Dx 2', 'Phone 1', 'AX A M1']}
TESTS = {                                       # file name: content, sector size, how the sound is stored
    'AAF test 1 one clip': (ONE, 512, 'AIFC'),
    'AAF test 2 big file type': (ONE, 4096, 'AIFC'),
    'AAF test 3 wav sound': (ONE, 512, 'WAVE'),
    'AAF test 4 more tracks': (MANY, 512, 'AIFC'),
}


def beeps(pitch, seconds):
    """24 bit mono samples: half a second tone, half a second silence, a little louder each time."""
    out = []
    for i in range(seconds * RATE):
        s, k = divmod(i, RATE)
        edge = min(1, k / 480, (RATE // 2 - k) / 480)
        out.append(round(700000 * (1 + s * .2) * edge * math.sin(2 * math.pi * pitch * i / RATE))
                   if k < RATE // 2 else 0)
    return out


def pcm(samples, order):
    return b''.join(v.to_bytes(3, order, signed=True) for v in samples)


def sound_file(samples, kind):
    """(whole sound file, only its header for the Summary property)"""
    n = len(samples)
    if kind == 'WAVE':
        fmt = b'fmt ' + struct.pack('<IHHIIHH', 16, 1, 1, RATE, RATE * 3, 3, 24)
        data = pcm(samples, 'little')
        return (b'RIFF' + struct.pack('<I', 4 + len(fmt) + 8 + len(data)) + b'WAVE' + fmt
                + b'data' + struct.pack('<I', len(data)) + data,
                b'RIFF' + struct.pack('<I', 4 + len(fmt)) + b'WAVE' + fmt)

    def comm(frames):                           # same bytes as in Premiere's AAF, 48000 as 80 bit float
        body = struct.pack('>hIh', 1, frames, 24) + bytes.fromhex('400ebb80000000000000') + b'NONE\x0eNot Compressed\0'
        return b'COMM' + struct.pack('>I', len(body)) + body
    data = pcm(samples, 'big')
    body = b'AIFC' + comm(n) + b'SSND' + struct.pack('>III', len(data) + 8, 0, 0) + data
    head = b'AIFC' + comm(0)
    return b'FORM' + struct.pack('>I', len(body)) + body, b'FORM' + struct.pack('>I', len(head)) + head


def close_header(path, sector):
    """pyaaf2 marks a 512 byte file as version 4. That is not allowed, Windows itself refuses it."""
    if sector == 512:
        with open(path, 'r+b') as f:
            f.seek(26); f.write(struct.pack('<H', 3))
            f.seek(40); f.write(struct.pack('<I', 0))


def codec(f, kind):
    cls = {'AIFC': 'AIFCDescriptor', 'WAVE': 'WAVEDescriptor'}[kind]
    for c in f.dictionary['CodecDefinitions'].value if f.dictionary.get('CodecDefinitions') else []:
        if c.auid == CODEC[kind]:
            return c
    c = f.create.CodecDef(f.dictionary, CODEC[kind], kind + ' Codec', 'Handles RIFF %s data.' % kind, cls, ['DataDef_Sound'])
    f.dictionary.register_def(c)
    return c


def add_sound(f, name, samples, kind):
    n = len(samples)
    whole, head = sound_file(samples, kind)
    # where the sound came from (the protocol wants a source behind every file)
    src = f.create.SourceMob(name)
    f.content.mobs.append(src)
    src.descriptor = f.create.ImportDescriptor()
    loc = f.create.NetworkLocator()
    loc['URLString'].value = 'file:///AAF%20test/' + urllib.parse.quote(name) + '.wav'
    src.descriptor['Locator'].value = [loc]
    s = src.create_empty_slot(RATE, 'sound')
    s.name, s.segment.length = 'A1', n
    s['PhysicalTrackNumber'].value = 1
    tc = src.create_timecode_slot(FPS, FPS, length=FPS * 86400)
    tc.name = 'TC1'
    tc['PhysicalTrackNumber'].value = 1
    # the sound itself
    phys = f.create.SourceMob(name)
    f.content.mobs.append(phys)
    ess, slot = phys.create_essence(RATE, 'sound')
    slot.name = 'A1'
    slot['PhysicalTrackNumber'].value = 1
    slot.segment = src.create_source_clip(s.slot_id, 0, n, 'sound')
    d = getattr(f.create, 'AIFCDescriptor' if kind == 'AIFC' else 'WAVEDescriptor')()
    phys.descriptor = d
    d['SampleRate'].value, d['Length'].value = RATE, n
    d['ContainerFormat'].value = next(c for c in f.dictionary['ContainerDefinitions'].value if c.auid == CONTAINER_AAF)
    d['CodecDefinition'].value = codec(f, kind)
    d['Summary'].value = bytearray(head)
    ess.open('w').write(whole)
    # the clip name Pro Tools shows
    master = f.create.MasterMob(name)
    f.content.mobs.append(master)
    m = master.create_timeline_slot(RATE)
    m.name = 'A1'
    m.segment = f.create.Sequence('sound', n)
    m.segment.components.append(phys.create_source_clip(1, 0, n, 'sound'))
    return master


def fill(f, name, content, kind, add=add_sound):
    """put the sounds and the timeline into an empty file"""
    end = max(c[2] + c[3] for c in content['clips'])
    masters = {n: add(f, n, beeps(*v), kind) for n, v in content['sounds'].items()}
    comp = f.create.CompositionMob(name)
    comp.usage = 'Usage_TopLevel'
    f.content.mobs.append(comp)
    for no, track in enumerate(content['tracks'], 1):
        slot = comp.create_timeline_slot(FPS)
        slot.name = track
        slot['PhysicalTrackNumber'].value = no
        seq = slot.segment = f.create.Sequence('sound', end)
        at = 0
        for _, sound, start, length, inside in sorted((c for c in content['clips'] if c[0] == track),
                                                      key=lambda c: c[2]):
            if start > at:
                seq.components.append(f.create.Filler('sound', start - at))
            seq.components.append(masters[sound].create_source_clip(1, inside, length, 'sound'))
            # master slot counts samples, this start counts frames of the track (as Premiere does)
            at = start + length
        if at < end:
            seq.components.append(f.create.Filler('sound', end - at))
    tc = comp.create_timeline_slot(FPS)
    tc.segment = f.create.Timecode(FPS, length=end)
    tc.name = 'TC1'
    tc['PhysicalTrackNumber'].value = 1


def build(path, content, sector, kind):
    with aaf2.open(path, 'w', sector_size=sector, extensions=False) as f:
        fixes(f)
        fill(f, os.path.splitext(os.path.basename(path))[0], content, kind)
    close_header(path, sector)


def read_back(path):
    """tracks [(name, number)], clips as in TESTS, {sound: samples}, all from the file alone"""
    tracks, clips, sounds = [], [], {}
    with open(path, 'rb') as h:
        head = h.read(48)
    sector = 1 << struct.unpack_from('<H', head, 30)[0]
    version = struct.unpack_from('<H', head, 26)[0]
    assert (sector, version) in ((512, 3), (4096, 4)), (sector, version)
    with aaf2.open(path, 'r') as f:
        comp, = f.content.toplevel()
        timecode = []
        for slot in comp.slots:
            assert slot.edit_rate == FPS
            if type(slot.segment).__name__ == 'Timecode':
                timecode.append((slot.name, slot.segment.fps, slot.segment.start, slot.segment.drop))
                continue
            tracks.append((slot.name, slot['PhysicalTrackNumber'].value))
            at = 0
            for c in slot.segment.components:
                if type(c).__name__ == 'SourceClip':
                    master = c.mob
                    clips.append((slot.name, master.name, at, c.length, c.start))
                    inner, = master.slot_at(1).segment.components
                    phys = inner.mob
                    assert inner.start == 0 and master.slot_at(1).edit_rate == RATE
                    data = phys.essence.open('r').read()
                    kind = type(phys.descriptor).__name__
                    sounds[master.name] = samples_of(data, kind)
                    assert phys.descriptor['Length'].value == len(sounds[master.name]) == inner.length
                    assert phys.slot_at(1).segment.mob is not None
                    assert (c.start + c.length) * SPF <= inner.length
                else:
                    assert type(c).__name__ == 'Filler'
                at += c.length
            assert at == slot.segment.length
        assert timecode == [('TC1', FPS, 0, False)], timecode
    return tracks, clips, sounds, sector, kind


def samples_of(data, kind):
    """decode on its own, by walking the chunks"""
    big = kind == 'AIFCDescriptor'
    assert data[:4] == (b'FORM' if big else b'RIFF') and data[8:12] == (b'AIFC' if big else b'WAVE')
    end = '>' if big else '<'
    assert struct.unpack_from(end + 'I', data, 4)[0] == len(data) - 8
    at, sound = 12, None
    while at < len(data):
        tag, size = data[at:at + 4], struct.unpack_from(end + 'I', data, at + 4)[0]
        if tag in (b'SSND', b'data'):
            sound = data[at + (16 if big else 8):at + 8 + size]
        at += 8 + size + (size & 1)
    padded = bytearray(len(sound) // 3 * 4)
    for i in range(3):
        padded[(3 - i if big else i + 1)::4] = sound[i::3]
    out = array.array('i', bytes(padded))
    return [v >> 8 for v in out]


def make(folder):
    os.makedirs(folder, exist_ok=True)
    for name, args in TESTS.items():
        path = os.path.join(folder, name + '.aaf')
        build(path, *args)
        print('written', name, os.path.getsize(path), 'bytes')


def check(folder):
    for name, (content, sector, kind) in TESTS.items():
        tracks, clips, sounds, s, k = read_back(os.path.join(folder, name + '.aaf'))
        assert s == sector and k == kind + 'Descriptor'
        assert tracks == [(t, i) for i, t in enumerate(content['tracks'], 1)], tracks
        assert sorted(clips) == sorted(content['clips']), clips
        assert set(sounds) == set(content['sounds'])
        for n, v in content['sounds'].items():
            assert sounds[n] == beeps(*v), n
        print('ok', name, '|', len(tracks), 'tracks', len(clips), 'clips', sum(map(len, sounds.values())), 'samples equal')


if __name__ == '__main__':
    {'make': make, 'check': check}[sys.argv[1]](sys.argv[2])
