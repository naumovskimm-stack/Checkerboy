"""The video of the session: finds it, reads single pictures of it, and says where it starts on the timeline (with sync.py)."""
import json, math, os, subprocess, sys, threading, time
from collections import Counter, namedtuple
from fractions import Fraction
HERE = os.path.dirname(os.path.abspath(__file__))
for p in (os.path.join(HERE, 'vendor'), os.path.join(os.path.dirname(HERE), 'listening'), HERE):
    if p not in sys.path and os.path.isdir(p): sys.path.insert(0, p)
from PIL import Image
import sync
from convert import QUIET, find_ffmpeg

RATE = 48000; KINDS = ('.mov', '.mp4', '.m4v', '.mxf', '.avi', '.mkv', '.mpg', '.mpeg', '.wmv', '.webm'); AWAY = 0x400000 | 0x40000 | 0x1000      # Windows: the content is not on this computer
DELAYS = (0, 1024, 1026, 2048, 2112)            # samples that an encoder can put before the sound of a video, usual ones; 1026 is what we saw in both of the user's videos
Start = namedtuple('Start', 'at sure how places tried others')          # at: samples; sure: the frame is certain; how: 'sound and picture', 'sound', 'picture'


# ---- which video ----

def is_away(path):
    """A file that only looks as if it is here: opening it would download it"""
    try: return bool(getattr(os.stat(path), 'st_file_attributes', 0) & AWAY)
    except OSError: return True


def folder_of(omf):
    """Pro Tools keeps the videos of a session in "Video Files"; the OMF lies in the session folder or in a folder inside it. Looks at two folders up only."""
    here = os.path.dirname(os.path.abspath(omf))
    for _ in range(3):
        for name in ('Video Files', 'Video File'):
            if os.path.isdir(p := os.path.join(here, name)): return p
        if os.path.dirname(here) == here: break
        here = os.path.dirname(here)


def videos(omf):
    """-> [paths of the videos of the session, the newest first], names of newer videos that are not on this computer"""
    folder = folder_of(omf); found = []; away = []; here = []
    if not folder: return here, away
    with os.scandir(folder) as d:
        for e in d:
            if e.is_file() and e.name.lower().endswith(KINDS) and not e.name.startswith('.'):
                if (s := e.stat()).st_size: found.append((s.st_mtime, e.name, e.path))
    for _, name, path in sorted(found, reverse=True):
        if not is_away(path): here.append(path)
        elif not here: away.append(name)
    return here, away


def sign(path): s = os.stat(path); return dict(path=path, size=s.st_size, time=int(s.st_mtime))


def fits(start, clips, long):
    """How well a video fits, 0 to 1: the part of the places that give the same start, times the part of the programme that the video holds. long: of the video, in samples"""
    if start is None: return 0
    a, b = min(c.start for c in clips), max(c.end for c in clips); return start.places / (start.places + len(start.others) or 1) * max(0, min(b, start.at + long) - max(a, start.at)) / (b - a)


# ---- single pictures ----

