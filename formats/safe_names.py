"""A file name without special characters, because Pro Tools can refuse an OMF that has them.


    safe('Client’s café: 1/2')              -> 'Clients cafe_ 1_2'
    odd('Client’s café: 1/2')               -> '’é:/'       the characters that safe() takes out, for the message to the user
    safe_file(r'C:\\x\\Client’s cut.omf')     -> r'C:\\x\\Clients cut.omf'      only the file name, never the folder

Only the file name matters. The user tried four small OMFs in Pro Tools (27 Dec 2026): the one with a curly quote in its FILE name was refused.
He named no other: a curly quote in the timeline name, accents in clip names, and signs like / : * ? in clip names. So names inside the OMF stay as they are.

What goes out:
  / \\ : * ? " < >      Avid's own list for audio files (help of Pro Tools First)
  | ;                  named by others as trouble in Pro Tools
  everything that is not on a plain English keyboard: accents, curly quotes, long dashes, other alphabets, emoji
  '                    only to be careful, because the curly one is refused
"""
import os, unicodedata

BAD = '/\\:*?"<>|;'
SPECIAL = {**dict.fromkeys("'’‘‚‛`´′\"“”„‟″«»", ''), **dict.fromkeys('‐‑‒–—―−', '-'),
           'ß': 'ss', 'æ': 'ae', 'Æ': 'AE', 'œ': 'oe', 'Œ': 'OE', 'ø': 'o', 'Ø': 'O', 'đ': 'd', 'Đ': 'D', 'ð': 'd', 'Ð': 'D', 'þ': 'th', 'Þ': 'Th', 'ł': 'l', 'Ł': 'L', 'ı': 'i'}
CYRILLIC = dict(zip('абвгдѓежзѕијйклљмнњопрстќћуфхцчџшђыэ', 'a b v g d gj e zh z dz i j j k l lj m n nj o p r s t kj c u f h c ch dj sh dj y e'.split()), щ='sht', ъ='', ь='', ю='yu', я='ya', ё='e', ї='i', і='i', є='e', ґ='g', ў='u')
SPECIAL.update(CYRILLIC); SPECIAL.update({k.upper(): v.capitalize() for k, v in CYRILLIC.items()})


def _one(c):
    if c in SPECIAL: return SPECIAL[c]
    if ' ' <= c <= '~': return '_' if c in BAD else c
    if unicodedata.category(c) in ('Mn', 'Cf'): return ''         # loose accents and characters that nobody can see
    plain = unicodedata.normalize('NFKD', c)
    return '_' if plain == c else ''.join(map(_one, plain))


def safe(text):
    new = ''.join(map(_one, unicodedata.normalize('NFC', text)))
    return new if new == text or any(c.isalnum() for c in new) else 'Untitled'


def odd(text):
    if text.isascii(): whole = text
    else: whole = unicodedata.normalize('NFC', text); whole = text if whole.isascii() else whole
    return ''.join(dict.fromkeys(c for c in whole if _one(c) != c))


def safe_file(path):
    folder, name = os.path.split(path); stem, ext = os.path.splitext(name)
    return os.path.join(folder, (safe(stem).strip() if odd(stem) else stem) + ext)
