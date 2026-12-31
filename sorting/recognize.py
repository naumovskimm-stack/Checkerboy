"""What is every recording? For any project, not for the recorders of one show (User, 30 Dec 2026: "i need it to be able to recognize everything").

recognize(clips, listen=None, say=...) -> Known: .rec(clip name) the recording it belongs to, .info[recording] = Info(kind, why, sure)
Four steps; the first one that knows it decides:
1. The name: the names of the user's shows (tracks.kind()), then the names that recorders, cameras, phones and sound libraries give, and plain words (lav, voice over, riser, theme, stem).
2. How it lies on the tracks: one recording on three or more mono tracks at the same time is a recorder with its microphones. Files that a recorder wrote one for each microphone (ZOOM0001_Tr1, _Tr2) are one recording.
3. The other recordings on its tracks: only music there = music.
4. The sound (Listen): dialogue, music or effect. The name says nothing then, so this is a guess, and the first clip of the recording is "please check".
Kinds: recorder, camera, call, bodycam, interview, music, effect as in tracks.py, and
  voice   one microphone in a file of its own (lav, voice over, a voice that was heard): dialogue tracks from 3 on, or a boom track when the name says boom
  video   the finished sound of a video (trailer, intro): effects tracks
  stem    a finished mix or stem of the editor: new tracks, Editor MIX, Editor DX STEM, Editor FX STEM or Editor MX STEM
Nothing here moves, cuts or removes a clip."""
import cmath, math, re
from collections import Counter, defaultdict, namedtuple
from scenes import RATE, recording
from tracks import _order, kind

Info = namedtuple('Info', 'kind why sure to', defaults=('',))          # why: '' = the name says it. to: which stem, or 'boom'
VIDEO = r'\.(mp4|mov|mxf|m4v|avi|mkv|mts|m2ts|webm|wmv|3gp|mpe?g|braw|r3d)$'
TAIL = r'(\.\w{2,4})?$'
RECORDER = (r'(^|[-_ ])t(ake)?[-_ ]?\d{2,4}' + TAIL,                        # TAKE-T002, 12A-T03
            r'^\d+[a-z]{0,2}[-_/ ]?t\d+' + TAIL,                           # 12AT3
            r'^zoom[-_ ]?\d{3,}', r'^(ste|mono|stereo|4ch|multi|ms|xy)[-_]\d{3}', r'^dr[-_]?\d{3,}', r'^\d{6}[-_]\d{3,4}(?!\d)', r'^\d{2}[a-z]?\d{2}[a-z]?\d{2}[-_]\d{3}(?!\d)', r'^f[368][-_]?\d{3}', r'^r\d\d[-_]\d{4}',
            r'(?<![a-z])(mix ?pre|tascam|sound ?devices|zoom ?[fh]\d|location sound|prod(uction)? sound|sync sound|poly ?wav|wild ?track|wildlines?)(?![a-z])')
