"""python sort_omf.py <file.omf> <markers.txt> <template.ptxt or .txt> <remove list.csv> <new folder> <name> [folder with the WAVs, to leave out flat clips]
Writes <name>.omf (every clip on its suggested track) and <name> track plan.csv. The source and the audio files are only read; no clip is moved in time or cut.
Identical channels stay out of the new file as listening\\remove_list.py suggests (User, 27 Dec 2026: dialogue loses both, effects and music lose one);
the track plan lists them as "left out". Flat clips (no signal or barely any) stay out too, but only after every clip has its track,
so an empty place stays there and nobody else moves to another track (User, 27 Dec 2026).
The app uses the same three steps: read(), sort() (again after every boom choice) and save()."""
import csv, os, re, sys
from collections import Counter, defaultdict, namedtuple
from types import SimpleNamespace
HERE = os.path.dirname(os.path.abspath(__file__))
for d in ('formats', 'listening'): sys.path.append(os.path.join(HERE, '..', d))
import mics
from inputs import markers_from_export
from report import START, tc
from scenes import Clip, assign
import suggest
from recognize import Info, Listen, recognize
from timeline import read_timeline, write_sorted
from tracks import MARKED, duplicates, futz_ranges, numbers, order_of, place, share, template_names, what

Row = namedtuple('Row', 'clip to kind scene check reason')      # to: track name, or LEFT_OUT
LEFT_OUT = 'left out'
MARKS = {'voice': 'dialogue', 'effect': 'SFX', 'foley': 'foley', 'music': 'music'}          # what the user can say about a clip: our kind and the word for it


class Refused(SystemExit):
    """Something does not fit; the message is for the user. Nothing was written."""


def identical(path):
    """Sort Listener's list of identical channels -> {(track, start, end): reason} left out, {same: reason} kept but "please check"."""
    with open(path, newline='', encoding='utf-8-sig') as f: R = list(csv.DictReader(f, delimiter=';'))
    if bad := {r['Suggestion'] for r in R} - {'remove', 'keep'}: raise Refused('refused: unknown suggestion in the list: %s' % bad)
    key = lambda r: (r['Track'], int(r['Start sample']), int(r['End sample']))
    return {key(r): r['Reason'] for r in R if r['Suggestion'] == 'remove'}, {key(r): r['Reason'] for r in R if r['Suggestion'] == 'keep' and r['Check']}


def read(omf, txt, template, gone, look, start=START, fps=25, clips=None, flat=None, audio=None, say=lambda i, n: None, speech=None, known=None, one=None):
    """one: does the whole video play in one place, see suggest.assign(). known: what every recording is, from recognize.py. audio: remove_list.Audio, to find a microphone that the editor put on another track by its sound; say: how far that is. gone, look: as identical() gives them. flat: {(track, start, end): reason}, as flat_list.flat_places() gives them; one side of a stereo sound stays as long as the other side has sound. speech: {(track, start, end): ('yes', 'no' or 'unsure', reason)} for body-cam clips, from listening/speech.py. txt: '' = no marker file, the scenes are suggested from the recording names. -> everything that sort() and save() need"""
    T = clips or read_timeline(omf); ident = {(c.track, c.start, c.end): c for c in T}
    if len(ident) != len(T): raise Refused('refused: two clips on one track have the same time')
    quiet = flat or {}; flat = _flat(quiet, gone, ident)
    if lost := [k for k in (*gone, *look, *flat) if k not in ident]: raise Refused('refused: the list of clips to leave out does not belong to this OMF, for example %s' % (lost[0],))
    C = [Clip(c.track, c.start, c.end, c.name) for c in T]; futz, alone = futz_ranges(markers_from_export(txt, 'futz'), markers_from_export(txt, 'futz end')) if txt else ([], [])
    if txt: M = markers_from_export(txt); G = assign(C, M, True, known); n = len(M); moments = None
    else: G, moments = suggest.assign(C, None, known, one); n = max(g['scene'] for g in G)
    out = {c for g in G for c in g['clips'] if c[:3] in gone}; same = mics.same_sound(G, lambda c: ident[c[:3]].wav, audio, out, say) if audio else {}
    return _number(SimpleNamespace(omf=omf, clips=T, ident=ident, gone=gone, look=look, flat=flat, groups=G, scenes=n, moments=moments, futz=futz, futz_alone=alone, template=template_names(template),
                           left_out=out, same=same, known=known, speech=speech or {}, start=start, fps=fps, one=one, quiet=quiet, marks={'files': {}, 'clips': {}}))


