"""Bundle the read-only Qt5 client separately from the Qt6 application.
Everything is installed/built inside this project; no vendor installation edits.
"""
import argparse
from pathlib import Path
import shutil
import subprocess
import os

ROOT=Path(__file__).resolve().parents[1]

def build(uv='uv',python=None):
    if os.name!='nt':return None  # Other platforms keep the JSON reader.
    env=os.environ.copy();env['UV_CACHE_DIR']=str(ROOT/'.project_deps/uv-cache')
    env['UV_PYTHON_INSTALL_DIR']=str(ROOT/'.project_deps/python')
    def run(args):subprocess.run(list(map(str,args)),cwd=ROOT,env=env,check=True)
    if python is None:
        python=ROOT/'.project_deps/femto-binary/Scripts/python.exe'
        if not python.is_file():run([uv,'venv','--python','3.10',python.parents[1]])
        run([uv,'pip','install','--python',python,'femtoapi==1.0.2','PySide2==5.15.2.1','numpy==1.26.4','pyinstaller==6.17.0'])
    else:python=Path(python).resolve()
    import_check='import sys; assert sys.version_info[:2]==(3,10); import PySide2; assert PySide2.__version__=="5.15.2.1"'
    run([python,'-c',import_check])
    api=python.parents[1]/'Lib/site-packages/femtoapi/FemtoAPI.dll'
    run([python,'-m','PyInstaller','--noconfirm','--name','SpikeQCBinary','--console',
         '--distpath','build/spike_binary_dist','--workpath','build/spike_binary_work',
         '--specpath','build/spike_binary_spec','--hidden-import','PySide2.QtNetwork',
         '--hidden-import','PySide2.QtWebSockets','--collect-binaries','femtoapi',
         '--add-binary',str(api)+';femtoapi',
         ROOT/'src/mesc_reader_app/femtoapi_binary/helper.py'])
    destination=ROOT/'.project_deps/spike_qc_binary'
    shutil.copytree(ROOT/'build/spike_binary_dist/SpikeQCBinary',destination,dirs_exist_ok=True)
    print(destination,flush=True)
    return destination

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--uv',default='uv');parser.add_argument('--python')
    args=parser.parse_args();build(args.uv,args.python)