CAMERA = (r'^(mvi|img|dsc[fn]?|_?dsc|dji|gopr|g[hxp]\d\d|pxl|mah|mov|clip|cam|vid|p\d)[-_]?\d{3,}', r'^c\d{4}(?!\d)', r'^[a-z]\d{3}[-_]?[a-z]?\d{3}', r'^[a-z]{2}\d{4}(?!\d)', r'(?<![a-z])(cam|camera)[-_ ]?([a-d]|\d{1,2})(?![a-z])', r'(?<![a-z])[a-d][-_ ]?cam(era)?(?![a-z])', r'(?<![a-z])(sony|canon|fx3|fx6|fx9|a7s?i*|gh[4-7]|bmpcc|gopro|drone footage)(?![a-z0-9])')
CALL = (r'(?<![a-z])(zoom|teams|skype|whats ?app|facetime|google meet|signal|phone|video)[-_ ]?(call|meeting|interview|recording)', r'^gmt\d{8}[-_]\d{6}', r'(?<![a-z])(voice ?mail|voice memo|phone call|911 call|call recording|jail call|video call)', r'^whatsapp (audio|video|ptt)', r'^zoom_\d')
VOICE = (r'(?<![a-z])(v\.?o\.?|voice ?overs?|narrat(or|ion)|adr|lavs?|lavalier|lapel|shotgun mic|boom ?(mic|op|pole)|dialog(ue)?|voice|vocals? take|scratch track)(?![a-z])', r'(?<![a-z])(host|guest|speaker|mic|presenter)[-_ ]?\d*' + TAIL, r'^(host|guest|speaker|mic|boom|riverside)(?![a-z])')
STEM = (('MIX', r'(?<![a-z])(((full|final|temp|guide|rough|stereo|print|mono|offline|editors?|m&e|m and e) ?mix(down)?)|mix ?down|print ?master)(?![a-z])|(?<![a-z])mix( ?v?\d+)?' + TAIL), ('DX STEM', r'(?<![a-z])(dx|dia|dial|dialog(ue)?|vo) ?(stems?|mix)(?![a-z])'), ('FX STEM', r'(?<![a-z])(s?fx|efx|effects?) ?(stems?|mix)(?![a-z])'), ('MX STEM', r'(?<![a-z])(mx|mus|music) ?(stems?|mix)(?![a-z])'))
EFFECT = (r'(?<![a-z])(risers?|swells?|impacts?|sub ?drops?|braa?ms?|stingers?|swoosh(es)?|swish(es)?|wh?ooshes|foley|ambi(ence|ance|ent)|atmos?|room ?tone|walla|sound ?design|sfx|efx|fx|transitions?|glitch(es)?|foot ?steps?|gun ?shots?|explosions?|beeps?|bleeps?|clicks?|slams?|thuds?|crash|whip|buzz(er)?|sirens?|alarms?|tick(s|ing)?|timer|countdown|clock|slate|2 ?pop|bars and tones?|test tone|1k(hz)? tone|static|noise|hum|drones?|hits?|booms?|tones?|door|crowd|cheer(s|ing)?|applause|laugh(s|ter)?|thunder|rain|wind|birds?|dogs?|traffic|keyboard|typing|camera shutter|shutter|heart ?beat)(?![a-z])',)
UCS = r'^(AIR|ALRM|AMB|ANML|ARCH|BEEP|BELL|BIRD|BLLT|BOAT|BULLT|CERM|CHAIN|CHEM|CLOCK|CLOTH|CMPT|CREA|CRWD|DESTR|DIRT|DOOR|DRWR|DSGN|ELEC|EQUIP|EXPL|FARM|FGHT|FIRE|FIREWRKS|FOL[YE]?|FOOD|FOOT|FEET|GAME|GEO|GLAS|GORE|GUN|HORN|HUMN|ICE|LASR|LETH|LIQD|MACH|MAGC|MECH|METL|MOTR|MOVE|OBJ|PAPR|PLAS|RAIN|ROBT|ROCK|ROPE|RUBR|SCI|SNOW|SPRT|SWSH|TOOL|TOON|TOYS?|TRN|UI|USER|VEH|VEGE|VOX|WATR|WEAP|WHSH|WIND|WNDW|WING|WOOD)[A-Z][a-z]+[-_]'
MUSIC = (r'(?<![a-z])(\d{2,3} ?bpm|bmgpm|apm|kpm|under ?score|instrumentals?|theme|songs?|remix|melod(y|ic)|jingles?|soundtracks?|music|musical|mus|mx|score|orchestral|piano|guitar|strings|synthwave|lo-?fi|hip ?hop|beat|(intro|outro) ?(track|theme|song|music)|(extended|radio|club|original|underscore|no vocals?|vocal) (mix|version|edit))(?![a-z])', r'(?<!\d)\dm\d{1,2}(?!\d)', r'^es_', r'(?<![a-z])[a-g][#b]? ?(min|maj|minor|major)(?![a-z])')
ONCE = ' (as in its first clip)'                 # the end of a reason that is a question only once
HEARD = dict(voice='the name does not say what this is: it sounds like dialogue', music='the name does not say what this is: it sounds like music', effect='the name does not say what this is: no dialogue found, taken as an effect')
LAID = 'on several tracks at the same time, so taken as a recorder'
QUIET = 'camera sound without dialogue'
CLIP = 'sound of a video'


def words(name):
    """'PodCASTIntroTrack-5m12' -> 'pod cast intro track-5m12': words can be found in names that are written together"""
    return re.sub(r'_+', ' ', re.sub(r'(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])', ' ', name)).lower()


