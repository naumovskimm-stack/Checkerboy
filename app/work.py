"""Everything the window does, without the window: read and check the files, list the boom choices, make the sound to listen to, remember choices.
Only reads the OMF, the text export and the audio. Every message in Problem is written for the user."""
import array, json, math, os, re, shutil, struct, sys, tempfile, wave
from collections import defaultdict, namedtuple
from fractions import Fraction
HERE = os.path.dirname(os.path.abspath(__file__))
for d in ('sorting', 'formats', 'listening'): sys.path.append(os.path.join(HERE, '..', d))
import sort_aaf, sort_omf
from embed import LIMIT, embed
from flat_list import flat_places
from inputs import export_info, markers_from_export
from mix_pairs import clips_with_wavs
from open_aaf import open_aaf
from remove_list import suggest
from safe_names import odd, safe, safe_file
from scan_wavs import find_audio
from rates import in_words, own, rate, written
from recognize import Listen, recognize
from scenes import RATE, Clip, recording
from speech import dialogue
from suggest import assign as suggest_scenes
from room import one_room
from sounds import Sounds, Unreadable, lay, relink, scan_all, take_back
from timeline import OmfError, _Omf, read_timeline
from tracks import EDITOR, booms, music_pairs, series, suggested_boom, template_names, what
from unpack import sound_inside, unpack

TEMPLATE = os.path.join(HERE, 'template-empty.txt')
SECONDS = 5
MIXES = ' editor mixes'      # end of the name of the second OMF or AAF when it holds only finished mixes of the editor, see in_second()
SAME = 'music', 'stem', 'video'          # kinds that stay stereo, also when both sides are the same sound
SURE = 'bodycam', 'interview', 'voice', 'video', 'stem'         # their left and right side can be the same sound; then one stays and there is nothing to ask
STEPS = ('Reading the file', 'Checking the audio files', 'Finding out what each clip is', 'Looking for identical channels', 'Looking for flat clips', 'Looking for the same mic on other tracks', 'Looking for dialogue in body-cam clips', 'Sorting the clips')     # one loading bar for each
Take = namedtuple('Take', 'start end scene mics numbers')    # mics: track names; numbers: which microphone each one is, from 0, as the sorting counts them


class Problem(Exception):
    pass


def audio_folder(omf, wavs):
    """The folder with all WAVs of the OMF: "Audio Files" beside it, or the folder of the OMF itself."""
    here = os.path.dirname(os.path.abspath(omf)); best = None
    for d in (os.path.join(here, 'Audio Files'), here):
        have = {n.lower() for n in os.listdir(d)} if os.path.isdir(d) else set(); lost = sorted(w for w in wavs if w.lower() not in have)
        if not lost: return d
        if best is None or len(lost) < len(best): best = lost
    raise Problem('%d of the %d audio files are missing, for example:\n%s\n\nThe folder "Audio Files" must be in the same folder as the OMF.' % (len(best), len(wavs), best[0]))


def tracks_in(template):
    """Track names of a Pro Tools template (.ptxt, .ptx) or a text export of it"""
    name = os.path.basename(template)
    try: names = template_names(template)
    except (ValueError, IndexError, struct.error): raise Problem('I cannot read the tracks in this Pro Tools file:\n%s\n\nYou can use a text export of it: File > Export > Session Info as Text.' % name)
    if not names: raise Problem('There are no tracks in this template file:\n' + name)
    return names


def check_export(txt, start, fps, wavs):
    """The text export must come from a session that holds this OMF or AAF, at the same times. -> (could its file list be checked, start and frame rate of the session)"""
    i = export_info(txt); scenes = markers_from_export(txt); again = '\n\nIn Pro Tools: File > Export > Session Info as Text, with markers and the file list switched on.'; stem = lambda w: os.path.splitext(w)[0].lower()
    if i['rate'] is None: raise Problem('This is not a text export from Pro Tools.' + again)
    if i['rate'] != RATE: raise Problem('The session is %g Hz. Only 48000 Hz works for now.' % i['rate'])
    if not i['fps'] or round(i['fps']) != round(fps): raise Problem('The session and the file from the editor do not have the same frame rate (session: %s, editor: %s).' % (in_words(i['fps']) if i['fps'] else 'not known', in_words(fps)))
    if digits(0, i['start'], i['fps']) != digits(0, start, fps): raise Problem('The session does not start at the same time as the file from the editor, which starts at %s.' % sort_omf.tc(0, start, fps))
    if wavs and i['wavs'] and not {stem(w) for w in i['wavs']} & {stem(w) for w in wavs}: raise Problem('The markers are from another episode: none of the audio files of the editor are in that session.')
    if i['beats']: raise Problem('%d markers count in bars and beats. Set them to Absolute in Pro Tools and export again.' % i['beats'])
    if not scenes: raise Problem('There are no markers named "scene" in this file.' + again)
    return bool(wavs and i['wavs']), (i['start'], i['fps'])


def digits(s, start, fps): return sort_omf.tc(s, start, fps).replace(';', ':')


