# Checkerboy

**Sorts the OMF or AAF from a video editor onto your Pro Tools template.** Checkerboy opens the editor's file, puts every
clip on the right track (dialogue, effects, foley, music) and saves a new OMF or AAF to import into Pro Tools.
The original files are never changed, and no clip is cut or moved in time.

![Checkerboy](docs/checkerboy.png)

## What it does

- Opens OMF and AAF files, with the audio inside or in an "Audio Files" folder beside an OMF.
- Finds the scenes from the recording names and lets them take turns on the DX and DX B tracks.
- Keeps each mic on the same track number in the whole file, with the boom on top.
- Finds dialogue, effects, foley, music, body cam and interviews. You can change any of them with "This is".
- Leaves out flat clips (nothing in the whole clip reaches -65 dB) and exact copies.
- Shows the waveform of every mic, with the video in sync beside it.
- Puts mics that don't fit in your template into a second file.
- Works at 23.976, 24, 25, 29.97 (drop and non-drop) and 30 fps.

## Install it

1. Download **Checkerboy-Setup-5.2.exe** from the [latest release](../../releases/latest) and open it.
2. Click through the setup. It installs into `C:\Program Files\Checkerboy`.
3. Open **Checkerboy** from the Start menu or the Desktop.

It needs 64-bit Windows 10 or 11, and nothing else has to be installed first.
The setup file is not signed, so Windows may show a "protected your PC" warning: click **More info**, then **Run anyway**.

**Update:** close Checkerboy and open the newer setup file. Your choices stay.
**Remove:** Windows **Settings > Apps > Installed apps > Checkerboy > Uninstall**.

MP3 and other sound formats, and videos that are not DNxHD .mov files, need [FFmpeg](https://ffmpeg.org) on the PC.

## Import into Pro Tools

1. Open a fresh copy of your template.
2. If Checkerboy made a second file, first duplicate the last DX track as often as its message says.
3. **File > Import > Session Data**, choose the new file, and click **Match Tracks**.
4. Set **Track Data to Import** to **None**.

## The code

| Folder | What is in it |
|---|---|
| `app` | the window, video, and `build.py`, which puts the program together |
| `sorting` | the sorting rules |
| `formats` | reading and writing OMF and AAF |
| `listening` | audio checks: flat clips, identical channels, speech |
| `installer` | the setup file (Inno Setup) |

Build it on Windows with Python 3.13 and Pillow: `python app\build.py "<new folder>"`
With `setup` behind it and [Inno Setup](https://jrsoftware.org/isinfo.php) 6.6 or newer it also makes the setup file.

Client files are not in this repository. Project names in the tests are made up. Tests that need a real project are
skipped, and a few stop with "No such file" because they need small test files that are not here.

## Other people's work inside

Python and Tcl/Tk, [Pillow](https://pypi.org/project/pillow/) (MIT-CMU), [pyaaf2](https://pypi.org/project/pyaaf2/) (MIT),
the [Inter](https://rsms.me/inter/) letter (SIL Open Font License), [PyAV](https://github.com/PyAV-Org/PyAV) (BSD-3-Clause) and
[FFmpeg](https://ffmpeg.org) (LGPL v2.1 or later, separate .dll files that you may replace; details and source in `app/vendor/README.txt`).
Each licence is beside its part.
