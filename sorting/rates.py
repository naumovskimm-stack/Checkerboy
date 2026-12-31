"""Frame rates from 24 to 30 (User, 30 Dec 2026): 23.976, 24, 25, 29.97 and 30, and the drop frame timecode of 29.97.
A timecode in here is always a number of frames that really exist: with drop frame 01:00:00;00 is frame 107892."""
from fractions import Fraction

SAMPLES = 48000
RATES = Fraction(24000, 1001), Fraction(24), Fraction(25), Fraction(30000, 1001), Fraction(30)


class Rate(Fraction):
    """Frames in a second that also know: drop = drop frame timecode; own = how the OMF wrote the rate, 2997/100 for example"""
    def __new__(cls, value, drop=False, own=None):
        r = super().__new__(cls, value); r.drop = bool(drop); r.own = Fraction(value if own is None else own); return r
    def __reduce__(self): return Rate, (Fraction(self), self.drop, self.own)
    def __copy__(self): return self
    def __deepcopy__(self, memo): return self


def rate(value, drop=False):
    """The real frame rate near this one: 2397/100 and 23.98 are 24000/1001. A whole number for 24, 25 and 30, as always. -> None when it is not one of RATES"""
    value = Fraction(value); near = min(RATES, key=lambda r: abs(r - value))
    if abs(near - value) >= Fraction(1, 100): return None
    drop = bool(drop) and round(near) == 30
    return int(near) if near == value and near.denominator == 1 and not drop else Rate(near, drop, value)


def drops(fps): return getattr(fps, 'drop', False)
def own(fps): return getattr(fps, 'own', fps)          # what formats\\aaf_writer.py compares with the OMF


def written(fps, as_):
    """The same rate, that knows how the OMF wrote it"""
    return fps if fps == as_ and not drops(fps) else Rate(fps, drops(fps), as_)


def in_words(fps):
    """24, 23.976, 29.97 drop frame"""
    return '%.5g' % fps + ' drop frame' * drops(fps)


def grid(fps):
    """Samples in a frame, or 1 when that is not a whole number (29.97)"""
    return int(SAMPLES / Fraction(fps)) if SAMPLES % Fraction(fps) == 0 else 1


def frames(h, m, s, f, fps):
    """hours, minutes, seconds, frames -> the number of the frame"""
    n = ((h * 60 + m) * 60 + s) * round(fps) + f; m += 60 * h
    return n - 2 * (m - m // 10) if drops(fps) else n


def tc(s, start, fps):
    """Timecode of a sample. start: the frame at sample 0. With 29.97 a frame does not start on a whole sample, and an OMF rounds that, so one sample too early is still the frame."""
    n = int(start + (s + (grid(fps) == 1)) * fps // SAMPLES); one = round(fps); mark = ':'
    if drops(fps):          # the first two numbers of every minute are not there, only in minutes 0, 10, 20 ...
        ten, rest = divmod(n, 17982); n += 18 * ten + 2 * max(0, (rest - 2) // 1798); mark = ';'
    return '%02d:%02d:%02d%s%02d' % (n // (3600 * one), n // (60 * one) % 60, n // one % 60, mark, n % one)