def clock(omf, tc):
    """tc: from clips_with_wavs(), (start frame, 24, 25 or 30) or None. -> (start frame, real frame rate, see rates.py), what to tell about it.
    The timecode of an OMF only counts whole numbers: 30 can be 29.97, and 24 can be 23.976. The rate of the timecode track says which, or else that of the picture track."""
    o = _Omf(omf); mine = None; other = []; drop = False
    for s in o.refs(o.timeline, 'MOBJ:Slots'):
        up, down = struct.unpack('<ii', o.get(s, 'MSLT:EditRate')); seg = o.ref(s, 'MSLT:Segment'); x = Fraction(up, down) if down > 0 else None
        if o.cls(seg) == 'TCCP': mine = x; drop = o.key(seg, 'TCCP:Drop') is not None and any(o.get(seg, 'TCCP:Drop'))
        elif x and rate(x): other.append(x)
    if tc is None:
        return (0, rate(other[0]) if other else 25), 'This file has no timecode, so the times in Checkerboy start at 00:00:00:00%s. The sorting is not changed by this.' % ('' if other else ' and count 25 frames in a second')
    if tc[1] not in (24, 25, 30): raise Problem('This file has %d frames in a second. Checkerboy works with 24 to 30 (23.976, 24, 25, 29.97 and 30).' % tc[1])
    real = next((x for x in [mine] * (mine is not None) + other if (r := rate(x)) and round(r) == tc[1] and x.denominator > 1), Fraction(30000, 1001) if drop and tc[1] == 30 else tc[1])
    return (tc[0], written(rate(real, drop), mine or tc[1])), ''


class Folder:
    """A temporary folder that outlives the program that made it. The window clears it"""
    def __init__(self, name): self.name = name
    def cleanup(self): shutil.rmtree(self.name, ignore_errors=True)


def forward(say):
    """A bar never goes back (User, 30 Dec 2026: "it even restarted"). What a step has shown stays, also when it later cannot say how far it is"""
    last = [None, None]
    def out(step, part=None, note=''):
        if step != last[0]: last[:] = step, None
        if last[1] is not None: part = max(last[1], part or 0)
        last[1] = part; say(step, part, note)
    return out


def read(omf, template, temp, memory, say):
    """Everything that "Read and sort" does before the window sorts, in the second program (beside.py). -> job"""
    job = prepare(omf, '', template, say, temp); listen_again(job, memory.marks(job))
    if job.keep:          # else the folders go when this program ends
        for t in (job.keep, getattr(job.keep, 'more', None)): t and t._finalizer.detach()
        job.keep = Folder(job.keep.name)          # the folder of the copies is inside this one, or it is this one
    return job


def heard(job, marks, say=None):
    """listen_again() in the second program. -> what is new in the notebook of the job"""
    listen_again(job, marks, say); return job.again


