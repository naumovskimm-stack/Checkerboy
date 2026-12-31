"""python mix_pairs.py <file.omf> <results of scan_wavs.py> <new file.csv>   only reads the OMF. A list of suggestions, nothing else.

Finds recordings where the first two tracks hold exactly the same audio. That is probably the recorder's mix pair, so the
boom is probably the third track. Clips belong to one moment when recording name, start and end are the same.
Columns (separator ;): Start, End, Recording, Suggestion, Mix track 1, Mix track 2, Boom probably on, Tracks, Reason,
then for the sorting code: Start sample, End sample (from session start), WAV 1, WAV 2.
Suggestion:
  probably mix pair   3 or more tracks, first two the same, and so in every moment of this recording
  only the pair       first two the same, but there is no other track, so there is no boom to suggest
  not sure            first two the same here, but different in another moment of this recording
Not found by this: a mix pair with a different left and right, one single mix track, and a pair whose two clips are cut differently.
"""
import csv, os, re, struct, sys
from collections import defaultdict, namedtuple
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'formats'))
from scan_wavs import read_results

HEAD = ['Start', 'End', 'Recording', 'Suggestion', 'Mix track 1', 'Mix track 2', 'Boom probably on', 'Tracks', 'Reason', 'Start sample', 'End sample', 'WAV 1', 'WAV 2']
Clip = namedtuple('Clip', 'track start end name wav')
Pair = namedtuple('Pair', 'start end recording suggestion mix1 mix2 boom tracks reason wav1 wav2')


def clips_with_wavs(path):
    """-> [Clip] with the WAV file name of every clip, and the session start in frames and frames per second (None if not found)"""
    from omf_container import load, names
    with open(path, 'rb') as f: A = load(f.read())
    R = {v[1].replace('OMFI:', ''): k for k, v in names(A).items()}
    def v(i, n):
        for (p, t), x in A[i].items():
            if p == R.get(n): return x.d
    u = lambda b: struct.unpack('<I', b)[0]
    ar = lambda b: struct.unpack_from('<%dI' % ((len(b) - 2) // 4), b, 2)
    s = lambda b: b.rstrip(b'\0').decode('utf-8', 'replace')
    mobs = {v(i, 'MOBJ:MobID'): i for i in ar(v(1, 'HEAD:Mobs'))}; out = []; tc = None
    def wav(mob):                    # clip name -> source -> WAV file name
        for _ in range(4):
            md = v(mob, 'SMOB:MediaDescription')
            for l in ar(v(u(md), 'MDES:Locator') or b'\0\0') if md else ():
                if v(l, 'MACL:FileName'): return s(v(l, 'MACL:FileName'))
            mob = mobs[v(u(v(ar(v(mob, 'MOBJ:Slots'))[0], 'MSLT:Segment')), 'SCLP:SourceID')]
        raise ValueError('no audio file name for a clip')
    for m in mobs.values():
        if v(m, 'OOBJ:ObjClass') != b'CMOB': continue
        for slot in ar(v(m, 'MOBJ:Slots')):
            seg = u(v(slot, 'MSLT:Segment'))
            if v(seg, 'OOBJ:ObjClass') == b'TCCP': tc = (u(v(seg, 'TCCP:Start')), struct.unpack('<H', v(seg, 'TCCP:FPS')[:2])[0])
            if v(seg, 'OOBJ:ObjClass') != b'SEQU': continue
            track = s(v(u(v(slot, 'MSLT:TrackDesc')), 'TRKD:TrackName')); pos = 0
            for x in ar(v(seg, 'SEQU:Components')):
                k = v(x, 'OOBJ:ObjClass'); n = u(v(x, 'CPNT:Length'))
                if k == b'TRAN': pos -= n; continue
                if k == b'NEST':
                    mob = mobs[v(ar(v(x, 'NEST:Slots'))[0], 'SCLP:SourceID')]
                    out.append(Clip(track, pos, pos + n, s(v(mob, 'MOBJ:Name')), wav(mob)))
                pos += n
    return out, tc


def _order(track):
    m = re.search(r'\d+', track); return (int(m[0]) if m else 0, track)


def find_pairs(clips, group):
    """clips: [Clip]. group: {WAV file name: copy group number, or '' / missing}. -> [Pair] in timeline order"""
    moments = defaultdict(list)
    for c in clips:
        if c.track.endswith(('_L', '_R')): continue          # left and right of a stereo sound, not two recorder channels
        moments[(c.start, c.end, re.sub(r'(\.[A-Za-z0-9]{2,4})-\d+$', r'\1', c.name))].append(c)
    same = {}; seen = defaultdict(list)
    for k, l in moments.items():
        l.sort(key=lambda c: _order(c.track))
        same[k] = len(l) > 1 and l[0].wav != l[1].wav and bool(group.get(l[0].wav)) and group.get(l[0].wav) == group.get(l[1].wav)
        if len(l) > 2: seen[k[2]].append(same[k])
    out = []
    for k in sorted(moments):
        if not same[k]: continue
        l = moments[k]; yes, all_ = sum(seen[k[2]]), len(seen[k[2]]); boom = ''
        if len(l) == 2: say, why = 'only the pair', 'both tracks are exactly the same and there is no other track of this recording here'
        elif yes < all_: say, why = 'not sure', 'the first two tracks are the same only %d of the %d times this recording has 3 or more tracks; maybe one microphone was put in twice' % (yes, all_)
        else: say, why, boom = 'probably mix pair', 'the first two tracks are the same every time this recording has 3 or more tracks (%d times)' % all_, l[2].track
        out.append(Pair(k[0], k[1], k[2], say, l[0].track, l[1].track, boom, ', '.join(c.track for c in l), why, l[0].wav, l[1].wav))
    return out


def timecode(sample, tc, rate=48000):
    if not tc: return ''
    fps = tc[1]; n = tc[0] + sample * fps // rate
    return '%02d:%02d:%02d:%02d' % (n // (3600 * fps), n // (60 * fps) % 60, n // fps % 60, n % fps)


def save(out, pairs, tc):
    with open(out, 'x', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f, delimiter=';'); w.writerow(HEAD)
        for p in pairs: w.writerow([timecode(p.start, tc), timecode(p.end, tc), *p[2:9], p.start, p.end, p.wav1, p.wav2])


def mix_places(path):
    """For the sorting code: {(track, start sample, end sample)} of every 'probably mix pair' channel in a saved list"""
    with open(path, newline='', encoding='utf-8-sig') as f:
        return {(r[t], int(r['Start sample']), int(r['End sample'])) for r in csv.DictReader(f, delimiter=';') if r['Suggestion'] == 'probably mix pair' for t in ('Mix track 1', 'Mix track 2')}


if __name__ == '__main__':
    if len(sys.argv) != 4: sys.exit(__doc__)
    omf, res, out = sys.argv[1:]
    if os.path.exists(out): sys.exit('refused: already exists: ' + out)
    W = read_results(res); clips, tc = clips_with_wavs(omf); lost = sorted({c.wav for c in clips} - set(W))
    if lost: sys.exit('refused: %d audio files of the OMF are not in the results, for example %s' % (len(lost), lost[0]))
    P = find_pairs(clips, {n: r['Copy group'] for n, r in W.items()}); save(out, P, tc)
    print(len(clips), 'clips;', ', '.join('%d %s' % (sum(p.suggestion == s for p in P), s) for s in ('probably mix pair', 'only the pair', 'not sure')))
