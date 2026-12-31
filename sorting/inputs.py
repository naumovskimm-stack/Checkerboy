"""Reads clips from an OMF (with Sort Formats' reader) and markers from a Pro Tools text export (File > Export > Session Info as Text, samples)."""
import os, re, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'formats'))
from omf_container import load, names
from rates import frames, rate
from scenes import Clip
SOUND = re.compile(r'\.(wav|aiff?|aifc|mp3|m4a|aac|wma|flac|ogg|opus|caf|sd2|mxf|mov|mp4)$', re.I)


def clips_from_omf(path):
    with open(path, 'rb') as f: A = load(f.read())
    R = {v[1].replace('OMFI:', ''): k for k, v in names(A).items()}
    def v(i, n):
        for (p, t), x in A[i].items():
            if p == R[n]: return x.d
    u = lambda b: struct.unpack('<I', b)[0]
    ar = lambda b: struct.unpack_from('<%dI' % ((len(b) - 2) // 4), b, 2)
    s = lambda b: b.rstrip(b'\0').decode('utf-8', 'replace')
    mobs = {v(i, 'MOBJ:MobID'): i for i in ar(v(1, 'HEAD:Mobs'))}; out = []
    for m in mobs.values():
        if v(m, 'OOBJ:ObjClass') != b'CMOB': continue
        for slot in ar(v(m, 'MOBJ:Slots')):
            seg = u(v(slot, 'MSLT:Segment'))
            if v(seg, 'OOBJ:ObjClass') != b'SEQU': continue
            track = s(v(u(v(slot, 'MSLT:TrackDesc')), 'TRKD:TrackName')); pos = 0
            for x in ar(v(seg, 'SEQU:Components')):
                k = v(x, 'OOBJ:ObjClass'); n = u(v(x, 'CPNT:Length'))
                if k == b'TRAN': pos -= n; continue
                if k == b'NEST': out.append(Clip(track, pos, pos + n, s(v(mobs[v(ar(v(x, 'NEST:Slots'))[0], 'SCLP:SourceID')], 'MOBJ:Name'))))
                pos += n
    return out


def markers_from_export(path, name='scene'):
    out = []; on = False
    with open(path, encoding='utf-8', errors='replace') as f:
        for l in f:
            if l.startswith('M A R K E R S'): on = True
            p = [x.strip() for x in l.split('\t')]
            if on and len(p) >= 5 and p[3] == 'Samples' and p[4].lower() == name: out.append(int(p[2]))   # TIME REFERENCE: samples in every kind of export
    return sorted(set(out))


def export_info(path):
    """-> dict(rate, start (frames), fps (see rates.py), wavs (file names in lower case), beats (scene and futz markers that count in bars and beats)) of a text export.
    A value that is not in the file is None."""
    out = dict(rate=None, start=None, fps=None, wavs=set(), beats=0); part = ''; time = None
    with open(path, encoding='utf-8', errors='replace') as f:
        for l in f:
            p = [x.strip() for x in l.split('\t')]
            if re.match(r'(\S ){3}', l): part = l.strip()
            elif l.startswith('SAMPLE RATE:'): out['rate'] = float(p[1])
            elif l.startswith('SESSION START TIMECODE:'): time = re.split('[:;.]', p[1])
            elif l.startswith('TIMECODE FORMAT:') and (m := re.fullmatch(r'(\d+(?:\.\d+)?)( Drop)? Frame', p[1], re.I)): out['fps'] = rate(m[1], m[2])
            elif part.startswith('F I L E S') and SOUND.search(p[0]): out['wavs'].add(p[0].lower())
            elif part.startswith('M A R K E R S') and len(p) >= 5 and p[3] != 'Samples' and p[4].lower() in ('scene', 'futz', 'futz end'): out['beats'] += 1
    if time and out['fps']: out['start'] = frames(*map(int, time), out['fps'])
    return out
