"""python report.py <file.omf> <markers.txt> <new folder>   writes three lists for clips up to the last marker; changes nothing else"""
import csv, os, sys
import rates
from inputs import clips_from_omf, markers_from_export
from scenes import assign, across, outside
START = 449625  # 04:59:45:00 at 25 fps
HEAD = ['Track', 'Start', 'End', 'Clip', 'Scene', 'Group', 'Across a marker', 'Frames outside its scene', 'Check', 'Reason']
SAY = {'': '', 'part': 'sticks out over a marker', 'whole': 'completely on the other side'}


def tc(s, start=START, fps=25): return rates.tc(s, start, fps)


def rows(G, M):
    """Everything that starts before the last marker."""
    for g in G:
        if g['start'] >= M[-1]: continue
        for c in g['clips']:
            yield [c.track, tc(c.start), tc(c.end), c.name, g['scene'], 'DX' if g['scene'] % 2 else 'DX B', SAY[across(g, c, M)], round(outside(g, c, M) / 1920), 'please check' if g['check'] else '', g['reason']]


if __name__ == '__main__':
    omf, txt, out = sys.argv[1:4]
    if os.path.exists(out): sys.exit('refused: already exists: ' + out)
    M = markers_from_export(txt); R = list(rows(assign(clips_from_omf(omf), M, last_scene_open=True), M)); os.makedirs(out)
    for name, some in (('1 clips across a marker.csv', [r for r in R if r[6]]), ('2 please check.csv', [r for r in R if r[8]]), ('3 all clips.csv', R)):
        with open(os.path.join(out, name), 'w', newline='', encoding='utf-8-sig') as f:
            w = csv.writer(f, delimiter=';'); w.writerow(HEAD); w.writerows(some)
        print(name, len(some), 'clips')
