"""Reads the track names out of a Pro Tools template (.ptxt) or session (.ptx). It only reads.

The file is lightly scrambled and made of blocks: 5A, kind (2 bytes), length (4), content (2). Content 2519 is the track list, in it one 251A per track.
Checked against Pro Tools' own text exports: TEMP 2.0.ptxt gives exactly the 60 names of template-empty.txt, the episode.ptx exactly the 66 names of its export.
"""
import struct
MAGIC = b'\x030010111100101011'
AUDIO, STEREO = 0, 1          # kinds of track: 0 audio; 2 aux, 5 master, 7 instrument, 8 video, 9 VCA are not in a text export


def is_pro_tools(path):
    with open(path, 'rb') as f: return f.read(len(MAGIC)) == MAGIC


def _plain(b):
    """Every 4096 bytes have their own key. Older sessions (.ptf) use another way and are not read."""
    if b[0x12] != 5: raise ValueError('this Pro Tools version is not known')
    step = next(i for i in range(256) if i * 11 & 255 == b[0x13]); out = [b[:0x14]]
    for a in range(0, len(b), 4096): key = -(a >> 12) * step & 255; out.append(b[max(a, 0x14):a + 4096].translate(bytes(i ^ key for i in range(256))))
    return b''.join(out)


def _blocks(b, order, at, end):
    """-> content, first and last byte of every block, without looking into them"""
    while (at := b.find(b'\x5a', at, end)) >= 0 and at + 9 <= end:
        kind, size, content = struct.unpack_from(order + 'HIH', b, at + 1)
        if kind > 255 or size < 2 or at + 7 + size > end: at += 1; continue
        yield content, at + 9, at + 7 + size; at += 7 + size


def track_names(path):
    """Names of the audio tracks from top to bottom, written as in a text export: exact capitals and spaces, stereo tracks with " (Stereo)". [] when there are none."""
    with open(path, 'rb') as f: b = f.read()
    if not b.startswith(MAGIC) or len(b) < 0x14: raise ValueError('not a Pro Tools file')
    b = _plain(b); order = '>' if b[0x11] else '<'; out = {}
    for content, a, z in _blocks(b, order, 0x14, len(b)):
        if content != 0x2519: continue
        for part, p, q in _blocks(b, order, a, z):
            if part != 0x251a or p + 7 > q: continue
            kind, n = struct.unpack_from(order + 'HI', b, p)
            if p + 6 + n < q and kind == AUDIO: out[b[p + 6:p + 6 + n].decode('utf-8', 'replace') + ' (Stereo)' * (b[p + 6 + n] == STEREO)] = 1      # the list is in the file twice
    return list(out)
