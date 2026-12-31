"""python plan.py <file.omf> <markers.txt> <template.txt> <new file.csv>   lists the suggested track of every clip; changes nothing else"""
import csv, os, sys
from collections import Counter
from inputs import clips_from_omf, markers_from_export
from scenes import assign
from tracks import place, template_names, futz_ranges
from report import tc


def make(omf, txt, template, **k):
    M = markers_from_export(txt); G = assign(clips_from_omf(omf), M, last_scene_open=True)
    ok, alone = futz_ranges(markers_from_export(txt, 'futz'), markers_from_export(txt, 'futz end'))
    return G, place(G, len(M), template_names(template), futz=ok, futz_alone=alone, **k), alone


if __name__ == '__main__':
    omf, txt, template, out = sys.argv[1:5]
    if os.path.exists(out): sys.exit('refused: already exists: ' + out)
    G, P, alone = make(omf, txt, template); scene = {c: g for g in G for c in g['clips']}
    with open(out, 'x', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f, delimiter=';'); w.writerow(['Start', 'End', 'Clip', 'From track', 'To track', 'Scene', 'Kind', 'Check', 'Reason'])
        for p in P:
            g = scene[p.clip]; why = [g['reason']] * g['check'] + [p.reason] * bool(p.reason)
            w.writerow([tc(p.clip.start), tc(p.clip.end), p.clip.name, p.clip.track, p.track, g['scene'], p.kind, 'please check' if why else '', '; '.join(why)])
    print(len(P), 'clips; futz markers without an end:', [tc(s) for s in alone]); print(Counter(p.track for p in P))
