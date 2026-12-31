"""Mono WAV copies of sound files that our reader can not use: mp3, m4a, flac, stereo WAV, 32 bit float and so on. Needs ffmpeg and ffprobe (one package).

    needs(path, rate=48000)              -> '' when scan_wavs and Audio can use the file as it is, else a short reason: 'MP3', '2 channels, 44100 Hz'.
                                            Looks only at the content, without ffmpeg. For a damaged file it gives the same text as the reader.
    to_wavs(path, folder, rate=48000)    -> [new WAV of channel 1, of channel 2, ...], full paths. Several sound tracks in a movie come one after the other.
        ValueError with a plain text when it can not be done, also for a damaged or cut-off file. Then nothing stays behind in the folder.
        notes=[]        gets plain texts that the user should know, such as a start that is not certain
        progress=f      calls f(samples done, samples expected or 0). When f raises an error, the work stops and is cleaned up.
    find_ffmpeg()                        -> full path of ffmpeg, or ValueError

16 bit without loss (WAV, AIFF, FLAC, ALAC) stays 16 bit, everything else becomes 24 bit. The original is only read.

Name of a copy: <name>_<ending>_<8 signs>_ch<channel>.wav, as in 'song_mp3_1f0a92c4_ch1.wav'
  name and ending: only A-Z a-z 0-9 space - _ , accents go, the rest becomes _ , not longer than 32 and 5
  8 signs: made from the full path, size and date of the original and the rate, so song.mp3, song.wav and a song.mp3 in another folder all differ
  When the name is taken all the same, all channels get _2, _3 ... before _ch. A file is never written over.

Time: a copy starts where ffmpeg starts the file. Nothing is shifted, with one exception: when the sound of a movie starts later than the movie, the copy begins
with that much silence. Where the file does not say how much its encoder put in front (see _unsure), the copy can start late, and notes says so.
"""
import array, errno, glob, hashlib, json, os, re, struct, subprocess, tempfile, unicodedata
from scan_wavs import MAC, find_audio

FORMATS = 'aac,ac3,aiff,asf,caf,eac3,flac,mov,mp3,ogg,w64,wav'          # what ffmpeg may open. Playlists are not in it: they can point to other files
LOCAL = ['-protocol_whitelist', 'file,pipe', '-format_whitelist', FORMATS]
LOSSLESS = ('flac', 'alac', 'pcm_s16le', 'pcm_s16be')
STEP = 1 << 20
MOST = 2 ** 32 - 1 - 44         # bytes of audio in one WAV
MOVE = 529                      # every mp3 decoder is this many samples late, ffmpeg takes them off when it knows the start
SURE_KINDS = ('vorbis', 'opus', 'flac', 'alac')
W64 = b'riff\x2e\x91\xcf\x11\xa5\xd6\x28\xdb\x04\xc1\x00\x00'
ASF = b'\x30\x26\xb2\x75\x8e\x66\xcf\x11'


# ---- looking at a file, without ffmpeg

def _parts(f, size, start, head, pad, extra=0):
    """-> {name of the part: (place, length)}, the first of each kind, up to the end of the file. extra: bytes of the head that the length includes"""
    found = {}; at = start; long = struct.calcsize(head)
    while at + long <= size:
        f.seek(at); name, n = struct.unpack(head, f.read(long)); n -= extra
        if n < 0 and name != b'data': break
        found.setdefault(name, (at + long, n))
        if n < 0: break
        at += long + n; at += -at % pad
    return found


def _complete(place, size):
    at, n = place
    if at + n > size: raise ValueError('file is cut off: %d bytes of audio are missing' % (at + n - size))
    if not n: raise ValueError('no audio in the file')


