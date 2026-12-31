"""WAV copies for sound files that the program cannot use directly: mp3, m4a, flac, stereo WAV, 44100 Hz and so on. The original files are only read.
prepare() in work.py makes the copies in a temporary folder and an OMF that plays them. save() puts them beside the audio of the project."""
import filecmp, os, shutil, struct, sys, tempfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
for d in ('formats', 'listening'): sys.path.append(os.path.join(HERE, '..', d))
from convert import needs, to_wavs
from copies import use_copies
from remove_list import Audio
import scan_wavs
from scan_wavs import scan
from timeline import OmfError
scan_wavs.STEP = 1 << 16          # small pieces: with 1 MB the eight readers of AIFF files kept the window waiting for up to 1.9 s (measured). The result is the same


class Unreadable(ValueError):
    """Has a text for the user"""


class Sounds(Audio):
    """Audio that finds the copies too. copies: {file name in the OMF: full path}"""
    def __init__(self, folder, copies): super().__init__(folder); self.copies = copies
    def head(self, wav):
        try: return super().head(self.copies.get(wav, wav))
        except (ValueError, struct.error) as e: raise Unreadable('This sound file cannot be read:\n%s\n\n%s' % (os.path.basename(wav), e)) from e
    def raw(self, wav, a, b): return super().raw(self.copies.get(wav, wav), a, b)


def relink(omf, folder, wavs, temp, say=lambda done, total: None):
    """Makes the copies that the OMF needs. temp: where a new folder for them may be made, None = the temp folder of Windows.
    -> (the temporary folder, or None when nothing was needed; it goes when nobody uses it any more), OMF to work with, {copy: full path}, {file: why it was converted}, {file: why it could not be}, [notes]"""
    why = {w: r for w in sorted(wavs) if (r := needs(os.path.join(folder, w)))}
    if not why: return None, omf, {}, {}, {}, []
    work = tempfile.TemporaryDirectory(prefix='checkerboy copies ', dir=temp, ignore_cleanup_errors=True); sounds = os.path.join(work.name, 'sounds'); made = {}; bad = {}; notes = {}

    def one(w):
        told = []
        try: return w, to_wavs(os.path.join(folder, w), sounds, notes=told), told
        except ValueError as e: return w, None, str(e)
    with ThreadPoolExecutor(4) as pool:
        for i, (w, files, told) in enumerate(pool.map(one, why), 1):
            if files: made[w] = files; notes[w] = told
            else: bad[w] = told
            say(i, len(why))
    new = os.path.join(work.name, 'copies.omf'); back = {}; tries = 20
    while made:
        try: back = use_copies(omf, new, made); break
        except OmfError as e:            # this file stays as it is in the OMF, the others still get their copies
            tries -= 1; text = str(e); lost = [w for w in made if '"%s"' % w in text or any(p in text for p in made[w])] if tries else []
            for w in made:
                for p in made[w]: text = text.replace(p, w)
            for w in lost or list(made): bad[w] = text; del made[w]
    texts = defaultdict(list)
    for w in made:
        for t in notes[w]: texts[t].append(w)
    return work, new if made else omf, back, {w: why[w] for w in made}, bad, ['%s%s\n%s' % (l[0], ' and %d more' % (len(l) - 1) if len(l) > 1 else '', t) for t, l in texts.items()]


def scan_all(folder, copies, progress):
    """scan() of the audio folder and of the copies, with exact copies found across both"""
    W, group = scan(folder, progress)
    if not copies: return W, group
    W = {**W, **scan(os.path.dirname(next(iter(copies.values()))))[0]}; same = defaultdict(list)
    for n in W:
        if W[n].silent is False: same[W[n].digest].append(n)
    return W, {n: i for i, l in enumerate(sorted((l for l in same.values() if len(l) > 1), key=lambda l: l[0]), 1) for n in l}


def lay(copies, folder, say=lambda i, n: None):
    """Puts the copies into the audio folder of the project. One that is there already is used again, and no file is ever written over. -> the new files"""
    new = []
    try:
        for i, (n, src) in enumerate(copies.items()):
            say(i, len(copies)); to = os.path.join(folder, n)
            if os.path.lexists(to):
                if filecmp.cmp(src, to, False): continue
                raise FileExistsError(17, 'Another file has this name already', to)
            fd, part = tempfile.mkstemp(prefix='copy_', suffix='.part', dir=folder); os.close(fd)
            try: shutil.copyfile(src, part); os.rename(part, to); new.append(to)
            finally:
                if os.path.exists(part): os.remove(part)
    except BaseException: take_back(new); raise
    return new


def take_back(files):
    for p in files:
        try: os.remove(p)
        except OSError: pass
