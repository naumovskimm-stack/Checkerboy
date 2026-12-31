"""Opens an OMF that has its sound inside ("embedded"): takes the sound out again.

sound_inside(path) -> True when there is sound inside the OMF
unpack(src, folder, say=None) -> (new OMF, folder with its sound files)
    src      an OMF with sound inside, from a video editor or from embed(). Only read.
    folder   an empty folder, or one that is not there yet. In it come a small OMF with the same name as src, that plays outside files,
             and a folder "Audio Files" with those files.
    say      say(done, total) is called with a number of bytes, for a loading bar
Both raise OmfError with a plain message when something does not fit; then folder is as empty as before.

The files are the bytes that are inside the OMF, nothing is converted: AIFF-C (class AIFC) or WAVE (class WAVE).
Clips, ids, times, fades, gain and names stay the same. Only this changes in the OMF: the sound goes, and every recording says which file it plays.

Names. Premiere leaves the names of outside files in the OMF, also when the sound is inside. Those names are used. An OMF from embed() has none, so
the name of the recording is used. Characters that Windows or Pro Tools do not take go out, the end becomes .aif or .wav to fit what is
in the file, and two recordings never get the same file.
Sound inside goes before a file with the same name outside. A recording without sound inside must have its file in "Audio Files" beside src, or beside src
itself; that file is copied, so that everything is in one folder.

Checked with one real embedded OMF from Premiere (54 recordings, 0.9 GB) and with files from embed(). Embedded OMFs from other programs (Avid, Resolve) were not there to try.
Kinds of sound that are not known (Sound Designer II for example) are refused."""
import mmap, os, shutil, struct
from omf_container import toc, write
from safe_names import safe
from timeline import OmfError, _Omf, _read, _some

KINDS = {'AIFC': ('AIFC:AudioData', '.aif'), 'WAVE': ('WAVE:AudioData', '.wav')}
PICTURES = ('TIFF', 'JPEG', 'RGBA', 'CDCI', 'MPEG', 'IDAT')      # video inside is not needed
SOUND_ENDS = ('.wav', '.wave', '.bwf', '.aif', '.aiff', '.aifc', '.mp3', '.m4a')
RESERVED = {'con', 'prn', 'aux', 'nul', *('com%d' % i for i in range(1, 10)), *('lpt%d' % i for i in range(1, 10))}
BLOCK = 1 << 22
FAULT = 'The sound of this OMF was taken out, but the result did not pass its own check, so it is not used. This is a fault in the program.'


class _Without:
    """The bytes of a file, but every piece that starts at one of these places is empty. So the sound never goes into the memory."""
    def __init__(self, data, places): self.data = data; self.places = places
    def __getitem__(self, s): return b'' if s.start in self.places else self.data[s]


def _open(path, data):
    """-> _Omf without the sound, {object: [(place, length), ...]} of the sound"""
    try:
        lines = toc(data)[0]; ends = {b'omfi:' + v[0].lower().encode() for v in KINDS.values()}
        ours = {x[0] for x in lines if x[3] == 'o' and x[1] < 65536 and x[5] < 64 and data[x[4]:x[4] + x[5]].rstrip(b'\0').lower() in ends}
    except Exception as e: raise OmfError('This is not an OMF file that can be read: %s (%s)' % (path, e))
    sound = {}
    for ob, pr, _, kind, at, n, _, _ in lines:
        if kind in ('o', 'oc') and ob != 1 and at + n > len(data): raise OmfError('This OMF is not complete, its end is missing. Please copy or export it again: %s' % path)
        if pr in ours and kind in ('o', 'oc') and n: sound.setdefault(ob, []).append((at, n))
    return _Omf(path, _Without(data, {at for x in sound.values() for at, _ in x})), sound


def _media(o): return o.refs(1, 'HEAD:MediaData') if o.key(1, 'HEAD:MediaData') else []


def _map(f):
    try: return mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
    except ValueError: raise OmfError('This file is empty: %s' % f.name)


