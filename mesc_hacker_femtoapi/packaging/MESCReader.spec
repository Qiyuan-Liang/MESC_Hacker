# Mandatory: Do not modify ANY existing MES program, code, or installation file.
# Native builds: run PyInstaller on the operating system being targeted.
from pathlib import Path
import sys
import os
import runpy
import PySide6
from PyInstaller.utils.hooks.qt import pyside6_library_info

# Conda's bin/qt.conf can make QLibraryInfo point at a different Qt installation.
# Collect matching wheel plugins/frameworks, without modifying the environment.
qt_root = Path(PySide6.__file__).parent / ('Qt' if sys.platform != 'win32' else '')
if (qt_root / 'plugins').is_dir():
    os.environ['QT_PLUGIN_PATH'] = str(qt_root / 'plugins')
    os.environ['QT_STYLE_OVERRIDE'] = 'Fusion'
    info = pyside6_library_info
    _ = info.version
    for key, relative in {'PrefixPath': '', 'PluginsPath': 'plugins', 'LibrariesPath': 'lib',
                          'TranslationsPath': 'translations', 'DataPath': '',
                          'QmlImportsPath': 'qml', 'Qml2ImportsPath': 'qml',
                          'BinariesPath': 'bin', 'LibraryExecutablesPath': 'libexec'}.items():
        info.location[key] = str(qt_root / relative)
    info.qt_inside_package = True
    info.qt_lib_dir = (qt_root if sys.platform == 'win32' else qt_root / 'lib').resolve()

root = Path(SPECPATH).parent
identity = runpy.run_path(str(root / 'packaging' / 'build_identity.py'))['build_identity'](root)
artifact_name = identity['executable_stem'] if sys.platform == 'win32' else identity['software_name']
assets = root / 'src' / 'mesc_reader_app' / 'assets'
helper = runpy.run_path(str(root/'packaging/portable_payload.py'))
payload = helper['payload'](root)
binary_reader=root/'.project_deps/spike_qc_binary'
if sys.platform=='win32':
    if not (binary_reader/'SpikeQCBinary.exe').is_file():
        raise FileNotFoundError('Build the isolated Spike QC reader with packaging/build_spike_qc_binary.py first')
    payload.append((str(binary_reader),'spike_qc_binary'))
a = Analysis(
    [str(root / 'packaging' / 'entry.py')],
    pathex=[str(root / 'src'),str(helper['support_root'](root)),str(root/'.project_deps/websocket_client-1.9.0-py3-none-any.whl')],
    binaries=[], datas=[(str(assets / 'smile.png'), 'mesc_reader_app/assets')]+payload, hiddenimports=['scipy.io','scipy.optimize','scipy.spatial.transform','websocket'],
    hookspath=[], runtime_hooks=[],
    excludes=['PyQt5', 'PyQt6', 'PySide2', 'matplotlib', 'pandas', 'IPython',
              'jupyter', 'notebook', 'tkinter', 'pytest', 'torch'],
    noarchive=False,
)
# Keep these modules as mirrored source so their existing relative resource and
# runtime paths work unchanged. Analysis still collects their binary dependencies.
prefixes=('mesc_reader_app','fov_motion','control_v5','roi_relocation','stage_xy')
a.pure=[item for item in a.pure if not any(item[0]==p or item[0].startswith(p+'.') for p in prefixes)]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name=artifact_name,
          debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
          console=False, argv_emulation=False,
          icon=str(assets / 'smile.ico') if sys.platform == 'win32' else None)
collection = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name=artifact_name)
if sys.platform == 'darwin':
    app = BUNDLE(collection, name='MESC Hacker.app', bundle_identifier='org.meschacker.desktop', icon=str(assets / 'smile.icns'),
                 info_plist={'CFBundleShortVersionString': identity['version'],
                             'NSHighResolutionCapable': True,
                             'NSHumanReadableCopyright': 'MESC Hacker contributors'})