def prepare(omf, txt='', template=TEMPLATE, say=lambda step, part=None, note='': None, temp=None):
    """Reads and checks everything. Without txt (the scene markers) the scenes are suggested; the window never gives txt since 30 Dec 2026 (user: no markers from Pro Tools), only our tests do. -> job for sort_omf.sort() and .save(), with .folder, .notes and .stamp added.
    The sound of an embedded OMF or AAF is taken out into a new folder inside temp; job.folder is then that folder, and job.unpacked is True.
    An AAF is made into an OMF first (formats\\open_aaf.py); when all its sound files lie in one folder beside it, they are used there.
    Sound files that are not mono WAV or AIFF get WAV copies in a new folder inside temp, and job.omf is then an OMF that plays the copies; job.source is always the one that was chosen.
    say(step, part, note): which of STEPS it is at, how much of that step is done (0 to 1, None = not known), and a few words for beside the bar"""
    for p in filter(None, (omf, txt, template)):
        if not os.path.isfile(p): raise Problem('This file is not there any more:\n' + p)
    tracks_in(template); say = forward(say)
    say(0); stamp = _stamp(omf); source = omf; box = folder = None; notes = []; aaf = omf.lower().endswith('.aaf')
    if aaf or sound_inside(omf):
        box = tempfile.TemporaryDirectory(prefix='checkerboy inside ', dir=temp, ignore_cleanup_errors=True); temp = box.name; new = os.path.join(temp, 'omf'); out = lambda done, total: say(0, .9 * done / (total or 1), 'Taking the sound out')
        omf, folder = open_aaf(omf, new, out, notes) if aaf else unpack(omf, new, out); say(0, .9)
    own_sound = bool(box) and os.path.normcase(os.path.abspath(folder)).startswith(os.path.normcase(os.path.abspath(new)))          # it was taken out or copied; else an AAF plays files that lie on the disk
    if box and not own_sound: own_sound = os.path.normcase(os.path.abspath(folder)) not in [os.path.normcase(os.path.abspath(os.path.join(os.path.dirname(source), n))) for n in ('', 'Audio Files')]          # Pro Tools looks for the sound beside the new OMF, or in "Audio Files" there; from any other folder it is copied when saving
    clips = read_timeline(omf)
    if not clips: raise Problem('There are no clips in this file.')
    tc = clips_with_wavs(omf)[1]
    tc, note = clock(omf, tc); wavs = {c.wav for c in clips}; notes += [note] * bool(note)
    if txt:
        sure, there = check_export(txt, *tc, () if box else wavs)          # the files of an embedded OMF get other names in Pro Tools
        if not sure: notes.append('The text export has no file list that I can compare, so I could not check that it belongs to this file.')
        if in_words(there[1]) != in_words(tc[1]): tc = there[0], written(there[1], own(tc[1]))          # the user's session knows the real rate
    folder = folder or audio_folder(omf, wavs); say(1, 0)
    keep, omf, copies, made, bad, more = relink(omf, folder, wavs, temp, lambda i, n: say(1, .5 * i / n, 'Making WAV copies, %d of %d' % (i, n)))
    if made:
        clips = read_timeline(omf); wavs = {c.wav for c in clips}; w = min(made)
        notes.append('%d sound file%s not mono 48000 Hz WAV or AIFF, for example %s (%s). I made WAV copies to work with. Your own files stay as they are.%s' % (len(made), ' is' if len(made) == 1 else 's are', w, made[w], '' if own_sound else '\n\nWhen you save, the copies go into this folder, because Pro Tools needs them there:\n%s\n\nWith "Embedded" they go into the new file.' % folder)); notes += more
    for w in bad:
        try:
            with open(os.path.join(folder, w), 'rb') as f: rate = find_audio(f, os.fstat(f.fileno()).st_size)[0][2]
        except (OSError, ValueError, struct.error): continue            # it is in the list of files that could not be read, below
        if rate != RATE: raise Problem('The audio is %d Hz, for example %s, and I could not make a copy with 48000 Hz:\n%s' % (rate, w, bad[w]))
    W, group = scan_all(folder, copies, lambda i, n: (i % 25 == 0 or i == n or n < 500) and say(1, (.5 + .5 * i / n) if keep else i / n, '%d of %d files' % (i, n)))
    good = {w.lower() for w in W if not W[w].problem} - {w.lower() for w in bad}; why = {**{w.lower(): W[w].problem for w in W}, **{w.lower(): x for w, x in bad.items()}}
    if bad := sorted(w for w in wavs if w.lower() not in good): notes.append('%d audio file%s could not be read completely, for example %s (%s). Their clips stay in.' % (len(bad), 's' * (len(bad) > 1), bad[0], why.get(bad[0].lower(), 'not a kind of audio file that the program knows')))
    by = defaultdict(list); audio = Sounds(folder, copies); R = []; moments = []; done = 0; say(2, 0); known = recognize([c for c in clips], Listen(audio, dialogue), lambda i, n: say(2, i / n)); say(3, 0); kind = known.kind
    for c in clips:
        if c.wav.lower() in good: by[recording(c.name)].append(c)          # a file that cannot be read cannot be compared; its clips stay in
    for l in by.values(): moments += together(l)
    size = [sum(c.end - c.start for c in l) * (1 if len({group.get(c.wav, c.wav) for c in l}) == len(l) else 20) for l in moments]      # moments with copies take much longer
    for l, z in zip(moments, size): now = lambda part: say(3, (done + z * part) / (sum(size) or 1)); R += identical(l, audio, group, kind(l[0].name), now); done += z; say(3, done / (sum(size) or 1))
    flat = {}; say(4, 0)
    for i in range(0, len(clips), 10): flat.update(flat_places(clips[i:i + 10], audio)); say(4, min(1, (i + 10) / len(clips)))
    say(5, 0)
    gone, look = both(R)
    one = None; first = 0          # the part of this step that the video took
    if not txt and sum(m['new'] for m in suggest_scenes([Clip(c.track, c.start, c.end, c.name) for c in clips], None, known, False)[1]) > 1: first = .5; one = one_room(source, lambda part: say(5, .5 * part, 'Looking at the video'))
    job = sort_omf.read(omf, txt, template, gone, look, *tc, clips=clips, flat=flat, audio=Sounds(folder, copies), say=lambda i, n: say(5, first + (1 - first) * i / n), known=known, one=one)
    say(6, 0); cams = [c for c in clips if kind(c.name) == 'bodycam' and (k := (c.track, c.start, c.end)) not in gone and k not in job.flat]
    if cams: heard = dialogue(cams, Sounds(folder, copies), lambda i, n: say(6, i / n)); job.speech = {(c.track, c.start, c.end): heard[c.id] for c in cams if c.id in heard}
    say(7)
    if box: box.more, keep = keep, box          # the folder of the copies is inside this one
    job.folder, job.notes, job.stamp, job.audio, job.source, job.copies, job.converted, job.keep, job.unpacked, job.group, job.good, job.again, job.found = folder, notes, stamp, Sounds(folder, copies), source, copies, len(made), keep, own_sound, group, good, {}, (gone, look)          # keep: the temporary folder lives as long as the job
    if job.futz_alone: notes.append('"futz" without a "futz end" after it at: ' + ', '.join(sort_omf.tc(s, *tc) for s in job.futz_alone))
    return job


def together(clips):
    """The clips of one recording -> one list for each time that they play. Identical channels are only looked for among clips that play at the same time, and this gives the same"""
    out = []; end = None
    for c in sorted(clips, key=lambda c: c.start):
        if end is None or c.start >= end: out.append([]); end = c.end
        out[-1].append(c); end = max(end, c.end)
    return out


def identical(clips, audio, group, kind, say=None):
    """Rows of remove_list.suggest() for clips of one recording that play at the same time"""
    return stereo(suggest(clips, audio, group, lambda name: 'effect'), clips) if kind in SAME else suggest(clips, audio, group, lambda name: 'effect' if kind == 'foley' else kind, say)          # foley is only a word of the user, for the search it is an effect


def both(rows):
    """-> {clip that goes: why}, {clip that stays, with a question: why}"""
    key = lambda r: (r.clip.track, r.clip.start, r.clip.end)
    return {key(r): 'same sound on the left and right side: one stays' if r.kind in SURE else r.reason for r in rows if r.suggestion == 'remove'}, {key(r): r.reason for r in rows if r.suggestion == 'keep' and r.check and r.kind not in SURE}


def mark_of(job, clip):
    """Where the user's word about this clip is kept, and for which clips it counts: ('files', recording), or ('clips', [this clip and its other side]) in a body-cam recording. -> which of the two, its keys, how many clips"""
    rec = job.known.rec(clip.name)
    if getattr(job, 'first', job.known.info)[rec].kind != 'bodycam': return 'files', [rec], sum(job.known.rec(c.name) == rec for c in job.clips)
    l = [k for k, c in job.ident.items() if k[1:] == (clip.start, clip.end) and job.known.rec(c.name) == rec]; return 'clips', l, len(l)