def by_name(name):
    """-> Info, or None when the name says nothing"""
    k = kind(name)
    if k not in ('unknown', 'music'): return Info(k, '', True)
    w = words(name); raw = name.lower(); has = lambda l: any(re.search(x, w) or re.search(x, raw) for x in l); film = re.search(VIDEO, raw)
    for to, x in STEM:
        if re.search(x, w): return Info('stem', '', True, to)
    if k == 'music': return Info(k, '', True)
    if has(CALL): return Info('call', '', True)
    if has(RECORDER) and not film: return Info('recorder', '', True)
    if has(VOICE): return Info('voice', '', True, 'boom' * bool(re.search(r'(?<![a-z])boom(?![a-z])', w)))
    if has(CAMERA) and (film or not re.search(r'\.\w{2,4}$', raw) or re.search(r'cam', w)): return Info('camera', '', True)
    if re.match(UCS, name) or has(EFFECT[:1]) and not has(MUSIC[:2]): return Info('effect', '', True)
    if re.search(r'(?<![a-z])(risers?|impacts?|stingers?|transitions?|sfx)(?![a-z])', w): return Info('effect', '', True)
    return Info('music', '', True) if has(MUSIC) else None


def families(clips):
    """Files of one take, one for each microphone: the names differ only in the channel at the end, and they have the same start and end. -> {recording: name for all of them}"""
    at = defaultdict(set); of = defaultdict(set)
    for c in clips: at[recording(c.name)].add((c.start, c.end))
    for r in at:
        m = re.match(r'(.*?\d.*?|.*?)[-_ .]*(?:(?:tr(?:ack)?|ch(?:annel)?|iso|mic|a)[-_ ]?\d{1,2}|(?<=[-_ .])(?:\d{1,2}|lr|l|r|mix))(\.\w{2,4})?$', r, re.I)
        if m and m[1] and (known := by_name(r)) is None or m and m[1] and known.kind in ('recorder', 'voice'): of[(m[1] + (m[2] or '')).lower()].add(r)
    out = {}
    for l in of.values():
        l = sorted(l); places = Counter(p for r in l for p in at[r])
        mine = [r for r in l if 2 * sum(places[p] > 1 for p in at[r]) >= len(at[r])]
        if len(mine) > 1: name = re.sub(r'[-_ .]*(?:(?:tr(?:ack)?|ch(?:annel)?|iso|mic|a)[-_ ]?\d{1,2}|(?<=[-_ .])(?:\d{1,2}|lr|l|r|mix))(\.\w{2,4})?$', r'\1', mine[0], flags=re.I); out.update(dict.fromkeys(mine, name))
    return out


class Known:
    def __init__(self, family, info): self.family, self.info = family, info
    def rec(self, name): r = recording(name); return self.family.get(r, r)
    def kind(self, name): return self.info[self.rec(name)].kind


def recognize(clips, listen=None, say=lambda done, total: None):
    """listen: Listen(), None = only names and tracks; then "unknown" stays. clips: anything with .name .track .start .end (for listening: from formats/timeline.py)"""
    clips = list(clips); family = families(clips); known = Known(family, {}); by = defaultdict(list); info = known.info
    for c in clips: by[known.rec(c.name)].append(c)
    todo = []; on = defaultdict(set)
    for r, t in {(recording(c.name), c.track) for c in clips}: i = by_name(r); on[t].add(i.kind if i else None)
    for rec in sorted(by):
        l = by[rec]; of = [by_name(r) for r in sorted({recording(c.name) for c in l})]; i = next(filter(None, of), None); mono = [c for c in l if c.track[-2:] not in ('_L', '_R')]; same = Counter((c.start, c.end) for c in mono); wide = max(same.values(), default=0)
        if (i is None or i.kind in ('voice', 'recorder') and len(of) > 1) and wide > 2: i = Info('recorder', '' if i else LAID, True)
        elif rec in family and i and i.kind == 'voice': i = Info('recorder', '', True)
        elif i is None and all(on[c.track] - {None} == {'music'} for c in l): i = Info('music', 'on the same tracks as other music, so taken as music', True)
        if i is None or i.kind == 'camera' and kind(rec) != 'camera': todo.append((rec, i))
        info[rec] = i or Info('unknown', 'kind of clip not known', False)
    for n, (rec, i) in enumerate(todo):
        say(n, len(todo)); film = re.search(VIDEO, rec, re.I); l = by[rec]
        if listen is None:
            if film and i is None and all(c.track[-2:] in ('_L', '_R') for c in l): info[rec] = Info('video', CLIP, True)
            continue
        speech, tonal, wide = listen(l)
        if i: info[rec] = Info('effect', QUIET, True) if speech == 'no' else i; continue          # a camera
        if film and wide: info[rec] = Info('video', CLIP, True); continue          # left and right are different: finished sound
        same = Counter((c.start, c.end) for c in l if c.track[-2:] not in ('_L', '_R')); long = max(c.end - c.start for c in l) >= 8 * RATE
        if speech == 'yes' and not (wide and tonal): k = 'recorder' if max(same.values(), default=0) > 1 else 'voice'
        elif speech is None:          # silent, or it cannot be read
            if film: info[rec] = Info('video', CLIP, True)
            continue
        else: k = 'music' if tonal and long else 'effect'
        info[rec] = Info(k, HEARD['voice' if k == 'recorder' else k], False)
    say(1, 1); return known