class Pictures:
    """get(n, (w, h)) -> picture number n, no bigger than w x h, or None after the end. Only one thread at a time."""
    def __init__(self, path):
        self.path = path; self.c = self.pipe = None; self.at = None
        if os.path.splitext(path)[1].lower() in ('.mov', '.mxf') and self._own(): return
        try: ffmpeg = find_ffmpeg()
        except ValueError: raise ValueError('This kind of video needs the free program ffmpeg, and it is not on this computer.') from None
        self.ffmpeg = ffmpeg; probe = os.path.join(os.path.dirname(ffmpeg), os.path.basename(ffmpeg).replace('ffmpeg', 'ffprobe'))
        r = subprocess.run([probe, '-v', 'error', '-protocol_whitelist', 'file,crypto,data', '-select_streams', 'v:0', '-show_entries', 'stream=width,height,avg_frame_rate,r_frame_rate,nb_frames,duration,sample_aspect_ratio:stream_side_data=rotation:format=duration', '-of', 'json', '-i', 'file:' + path], capture_output=True, **QUIET)
        d = json.loads(r.stdout.decode('utf-8', 'replace') or '{}'); s = (d.get('streams') or [None])[0]
        if not s or not s.get('width'): raise ValueError('There is no picture in this file.')
        for k in ('avg_frame_rate', 'r_frame_rate'):
            a, _, b = s.get(k, '0/0').partition('/')
            if int(a) and int(b or 1): self.fps = Fraction(int(a), int(b or 1)); break
        else: raise ValueError('The frame rate of this video is not known.')
        long = float(s.get('duration') or d.get('format', {}).get('duration') or 0); self.count = int(s.get('nb_frames') or 0) or round(long * self.fps); self.size = self._shape(s['width'], s['height'], s.get('sample_aspect_ratio', '1:1').replace(':', '/'))
        if any(abs(int(x.get('rotation', 0))) % 180 == 90 for x in s.get('side_data_list', [])): self.size = self.size[::-1]
    @staticmethod
    def _shape(w, h, sar):
        try: r = float(Fraction(sar))
        except (ValueError, ZeroDivisionError): r = 1
        return (round(w * r) if .3 < r < 3 else w), h
    def _own(self):
        """DNxHD: every picture stands alone, so the small reader that PicLock made gives any picture in a moment"""
        try: import av
        except ImportError: return False
        try: self.c = av.open(self.path)
        except (OSError, ValueError): return False
        v = next(iter(self.c.streams.video), None)
        if v is None or getattr(v.codec_context, 'name', '') != 'dnxhd' or not v.average_rate: self.c.close(); self.c = None; return False
        v.thread_type = 'SLICE'; self.v = v; self.fps = Fraction(v.average_rate); self.first = v.start_time or 0; self.count = v.frames or 0; self.size = (v.codec_context.width, v.codec_context.height); return True

    def fit(self, box):
        w, h = self.size; k = min(box[0] / w, box[1] / h, 1); return max(2, round(w * k)) // 2 * 2, max(2, round(h * k)) // 2 * 2
    def get(self, n, box):
        if n < 0 or self.count and n >= self.count: return None
        return self._get_own(n, self.fit(box)) if self.c else self._get_pipe(n, self.fit(box))
    def _get_own(self, n, size):
        tick = self.v.time_base * self.fps
        if self.at is None or not self.at < n <= self.at + 3: self.c.seek(self.first + round(n / tick), stream=self.v); self.frames = self.c.decode(self.v)
        for f in self.frames:
            self.at = round((f.pts - self.first) * tick)
            if self.at >= n:
                f = f.reformat(size[0], size[1], 'rgb24'); p = f.planes[0]; return Image.frombytes('RGB', size, bytes(p), 'raw', 'RGB', p.line_size)
        self.at = None
    def _get_pipe(self, n, size):
        if self.pipe is None or size != self.piped or not self.at < n <= self.at + 2 * self.fps:
            self._stop(); self.piped = size; self.at = n - 1
            self.pipe = subprocess.Popen([self.ffmpeg, '-v', 'error', '-nostdin', '-protocol_whitelist', 'file,crypto,data', *(['-ss', '%.6f' % float((n - Fraction(1, 2)) / self.fps)] if n else []), '-i', 'file:' + self.path, '-map', '0:v:0', '-an', '-sn', '-dn', '-fps_mode', 'passthrough', '-vf', 'scale=%d:%d' % size, '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **QUIET)
        d = b''
        while self.at < n:
            d = self.pipe.stdout.read(size[0] * size[1] * 3); self.at += 1
            if len(d) < size[0] * size[1] * 3: self._stop(); return None
        return Image.frombytes('RGB', size, d)
    def _stop(self):
        if self.pipe: self.pipe.kill(); self.pipe.stdout.close(); self.pipe.wait(); self.pipe = None
    def close(self):
        self._stop()
        if self.c: self.c.close(); self.c = None


# ---- where it starts ----

def edges(clips, marks=(), most=70):
    """Places where the picture most likely changes: the scene markers, then places where clips stop and others start. The best first."""
    a = Counter(c.start for c in clips); b = Counter(c.end for c in clips); both = {x: min(a[x], b[x], 4) for x in a if x in b}
    good = sorted(both, key=lambda x: (-both[x], x * .6180339887 % 1)); return list(dict.fromkeys([*sorted(marks, key=lambda x: x * .6180339887 % 1)[:most // 2], *good]))[:most]


def cut_near(pictures, n, reach=4):
    """The one picture between n - reach and n + reach that is new, or None"""
    g = []
    for i in range(max(0, n - reach - 1), n + reach + 1):
        if (p := pictures.get(i, (96, 54))) is None: return None
        g.append(p.convert('L').tobytes())
    if len(g) < 4: return None
    d = [math.sumprod(z, z) / len(z) for z in ([x - y for x, y in zip(p, q)] for p, q in zip(g, g[1:]))]; top = max(d); rest = sorted(d)[-2]
    return max(0, n - reach - 1) + 1 + d.index(top) if top > 200 and top > 9 * rest else None


def by_picture(pictures, places, near, stop=lambda: False, say=lambda t: None, enough=16):
    """Cuts in the picture beside places on the timeline, when the video starts about at near. -> Counter {start in frames: how many cuts}"""
    one = RATE / pictures.fps; votes = Counter()
    for i, e in enumerate(places):
        if stop(): break
        c = cut_near(pictures, round((e - near) / one)); say((i + 1) / len(places))
        if c is not None: votes[round(e / one) - c] += 1
        if votes and (top := votes.most_common(2))[0][1] >= enough and (len(top) < 2 or top[0][1] >= 3 * top[1][1]): break
    return votes


def by_cuts(pictures, places, stop=lambda: False, say=lambda t: None, most=15000):
    """For a video without sound: all the cuts in the first ten minutes against the places on the timeline. -> Counter as above, or empty when nothing stands out"""
    one = RATE / pictures.fps; last = None; d = []; cuts = []; n = min(most, pictures.count or most)
    for i in range(n):
        if stop() or (p := pictures.get(i, (96, 54))) is None: break
        g = p.convert('L').tobytes(); d.append(math.sumprod(z, z) / len(z) if last and (z := [x - y for x, y in zip(last, g)]) else 0.0); last = g
        if i % 50 == 0: say(i / n)
    for i in range(1, len(d)):
        beside = d[max(1, i - 4):i] + d[i + 1:i + 5]
        if d[i] > 200 and beside and d[i] > 9 * max(beside): cuts.append(i)
    votes = Counter(round(e / one) - c for e in places for c in cuts)
    if not votes: return votes
    k = _first(votes); near = votes[k] + votes[k - 1]; rest = max((v + votes[x - 1] for x, v in votes.items() if abs(x - k) > 2), default=0)
    return Counter({x: v for x, v in votes.items() if abs(x - k) <= 2}) if near >= 8 and near >= 2 * rest else Counter()


def _first(votes):
    """The start that most cuts give. When the editor worked with half frames (a 50 frame timeline and a 25 frame video) every second cut
    seems to be one frame early, because the OMF rounds down and the picture rounds up. Then two neighbours have about the same, and the later start is right."""
    k = max(votes, key=lambda x: (votes[x], x)); return k + 1 if votes[k + 1] >= .5 * votes[k] else k


def frame(found, votes, fps):
    """The exact frame, from the place that the sound gives and the cuts in the picture. -> (frame, sure, how) or None
    An encoder can only make the sound late, never early, so the start is at the sound or up to two frames after it."""
    one = RATE / fps; total = sum(votes.values())
    if found is None: return (_first(votes), True, 'picture') if votes else None
    late = {}
    for d in DELAYS:
        k = round((found.start + d) / one); miss = abs(found.start + d - k * one)
        if miss < 60: late[k] = min(miss, late.get(k, 60))
    if total >= 4:
        k = max(late, key=lambda k: votes[k]) if late else _first(votes)
        if votes[k] >= 4 and votes[k] >= .3 * total and votes[k] >= .5 * max(votes.values()) and -.6 <= k - found.start / one <= 2.2: return k, True, 'sound and picture'
    if len(late) == 1: return next(iter(late)), total < 4, 'sound'           # not sure when the picture has cuts, but at other places
    return (min(late, key=late.get) if late else round(found.start / one)), False, 'sound'


def find_start(path, clips, audio, marks=(), stop=lambda: False, say=lambda text, part: None, early=lambda at: None):
    """-> Start, or None when the video does not fit. early(at) gives a place that is right to about a frame, as soon as it is known."""
    p = Pictures(path)
    try:
        one = RATE / p.fps; sound = []; said = [None]
        def step(t, start=None):
            say('Comparing the sound', .3 + .6 * t)
            if start is not None and said[0] is None: said[0] = start; early(start)
        try: sound = sync.video_sound(path, stop, lambda t: say('Reading the sound of the video', .3 * t), float(p.count / p.fps))
        except ValueError: pass                    # no ffmpeg
        found = sync.by_sound(clips, audio, sound, stop, step) if len(sound) and any(sound[::101]) else None
        if stop(): return None
        if found: votes = by_picture(p, edges(clips, marks), found.start, stop, lambda t: say('Checking the cuts', .9 + .1 * t))
        elif len(sound) and max(sound) > 300: return None               # it has sound, but not the sound of this project
        else: votes = by_cuts(p, edges(clips, marks, 100000), stop, lambda t: say('Comparing the cuts', t))
        r = frame(found, votes, p.fps)
        if r is None or stop(): return None
        return Start(round(r[0] * one), r[1], r[2], found.places if found else votes[r[0]], found.tried if found else sum(votes.values()), found.others if found else [])
    finally: p.close()


# ---- beside the window ----

MOST = 6          # so many videos of the folder are tried, when the newest is cut in another way than the OMF
WORDS = {'sound and picture': 'In sync: sound and cuts fit', 'sound': 'In sync: the sound fits', 'picture': 'In sync: the cuts fit'}


class Film:
    """The video of one project. A thread reads the pictures (only the newest wish counts), a second program looks for the start, so the window never waits.
    state: 'looking', 'none' (no video), 'sure', 'check', 'hand' (user moved it), 'lost' (it does not fit), 'fault'"""
    def __init__(self, job, known=None):
        self.job = job; self.lock = threading.Condition(); self.open = True; self.wish = self.shown = self.find = None; self.count = 0; self.turn = 0; self.news = None; self._empty(); self.choose(None, known or {})
        threading.Thread(target=self._draw, daemon=True).start()
    def _empty(self): self.path = self.start = self.found = None; self.fps = Fraction(self.job.fps); self.state = 'looking'; self.text = 'Looking for the video…'; self.note = ''; self.shown = None; self.count += 1

    def choose(self, path, known=()):
        """path: None = the one that was chosen before, or the newest of the session"""
        self._stop()
        with self.lock: self.turn += 1; self._empty()
        threading.Thread(target=self._begin, args=(self.turn, path, dict(known)), daemon=True).start()

    def _set(self, turn, **k):
        with self.lock:
            if turn != self.turn or not self.open: return False
            for n, v in k.items(): setattr(self, n, v)
            self.lock.notify(); return True

    def _begin(self, turn, path, known):
        try: self._look(turn, path, known)
        except Exception as e: self._set(turn, state='fault', text='The video could not be read: %s' % (str(e)[:200] or type(e).__name__))

    def _look(self, turn, path, known):
        mine = path is not None; away = []; old = known.get('path'); here = [path]
        if not mine and known.get('mine') and isinstance(old, str) and os.path.isfile(old) and not is_away(old): here, mine = [old], True
        if not mine: here, away = videos(self.job.source)
        note = '"%s" is newer, but it is not on this computer.' % away[0] if away else ''
        if not here: self._set(turn, state='none', text=note and 'The video "%s" is not on this computer.' % away[0], note=''); return
        top = sign(here[0]); path = known.get('path') if known.get('newest') == top and isinstance(old, str) and os.path.isfile(old) else here[0]; now = sign(path)
        said = str(known.get('text', '')); state = known.get('state'); good = state in ('sure', 'check', 'hand') and ('newest' in known or mine or 'cut in another way' not in said) or state == 'lost' and 'newest' in known          # without "newest" it is from before Checkerboy looked at all videos of the folder
        if good and all(known.get(k) == now[k] for k in now) and type(known.get('start')) is int:
            p = Pictures(path); fps = p.fps; p.close(); self.sign = dict(now, mine=mine, newest=top, note=str(known.get('note', ''))); old = known['start'], state, said
            self._set(turn, path=path, fps=fps, note=note or self.sign['note'], start=old[0], state=old[1], text=old[2], found=old if old[1] != 'hand' else None); return
        tried = []; fault = None
        for i, path in enumerate(here[:MOST]):          # the newest video that is cut like the OMF
            try: p = Pictures(path); fps = p.fps; long = float(p.count / fps) * RATE; p.close()
            except (OSError, ValueError) as e: fault = fault or e; continue
            if not self._set(turn, path=path, start=None, fps=fps, note=note, text='Finding the exact start…'): return
            try: r = self._search(turn, path, ' (video %d)' % (i + 1) if i else '')
            except ValueError as e: fault = fault or e; continue
            tried.append((fits(r, self.job.clips, long), r, path, fps))
            if tried[-1][0] >= .9: break
        if turn != self.turn or not self.open: return
        if not tried: raise fault
        best = max(x[0] for x in tried); fit, r, path, fps = next(x for x in tried if x[0] >= .95 * best); new = tried[0]
        if path != new[2] and not note: note = '"%s" is newer, but %s' % (os.path.basename(new[2]), 'it does not fit this file.' if new[1] is None else 'it is cut in another way.' if new[1].others else 'it holds only a part.')
        self.sign = dict(sign(path), mine=mine, newest=top, note=note if path != new[2] else '')
        if r is None: start, state, text = 0, 'lost', 'This video does not fit the file from the editor. Another version?' if len(tried) == 1 else 'None of the %d newest videos fits the file from the editor. Another version?' % len(tried)
        else:
            start = r.at; state = 'sure' if r.sure else 'check'; text = WORDS[r.how] if r.sure else 'Please check: it can be one frame off'
            if r.others:
                from sort_omf import tc
                near = tc(min(a for a, _ in r.others), self.job.start, self.job.fps); many = len(r.others) > .1 * r.places
                if many: state, text = 'check', 'This video is cut in another way than the file from the editor. It fits only in some places, not near %s, for example' % near
                else: text += '. But near %s the video is cut in another way' % near
        if self._set(turn, path=path, fps=fps, start=start, note=note, state=state, text=text, found=(start, state, text)): self.news = self.known()

    def _search(self, turn, path, more=''):
        """-> Start or None, from the second program"""
        import pickle
        flags = {**QUIET, 'creationflags': QUIET['creationflags'] | getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0)}; del flags['stdin']
        with self.lock:
            if turn != self.turn or not self.open: return
            f = self.find = subprocess.Popen([sys.executable, os.path.abspath(__file__), str(os.getpid())], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **flags)
        end = None
        try:
            f.stdin.write(pickle.dumps((path, list(self.job.clips), type(self.job.audio)(self.job.folder, self.job.copies)))); f.stdin.close()
            for line in f.stdout:
                k, v = json.loads(line)
                if k == 'say': self._set(turn, text='%s… %d %%%s' % (v[0], v[1] * 100, more))
                elif k == 'early': self._set(turn, start=v)
                else: end = k, v
        except (OSError, ValueError): pass
        finally: f.stdout.close(); f.wait()
        if end is None:
            if turn == self.turn and self.open: raise ValueError('the search for the start stopped')
            return
        if end[0] == 'fault': raise ValueError(end[1])
        return end[1] and Start(*end[1])

    def known(self): return dict(self.sign, start=self.start, state=self.state, text=self.text)
    def step(self): return RATE / self.fps
    def move(self, frames):
        """By hand. The video starts later for a positive number."""
        if self.start is None or self.state == 'looking': return
        with self.lock: self.start = round(self.start + frames * self.step()); old = self.found; self.state, self.text = old[1:] if old and old[0] == self.start else ('hand', 'By hand: it starts %s' % self.where()); self.news = self.known(); self.lock.notify()
    def where(self): n = round(self.start / self.step()); return 'together with the file from the editor' if not n else '%d frame%s %s the file from the editor' % (abs(n), 's' * (abs(n) != 1), 'after' if n > 0 else 'before')

    def want(self, at, box):
        """at: place on the timeline in samples. The picture comes a moment later, in shown = (serial number, picture or None, words when there is none)"""
        with self.lock:
            if self.wish != (at, box): self.wish = at, box; self.lock.notify()

    def _draw(self):
        have = None; p = None; of = None
        while True:
            with self.lock:
                while self.open and (self.wish is None or self.path is None or self.start is None or have == (self.path, self.start, self.wish)): self.lock.wait()
                if not self.open: break
                have = path, start, (at, box) = self.path, self.start, self.wish
            try:
                if of != path:
                    if p: p.close(); p = None
                    p = Pictures(path); of = path; last = None
                n = math.floor((at - start + 1) / (RATE / p.fps)); key = n, box
                if key == last: continue
                img = p.get(n, box); last = key; words = '' if img else self._none(n < 0, start, p)
            except Exception as e: img, words, last = None, 'This picture could not be read', None
            with self.lock:
                if path == self.path: self.count += 1; self.shown = self.count, img, words
        if p: p.close()

    def _none(self, before, start, p):
        from sort_omf import tc
        return 'There is no picture here. This video %s at %s.' % (('starts', tc(start, self.job.start, self.job.fps)) if before else ('ends', tc(start + int(p.count * RATE / p.fps), self.job.start, self.job.fps)))

    def _stop(self):
        if self.find and self.find.poll() is None: self.find.kill()
        self.find = None
    def close(self):
        with self.lock: self.open = False; self.lock.notify()
        self._stop()


def alone():
    """The second program: gets a project, says what it finds, one line each"""
    import pickle
    for d in ('app', 'sorting', 'formats', 'listening'): sys.path.insert(0, os.path.join(os.path.dirname(HERE), d))
    import beside, work
    threading.Thread(target=beside.with_window, args=(int(sys.argv[1]),), daemon=True).start()          # it never stays behind when the window is gone
    last = [0]; out = lambda *x: (sys.stdout.write(json.dumps(x) + '\n'), sys.stdout.flush())
    def say(text, part):
        if time.time() - last[0] > .2: last[0] = time.time(); out('say', (text, part))
    try: path, clips, audio = pickle.loads(sys.stdin.buffer.read()); out('start', find_start(path, clips, audio, say=say, early=lambda at: out('early', at)))
    except Exception as e: out('fault', work.explain(e) or str(e) or type(e).__name__)


if __name__ == '__main__': alone()