def _flat(quiet, gone, ident):
    """quiet: every clip without signal. -> those that go: not the ones that go for another reason, and not one side of a stereo sound whose other side has sound"""
    flat = {k: v for k, v in quiet.items() if k not in gone}; other = lambda k: (k[0][:-1] + {'L': 'R', 'R': 'L'}[k[0][-1]], *k[1:]) if k[0].endswith(('_L', '_R')) else k
    return {k: v for k, v in flat.items() if other(k) in flat or other(k) not in ident}


def _number(job):
    """g['mics']: {source track: microphone number, from 0} of a group, exactly as place() counts them. Flat ones keep their number."""
    for g, m in zip(job.groups, numbers(job.groups, job.left_out, job.same)): g['mics'] = m
    return job


def change_scenes(job, edits):
    """Only without a marker file. edits: {start of a moment: True = a new scene starts here, False = same scene as before}"""
    job.groups, job.moments = suggest.assign([c for g in job.groups for c in g['clips']], edits, job.known, job.one); job.scenes = max(g['scene'] for g in job.groups); _number(job)


def marked_kind(job, rec, kind):
    """Our kind for what the user says about a recording. Dialogue is a recorder when several microphones play at the same time, and a camera stays a camera"""
    if kind != 'voice': return kind
    if job.known.info[rec].kind in ('recorder', 'camera', 'interview', 'voice'): return job.known.info[rec].kind
    same = Counter((c.start, c.end) for c in job.clips if job.known.rec(c.name) == rec and c.track[-2:] not in ('_L', '_R')); return 'recorder' if max(same.values(), default=0) > 1 else 'voice'


def mark(job, marks, gone=None, look=None):
    """The user says what a clip is, when the program cannot hear it (30 Dec 2026: "mark or flag the files as sfx, music, foley, dialog"). marks: {'files': {recording: one of MARKS}, 'clips': {(track, start, end): one of MARKS}}, always all of them. A mark counts for the whole recording; only in a body-cam recording for one clip, because there some clips have dialogue and others do not.
    gone, look: the identical channels for these kinds, as for read(). Without a marker file change_scenes() comes after this."""
    if not hasattr(job, 'first'): job.first = dict(job.known.info)
    info = job.known.info; info.clear(); info.update(job.first); info.update({r: Info(marked_kind(job, r, k), MARKED + MARKS[k], True, info[r].to if k == info[r].kind else '') for r, k in marks['files'].items() if r in info}); job.marks = marks
    if gone is not None: job.gone, job.look = gone, look; job.flat = _flat(job.quiet, gone, job.ident); job.left_out = {c for g in job.groups for c in g['clips'] if c[:3] in gone}
    for g in job.groups: i = info[g['rec']]; g.update(kind=i.kind, why=i.why, to=i.to)
    _number(job)


def _by_marks(job):
    """The groups for place(): body-cam clips that the user marked as something else than dialogue are taken out of theirs"""
    out = []
    for g in job.groups:
        l = defaultdict(list)
        for c in g['clips']: k = job.marks['clips'].get(c[:3]) if what(g) == 'bodycam' else None; l[None if k == 'voice' else k].append(c)
        out += [g] if set(l) == {None} else [dict(g, clips=x) if k is None else dict(g, clips=x, kind=k, why=MARKED + MARKS[k]) for k, x in l.items()]
    return out


def sort(job, boom=None):
    """boom: {recording without take number: which microphone, from 0, or None = no boom}. -> [Row] for every clip, in time order"""
    scene = {c: g for g in job.groups for c in g['clips']}; out = []; known = job.known or recognize(scene)
    speech = {c: ('no', 'flat') if c[:3] in job.flat else job.speech[c[:3]] for c in scene if c[:3] in job.flat or c[:3] in job.speech}
    speech.update({c: ('yes', '') for c in scene if job.marks['clips'].get(c[:3]) == 'voice'})
    for p in place(_by_marks(job), job.scenes, job.template, futz=job.futz, futz_alone=job.futz_alone, boom=boom, left_out=job.left_out, same=job.same, speech=speech):
        g = scene[p.clip]; asks = g['check'] and p.kind not in ('bodycam', 'interview', 'music', 'stem', 'video', 'foley') and not (p.kind == 'effect' and MARKED in p.reason)        # these have the same tracks in every scene, so a doubt about the scene changes nothing
        if p.clip[:3] in job.flat: out.append(Row(p.clip, LEFT_OUT, p.kind, g['scene'], False, job.flat[p.clip[:3]])); continue
        why = [g['reason']] * asks + [p.reason] * bool(p.reason) + [job.look[k] for k in [p.clip[:3]] if k in job.look]
        ask = p.check or p.clip[:3] in job.look or asks and job.moments is None      # without markers a doubt about a scene is shown once, in the list of scenes
        out.append(Row(p.clip, p.track, p.kind, g['scene'], ask, '; '.join(why)))
    out += [Row(c, LEFT_OUT, known.info[scene[c]['rec']].kind, scene[c]['scene'], False, job.gone[c[:3]]) for c in scene if c in job.left_out]
    return sorted(out, key=lambda r: (r.clip.start, r.to == LEFT_OUT))