# ---- the sound, only for what the name does not say

def _fft(x):
    n = len(x)
    if n == 1: return x
    a, b = _fft(x[::2]), _fft(x[1::2]); t = [cmath.exp(-2j * math.pi * k / n) * b[k] for k in range(n // 2)]
    return [p + q for p, q in zip(a, t)] + [p - q for p, q in zip(a, t)]


def flatness(v):
    """0 = clear notes, about .56 = noise. v: 12288 values at 48000 Hz; looks at 100 to 2000 Hz"""
    y = [sum(v[i:i + 12]) for i in range(0, len(v) - 11, 12)]; n = len(y); X = _fft([p * (.5 - .5 * math.cos(2 * math.pi * i / n)) for i, p in enumerate(y)]); a, b = n * 100 // 4000, n * 1900 // 4000
    P = [abs(X[k]) ** 2 + 1e-18 for k in range(a, b)]; return math.exp(sum(map(math.log, P)) / len(P)) / (sum(P) / len(P))


NOTES, PIECES, LONG = .12, 4, 10          # flatness under which it is notes; pieces of one recording, seconds of each


class Listen:
    """audio: remove_list.Audio or sounds.Sounds. dialogue: listening/speech.py"""
    def __init__(self, audio, dialogue): self.audio, self.dialogue = audio, dialogue

    def _loud(self, c):
        """The loudest piece of a clip, LONG seconds"""
        n = c.end - c.start; long = LONG * RATE
        if n <= long: return c
        step = max(RATE // 2, (n - long) // 60); at = range(0, n - long + 1, step); power = lambda a: sum(math.sumprod(x, x) for i in range(5) for x in [self.audio.values(c.wav, c.wav_start + a + i * long // 5, c.wav_start + a + i * long // 5 + 1200)])
        a = max(at, key=lambda a: (power(a), -a)); return c._replace(start=c.start + a, end=c.start + a + long, wav_start=c.wav_start + a)

    def __call__(self, clips):
        """-> 'yes', 'no', 'unsure' (dialogue) or None = could not be read; has notes; left and right are different"""
        by = defaultdict(list)
        for c in clips: by[c.start, c.end].append(c)
        told = []; tones = []; wide = 0
        for _, l in sorted(by.items(), key=lambda i: (i[0][0] - i[0][1], i[0][0]))[:PIECES]:
            l.sort(key=lambda c: _order(c.track)); side = {c.track[-2:]: c for c in l}
            try:
                c = self._loud(l[0]); v = self.audio.values(c.wav, c.wav_start, c.wav_start + c.end - c.start); top = max(map(abs, v), default=0)
                if top < 10 ** (-70 / 20): continue
                if '_L' in side and '_R' in side:
                    r = side['_R']; a = r.wav_start + c.start - r.start; x = self.audio.values(r.wav, a, a + len(v)); n = min(len(x), len(v)); wide += math.fsum((p - q) ** 2 for p, q in zip(v[:n:7], x[:n:7])) > 1e-4 * math.fsum(p * p for p in v[:n:7])
                size = 12288; tones += [flatness(v[i:i + size]) for i in range(0, len(v) - size + 1, max(size, (len(v) - size) // 8 or 1))]; told.append(self.dialogue([c], self.audio)[c.id][0])
            except (OSError, ValueError, ArithmeticError, IndexError): continue
            if told[-1] == 'yes': break
        tones.sort(); return next((x for x in ('yes', 'unsure', 'no') if x in told), None), bool(tones) and tones[len(tones) // 2] < NOTES, wide * 2 > len(told)
