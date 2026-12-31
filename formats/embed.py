"""Puts the sound of an OMF inside the OMF ("embedded"), so that it needs no folder with audio files beside it.

embed(src, audio_folder, out, handle=None, limit=LIMIT, say=None, copies=None, apart=False) -> list of the files that were written
    src           an OMF with its audio files outside, for example one from write_sorted. Only read.
    audio_folder  the folder with its audio files, WAV or AIFF, also mixed. Only read.
    out           the new OMF. When everything together is over the limit, whole tracks go to several files, with
                  "1 of 3" and so on after the name; X_L and X_R stay together. All of them start at the same place.
    handle        samples to keep before and after the used part of a recording. None = keep every recording complete.
                  When several clips play one recording, everything from the first to the last used sample stays.
    say           say(done, total) is called with a number of bytes, for a loading bar
    copies        {file name in the OMF: full path} for files that are not in audio_folder, as use_copies returns it. It goes before the folder.
    apart         for short clips in long recordings (CHECK tracks), only together with handle: used parts of a recording that do not touch, handles
                  included, become recordings of their own, each with only its own sound, its own number and its own time stamp. The names stay.
Raises OmfError with a plain message when something does not fit; then no file is written.

How it is stored (OMF Interchange Specification 2.1, classes WAVE, WAVD, HEAD): every recording (SMOB) gets a WAVE object with
the same MobID and a complete RIFF WAVE in it, and HEAD:MediaData lists them. The locator (name of the outside file) goes, so
that a program can only take the sound inside. The name stays as the name of the recording.
In the WAVE: fmt, data, and bext with its time stamp. Other chunks (Premiere's own data) stay out.
AIFF files (AIFF, and AIFF-C without compression) also go in as WAVE: the same sample values, only the order of the bytes in a
sample turns around, and their description (AIFD) becomes the one of a WAVE (WAVD). The specification also allows AIFF-C inside
(class AIFC), but WAVE is the way that Pro Tools already took from us, and so every recording in a file is stored the same way.
The kind is read from the file itself, not from its name. The recording keeps its name, also when it ends with .aif.
handle: the start inside the recording moves, the time stamps move the same way, so every clip still plays the same samples.
A file that is up to a second too short for its clip gets silence at its end, as in the timeline.

Pro Tools took two small embedded files made from WAV (User, 27 Dec 2026). NOT tried: a full size file, and sound from AIFF. The limit of 2 GB comes from users' reports, not from Avid.
NOT tried there either: apart."""
import hashlib, mmap, os, shutil, struct, tempfile
from collections import defaultdict
from typing import NamedTuple
from omf_container import load, toc, write
from timeline import OmfError, _Omf, _read, _some, write_sorted

LIMIT = 2_000_000_000
BLOCK = 1 << 22


class _Sound(NamedTuple):
    """One recording: samples a to b of a WAV or AIFF. fmt is that of the WAVE inside the OMF. b can be past the end of the file (silence)."""
    path: str
    fmt: bytes
    bext: bytes
    at: int                        # place of the first sample in the file, in bytes
    n: int                         # samples in the file
    a: int
    b: int
    turn: bool = False             # the file has the highest byte of a sample first (AIFF)

    @property
    def frame(self): return struct.unpack_from('<H', self.fmt, 12)[0]
    @property
    def head(self):
        size = (self.b - self.a) * self.frame
        return b'RIFF' + struct.pack('<I', 36 + size + len(self.tail)) + b'WAVEfmt ' + struct.pack('<I', 16) + self.fmt + b'data' + struct.pack('<I', size)
    @property
    def tail(self):
        pad = bytes((self.b - self.a) * self.frame % 2); x = self.bext
        if not x: return pad
        if len(x) >= 346: x = x[:338] + struct.pack('<Q', struct.unpack_from('<Q', x, 338)[0] + self.a) + x[346:]      # time stamp of the first sample
        return pad + b'bext' + struct.pack('<I', len(x)) + x + bytes(len(x) % 2)
    @property
    def size(self): return 44 + (self.b - self.a) * self.frame + len(self.tail)

    def parts(self):
        yield self.head
        end = min(self.b, self.n); left = max(0, end - self.a) * self.frame
        with open(self.path, 'rb') as f:
            f.seek(self.at + self.a * self.frame)
            while left:
                want = min(BLOCK - BLOCK % self.frame, left); d = f.read(want); left -= len(d)      # always whole samples
                if len(d) != want: raise OmfError('This audio file cannot be read to its end: %s' % self.path)
                yield _turn(d, self.frame) if self.turn else d
        yield bytes((self.b - max(end, self.a)) * self.frame) + self.tail


