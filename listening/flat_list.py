"""python flat_list.py <file.omf> <folder with WAVs or AIFFs> <new file.csv>   only reads; it removes nothing itself

The user's rule of 27 Dec 2026: always leave out flat clips, with no signal or barely any, and do not change the order of the other tracks.
The limit was -70 dB until 1 Jan 2027; the user wanted clips that are 5 dB louder to go too.
Flat = in the part that plays, the loudest swing never reaches LIMIT. Every sample is looked at, so one short uhm keeps the clip.
A constant offset does not count as sound. The limit is below a quiet microphone: Episode has 85 clips under -80 dB, the next one is at -58 dB.
Not looked at: clip gain, and the extra audio before and after the clip.
A clip whose audio is damaged, missing or too short is never called flat.

For the sorting code: flat_places(clips, audio) -> {(track, start, end): reason}. To keep every microphone on its track, place ALL clips
first and take the flat ones out of the result afterwards. Do not take them out before placing: the microphones below would move up.
"""
import array, csv, math, os, struct, sys
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.append(os.path.join(HERE, '..', 'formats'))
from mix_pairs import _order, clips_with_wavs, timecode
from remove_list import Audio

LIMIT = -65.0         # dB below the loudest possible sample
STEP = 4800           # small, so that a normal clip is done after the first look
HEAD = ['Suggestion', 'Track', 'Start', 'End', 'Clip', 'Level in dB', 'Reason', 'Start sample', 'End sample']
SILENT, BARELY = 'flat: no signal at all', 'flat: barely any signal'


def swing(clip, audio, limit=LIMIT):
    """Half the distance between the lowest and the highest sample that plays, 0 to 1. Stops, with None, as soon as it reaches the limit
    or when the audio cannot be read completely."""
    top = 10 ** (limit / 20); lo = hi = None
    try:
        for a in range(clip.wav_start, clip.wav_start + clip.end - clip.start, STEP):
            b = min(a + STEP, clip.wav_start + clip.end - clip.start)
            if a < 0 or b > audio.length(clip.wav): return None
            v = audio.values(clip.wav, a, b); x, y = min(v), max(v); lo = x if lo is None else min(lo, x); hi = y if hi is None else max(hi, y)
            if (hi - lo) / 2 >= top: return None
    except (ValueError, OSError, struct.error): return None
    return None if lo is None else (hi - lo) / 2


def flat_clips(clips, audio, limit=LIMIT):
    """-> [(clip, level in dB, or None when there is no signal at all)] in time order"""
    with ThreadPoolExecutor(8) as p: S = list(p.map(lambda c: swing(c, audio, limit), clips))
    return sorted(((c, 20 * math.log10(s) if s else None) for c, s in zip(clips, S) if s is not None), key=lambda r: (r[0].start, _order(r[0].track)))


def flat_places(clips, audio, limit=LIMIT):
    return {(c.track, c.start, c.end): SILENT if db is None else BARELY for c, db in flat_clips(clips, audio, limit)}


def save(out, rows, tc):
    with open(out, 'x', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f, delimiter=';'); w.writerow(HEAD)
        for c, db in rows: w.writerow(['remove', c.track, timecode(c.start, tc), timecode(c.end, tc), c.name, '' if db is None else '%.1f' % db, SILENT if db is None else BARELY, c.start, c.end])


if __name__ == '__main__':
    if len(sys.argv) != 4: sys.exit(__doc__)
    from timeline import read_timeline
    omf, folder, out = sys.argv[1:]
    if os.path.exists(out): sys.exit('refused: already exists: ' + out)
    T = read_timeline(omf); R = flat_clips(T, Audio(folder)); save(out, R, clips_with_wavs(omf)[1])
    print(len(T), 'clips;', len(R), 'flat:', sum(d is None for _, d in R), 'with no signal,', sum(d is not None for _, d in R), 'with barely any')
