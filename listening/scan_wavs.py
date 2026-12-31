"""python scan_wavs.py <folder with WAVs or AIFFs> <new file.csv>   needs only Python. Only reads the audio, never changes it.

Checks EVERY sample of every WAV and AIFF (.wav .aif .aiff .aifc) and writes one row per file (separator ;):
  WAV file      name of the file, also for an AIFF (the old lists have this column name)
  Silent        yes = every single sample is digital zero; no = at least one sample is not; ? = could not be checked (see Problem)
  Copy group    files with the same number hold exactly the same audio, sample for sample; a WAV and an AIFF can be copies too. Empty = no exact copy found, or silent
  Samples       length of the audio
  Non-zero from / Non-zero to   first and last sample (from 0) that is not zero. Empty when silent
  Problem       why a file could not be fully checked. Such a file is never called silent or a copy

A copy group says that two FILES sound the same. It does not say that a CLIP is not needed: clips that use these
files can sit at different times, start at a different place in the file, or be the left and right side of a stereo sound.
"""
import array, csv, hashlib, os, struct, sys
from collections import defaultdict, namedtuple
from concurrent.futures import ThreadPoolExecutor

HEAD = ['WAV file', 'Silent', 'Copy group', 'Samples', 'Non-zero from', 'Non-zero to', 'Problem']
Wav = namedtuple('Wav', 'silent digest samples first last problem')   # silent: True, False or None (not known)
STEP = 1 << 20
KINDS = ('.wav', '.aif', '.aiff', '.aifc')
MAC = b'\0\5\x16\7'          # start of the '._' files that a Mac leaves beside every file on some disks: no audio, although the name ends the same


def find_audio(f, size):
    """WAV or AIFF -> ((code, channels, rate, bits), bytes per moment, start of the audio, length of the audio in bytes, True when the bytes of
    every sample are in the other order than in a WAV: see turned())"""
    head = f.read(12); fmt = None
    if head[:4] == b'FORM' and head[8:] in (b'AIFF', b'AIFC'): return _find_aiff(f, size, head[8:] == b'AIFC')
    if len(head) < 12 or head[:4] != b'RIFF' or head[8:] != b'WAVE': raise ValueError('not a WAV or AIFF file')
    while True:
        h = f.read(8)
        if len(h) < 8: raise ValueError('no audio in the file')
        kind, n = struct.unpack('<4sI', h); at = f.tell()
        if kind == b'fmt ':
            fmt = f.read(n)
            if len(fmt) < 16: raise ValueError('WAV header is damaged')
        elif kind == b'data':
            if fmt is None: raise ValueError('WAV header is damaged')
            code, channels, rate, _, block, bits = struct.unpack_from('<HHIIHH', fmt)
            if code == 0xFFFE and len(fmt) >= 26: code = struct.unpack_from('<H', fmt, 24)[0]
            if code not in (1, 3) or bits not in (16, 24, 32, 64) or block != channels * bits // 8 or not block:
                raise ValueError('kind of WAV not supported: format %d, %d bit' % (code, bits))
            if at + n > size: raise ValueError('file is cut off: %d bytes of audio are missing' % (at + n - size))
            if not n: raise ValueError('no audio in the file')
            if n % block: raise ValueError('last sample is not complete')
            return (code, channels, rate, bits), block, at, n, False
        f.seek(at + n + (n & 1))


def _find_aiff(f, size, packed):
    """The two parts that count, COMM (format) and SSND (audio), can come in any order"""
    comm = sound = None
    while comm is None or sound is None:
        h = f.read(8)
        if len(h) < 8: raise ValueError('no audio in the file' if sound is None else 'AIFF header is damaged')
        kind, n = struct.unpack('>4sI', h); at = f.tell()
        if kind == b'COMM':
            comm = f.read(min(n, 22))
            if len(comm) < (22 if packed else 18): raise ValueError('AIFF header is damaged')
        elif kind == b'SSND':
            b = f.read(8)
            if n < 8 or len(b) < 8: raise ValueError('no audio in the file')
            sound = at + 8 + struct.unpack('>I', b[:4])[0], at + n          # the audio may start later in the part
        f.seek(at + n + (n & 1))
    channels, moments, bits, power, number = struct.unpack_from('>HIHHQ', comm); at, end = sound; how = comm[18:22] if packed else b'NONE'
    if how not in (b'NONE', b'sowt'): raise ValueError('kind of AIFF not supported: compressed or special audio (%s)' % how.decode('latin-1').strip())
    if bits not in (16, 24, 32) or not channels: raise ValueError('kind of AIFF not supported: %d channels, %d bit' % (channels, bits))
    if not 16383 <= power <= 16383 + 63 or not number >> 63: raise ValueError('AIFF header is damaged')
    down = 16383 + 63 - power; rate = number / (1 << down) if number & ((1 << down) - 1) else number >> down
    block = channels * bits // 8; n = moments * block
    if end > size: raise ValueError('file is cut off: %d bytes of audio are missing' % (end - size))
    if not n: raise ValueError('no audio in the file')
    if at + n > end: raise ValueError('file is cut off: %d bytes of audio are missing' % (at + n - end))
    return (1, channels, rate, bits), block, at, n, how == b'NONE'