def _wave(f, size, parts, name):
    if b'data' not in parts: raise ValueError('no audio in the file')
    if b'fmt ' not in parts: raise ValueError('WAV header is damaged')
    f.seek(parts[b'fmt '][0]); fmt = f.read(min(parts[b'fmt '][1], 40))
    if len(fmt) < 16: raise ValueError('WAV header is damaged')
    code, channels, rate, _, block, bits = struct.unpack_from('<HHIIHH', fmt)
    if code == 0xFFFE and len(fmt) >= 26: code = struct.unpack_from('<H', fmt, 24)[0]
    if not channels or not rate or not block or code in (1, 3) and block != channels * ((bits + 7) // 8): raise ValueError('WAV header is damaged')
    _complete(parts[b'data'], size)
    if code in (1, 3) and parts[b'data'][1] % block: raise ValueError('last sample is not complete')
    return name if name != 'WAV' else '%d bit' % bits if code == 1 else '%d bit float' % bits if code == 3 else 'compressed WAV'


def _aiff(f, size):
    parts = _parts(f, size, 12, '>4sI', 2)
    if b'SSND' not in parts: raise ValueError('no audio in the file')
    if b'COMM' not in parts: raise ValueError('AIFF header is damaged')
    f.seek(parts[b'COMM'][0]); comm = f.read(min(parts[b'COMM'][1], 22)); at, n = parts[b'SSND']
    if len(comm) < 18: raise ValueError('AIFF header is damaged')
    channels, moments, bits = struct.unpack_from('>HIH', comm); how = comm[18:22].lower() or b'none'
    if not channels or not moments or n <= 8: raise ValueError('no audio in the file')
    _complete((at, n), size); wide = {b'none': (bits + 7) // 8, b'raw ': 1, b'ulaw': 1, b'alaw': 1, b'fl32': 4, b'fl64': 8, b'in24': 3, b'in32': 4}.get(how, 0)
    if moments * channels * wide > n - 8: raise ValueError('file is cut off: %d bytes of audio are missing' % (moments * channels * wide - n + 8))
    return '%d bit AIFF' % bits if how == b'none' else 'compressed or special AIFF'


def _kind(f, size, head):
    """The reason for a file that find_audio does not take. ValueError when it is damaged."""
    if head[:4] == b'RIFF' and head[8:12] == b'WAVE': return _wave(f, size, _parts(f, size, 12, '<4sI', 2), 'WAV')
    if head[:4] == b'FORM' and head[8:12] in (b'AIFF', b'AIFC'): return _aiff(f, size)
    if head[:4] in (b'RF64', b'BW64') and head[8:12] == b'WAVE':
        parts = _parts(f, size, 12, '<4sI', 2)
        if b'ds64' not in parts: raise ValueError('WAV header is damaged')
        if parts.get(b'data', (0, 0))[1] == 0xFFFFFFFF: f.seek(parts[b'ds64'][0] + 8); parts[b'data'] = parts[b'data'][0], struct.unpack('<Q', f.read(8))[0]
        return _wave(f, size, parts, 'large WAV (RF64)')
    if head[:16] == W64: return _wave(f, size, _parts(f, size, 40, '<4s12xQ', 8, 24), 'large WAV (W64)')
    if head[:4] == b'caff':
        parts = _parts(f, size, 8, '>4sq', 1)
        if b'data' not in parts: raise ValueError('no audio in the file')
        if parts[b'data'][1] >= 0: _complete(parts[b'data'], size)          # -1: up to the end of the file
        return 'CAF'
    if head[:3] == b'ID3' or head[:1] == b'\xff' and head[1:2] and head[1] & 0xE6 in (0xE2, 0xE4): return 'MP3'
    if head[:1] == b'\xff' and head[1:2] and head[1] & 0xF6 == 0xF0: return 'AAC'
    if head[4:8] in (b'ftyp', b'moov', b'mdat', b'wide', b'free', b'skip'): return 'M4A, MP4 or MOV'
    for start, name in ((b'fLaC', 'FLAC'), (b'OggS', 'OGG or Opus'), (ASF, 'WMA'), (b'\x0b\x77', 'AC3')):
        if head.startswith(start): return name
    return ''


def _look(path, rate):
    """-> reason, True when a copy can help"""
    try:
        with open(path, 'rb') as f:
            size = os.fstat(f.fileno()).st_size; head = f.read(64)
            if not size: return 'the file is empty', False
            if head[:4] == MAC: return 'helper file of a Mac, without sound', False
            try: f.seek(0); code, channels, r, bits = find_audio(f, size)[0]
            except ValueError as e:
                if 'not supported' not in str(e) and 'not a WAV' not in str(e): return str(e), False
                why = _kind(f, size, head)
                if why: return why, True
                return 'not a WAV or AIFF file', not path.lower().endswith(('.wav', '.aif', '.aiff', '.aifc'))         # a WAV without its start is damaged, never something for ffmpeg to guess
    except (OSError, ValueError, struct.error) as e: return (e.strerror if isinstance(e, OSError) and e.strerror else str(e)), False
    why = []
    if channels != 1: why.append('%d channels' % channels)
    if code != 1 or bits not in (16, 24): why.append('%d bit%s' % (bits, ' float' if code == 3 else ''))
    if r != rate: why.append('%g Hz' % r)
    return ', '.join(why), True


def needs(path, rate=48000): return _look(os.fspath(path), rate)[0]


# ---- ffmpeg

def find_ffmpeg():
    exe = '.exe' if os.name == 'nt' else ''; home = os.environ.get('LOCALAPPDATA') or os.path.expanduser(r'~\AppData\Local'); winget = os.path.join(home, 'Microsoft', 'WinGet')
    places = [p.strip('"') for p in os.environ.get('PATH', '').split(os.pathsep)]; places = [p for p in places if os.path.isabs(p)]         # never the folder we happen to be in
    found = glob.glob(os.path.join(glob.escape(winget), 'Packages', '*FFmpeg*', '**', 'ffmpeg' + exe), recursive=True)
    places += sorted(map(os.path.dirname, found), key=lambda p: [int(x) for x in re.findall(r'\d+', os.path.basename(os.path.dirname(p)))], reverse=True) + [os.path.join(winget, 'Links')]
    for p in places:
        if all(os.path.isfile(os.path.join(p, n + exe)) for n in ('ffmpeg', 'ffprobe')): return os.path.join(p, 'ffmpeg' + exe)
    raise ValueError('This sound file needs the free program ffmpeg, and it is not on this computer.')


QUIET = {'stdin': subprocess.DEVNULL, 'creationflags': getattr(subprocess, 'CREATE_NO_WINDOW', 0)}


def _said(text):
    lines = [re.sub(r'^(\[[^\]]*\] *)+', '', x).strip() for x in text.decode('utf-8', 'replace').splitlines()]; lines = [x for x in lines if x]
    return lines[0][:150] if lines else 'no reason given'


def _probe(ffmpeg, path, *what):
    probe = os.path.join(os.path.dirname(ffmpeg), os.path.basename(ffmpeg).replace('ffmpeg', 'ffprobe'))
    try: r = subprocess.run([probe, '-v', 'error', *LOCAL, *what, '-of', 'json', '-i', 'file:' + path], capture_output=True, **QUIET)
    except OSError as e: raise ValueError('ffmpeg could not be started: %s' % (e.strerror or e)) from e
    if r.returncode: raise ValueError('the sound could not be read: ' + _said(r.stderr))
    return json.loads(r.stdout.decode('utf-8', 'replace') or '{}')


def _number(x):
    try: return float(x)
    except (TypeError, ValueError): return None


def _lame_delay(path):
    """Samples that the mp3 encoder put in front, from the header that LAME and many others write. 0 = not known"""
    with open(path, 'rb') as f:
        at = 0; h = f.read(10)
        while h[:3] == b'ID3' and len(h) == 10: at += 10 + (h[6] << 21 | h[7] << 14 | h[8] << 7 | h[9]); f.seek(at); h = f.read(10)
        f.seek(at); d = f.read(2000)
    for name in (b'Xing', b'Info'):
        i = d.find(name)
        if i > 0 and len(d) >= i + 144: return d[i + 141] << 4 | d[i + 142] >> 4
    return 0


def _unsure(ffmpeg, path, number, s, form, tags):
    """True when the file does not say where its sound begins. Measured with files from ffmpeg, LAME and Windows: then the copy was 0 to 2048 samples off."""
    codec = s.get('codec_name', ''); rate = float(s['sample_rate'])
    if codec.startswith(('pcm_', 'adpcm_')) or codec in SURE_KINDS: return False
    if codec.startswith('wma'): return form != 'asf' or 'MediaFoundationVersion' not in tags          # made by Windows: exact. Made by ffmpeg: starts 2048 early
    if codec == 'mp3' and form == 'mp3':
        d = _lame_delay(path); return not d or abs((_number(s.get('start_time')) or 0) * rate - d - MOVE) > 2
    if form.startswith('mov') and not s.get('profile', '').startswith('HE'):
        packets = _probe(ffmpeg, path, '-select_streams', 'a:%d' % number, '-read_intervals', '%+#1', '-show_packets').get('packets', [])
        return not any(int(x.get('skip_samples', 0)) for p in packets[:1] for x in p.get('side_data_list', []))
    return True


# ---- writing

def _head(width, rate, n): return struct.pack('<4sI4s4sIHHIIHH4sI', b'RIFF', 36 + n + (n & 1), b'WAVE', b'fmt ', 16, 1, 1, rate, rate * width, width, 8 * width, b'data', n)


def _split(d, width, channels):
    if channels == 1: return [d]
    if width == 2: a = array.array('H', d); return [a[c::channels].tobytes() for c in range(channels)]
    out = []
    for c in range(channels):
        x = bytearray(len(d) // channels)
        for i in range(3): x[i::3] = d[3 * c + i::3 * channels]
        out.append(x)
    return out


def _full(x):
    """True when two samples in a row (24 bit) stand at the very limit"""
    for limit in (b'\xff\xff\x7f' * 2, b'\0\0\x80' * 2):
        i = x.find(limit)
        while i >= 0:
            if i % 3 == 0: return True
            i = x.find(limit, i + 1)
    return False


def _track(ffmpeg, path, number, s, form, tags, rate, new_file, notes, progress):
    """Writes one sound track of the file, one WAV per channel"""
    codec = s.get('codec_name', ''); channels = int(s['channels']); own = float(s['sample_rate']); width = 2 if codec in LOSSLESS and s.get('sample_fmt', '').startswith('s16') else 3
    unsure = _unsure(ffmpeg, path, number, s, form, tags); length = _number(s.get('duration')); start = _number(s.get('start_time')) or 0; wait = 0; slack = 8
    if form.startswith('mov'): wait = max(0, round(start * rate)); slack = 900 * rate / own
    if form == 'ogg': length = length and length - int(s.get('initial_padding') or 0) / own; slack = 900 * rate / own
    if form == 'asf': slack = rate / 10
    if form in ('aac', 'ac3', 'eac3') or form == 'mp3' and unsure: length = None          # only an estimate from the size of the file
    expect = round(length * rate) if length else 0; most = MOST // width; block = width * channels; files = [new_file() for _ in range(channels)]; full = False
    for f in files: f.write(bytes(44))
    done = 0
    while done < wait:
        n = min(STEP, wait - done); done += n
        for f in files: f.write(bytes(n * width))
    call = [ffmpeg, '-hide_banner', '-v', 'error', '-nostdin', *LOCAL, '-i', 'file:' + path, '-map', '0:a:%d' % number, '-vn', '-sn', '-dn']
    if own != rate: call += ['-af', 'aresample=%d:internal_sample_fmt=dblp:filter_size=64' % rate]
    form_out = 's16le' if width == 2 else 's24le'; call += ['-ac', str(channels), '-c:a', 'pcm_' + form_out, '-f', form_out, 'pipe:1']
    with tempfile.TemporaryFile() as said:
        p = subprocess.Popen(call, stdout=subprocess.PIPE, stderr=said, **QUIET)
        try:
            while True:
                d = p.stdout.read(STEP // block * block or block)
                if not d: break
                if len(d) % block: raise ValueError('the sound could not be read completely')
                done += len(d) // block
                if done > most: raise ValueError('too long: a WAV file can not hold more than 4 GB')
                for f, x in zip(files, _split(d, width, channels)):
                    f.write(x)
                    if not full and codec.startswith('pcm_f'): full = _full(x)
                if progress: progress(done, wait + expect)
            bad = p.wait()
        finally:
            if p.poll() is None: p.kill()
            p.stdout.close(); p.wait()
        said.seek(0); said = said.read(20000).strip()
    if bad: raise ValueError('the sound could not be read: ' + _said(said))
    if done == wait: raise ValueError('no audio in the file')
    if expect and done - wait < expect - slack: raise ValueError('file is damaged or cut off: it should have %.2f seconds of sound, only %.2f could be read' % (expect / rate, (done - wait) / rate))
    if said and not expect: raise ValueError('file is damaged: ' + _said(said))
    for f in files:
        if done * width & 1: f.write(b'\0')
        f.seek(0); f.write(_head(width, rate, done * width))
    if unsure: notes.append('The start is not certain: this file does not say where its sound begins. It can be up to 0.05 seconds off.')
    if said: notes.append('The file has small faults, but its length is right. Please listen to it.')
    if full: notes.append('Some peaks reach the highest level of a 24 bit file. Anything louder in the original is cut off in the copy.')


def _plain(text, most, empty):
    x = unicodedata.normalize('NFKD', text); x = ''.join(c for c in x if not unicodedata.combining(c))
    return re.sub('[^A-Za-z0-9 -]+', '_', x).strip(' _-')[:most].strip(' _-') or empty


def _base(path, rate):
    stem, end = os.path.splitext(os.path.basename(path)); s = os.stat(path)
    sign = hashlib.sha256(repr((os.path.normcase(path), s.st_size, s.st_mtime_ns, rate)).encode('utf-8', 'surrogatepass')).hexdigest()[:8]
    return '%s_%s_%s' % (_plain(stem, 32, 'audio'), _plain(end, 5, 'file'), sign)


def _publish(parts, folder, base):
    """Gives the finished files their names, all or none"""
    number = 1
    while True:
        names = [os.path.join(folder, '%s%s_ch%d.wav' % (base, '_%d' % number if number > 1 else '', c)) for c in range(1, len(parts) + 1)]; number += 1; done = []
        if any(map(os.path.lexists, names)): continue
        try:
            for a, b in zip(parts, names):
                if os.name != 'nt' and os.path.lexists(b): raise FileExistsError(b)
                os.rename(a, b); done.append((a, b))          # on Windows this never writes over a file
            return names
        except BaseException as e:
            for a, b in done: os.rename(b, a)
            if not isinstance(e, FileExistsError): raise


def to_wavs(path, folder, rate=48000, notes=None, progress=None):
    path = os.path.abspath(path); folder = os.path.abspath(folder); why, can = _look(path, rate); told = []
    if not can: raise ValueError(why)
    ffmpeg = find_ffmpeg(); info = _probe(ffmpeg, path, '-show_streams', '-show_format', '-select_streams', 'a'); tracks = info.get('streams', [])
    if not tracks: raise ValueError('no audio in the file')
    if any(not int(s.get('channels') or 0) or not int(s.get('sample_rate') or 0) for s in tracks): raise ValueError('the sound could not be read: its kind is not known')
    form = info['format']['format_name']; tags = info['format'].get('tags', {}); parts = []; files = []

    def new_file():
        fd, name = tempfile.mkstemp(prefix='copy_', suffix='.part', dir=folder); parts.append(name); f = os.fdopen(fd, 'wb'); files.append(f); return f
    try:
        os.makedirs(folder, exist_ok=True)
        for i, s in enumerate(tracks): _track(ffmpeg, path, i, s, form, tags, rate, new_file, told, progress)
        for f in files: f.close()
        names = _publish(parts, folder, _base(path, rate)); parts = []
    except OSError as e: raise ValueError('The disk is full.' if e.errno == errno.ENOSPC else 'the copy could not be written: %s' % (e.strerror or e)) from e
    finally:
        for f in files:
            try: f.close()
            except OSError: pass
        for p in parts:
            if os.path.exists(p): os.remove(p)
    if notes is not None: notes += dict.fromkeys(told)
    return names