def _turn(d, frame):
    """The other order of the bytes in every sample."""
    out = bytearray(d)
    for i in range(frame): out[i::frame] = d[frame - 1 - i::frame]
    return bytes(out)


def _file(path, rate):
    """-> _Sound of a complete WAV or AIFF"""
    with open(path, 'rb') as f: h = f.read(12)
    return (_aiff if h[:4] == b'FORM' and h[8:] in (b'AIFF', b'AIFC') else _wav)(path, rate)


def _aiff(path, rate):
    comm = data = None
    with open(path, 'rb') as f:
        size = os.fstat(f.fileno()).st_size; packed = f.read(12)[8:] == b'AIFC'
        while len(c := f.read(8)) == 8:
            n = struct.unpack('>I', c[4:])[0]; at = f.tell()
            if c[:4] == b'COMM': comm = f.read(min(n, 22))
            elif c[:4] == b'SSND' and len(x := f.read(8)) == 8: skip = 8 + struct.unpack('>I', x[:4])[0]; data = at + skip, min(n, size - at) - skip
            f.seek(at + n + n % 2)
    if not comm or not data or len(comm) < (22 if packed else 18) or data[1] < 0: raise OmfError('This is not a WAV or AIFF file that can be read: %s' % path)
    channels, frames, bits, power, number = struct.unpack('>hIhHQ', comm[:18]); kind = comm[18:22] if packed else b'NONE'; frame = bits // 8
    if kind not in (b'NONE', b'sowt'): raise OmfError('This AIFF file is compressed or of a kind that is not known, so it cannot go inside an OMF: %s' % path)
    if channels != 1 or bits not in (16, 24): raise OmfError('Only mono WAV or AIFF files with 16 or 24 bits can go inside an OMF: %s' % path)
    hz = number * 2.0 ** (power - 16446) if power < 16446 else 0      # stored as a number of 80 bits
    if hz != rate: raise OmfError('This audio file has another sample rate than the OMF (%d instead of %d): %s' % (hz, rate, path))
    n = min(frames, data[1] // frame)
    return _Sound(path, struct.pack('<HHIIHH', 1, 1, rate, rate * frame, frame, bits), b'', data[0], n, 0, n, kind == b'NONE')


def _wav(path, rate):
    fmt = data = None; bext = b''
    with open(path, 'rb') as f:
        size = os.fstat(f.fileno()).st_size; h = f.read(12)
        while h[:4] == b'RIFF' and h[8:] == b'WAVE' and len(c := f.read(8)) == 8:
            n = struct.unpack('<I', c[4:])[0]; at = f.tell()
            if c[:4] == b'fmt ': fmt = f.read(16)
            elif c[:4] == b'bext': bext = f.read(n)
            elif c[:4] == b'data': data = at, min(n, size - at)
            f.seek(at + n + n % 2)
    if not data or not fmt or len(fmt) < 16: raise OmfError('This is not a WAV or AIFF file that can be read: %s' % path)
    kind, channels, hz, _, frame, bits = struct.unpack('<HHIIHH', fmt)
    if (kind, channels) != (1, 1) or bits not in (16, 24) or frame != bits // 8: raise OmfError('Only mono WAV or AIFF files with 16 or 24 bits can go inside an OMF: %s' % path)
    if hz != rate: raise OmfError('This audio file has another sample rate than the OMF (%d instead of %d): %s' % (hz, rate, path))
    return _Sound(path, fmt, bext, data[0], data[1] // frame, 0, data[1] // frame)


def joined(spans, before, after):
    """[(first, last, anything)] in samples of one recording -> lists of those whose parts touch or overlap, with so many samples before and after each"""
    out = []; end = None
    for s in sorted(spans, key=lambda s: s[:2]):
        if out and s[0] - before <= end + after: out[-1].append(s); end = max(end, s[1])
        else: out.append([s]); end = s[1]
    return out


def _apart(o, handle):
    """Gives every part of a recording that is used on its own a recording of its own (a copy of the SMOB; _sounds then cuts each one to its part).
    A master clip (MMOB) that plays several parts gets a copy for each. The new numbers always come out the same. A recording that is built in another way stays one."""
    owner = {o.ref(s, 'MSLT:Segment'): m for m in o.mobs.values() if m != o.timeline for s in o.refs(m, 'MOBJ:Slots')}; uses = defaultdict(list); new = []
    for i in o.F:
        if o.key(i, 'SCLP:SourceID'): uses[o.get(i, 'SCLP:SourceID')].append(i)

    def twin(m, mark):
        old = o.get(m, 'MOBJ:MobID'); x = o.copy(m, True)
        while (number := old[:4] + hashlib.sha256(old + mark.encode()).digest()[:len(old) - 4]) in o.mobs: mark += '+'
        o.set(x, 'MOBJ:MobID', number); o.mobs[number] = x; new.append(x); return x
    for m in o.wavs():
        inner = uses[o.get(m, 'MOBJ:MobID')]; tape = [i for s in o.refs(m, 'MOBJ:Slots') for i in [o.ref(s, 'MSLT:Segment')] if o.key(i, 'SCLP:StartTime')]
        if not all(i in owner and o.int(i, 'SCLP:StartTime') == 0 and len(o.refs(owner[i], 'MOBJ:Slots')) == 1 for i in inner): continue
        parts = joined([(a, a + o.int(c, 'CPNT:Length'), (c, owner[i])) for i in inner for c in uses[o.get(owner[i], 'MOBJ:MobID')] for a in [o.int(c, 'SCLP:StartTime')]], handle, handle)
        if len(parts) < 2 or any(o.int(i, 'SCLP:StartTime') + parts[-1][0][0] >= 2 ** 31 for i in tape): continue          # the time stamp of a later part would not fit
        taken = set()
        for no, part in enumerate(parts):
            mark = 'part at %d' % part[0][0]; smob = twin(m, mark) if no else m; here = {}
            for _, _, (c, master) in part:
                if master not in here:
                    here[master] = x = twin(master, mark) if master in taken else master; taken.add(master); o.set(o.ref(o.refs(x, 'MOBJ:Slots')[0], 'MSLT:Segment'), 'SCLP:SourceID', o.get(smob, 'MOBJ:MobID'))
                o.set(c, 'SCLP:SourceID', o.get(here[master], 'MOBJ:MobID'))
    for n, l in (('HEAD:Mobs', new), ('HEAD:PrimaryMobs', [x for x in new if o.cls(x) != 'SMOB'])):
        if l and o.key(1, n): o.relink(1, n, o.refs(1, n) + l)


def _recording(o, nest):
    """The recording (SMOB) that a clip plays"""
    m = o.mobs[o.get(o.refs(nest, 'NEST:Slots')[0], 'SCLP:SourceID')]
    while o.cls(m) != 'SMOB': m = o.mobs[o.get(o.ref(o.refs(m, 'MOBJ:Slots')[0], 'MSLT:Segment'), 'SCLP:SourceID')]
    return m


def _sounds(o, folder, handle, known, copies):
    """-> {recording: _Sound}. Also moves the starts, sets the lengths and makes every description one of a WAVE in o, so that they fit."""
    owner = {o.ref(s, 'MSLT:Segment'): m for m in o.mobs.values() if m != o.timeline for s in o.refs(m, 'MOBJ:Slots')}
    uses = defaultdict(list); out = {}; wavs = o.wavs()
    for i in o.F:
        if o.key(i, 'SCLP:SourceID'): uses[o.get(i, 'SCLP:SourceID')].append(i)
    if lost := sorted({copies[w] for w in wavs.values() if w in copies and not os.path.isfile(copies[w])}): raise OmfError('%d WAV copies are missing: %s' % (len(lost), _some(lost)))
    if lost := sorted({w for w in wavs.values() if w not in copies and not os.path.isfile(os.path.join(folder, w))}): raise OmfError('%d audio files are missing in %s: %s' % (len(lost), folder, _some(lost)))
    def shift(i, n, by): o.set(i, n, struct.pack('<i', o.int(i, n) + by))
    for m, w in wavs.items():
        desc = o.ref(m, 'SMOB:MediaDescription'); up, down = struct.unpack('<ii', o.get(desc, 'MDFL:SampleRate')); rate = up // down
        if o.cls(desc) == 'AIFD': _as_wave(o, desc)
        elif o.cls(desc) != 'WAVD': raise OmfError('This recording is described in a way that is not known yet (%s), so it cannot go inside the OMF: %s' % (o.cls(desc), w))
        if w not in known: known[w] = _file(copies.get(w) or os.path.join(folder, w), rate)
        s = known[w]; inner = uses[o.get(m, 'MOBJ:MobID')]; clips = []; own = [o.ref(x, 'MSLT:Segment') for x in o.refs(m, 'MOBJ:Slots')]
        for i in inner:
            if i in owner: clips += [(c, o.int(c, 'SCLP:StartTime') + o.int(i, 'SCLP:StartTime')) for c in uses[o.get(owner[i], 'MOBJ:MobID')]]
            else: clips.append((i, o.int(i, 'SCLP:StartTime')))
        first = min((x for _, x in clips), default=0); last = max((x + o.int(c, 'CPNT:Length') for c, x in clips), default=0)
        if last > s.n + rate: raise OmfError('This audio file is %.1f seconds too short for its clip: %s' % ((last - s.n) / rate, w))
        a, b = 0, max(s.n, last)
        tape = [i for i in own if o.key(i, 'SCLP:StartTime')]
        simple = all(i in owner and o.int(i, 'SCLP:StartTime') == 0 and len(o.refs(owner[i], 'MOBJ:Slots')) == 1 for i in inner)
        if handle is not None and clips and simple:         # anything built in another way keeps its complete recording
            a = max(0, first - handle)
            if any(o.int(i, 'SCLP:StartTime') + a >= 2 ** 31 for i in tape): a = 0
            b = max(last, min(s.n, last + handle))
        for c, _ in clips if a else (): shift(c, 'SCLP:StartTime', -a)
        for i in tape if a else (): shift(i, 'SCLP:StartTime', a)
        for i in (*inner, *own): o.set(i, 'CPNT:Length', struct.pack('<i', b - a - (o.int(i, 'SCLP:StartTime') if i in inner else 0)))
        o.set(desc, 'MDFL:Length', struct.pack('<i', b - a)); o.set(desc, 'WAVD:Summary', b'RIFF' + struct.pack('<I', 28) + b'WAVEfmt ' + struct.pack('<I', 16) + s.fmt)
        out[m] = s._replace(a=a, b=b)
    return out


def _as_wave(o, desc):
    """Makes the description of an AIFF (AIFD) one of a WAVE (WAVD), as the same program writes it for a WAV. _sounds fills in the summary."""
    old = o.key(desc, 'AIFD:Summary'); new = o.prop.get('WAVD:Summary')
    if not old or not new: raise OmfError('This OMF comes from a program that is not known yet, so the audio cannot be put inside it.')
    del o.F[desc][old]; o.F[desc][new, old[1]] = (b'', None); o.set(desc, 'OOBJ:ObjClass', b'WAVD')
    o.set(desc, 'MDES:KitCodecID', b'WAVE\0'); o.set(desc, 'MDES:KitCodecDesc', b'WAVE Codec\0')


def _write(src, folder, tmp, handle, known, say, copies, apart):
    """Writes one embedded OMF and checks it."""
    o = _Omf(src); before = _read(o)[0]
    if apart: _apart(o, handle)
    wavs = o.wavs(); sounds = _sounds(o, folder, handle, known, copies); after, nest, _ = _read(o); cut = defaultdict(set)
    for m, s in sounds.items(): cut[wavs[m]].add(s.a)
    fault = OmfError('The new OMF did not pass its own check, so it was not saved. This is a fault in the program.')
    if len(before) != len(after) or any(x._replace(wav_start=0) != y._replace(wav_start=0) or x.wav_start - y.wav_start not in cut[x.wav] for x, y in zip(before, after)): raise fault
    plays = [(x, y.wav_start, _recording(o, nest[y.id])) for x, y in zip(before, after)] if apart else ()
    if any(at < 0 or at + sounds[m].a != x.wav_start or at + x.end - x.start > sounds[m].b - sounds[m].a for x, at, m in plays) or len({o.get(m, 'MOBJ:MobID') for m in sounds}) != len(sounds): raise fault
    need = ('HEAD:MediaData', 'MDAT:MobID', 'WAVE:AudioData', 'omfi:DataValue', 'omfi:ObjRefArray')
    if any(n not in o.prop for n in need): raise OmfError('This OMF comes from a program that is not known yet, so the audio cannot be put inside it.')
    media, mob_id, audio, value, array = (o.prop[n] for n in need); by = {}; at_ = {}
    for m in sounds:
        desc = o.ref(m, 'SMOB:MediaDescription'); k = o.key(desc, 'MDES:Locator')
        for x in o.refs(desc, 'MDES:Locator'): o.drop(x)
        del o.F[o.F[desc].pop(k)[1]]
        by[o.add({o.key(m, 'OOBJ:ObjClass'): (b'WAVE', None), (mob_id, o.key(m, 'MOBJ:MobID')[1]): (o.get(m, 'MOBJ:MobID'), None), (audio, value): (b'to come ', None)})] = sounds[m]
    o.F[1][media, array] = (b'', None); o.set_refs(1, 'HEAD:MediaData', list(by))
    if any(x not in o.F for i in o.F if i not in o.name for x in o.links(i)): raise fault

    write(tmp, o.F)                                                     # first without the sound; then the sound goes between the data and the table of contents
    with open(tmp, 'rb') as f: d = f.read()
    if {i: {k: (v.d, v.ref) for k, v in x.items()} for i, x in load(d).items() if i != 1} != {i: x for i, x in o.F.items() if i != 1}: raise fault
    small, _, (_, _, _, _, off, size), table = toc(d); table = bytearray(table); pos = off; order = []; where = {}
    for ob, pr, ty, kind, a, n, gen, q in small:
        if pr == audio and ob in by:
            where[ob] = pos, by[ob].size; struct.pack_into('<II', table, q + 1, *where[ob]); order.append(ob); pos += by[ob].size; pos += -pos % 4
        elif ob == 1 and pr == 4: q4 = q
        elif ob == 1 and pr == 5: q5 = q
    if len(order) != len(by): raise fault
    total = pos + size + 24
    if total >= 2 ** 32: raise OmfError('This OMF would be too big (%.1f GB).' % (total / 1e9))
    struct.pack_into('<II', table, q4 + 1, pos, size); struct.pack_into('<II', table, q5 + 1, 0, total)
    with open(tmp, 'r+b') as f:
        f.seek(off)
        for ob in order:
            f.seek(where[ob][0])
            for x in by[ob].parts(): f.write(x); say(len(x))
        f.seek(pos); f.write(table); f.write(d[-24:-8] + struct.pack('<II', pos, size))

    with open(tmp, 'rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as new:      # and read it all again
        big = toc(new)[0]
        if len(new) != total or len(big) != len(small): raise fault
        for x, y in zip(small, big):
            if x[:4] + x[6:] != y[:4] + y[6:]: raise fault
            if x[1] == audio and x[0] in by:
                p = y[4]
                for part in by[x[0]].parts():
                    if new[p:p + len(part)] != part: raise fault
                    p += len(part); say(len(part))
                if p != y[4] + y[5]: raise fault
                at_[x[0]] = y[4]
            elif x[0] == 1 and x[1] in (4, 5): pass
            elif x[3] in ('o', 'oc'):
                if d[x[4]:x[4] + x[5]] != new[y[4]:y[4] + y[5]]: raise fault
            elif x != y: raise fault
        inside = {id(s): at_[ob] for ob, s in by.items()}
        for x, at, m in plays:                                          # what every clip plays now, against its own audio file
            s = sounds[m]; p = inside[id(s)] + 44 + at * s.frame; left = (x.end - x.start) * s.frame; real = known[x.wav]._replace(bext=b'', a=x.wav_start, b=x.wav_start + x.end - x.start).parts(); next(real)
            for part in real:
                part = part[:left]; left -= len(part)
                if new[p:p + len(part)] != part: raise fault
                p += len(part)
            if left: raise fault


def embed(src, audio_folder, out, handle=None, limit=LIMIT, say=None, copies=None, apart=False):
    copies = copies or {}; apart = apart and handle is not None
    if handle is not None and handle < 0: raise OmfError('The handles cannot be shorter than nothing.')
    if os.path.exists(out): raise OmfError('The output already exists: %s' % out)
    o = _Omf(src); clips, nest, _ = _read(o); known = {}; sizes = defaultdict(int); extra = os.path.getsize(src)
    if apart: _apart(o, handle)
    wavs = o.wavs(); key = (lambda m: m) if apart else wavs.get
    if not clips: raise OmfError('There are no clips in this OMF.')
    for m, s in _sounds(o, audio_folder, handle, known, copies).items(): sizes[key(m)] += s.size + (3000 if apart else 400)        # 400: its own object and table lines. 3000: also a recording and a master clip of its own
    order = list(dict.fromkeys(c.track for c in clips)); groups = defaultdict(list); need = defaultdict(set); parts = []; full = None
    for t in order: groups[(t[:-2],) if t.endswith(('_L', '_R')) and {t[:-2] + '_L', t[:-2] + '_R'} <= set(order) else t].append(t)
    for c in clips: need[c.track].add(_recording(o, nest[c.id]) if apart else c.wav)
    if extra + sum(sizes.values()) <= limit: parts = [order]
    else:
        for g in groups.values():
            more = set().union(*(need[t] for t in g)); both = (full or set()) | more
            if extra + sum(sizes[w] for w in more) > limit: raise OmfError('Track "%s" alone is too big for one embedded OMF.' % g[0] if len(g) == 1 else 'Tracks "%s" and "%s" stay together, and together they are too big for one embedded OMF.' % tuple(g))
            if full is None or extra + sum(sizes[w] for w in both) > limit: parts.append([]); both = more
            parts[-1] += g; full = both
    stem, ext = os.path.splitext(out); names = [out] if len(parts) == 1 else ['%s %d of %d%s' % (stem, i + 1, len(parts), ext) for i in range(len(parts))]
    if old := [n for n in names if os.path.exists(n)]: raise OmfError('The output already exists: %s' % old[0])
    home = os.path.dirname(os.path.abspath(out)); space = len(parts) * 2 * extra + sum(sizes[w] for p in parts for w in set().union(*(need[t] for t in p)))
    if (free := shutil.disk_usage(home).free) < space: raise OmfError('There is not enough free space for the embedded OMF: it needs %.1f GB and %.1f GB is free.' % (space / 1e9, free / 1e9))
    done = 0
    def count(n):
        nonlocal done
        done += n
        if say: say(min(done, 2 * space), 2 * space)
    finished = []
    with tempfile.TemporaryDirectory(prefix='embed ', dir=home) as work:
        for i, tracks in enumerate(parts):
            part = src
            if len(parts) > 1:
                part = os.path.join(work, 'part.omf'); here = set(tracks); write_sorted(src, part, {c.id: c.track for c in clips if c.track in here}, order, leave_out=[c.id for c in clips if c.track not in here])
            _write(part, audio_folder, os.path.join(work, str(i)), handle, known, count, copies, apart)
            if part != src: os.remove(part)
        try:
            for i, n in enumerate(names):
                if os.path.exists(n): raise OmfError('The output already exists: %s' % n)
                os.rename(os.path.join(work, str(i)), n); finished.append(n)
        except BaseException:
            for n in finished: os.remove(n)        # never half of the work
            raise
    if say: say(1, 1)
    return names