def to_hear(job, marks): return [(r, k) for r, k in ((r, sort_omf.marked_kind(job, r, k)) for r, k in marks['files'].items()) if (r, k) not in job.again]


def listen_again(job, marks, say=None):
    """What is left out as an identical channel depends on the kind of clip (dialogue loses both, music neither of its sides), so a marked recording is compared again. Changes nothing in the job but its notebook, so it can run beside the window"""
    l = to_hear(job, marks)
    for i, (rec, kind) in enumerate(l):
        R = [r for m in together(c for c in job.clips if job.known.rec(c.name) == rec and c.wav.lower() in job.good) for r in identical(m, job.audio, job.group, kind)]
        job.again[rec, kind] = both(R); say and say((i + 1) / len(l))


def mark(job, marks):
    """marks: see sort_omf.mark(). After listen_again() for the same marks"""
    here = {k: job.known.rec(c.name) for k, c in job.ident.items()}; marked = {r: sort_omf.marked_kind(job, r, k) for r, k in marks['files'].items()}; out = []
    for i in (0, 1): d = {k: v for k, v in job.found[i].items() if here[k] not in marked}; [d.update(job.again[x][i]) for x in marked.items()]; out.append(d)
    sort_omf.mark(job, marks, *out)


def stereo(rows, clips):
    """Music stays stereo, also when both sides are the same sound (User, 27 Dec 2026). rows: from suggest() for these clips of one recording. A real copy on other tracks still goes."""
    pair = {c.id: i for i, l in enumerate(music_pairs(clips)) for c in l}; stay = {(r.pair, pair[r.clip.id]) for r in rows if r.suggestion == 'keep'}
    return [r for r in rows if r.suggestion == 'keep' or (r.pair, pair[r.clip.id]) not in stay]


def dropped(paths, row=None):
    """Which file is which, for files dropped onto the window. row: 'template' when they landed on that row. -> {'omf' or 'template': path}, or a Problem and nothing changes.
    The template is remembered for later, so a text file or a session changes it only on its own row. A .ptxt is always the template."""
    out = {}
    for p in map(os.path.normpath, paths):
        name = os.path.basename(p) or p; end = os.path.splitext(p)[1].lower()
        if os.path.isdir(p): raise Problem('"%s" is a folder. Please drop the OMF or AAF file itself. It stays in its folder, beside its audio.' % name)
        if end in ('.omf', '.aaf'): k = 'omf'
        elif end in ('.ptxt', '.ptx'):
            if row != 'template' and end == '.ptx': raise Problem('This is a Pro Tools session:\n%s\n\nIs it your template? Then drop it on the row "Your template".' % name)
            tracks_in(p); k = 'template'
        elif end != '.txt': raise Problem('I cannot use this file:\n%s\n\nPlease drop an OMF or AAF, or your Pro Tools template (.ptxt).' % name)
        elif export_info(p)['rate'] is None: raise Problem('This is not a text export from Pro Tools:\n%s\n\nIn Pro Tools: File > Export > Session Info as Text.' % name)
        elif row != 'template': raise Problem('This is a text export from Pro Tools:\n%s\n\nIs it your template? Then drop it on the row "Your template".\nMarkers are not needed: Checkerboy finds the scenes itself.' % name)
        else: tracks_in(p); k = 'template'
        if k in out: raise Problem('These two files are for the same place:\n%s\n%s\n\nPlease drop only one of them.' % (os.path.basename(out[k]), name))
        out[k] = p
    return out


def _stamp(path):
    s = os.stat(path); return '%s|%d|%d' % (os.path.abspath(path).lower(), s.st_size, s.st_mtime_ns)


def recordings(job):
    """The boom choices. -> {recording without take number: [Take]}, only recorders with more than one microphone in the marked scenes"""
    out = {}
    for g in job.groups:
        if what(g) != 'recorder' or g['scene'] > job.scenes: continue
        have = {c.track for c in g['clips'] if c not in job.left_out}; mics = sorted(have, key=g['mics'].get)
        if mics: out.setdefault(series(g['rec']), []).append(Take(g['start'], g['end'], g['scene'], mics, [g['mics'][t] for t in mics]))
    return {k: v for k, v in sorted(out.items(), key=lambda i: i[1][0].start) if max(len(t.mics) for t in v) > 1}


def is_flat(job, start, end, track):
    """Nothing of this microphone is left in this time: every clip is flat"""
    l = [k for k in job.ident if k[0] == track and start <= k[1] < end]; return bool(l) and all(k in job.flat for k in l)


def _pieces(job, track, a, b):
    return [c for c in job.clips if c.track == track and c.start < b and a < c.end]


def _values(job, track, a, b, pieces=None):
    """What the clips on one source track play between a and b, without fades and clip gain"""
    out = array.array('d', bytes(8 * (b - a)))
    for c in _pieces(job, track, a, b) if pieces is None else pieces:
        s, e = max(a, c.start), min(b, c.end); out[s - a:e - a] = job.audio.values(c.wav, c.wav_start + s - c.start, c.wav_start + e - c.start)
    return out


def mic_values(job, group, track):
    """One track of a group, over the whole time of the group; other recordings on that track are not in it"""
    return _values(job, track, group['start'], group['end'], [job.ident[c[:3]] for c in group['clips'] if c.track == track])