def extra_tracks(rows, template):
    """The tracks for the second file: all that the template does not have, also DX C (User, 30 Dec 2026: "can everything like that go in the second aaf"). So Match Tracks finds a track for everything in the first file, and never one for the second file.
    The left and right side of a stereo track of the template (MUS S1_L) stay in the first file. When nothing fits on the template there is no second file. -> {track name}"""
    have = {re.sub(r' \(Stereo\)$', '', t) for t in template}; wide = {t[:-9] for t in template if t.endswith(' (Stereo)')}; on = {r.to for r in rows} - {LEFT_OUT}
    far = {t for t in on if t not in have and not (t[-2:] in ('_L', '_R') and t[:-2] in wide)}; return far if far != on else set()


def shared(rows, template, was=None):
    """For a second OMF with the extra microphones: DX and DX B scenes share one set of extra tracks, named as copies of the last DX track, see duplicates(). No clip changes between fitting and not fitting. was: gets {name of the copy: name before}"""
    on = share([(r.to, r.scene, r.clip.start, r.clip.end) for r in rows], template); new = duplicates(set(on) - {LEFT_OUT}, template)
    if was is not None: was.update({b: a for a, b in new.items()})
    return [r._replace(to=new.get(t, t)) for r, t in zip(rows, on)]


def save(job, rows, omf, plan='', extra='', write=None):
    """write(path, rows) -> track names: another way to make the files, for an AAF from sort_aaf.writer(). Writes the new OMF. plan: path of a list of all clips, only for us (User, 30 Dec 2026: the program does not save one). extra: path of a second OMF for everything that has no track in the template, '' = everything in one file. Refuses to write over a file. -> the track names of the first OMF, top to bottom"""
    for p in filter(None, (omf, plan, extra)):
        if os.path.exists(p): raise Refused('refused: already exists: ' + p)
    far = extra_tracks(rows, job.template) if extra else set(); stay = [r for r in rows if r.to != LEFT_OUT]; second = [r for r in stay if r.to in far]; first = [r for r in stay if r.to not in far]
    def as_omf(path, part):
        to = {job.ident[r.clip[:3]].id: r.to for r in part}; return write_sorted(job.omf, path, to, order_of(to.values(), job.template), leave_out={c.id for c in job.clips} - set(to))
    write = write or as_omf
    if len(rows) != len(job.clips): raise Refused('refused: the plan does not have every clip')
    if second: write(extra, second)
    try: tracks = write(omf, first)
    except BaseException:
        if second: os.remove(extra)         # never half of the work
        raise
    if not plan: return tracks
    with open(plan, 'x', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f, delimiter=';'); w.writerow(['Start', 'End', 'Clip', 'From track', 'To track', 'Scene', 'Kind', 'Check', 'Reason'] + ['File'] * bool(second)); t = lambda s: tc(s, job.start, job.fps)
        for r in rows: w.writerow([t(r.clip.start), t(r.clip.end), r.clip.name, r.clip.track, r.to, r.scene, r.kind, 'please check' if r.check else '', r.reason] + ['' if r.to == LEFT_OUT else os.path.basename(extra if r.to in far else omf)] * bool(second))
    return tracks


def build(omf, txt, template, removals, out, name, flat=None, audio=None):
    if os.path.exists(out): raise Refused('refused: already exists: ' + out)
    from speech import dialogue
    T = read_timeline(omf); job = read(omf, txt, template, *identical(removals), clips=T, flat=flat, audio=audio, known=recognize(T, audio and Listen(audio, dialogue))); rows = sort(job); os.makedirs(out)
    return rows, save(job, rows, os.path.join(out, name + '.omf'), os.path.join(out, name + ' track plan.csv')), {**job.gone, **job.flat}


if __name__ == '__main__':
    flat = audio = None
    if sys.argv[7:]:
        from flat_list import flat_places
        from remove_list import Audio
        audio = Audio(sys.argv[7]); flat = flat_places(read_timeline(sys.argv[1]), audio)
    rows, tracks, gone = build(*sys.argv[1:7], flat, audio); print(len(rows) - len(gone), 'clips on', len(tracks), 'tracks,', len(gone), 'left out'); print(tracks)
