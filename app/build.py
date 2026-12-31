"""python build.py <new folder>   puts the program together: Checkerboy.exe, our code, and a copy of the Python on this computer. Installs nothing.
python build.py <new folder> setup   makes also "<new folder> setup\\Checkerboy-Setup-<version>.exe", the installer. Needs Inno Setup 6.6 or newer.
Pillow (drawing), pyaaf2 (AAF), PyAV with FFmpeg (video) and the letter Inter go in too, each with its licence.
The exe is made with the C# compiler that is part of Windows. Tests, results and client files are not copied."""
import compileall, glob, os, py_compile, shutil, subprocess, sys, tempfile
import PIL, pictures
VERSION = '5.1'          # of the program and of the installer
HERE = os.path.dirname(os.path.abspath(__file__)); PY = sys.base_prefix
CSC = os.path.join(os.environ['WINDIR'], r'Microsoft.NET\Framework64\v4.0.30319\csc.exe')
NOT_LIB = {'test', 'idlelib', 'ensurepip', 'site-packages', 'turtledemo', '__pycache__', 'venv', 'lib2to3', 'pydoc_data'}
NOT_PIL = '_avif', '_webp', '_imagingcms', '_imagingmath', '_imagingmorph', '__pycache__'; LOOKS = 'template-empty.txt', 'InterVariable.woff2', 'Inter-LICENSE.txt'


def build(out):
    if os.path.exists(out): sys.exit('refused: already exists: ' + out)
    run = os.path.join(out, 'runtime'); os.makedirs(run)
    for n in ('pythonw.exe', 'python313.dll', 'python3.dll', 'vcruntime140.dll', 'vcruntime140_1.dll', 'LICENSE.txt'): shutil.copy2(os.path.join(PY, n), run)
    shutil.copytree(os.path.join(PY, 'Lib'), os.path.join(run, 'Lib'), ignore=lambda d, l: [n for n in l if n == '__pycache__' or (os.path.normcase(d) == os.path.normcase(os.path.join(PY, 'Lib')) and n in NOT_LIB)])
    shutil.copytree(os.path.join(PY, 'DLLs'), os.path.join(run, 'DLLs'), ignore=lambda d, l: [n for n in l if n.startswith('_test') or n.endswith(('.ico', '.cat'))])
    shutil.copytree(os.path.join(PY, 'tcl'), os.path.join(run, 'tcl'), ignore=lambda d, l: [n for n in l if n.endswith(('.lib', '.sh')) or n in ('nmake', 'demos', 'tzdata')])
    pil = os.path.dirname(PIL.__file__); shutil.copytree(pil, os.path.join(run, 'Lib', 'PIL'), ignore=lambda d, l: [n for n in l if n.startswith(NOT_PIL) or n.endswith('.pyi')])
    shutil.copy2(os.path.join(pil, '..', 'pillow-%s.dist-info' % PIL.__version__, 'licenses', 'LICENSE'), os.path.join(run, 'Lib', 'PIL', 'LICENSE.txt'))
    with open(os.path.join(run, 'python313._pth'), 'w') as f: f.write('Lib\nDLLs\n')         # only this Python; an installed one is ignored
    for d in ('app', 'sorting', 'formats', 'listening'):
        to = os.path.join(out, 'code', d); os.makedirs(to)
        for n in sorted(os.listdir(os.path.join(HERE, '..', d))):
            if n.endswith('.py') and not n.startswith('test_') and n not in ('build.py', 'pictures.py') or (d == 'app' and n in LOOKS): shutil.copy2(os.path.join(HERE, '..', d, n), to)
    shutil.copytree(os.path.join(HERE, '..', 'formats', 'vendor'), os.path.join(out, 'code', 'formats', 'vendor'), ignore=shutil.ignore_patterns('__pycache__'))         # pyaaf2, with its licence
    shutil.copytree(os.path.join(HERE, 'vendor'), os.path.join(out, 'code', 'app', 'vendor'), ignore=shutil.ignore_patterns('__pycache__'))         # the video reader, with its licences
    ico = os.path.join(out, 'code', 'app', 'checkerboy.ico'); pictures.icon(ico)
    with tempfile.TemporaryDirectory() as tmp:
        about = os.path.join(tmp, 'about.cs')          # what Windows shows under Properties > Details
        with open(about, 'w') as f: f.write('using System.Reflection;\n[assembly: AssemblyVersion("%s.0")]\n[assembly: AssemblyInformationalVersion("%s")]\n[assembly: AssemblyDescription("Checkerboy")]\n' % (VERSION, VERSION))
        exe(os.path.join(out, 'Checkerboy.exe'), ico, pictures.splash_files(tmp), about)
    for d in ('code', r'runtime\Lib'): compileall.compile_dir(os.path.join(out, d), quiet=2, workers=4, stripdir=out, invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)          # C:\Program Files cannot be written later; no folder names of this computer inside


def exe(path, ico, files, *more):
    r = subprocess.run([CSC, '/nologo', '/target:winexe', '/platform:x64', '/win32icon:' + ico, '/out:' + path, *('/resource:%s,%s' % (f, os.path.basename(f)) for f in files), os.path.join(HERE, 'launcher.cs'), *more], capture_output=True, text=True)
    if r.returncode: sys.exit('the exe could not be made:\n' + r.stdout + r.stderr)


def setup(program):
    """The installer, from a finished program folder"""
    home = os.path.join(HERE, '..', 'installer'); to = program + ' setup'
    iscc = next((p for r in ('LOCALAPPDATA', 'ProgramFiles', 'ProgramFiles(x86)') for p in glob.glob(os.path.join(os.environ.get(r, ''), 'Programs' if r == 'LOCALAPPDATA' else '', 'Inno Setup *', 'ISCC.exe'))), None)
    if not iscc: sys.exit('Inno Setup is not on this computer: https://jrsoftware.org/isdl.php')
    with tempfile.TemporaryDirectory() as tmp:
        pictures.setup_files(tmp); r = subprocess.run([iscc, '/Q', '/DVersion=' + VERSION, '/DProgram=' + program, '/DPictures=' + tmp, '/DOutput=' + to, os.path.join(home, 'Checkerboy.iss')], capture_output=True, text=True)
    if r.returncode: sys.exit('the installer could not be made:\n' + r.stdout + r.stderr)
    print('installer', os.path.join(to, 'Checkerboy-Setup-%s.exe' % VERSION)); r.stdout.strip() and print(r.stdout)


if __name__ == '__main__':
    if len(sys.argv) not in (2, 3) or sys.argv[2:] not in ([], ['setup']): sys.exit(__doc__)
    build(os.path.abspath(sys.argv[1])); n = sum(os.path.getsize(os.path.join(d, x)) for d, _, l in os.walk(sys.argv[1]) for x in l); print('done, %.0f MB' % (n / 1e6))
    if sys.argv[2:]: setup(os.path.abspath(sys.argv[1]))