def sound_inside(path):
    with open(path, 'rb') as f, _map(f) as data:
        o, _ = _open(path, data); return any(o.cls(x) not in PICTURES for x in _media(o))


def _name(text, end, taken):
    """A file name that Windows and Pro Tools take, with the right end, that is not taken yet"""
    text = text.replace('\\', '/').rstrip('/').split('/')[-1]; stem, old = os.path.splitext(text)
    if old.lower() not in SOUND_ENDS: stem = text
    elif old.lower() in (('.aif', '.aiff', '.aifc') if end == '.aif' else ('.wav', '.wave', '.bwf')): end = old
    stem = ''.join(c for c in safe(stem) if c >= ' ').strip(' .')[:120].strip(' .') or 'Sound'
    if stem.split('.')[0].strip().lower() in RESERVED: stem = '_' + stem
    name = stem + end; i = 1
    while name.lower() in taken: i += 1; name = '%s (%d)%s' % (stem, i, end)
    taken.add(name.lower()); return name


def _define(o, name, like):
    """The number of a property or type; it is added to the OMF when it is not there."""
    if name not in o.prop:
        (k, (b, r)), = o.F[o.prop[like]].items(); i = o.add({k: ((b'' if name.startswith('omfi:') else b'OMFI:') + name.encode() + b'\0', r)}); o.name[i] = name; o.prop[name] = i
    return o.prop[name]


def _play(o, mob, name):
    """The recording plays this outside file from now on."""
    desc = o.ref(mob, 'SMOB:MediaDescription'); locs = o.refs(desc, 'MDES:Locator') if o.key(desc, 'MDES:Locator') else []; text = name.encode('ascii') + b'\0'
    own = next((x for x in locs if o.key(x, 'MACL:FileName')), None)
    if own is None:
        string = o.key(mob, 'MOBJ:Name')[1]; loc = {o.key(mob, 'OOBJ:ObjClass'): (b'MACL', None), (_define(o, 'MACL:FileName', 'OOBJ:ObjClass'), string): (text, None)}
        if 'MACL:VName' in o.prop: loc[o.prop['MACL:VName'], string] = (b'M-2\0\0', None)          # these two as Premiere writes them
        if 'MACL:DirID' in o.prop and 'omfi:Int32' in o.prop: loc[o.prop['MACL:DirID'], o.prop['omfi:Int32']] = (b'\xf5\2\0\0', None)
        own = o.add(loc)
    o.set(own, 'MACL:FileName', text); o.set(mob, 'MOBJ:Name', text)
    if locs != [own]:
        k = o.key(desc, 'MDES:Locator')
        if k: del o.F[o.F[desc].pop(k)[1]]
        o.F[desc][_define(o, 'MDES:Locator', 'OOBJ:ObjClass'), o.key(1, 'HEAD:Mobs')[1]] = (b'', None); o.set_refs(desc, 'MDES:Locator', [own])
        for x in locs:
            if x != own: o.drop(x)
    o.set(desc, 'MDFL:IsOMFI', b'\1')          # Premiere writes 1 when the files are outside, and 0 when they are inside


def _outside(src, name):
    here = os.path.dirname(os.path.abspath(src))
    return next((p for p in (os.path.join(here, 'Audio Files', name), os.path.join(here, name)) if os.path.isfile(p)), None)


def _pieces(data, sound):
    for at, n in sound:
        for p in range(at, at + n, BLOCK): yield data[p:min(p + BLOCK, at + n)]


def _file(path):
    with open(path, 'rb') as f:
        while d := f.read(BLOCK): yield d


def _put(path, pieces, count):
    """Writes a file and reads it again."""
    with open(path, 'xb') as f:
        for d in pieces(): f.write(d); count(len(d))
    with open(path, 'rb') as f:
        for d in pieces():
            if f.read(len(d)) != d: raise OmfError(FAULT)
            count(len(d))
        if f.read(1): raise OmfError(FAULT)