def turned(b, width):
    """Whole samples of width bytes, with the bytes of every sample in the other order: AIFF <-> WAV"""
    if width == 3: x = bytearray(b); x[::3], x[2::3] = b[2::3], b[::3]; return bytes(x)
    x = array.array({2: 'H', 4: 'I'}[width]); x.frombytes(b); x.byteswap(); return x.tobytes()


def check(path):
    try:
        with open(path, 'rb') as f:
            fmt, block, at, n, turn = find_audio(f, os.fstat(f.fileno()).st_size); step = STEP // block * block
            f.seek(at); h = hashlib.sha256(repr(fmt).encode()); pos = 0; first = last = None
            while pos < n:
                b = f.read(min(step, n - pos))
                if not b: raise ValueError('could not read all of the audio')
                if turn: b = turned(b, fmt[3] // 8)          # so that the same sound in a WAV and in an AIFF is a copy
                h.update(b); rest = b.lstrip(b'\0')          # looks at every byte, so at every sample
                if rest:
                    if first is None: first = (pos + len(b) - len(rest)) // block
                    last = (pos + len(b.rstrip(b'\0')) - 1) // block
                pos += len(b)
            return Wav(first is None, h.digest(), n // block, first, last, '')
    except (OSError, ValueError, struct.error) as e:
        return Wav(None, None, None, None, None, str(e))


def _is_audio(folder, name):
    if not name.lower().endswith(KINDS): return False
    if name[:2] != '._': return True
    try:
        with open(os.path.join(folder, name), 'rb') as f: return f.read(4) != MAC
    except OSError: return True


def scan(folder, progress=None):
    """-> {file name: Wav}, {file name: copy group number}"""
    names = sorted(n for n in os.listdir(folder) if _is_audio(folder, n)); W = {}
    with ThreadPoolExecutor(8) as pool:
        for i, (n, w) in enumerate(zip(names, pool.map(lambda n: check(os.path.join(folder, n)), names)), 1):
            W[n] = w
            if progress: progress(i, len(names))
    same = defaultdict(list)
    for n in names:
        if W[n].silent is False: same[W[n].digest].append(n)
    groups = sorted((v for v in same.values() if len(v) > 1), key=lambda v: v[0])
    return W, {n: i for i, v in enumerate(groups, 1) for n in v}


def save(out, W, group):
    with open(out, 'x', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f, delimiter=';'); w.writerow(HEAD); e = lambda x: '' if x is None else x
        for n, r in W.items():
            w.writerow([n, {True: 'yes', False: 'no', None: '?'}[r.silent], group.get(n, ''), e(r.samples), e(r.first), e(r.last), r.problem])


def read_results(path):
    """-> {WAV file name: row as dict}, for the other scripts"""
    with open(path, newline='', encoding='utf-8-sig') as f: return {r['WAV file']: r for r in csv.DictReader(f, delimiter=';')}


if __name__ == '__main__':
    if len(sys.argv) != 3: sys.exit(__doc__)
    folder, out = sys.argv[1:]
    if os.path.exists(out): sys.exit('refused: already exists: ' + out)
    if os.path.realpath(out).lower().startswith(os.path.realpath(folder).lower() + os.sep): sys.exit('refused: the result may not go in the audio folder')
    W, group = scan(folder, lambda i, n: i % 500 == 0 and print(i, 'of', n, flush=True)); save(out, W, group)
    print(len(W), 'files;', sum(w.silent is True for w in W.values()), 'silent in every sample;', len(group), 'files in', len(set(group.values())), 'groups of exact copies;', sum(w.silent is None for w in W.values()), 'could not be checked')