def peaks(v, n):
    """-> (lowest, highest) of n equal pieces. Looks at every sample, so a short sound cannot get lost."""
    size = len(v); out = []
    for i in range(n): a = i * size // n; x = v[a:max(a + 1, (i + 1) * size // n)]; out.append((min(x), max(x)))
    return out


def gain_for(top): return min(30.0, 0.7 / top) if top else 1.0
def sound(v, gain): return array.array('h', [int(x * gain * 32767) for x in v]).tobytes()


def loudest(job, tracks, start, end, seconds=SECONDS):
    """Start of the loudest few seconds, all tracks together, so that there is something to hear. Looks at short pieces only."""
    size = seconds * RATE
    if end - start <= size: return start
    step = max(RATE // 2, (end - start) // 240); at = list(range(start, end, step)); power = [0.0] * len(at)
    for t in tracks:
        for i, a in enumerate(at): x = _values(job, t, a, min(a + 2000, end)); power[i] += math.sumprod(x, x)
    n = max(1, size // step); best = max(range(max(1, len(at) - n + 1)), key=lambda i: (sum(power[i:i + n]), -i))
    return min(at[best], end - size)


def excerpt(job, tracks, start, end, seconds=SECONDS):
    """-> start of the piece, {track: 16 bit audio}. All tracks get the same extra volume, so they can be compared."""
    a = loudest(job, tracks, start, end, seconds); b = min(a + seconds * RATE, end); V = {t: _values(job, t, a, b) for t in tracks}
    top = max((max(map(abs, v), default=0) for v in V.values()), default=0); gain = gain_for(top)
    return a, {t: sound(v, gain) for t, v in V.items()}


def write_wav(path, data):
    with wave.open(path, 'wb') as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE); w.writeframes(data)


def _base(omf): return safe(re.sub(r'_sorted_\d+$', '', os.path.splitext(os.path.basename(omf))[0]))


def odd_signs(asked, omf=''):
    """The special characters that the new OMF does not get, "’ é" for example. asked: the name the user chose. omf: the OMF that was read; its name counts when the new name was made from it by free_name()."""
    stem = os.path.splitext(os.path.basename(asked))[0]; l = odd(stem)
    if not l and omf and stem.startswith(_base(omf)): l = odd(os.path.splitext(os.path.basename(omf))[0])
    return ' '.join(c for c in l if c.isprintable()) or ('invisible' if l else '')


def free_name(omf, end='.omf'):
    """First free "<name>_sorted_1", "_2" ... beside the OMF. Any file that starts like this counts, also "_sorted_1 2 of 3.omf". Without special characters."""
    omf = os.path.abspath(omf); base = _base(omf); n = 1
    used = {int(m[1]) for f in os.listdir(os.path.dirname(omf)) if (m := re.match(re.escape(base) + r'_sorted_(\d+)(?=[ .])', f, re.I))} if os.path.isdir(os.path.dirname(omf)) else set()
    while n in used: n += 1
    return base + '_sorted_%d' % n + end


def new_tracks(job, rows):
    """Tracks that Pro Tools has to add, because the template does not have them. -> those of the main OMF, those of the second one"""
    have = {re.sub(r' \(Stereo\)$', '', t) for t in job.template}; far = sort_omf.extra_tracks(rows, job.template); l = [r for r in rows if r.to != sort_omf.LEFT_OUT and r.to not in have]
    return [sort_omf.order_of([r.to for r in l if (r.to in far) == x], job.template) for x in (False, True)]


def in_second(names):
    """What the second file holds, from its tracks. -> (words for the user, end of its name)"""
    mix = [t.startswith(EDITOR) for t in names]; what = 'the extra mics' if any(re.match(r'(DX|DIA)', t, re.I) for t in names) else 'the extra tracks'          # music or effects only: no mics
    return ("the editor's mixes", MIXES) if all(mix) else (what + " and the editor's mixes" * any(mix), what[3:])


def stereo_music(job, rows):
    """What to say when music belongs on stereo tracks of the template: an OMF has only mono tracks (Pro Tools Reference Guide, pages 331, 344 and 555)."""
    have = {t[:-9] for t in job.template if t.endswith(' (Stereo)')}; l = sort_omf.order_of({r.to[:-2] for r in rows if r.kind in ('music', 'stem') and r.to != sort_omf.LEFT_OUT and r.to[-2:] in ('_L', '_R')} & have, job.template)
    if not l: return ''
    return 'An OMF can only hold mono tracks, so left and right come in as two tracks. To put them on your stereo track%s %s: select left and right together, then hold the Windows key and drag them there. The key keeps them in time.' % ('s' * (len(l) > 1), ', '.join(l))


Part = namedtuple('Part', 'head text files names', defaults=('', '', (), ''))          # one part of a message, see ui.message(). files: (name, line below it). names: a short list of tracks


def plain(parts):
    """The words of a message, for the checks"""
    return '\n\n'.join(x for p in parts for x in (*('\n'.join(filter(None, f)) for f in p.files), p.head, p.text, p.names) if x)


def short(names):
    """DX 9, DX 10, DX 11, DX C1 -> DX 9 to DX 11, DX C1"""
    out = []
    for n in names:
        m = re.fullmatch(r'(.*?)(\d+)', n); k, i = (m[1], int(m[2])) if m else (n, None)
        if m and out and out[-1][0] == k and out[-1][2] == i - 1: out[-1][2:] = i, n
        else: out.append([k, n, i, n])
    return ', '.join(a if a == b else a + (' to ' if int(i) - int(re.search(r'\d+$', a)[0]) > 1 else ', ') + b for _, a, i, b in out)


def copies_of(names):
    """The tracks that are copies of a template track, see tracks.duplicates(). -> {'DX 8': ['DX 8.dup1', 'DX 8.dup2']}"""
    out = {}
    for n in names:
        if m := re.fullmatch(r'(.+)\.dup\d+', n): out.setdefault(m[1], []).append(n)
    return out


def _on_copies(job, names):
    """What the copies hold. job.was: the names before, from sort_omf.shared()"""
    was = getattr(job, 'was', {}); c = [n for n in names if was.get(n, '').upper().startswith('DX C')]; l = [n for n in names if n not in c]
    return '\n'.join(short(x) + ': ' + words for x, words in ((l, 'the extra mics'), (c, 'what goes on DX C (calls, futz, a mic whose track is busy)')) if x)


def saved_parts(job, rows, asked, extra, files, inside):
    """What the user has to know after saving"""
    p = files[0]; aaf = p.lower().endswith('.aaf'); k = 'AAF' if aaf else 'OMF'; new, far = new_tracks(job, aaf_rows(job, rows) if aaf else rows); odd = odd_signs(asked, job.source); base = os.path.basename; some = lambda l: '%d track%s' % (len(l), 's' * (len(l) != 1))
    dup = copies_of(far + new); other = [n for n in far if not any(n in l for l in dup.values())]; count = 1 + bool(extra)
    home = os.path.dirname(job.folder) if base(job.folder).lower() == 'audio files' else job.folder; out = [Part(files=[(base(p), 'Import this one first'), (base(files[1]), 'Import this one second. It has ' + in_second(far)[0])] if extra else [(base(p), '')]), Part('Folder', os.path.dirname(p) + ('\nThe audio is inside the file%s.' % ('s' * (count > 1)) if inside else ''))]
    if odd: out.append(Part('I changed the file name', 'Special characters (%s) are out, because Pro Tools can refuse them.' % odd))
    if not inside and not job.unpacked and os.path.normcase(os.path.dirname(p)) != os.path.normcase(home): out.append(Part('First copy %s into this folder, beside the audio' % ('both new OMFs' if extra else 'the new OMF'), home))
    steps = ['Open a copy of your template.'] + ['Click the name of the track %s, then Track > Duplicate. Number of Duplicates: %d.' % (t, len(l)) for t, l in dup.items()] + ['File > Import > Session Data, and choose %s %s.' % ('the first' if extra else 'this', k), 'Click Match Tracks. Set Track Data to Import to None.'] + ['Do the same with the second %s.' % k] * bool(extra and dup)
    out.append(Part('In Pro Tools', '\n'.join('%d. %s' % (i, s) for i, s in enumerate(steps, 1))))
    if dup: out.append(Part('On the copies', '\n'.join(_on_copies(job, l) for l in dup.values())))
    if not extra: new = [n for n in new + far if not any(n in l for l in dup.values())]
    if new: out.append(Part('Your template does not have %s of this %s' % (some(new), k), names=short(new)))
    if not aaf and (t := stereo_music(job, rows)): out.append(Part('Stereo music', t))
    if other and dup and extra: out.append(Part('%s of the second %s %s not in your template' % (some(other), k, 'is' if len(other) == 1 else 'are'), 'In the import window, click the menu beside %s and choose New Track.' % ('it' if len(other) == 1 else 'each of them'), names=short(other)))
    elif extra and not dup: out += [Part('Then %s: %s to add' % (in_second(far)[0], some(far)), names=short(far)), Part('', 'Import the second %s into the same session. To let Pro Tools make all these tracks: in the import window hold Alt, click the menu beside any track, and choose Import As New Track.\nOr make them yourself before you import, with exactly these names. Then Match Tracks finds them.' % k)]
    if job.unpacked and not inside: out.append(Part('Keep the folder "Audio Files" there', 'The sound is now in this folder. Pro Tools needs it:\n%s' % os.path.join(os.path.dirname(p), 'Audio Files')))
    elif job.copies and not inside: out.append(Part('Leave the WAV copies there', 'WAV copies of %d sound file%s are now in this folder. Pro Tools needs them:\n%s' % (job.converted, 's' * (job.converted > 1), job.folder)))
    return out


def samples(job, n): return int(n * RATE // job.fps)          # so long are n frames


def aaf_grid(clips, fps):
    from aaf_writer import grid
    return grid(clips, fps)


def in_use(job, rows, second=False, aaf=False):
    """What an embedded save has to hold. aaf: a recording is in the AAF once for each place inside a frame where its clips start, because an AAF counts in whole frames. -> for the main OMF, and for the second one when there is one: (its share of the clips, [(bytes per sample, samples in the file, first and last sample that a clip plays)] for every audio file)"""
    out = []; stay = [r for r in rows if r.to != sort_omf.LEFT_OUT]; far = sort_omf.extra_tracks(rows, job.template) if second else set()
    for part in ([r for r in stay if r.to not in far], [r for r in stay if r.to in far]):
        W = {}
        clips = [job.ident[r.clip[:3]] for r in part]; one = aaf and aaf_grid(clips, job.fps)          # one step of the AAF: a frame, or one sample when a clip starts inside a frame
        for c in clips: a, b = c.wav_start, c.wav_start + c.end - c.start; k = c.wav, aaf and a % one; x = W.get(k, (a, b)); W[k] = min(a, x[0]), max(b, x[1])
        l = []
        for (w, _), (a, b) in W.items():
            try: block, _, n = job.audio.head(w)[:3]
            except (ValueError, struct.error): block, n = 1, os.path.getsize(os.path.join(job.folder, w))         # saving will say what is wrong with it
            l.append((block, n, a, b))
        if part: out.append((len(part) / len(job.clips), l))
    return out


def embedded_sizes(job, use, handle=None):
    """How big each embedded OMF becomes, in bytes, before anything is written. use: from in_use(). handle: in frames, None = complete recordings. A little too much rather than too little."""
    h = None if handle is None else samples(job, handle); size = os.path.getsize(job.omf)
    return [int(size * share * 1.1) + sum(1500 + block * (max(n, b) if h is None else max(b, min(n, b + h)) - max(0, a - h)) for block, n, a, b in l) for share, l in use]


def most_handles(job, use, top=999):
    """The longest handles in frames with which every embedded OMF stays under the limit, None = not even without handles"""
    if max(embedded_sizes(job, use, 0), default=0) > LIMIT: return None
    lo, hi = 0, top
    while lo < hi:
        n = (lo + hi + 1) // 2
        if max(embedded_sizes(job, use, n), default=0) > LIMIT: hi = n - 1
        else: lo = n
    return lo


def gb(n): return '%.1f GB' % (n / 1e9) if n >= 95e6 else '%d MB' % max(1, round(n / 1e6))


def over(n): return ('just over ' if gb(n) == gb(LIMIT) else 'about ') + gb(n)


def save(job, rows, path, second=False, inside=False, say=None, handle=None, aaf=False):
    """aaf: makes AAFs, always with the audio inside, of any size. second: everything that has no track in the template goes to a second OMF. inside: the audio goes into the OMF (embedded). Never more than one file for each OMF: too big is refused before anything is written (User, 27 Dec 2026).
    handle: with inside, so many frames of sound before and after each clip (user sets them). None = the complete recordings.
    Special characters go out of the file name, because Pro Tools refused an OMF with a curly quote in its name (User, 27 Dec 2026).
    -> path of the second OMF or '', all new OMFs"""
    asked = os.path.abspath(path); path = safe_file(asked); end = '.aaf' if aaf else '.omf'; far = second and new_tracks(job, rows)[1]; extra = os.path.splitext(path)[0] + in_second(far)[1] + end if far else ''
    if not path.lower().endswith(end): raise Problem('The name must end with ' + end)
    for p in filter(None, (path, extra)):
        if os.path.exists(p): raise Problem('This file already exists, and I never write over a file:\n%s\n\n%sPlease choose another name.' % (p, '' if path == asked else 'I take special characters out of the name (%s), because Pro Tools can refuse them. ' % odd_signs(asked)))
    if not os.path.isfile(job.source) or _stamp(job.source) != job.stamp: raise Problem('The file from the editor changed after it was read. Please click "Read and sort" again.')
    if aaf: return _save_aaf(job, rows, path, extra, say, handle)
    if not inside:
        files, folder = job.copies, job.folder; fresh = False
        if job.unpacked: folder = os.path.join(os.path.dirname(path), 'Audio Files'); files = {w: files.get(w) or os.path.join(job.folder, w) for w in sorted({c.wav for c in job.clips})}          # an embedded OMF has no such folder yet
        try:
            if job.unpacked and not os.path.isdir(folder): os.mkdir(folder); fresh = True
            new = lay(files, folder, lambda i, n: say and job.unpacked and say(i / n))
        except OSError as e:
            if fresh: os.rmdir(folder)
            raise Problem('I could not put the %s into this folder:\n%s\n\n%s\n\nNothing was saved. You can switch Embedded on, then %s the new file.' % (*(('sound files', folder) if job.unpacked else ('WAV copies', folder)), 'The disk is full.' if e.errno == 28 else e.strerror or e, 'the sound goes into' if job.unpacked else 'the copies go into'))
        try: sort_omf.save(job, rows, path, extra=extra)
        except BaseException:
            take_back(new)
            if fresh: os.rmdir(folder)
            raise
        return extra, [p for p in (path, extra) if p]
    big = max(embedded_sizes(job, in_use(job, rows, second), handle), default=0); no = 'This is too big for one embedded OMF: %s, and the limit is %s.\n\nPlease choose AAF, which can be bigger, or switch Embedded off. Then the OMF uses the separate audio files.'
    if big > LIMIT: raise Problem(no % (over(big), gb(LIMIT)))
    made = []
    with tempfile.TemporaryDirectory(prefix='checkerboy ', dir=os.path.dirname(path)) as d:          # first the same OMFs as always, then the audio goes in
        a, b = (os.path.join(d, n) for n in ('a.omf', 'b.omf')); sort_omf.save(job, rows, a, extra=b if extra else '')
        try:
            for i, (src, out) in enumerate(x for x in ((a, path), (b, extra)) if x[1]):
                l = embed(src, job.folder, out, handle=None if handle is None else samples(job, handle), say=say and (lambda done, total, i=i: say((i + done / total) / (2 if extra else 1))), copies=job.copies); made += l
                if len(l) > 1: raise Problem(no % ('more than ' + gb(LIMIT), gb(LIMIT)))          # the size was only just too big, and embed() made several files
        except BaseException:
            for p in made: os.remove(p)          # only files that this call made: never half of the work
            raise
    return extra, made


def aaf_rows(job, rows): return sort_aaf.stereo(job, rows)[0]          # with the track names of the AAF: MUS S1 for MUS S1_L and MUS S1_R


def _save_aaf(job, rows, path, extra, say, handle):
    rows, pairs = sort_aaf.stereo(job, rows); made = []
    with tempfile.TemporaryDirectory(prefix='checkerboy ', dir=os.path.dirname(path)) as d:          # everything is finished in here first; the AAF has its own name inside, so the names stay the same
        at = lambda p: os.path.join(d, os.path.basename(p)); order = [at(extra), at(path)] if extra else [at(path)]          # the order in which sort_omf.save() writes
        write = sort_aaf.writer(job, pairs, job.folder, job.copies, None if handle is None else samples(job, handle), say and (lambda p, part: say((order.index(p) + part) / len(order))))
        sort_omf.save(job, rows, at(path), extra=extra and at(extra), write=write)
        try:
            for p in filter(None, (path, extra)): os.rename(at(p), p); made.append(p)
        except BaseException:
            for p in made: os.remove(p)          # only files that this call made: never half of the work
            raise
    return extra, [p for p in (path, extra) if p]


class Memory:
    """Template, boom and scene choices, kept on this computer only."""
    def __init__(self, path):
        self.path = path; self.data = {}
        try:
            with open(path, encoding='utf-8') as f: d = json.load(f)
            if isinstance(d, dict): self.data = d
        except (OSError, ValueError): pass
    def _save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True); tmp = self.path + '.new'
        with open(tmp, 'w', encoding='utf-8') as f: json.dump(self.data, f, indent=1)
        os.replace(tmp, self.path)
    @property
    def template(self):
        t = self.data.get('template'); return t if isinstance(t, str) and os.path.isfile(t) else TEMPLATE
    @template.setter
    def template(self, path): self.data['template'] = path; self._save()
    @property
    def second(self): return self.data.get('second_omf') is not False       # on, until the user switches it off
    @second.setter
    def second(self, yes): self.data['second_omf'] = bool(yes); self._save()
    @property
    def inside(self): return self.data.get('embedded') is True             # the audio inside the new OMF
    @inside.setter
    def inside(self, yes): self.data['embedded'] = bool(yes); self._save()
    @property
    def aaf(self): return self.data.get('embedded_aaf') is True            # an embedded AAF, not an embedded OMF
    @aaf.setter
    def aaf(self, yes): self.data['embedded_aaf'] = bool(yes); self._save()
    @property
    def short(self): return self.data.get('embedded_short') is True        # with handles, not the complete recordings
    @short.setter
    def short(self, yes): self.data['embedded_short'] = bool(yes); self._save()
    @property
    def frames(self): n = self.data.get('embedded_frames'); return n if type(n) is int and 0 <= n < 100000 else 25        # length of the handles; 25 was the only one before
    @frames.setter
    def frames(self, n): self.data['embedded_frames'] = int(n); self._save()
    @property
    def apart(self): return self.data.get('preview_window') is True         # the preview in a window of its own
    @apart.setter
    def apart(self, yes): self.data['preview_window'] = bool(yes); self._save()
    def boom(self, job):
        d = self.data.get('boom', {}).get(job.stamp, {}); most = {k: 1 + max(max(t.numbers) for t in v) for k, v in recordings(job).items()}
        ok = lambda n, k: type(n) is int and 0 <= n < most[k]          # two booms: [first, second]
        return {k: n for k, n in d.items() if k in most and (n is None or ok(n, k) or isinstance(n, list) and len(n) == 2 and n[0] != n[1] and ok(n[0], k) and ok(n[1], k))}
    def set_boom(self, job, boom): self.data.setdefault('boom', {})[job.stamp] = dict(boom); self._save()
    def marks(self, job):
        """What the user said about clips: see sort_omf.mark()"""
        d = self.data.get('kinds', {}).get(job.stamp, {}); recs = {job.known.rec(c.name) for c in job.clips}; keys = {'%d|%d|%s' % (k[1], k[2], k[0]): k for k in job.ident}; ok = lambda x, have: {have[k]: v for k, v in (x.items() if isinstance(x, dict) else ()) if k in have and v in sort_omf.MARKS}
        return {'files': ok(d.get('files'), {r: r for r in recs}), 'clips': ok(d.get('clips'), keys)}
    def set_marks(self, job, marks): self.data.setdefault('kinds', {})[job.stamp] = {'files': dict(marks['files']), 'clips': {'%d|%d|%s' % (k[1], k[2], k[0]): v for k, v in marks['clips'].items()}}; self._save()
    def scenes(self, job):
        have = {m['start'] for m in job.moments}; return {int(k): v for k, v in self.data.get('scenes', {}).get(job.stamp, {}).items() if k.isdigit() and int(k) in have and isinstance(v, bool)}
    def set_scenes(self, job, edits): self.data.setdefault('scenes', {})[job.stamp] = {str(k): v for k, v in edits.items()}; self._save()
    def video(self, job): d = self.data.get('video', {}).get(job.stamp); return d if isinstance(d, dict) else {}          # which video, and where it starts
    def set_video(self, job, d): self.data.setdefault('video', {})[job.stamp] = d; self._save()


def explain(e):
    """Text for the user, or None when it is a fault in the program"""
    if isinstance(e, (Problem, Unreadable, OmfError, SystemExit)): return re.sub('^refused: ', '', str(e))
    if isinstance(e, PermissionError): return 'Windows does not allow this file or folder to be used:\n%s' % (e.filename or e)
    if isinstance(e, OSError): return 'A file could not be read or written:\n%s' % e
    if isinstance(e, ValueError) and str(e).startswith('not a mono'): return 'The program only knows audio files with one channel and 16 or 24 bit:\n%s' % e