def _plan(o, src, data, sound):
    """Makes o play outside files. -> {file name: (function that gives the bytes, how many)}"""
    recording = {i: m for m, i in o.mobs.items()}; inside = {}; used = o.below([o.timeline])
    for x in _media(o):
        kind = o.cls(x); mob = o.mobs.get(o.get(x, 'MDAT:MobID'))
        if kind in PICTURES or mob is None or mob in inside: continue
        if kind not in KINDS:
            if mob in used: raise OmfError('The sound inside this OMF is of a kind that is not known yet (%s).' % kind)
            continue
        places = sound.get(x, []); head = b''.join(data[at:at + min(n, 12)] for at, n in places[:12])[:12]
        if not (head[:4] == b'FORM' and head[8:] in (b'AIFF', b'AIFC') if kind == 'AIFC' else head[:4] == b'RIFF' and head[8:] == b'WAVE'):
            if mob in used: raise OmfError('The sound of recording "%s" inside this OMF is empty or of a kind that is not known.' % (o.text(mob, 'MOBJ:Name') if o.key(mob, 'MOBJ:Name') else '?'))
            continue
        inside[mob] = places, KINDS[kind][1]
    if not inside: raise OmfError('There is no sound inside this OMF.')
    names = o.wavs(); files = {}; taken = set(); lost = []; old = {}
    for m, w in names.items():
        if m in inside or m not in used or w in old: continue
        p = _outside(src, w)
        if not p: lost.append(w); continue
        old[w] = p; taken.add(w.lower()); files[w] = (lambda p=p: _file(p)), os.path.getsize(p)
    if lost := sorted(set(lost)): raise OmfError('The sound of %d recordings is not inside this OMF, and their files are not beside it: %s' % (len(lost), _some(lost)))
    for m, (places, end) in inside.items():
        if o.key(m, 'SMOB:MediaDescription') is None or o.key(m, 'MOBJ:Name') is None: raise OmfError('A recording in this OMF is described in a way that is not known yet.')
        name = _name(names.get(m) or o.text(m, 'MOBJ:Name'), end, taken); _play(o, m, name); files[name] = (lambda places=places: _pieces(data, places)), sum(n for _, n in places)
    k = o.key(1, 'HEAD:MediaData')
    for x in _media(o): o.drop(x)
    del o.F[o.F[1].pop(k)[1]]
    if any(x not in o.F for i in o.F if i not in o.name for x in o.links(i)): raise OmfError('This OMF is built in a way that is not known yet, so its sound cannot be taken out.')
    return files


def unpack(src, folder, say=None):
    new = os.path.join(folder, os.path.basename(src)); audio = os.path.join(folder, 'Audio Files'); there = os.path.isdir(folder)
    if there and os.listdir(folder): raise OmfError('This folder is not empty: %s' % folder)
    with open(src, 'rb') as f, _map(f) as data:
        o, sound = _open(src, data); files = _plan(o, src, data, sound); clips = _read(o)[0]
        total = sum(n for _, n in files.values()); need = total + 2 * sum(len(v[0]) + 40 for x in o.F.values() for v in x.values()) + 1_000_000; home = os.path.abspath(folder)
        while not os.path.isdir(home): home = os.path.dirname(home)
        if (free := shutil.disk_usage(home).free) < need: raise OmfError('There is not enough free space on the disk %s to open this embedded OMF: it needs %.1f GB and %.1f GB is free.' % (os.path.splitdrive(home)[0], need / 1e9, free / 1e9))
        done = 0
        def count(n):
            nonlocal done
            done += n
            if say: say(min(done, 2 * total), 2 * total)
        try:
            os.makedirs(audio)
            for name, (pieces, _) in files.items(): _put(os.path.join(audio, name), pieces, count)
            write(new, o.F); again = _Omf(new)
            if {i: x for i, x in again.F.items() if i != 1} != {i: x for i, x in o.F.items() if i != 1} or _read(again)[0] != clips or not {c.wav for c in clips} <= set(files): raise OmfError(FAULT)
        except BaseException:
            shutil.rmtree(audio, True)
            if os.path.exists(new): os.remove(new)
            if not there and os.path.isdir(folder): os.rmdir(folder)
            raise
    return new, audio
