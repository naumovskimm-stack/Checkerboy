"""The same sorting, saved as an AAF: left and right become one clip on a stereo track (an OMF has only mono tracks).
Only names change here. The AAF itself is made by formats\\aaf_writer.py."""
import os, re, sys
from collections import defaultdict
from rates import own
from sort_omf import LEFT_OUT, order_of
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'formats'))
OURS = re.compile(r'(MUS S\d+|FX \d+S|Editor (MIX|[DFM]X STEM)( \d+)?)$')           # new stereo tracks of tracks.py, when the template has none free


def _volumes(job):
    """{clip id: its volume}, read once for each job. Raises OmfError when a clip has something that cannot go into an AAF."""
    if getattr(job, 'volumes', None) is None:
        import aaf_writer as w            # here, because its library is only needed for an AAF
        o = w._Omf(job.omf); l, nest, _ = w._read(o); job.volumes = {c.id: w._gain(o, nest[c.id], c.name, c.end - c.start) for c in l}
    return job.volumes


def stereo(job, rows, volume=None):
    """-> [Row] with the track names of the AAF, {stereo track: [(left row, right row)]}.
    One track "X" takes the place of X_L and X_R when X is a stereo track of the template, or one of our own new ones. A source track (Audio 5_L, Audio 5_R) becomes one only when all its clips are pairs.
    A side that is alone plays on both sides. Left and right with other fades or another volume cannot be one clip: these stay on mono tracks, as in an OMF."""
    of = lambda r: job.ident[r.clip[:3]]; volume = _volumes(job) if volume is None else volume; wide = {t[:-9] for t in job.template if t.endswith(' (Stereo)')}; on = defaultdict(lambda: defaultdict(dict)); to = {}; out = {}
    for r in rows:
        if r.to != LEFT_OUT and r.to[-2:] in ('_L', '_R') and r.to not in job.template: on[r.to[:-2]][r.clip.start, r.clip.end].setdefault(r.to[-1], r)
    for t, places in on.items():
        own = t in wide or OURS.match(t); l = []; same = lambda a, b: (a.fade_in, a.fade_out, volume[a.id]) == (b.fade_in, b.fade_out, volume[b.id])
        for (a, b), d in places.items():
            if len(d) == 2 and same(of(d['L']), of(d['R'])): l.append((d['L'], d['R']))
            elif len(d) == 1 and own and not any(x < b and a < y for x, y in places if (x, y) != (a, b)): l.append(2 * tuple(d.values()))
        while True:          # a fade from the clip before must come from the same pair
            right = {of(x).id: of(y).id for x, y in l}; left = {v: k for k, v in right.items()}; fits = lambda x, y: right.get(x.fade_in_with, y.fade_in_with) == y.fade_in_with and left.get(y.fade_in_with, x.fade_in_with) == x.fade_in_with
            good = [p for p in l if fits(*map(of, p))]
            if len(good) == len(l): break
            l = good
        if not l or not own and len(l) < len(places): continue
        out[t] = l; to.update((r.clip, t) for p in l for r in p)
    return [r._replace(to=to[r.clip]) if r.clip in to else r for r in rows], out


def writer(job, pairs, folder, copies=None, handle=None, say=None):
    """-> write(path, rows) for sort_omf.save(). pairs: from stereo(), for the same rows. handle: in samples, None = complete recordings."""
    from aaf_writer import write_aaf
    of = lambda r: job.ident[r.clip[:3]].id
    def write(path, part):
        mine = {r.clip for r in part}; two = {x.clip for l in pairs.values() for p in l for x in p}; tracks = order_of([r.to for r in part], job.template)
        clips = [dict(track=t, left=of(a), right=of(b)) for t, l in pairs.items() for a, b in l if a.clip in mine] + [dict(track=r.to, clip=of(r)) for r in part if r.clip not in two]
        write_aaf(job.omf, folder, path, [(t, 1 + (t in pairs)) for t in tracks], clips, own(job.fps), handle=handle, say=say and (lambda done, total: say(path, done / total)), copies=copies or {}, leave_out={c.id for c in job.clips} - {of(r) for r in part})
        return tracks
    return write
