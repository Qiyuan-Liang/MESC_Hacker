# Mandatory: Do not modify ANY existing MES program, code, or installation file.
from pathlib import Path
import struct
import tomllib
import runpy
import pytest

from PySide6.QtGui import QImage
import mesc_reader_app


def test_smile_icon_contains_all_windows_sizes():
    assets=Path(mesc_reader_app.__file__).parent/'assets'
    data=(assets/'smile.ico').read_bytes()
    assert struct.unpack_from('<HHH',data)==(0,1,7)
    for index,size in enumerate((16,24,32,48,64,128,256)):
        w,h,colors,reserved,planes,bits,length,offset=struct.unpack_from('<BBBBHHII',data,6+16*index)
        assert (w or 256,h or 256)==(size,size)
        assert planes==1 and bits==32
        image=QImage.fromData(data[offset:offset+length],'PNG')
        assert not image.isNull() and image.width()==size and image.height()==size
        assert image.pixelColor(0,0).alpha()==0
        assert image.pixelColor(size//2,size//2).alpha()==255
    assert QImage(str(assets/'smile.png')).size().width()==512


def test_uv_lock_and_distribution_assets():
    root=Path(__file__).resolve().parents[1]
    check_project_files(root)


def check_project_files(root):
    project=tomllib.loads((root/'pyproject.toml').read_text())
    lock=tomllib.loads((root/'uv.lock').read_text())
    assert 'dev' in project['dependency-groups']
    # Dotfiles can be omitted by Finder/manual copies. Windows selects Python
    # explicitly, so a missing optional development pin must not abort packaging.
    pin=root/'.python-version'
    if pin.exists():
        assert pin.read_text().strip()=='3.11'
    builder=(root/'Build Windows.bat').read_text()
    assert '"%TASK_UV%" sync --locked --python 3.11' in builder
    assert 'UV_UNMANAGED_INSTALL' in builder and 'https://astral.sh/uv/install.ps1' in builder
    assert 'if not exist "dist\\%TASK_EXE_STEM%\\%TASK_EXE_STEM%.exe"' in builder
    assert 'packaging\\build_identity.py --batch' in builder
    assert '"/DAppVersion=%TASK_APP_VERSION%"' in builder
    package=next(p for p in lock['package'] if p['name']=='mesc-reader-app')
    assert package['version']==project['project']['version']
    assert 'assets/*.ico' in project['tool']['setuptools']['package-data']['mesc_reader_app']


def test_manual_copy_without_hidden_python_pin(tmp_path):
    import shutil
    root=Path(__file__).resolve().parents[1]
    for name in ('pyproject.toml','uv.lock','Build Windows.bat'):
        shutil.copy2(root/name,tmp_path/name)
    assert not (tmp_path/'.python-version').exists()
    check_project_files(tmp_path)


def test_windows_source_archive_is_complete(tmp_path):
    import importlib.util
    import zipfile
    root=Path(__file__).resolve().parents[1]
    spec=importlib.util.spec_from_file_location('create_windows_source',root/'packaging/create_windows_source.py')
    helper=importlib.util.module_from_spec(spec); spec.loader.exec_module(helper)
    target=helper.create_archive(tmp_path/'kit.zip')
    with zipfile.ZipFile(target) as archive:
        names=set(archive.namelist())
    prefix='MESC Hacker_v1.2.21_build/'
    required={prefix+"mesc_hacker_femtoapi/"+name for name in ('Build Windows.bat','pyproject.toml','uv.lock',
              'packaging/MESCReader.spec','packaging/build_identity.py','src/mesc_reader_app/app.py',
              'src/mesc_reader_app/assets/smile.ico','tests/conftest.py')}
    assert required <= names
    assert prefix+'control_v5/mes_live_readout_1134.m' in names
    assert prefix+'control_v5/load_matched_rois_1137.m' in names
    if (root.parent/'fov_motion/operator_config.json').is_file():
        assert prefix+'fov_motion/operator_config.json' in names
    wheel='mesc_hacker_femtoapi/.project_deps/websocket_client-1.9.0-py3-none-any.whl'
    assert (prefix+wheel in names)==(root.parent/wheel).is_file()
    assert prefix+'mesc_hacker_femtoapi/packaging/build_spike_qc_binary.py' in names
    assert prefix+'mesc_hacker_femtoapi/src/mesc_reader_app/femtoapi_binary/helper.py' in names
    assert prefix+'MESC_READING_OPTIONS.md' in names
    assert all(name.startswith(prefix) for name in names)
    assert len(names) >= 35
    assert not any('/sample_data/' in name or '/.venv/' in name or '/.build-tools/' in name or '/dist/' in name for name in names)


def test_shared_build_identity_and_version_change(tmp_path):
    root=Path(__file__).resolve().parents[1]
    identity=runpy.run_path(str(root/'packaging/build_identity.py'))['build_identity']
    assert identity(root)==dict(software_name='MESC Hacker',version='1.2.21',
                               executable_stem='MESC Hacker v1.2.21',
                               kit_stem='MESC Hacker_v1.2.21_build',
                               installer_stem='MESC Hacker v1.2.21 Setup')
    (tmp_path/'src/mesc_reader_app').mkdir(parents=True)
    metadata=tmp_path/'src/mesc_reader_app/__init__.py'
    metadata.write_text('APP_NAME = "Test Software"\n__version__ = "0.3.0"\n')
    (tmp_path/'pyproject.toml').write_text('[project]\nversion="0.3.0"\n')
    changed=identity(tmp_path)
    assert changed['executable_stem']=='Test Software v0.3.0'
    assert changed['kit_stem']=='Test Software_v0.3.0_build'
    assert changed['installer_stem']=='Test Software v0.3.0 Setup'
    metadata.write_text('APP_NAME = "Test Software"\n__version__ = "0.2.4"\n')
    with pytest.raises(ValueError,match='versions disagree'):
        identity(tmp_path)


@pytest.mark.parametrize('version', ['0.2.4','0.3.0'])
def test_pyinstaller_names_follow_platform_and_installer_uses_same_stem(tmp_path,version):
    """Evaluate name wiring without compiling or pretending to run Windows."""
    import builtins
    import shutil
    from types import SimpleNamespace
    root=Path(__file__).resolve().parents[1]
    spec=(root/'packaging/MESCReader.spec').read_text()
    (tmp_path/'packaging').mkdir()
    shutil.copy2(root/'packaging/build_identity.py',tmp_path/'packaging/build_identity.py')
    (tmp_path/'packaging/portable_payload.py').write_text('def payload(root): return []\ndef support_root(root): return root.parent\n')
    (tmp_path/'src/mesc_reader_app').mkdir(parents=True)
    (tmp_path/'src/mesc_reader_app/__init__.py').write_text(f'APP_NAME="MESC Hacker"\n__version__="{version}"\n')
    (tmp_path/'pyproject.toml').write_text(f'[project]\nversion="{version}"\n')
    helper_dir=tmp_path/'.project_deps/spike_qc_binary';helper_dir.mkdir(parents=True)
    (helper_dir/'SpikeQCBinary.exe').write_bytes(b'packaging fixture, never executed')
    for platform in ('win32','darwin'):
        calls={}
        def record(kind):
            def collect(*args,**kwargs):
                calls[kind]=kwargs
                return SimpleNamespace(pure=[],scripts=[],binaries=[],datas=[])
            return collect
        def local_import(name,*args,**kwargs):
            if name=='sys':return SimpleNamespace(platform=platform)
            if name=='PySide6':return SimpleNamespace(__file__=str(tmp_path/'fake-qt/__init__.py'))
            if name=='PyInstaller.utils.hooks.qt':return SimpleNamespace(pyside6_library_info=None)
            return builtins.__import__(name,*args,**kwargs)
        namespace={'__builtins__':dict(vars(builtins),__import__=local_import),
                   'SPECPATH':str(tmp_path/'packaging')}
        namespace.update({kind:record(kind) for kind in ('Analysis','PYZ','EXE','COLLECT','BUNDLE')})
        exec(compile(spec,'MESCReader.spec','exec'),namespace)
        expected=f'MESC Hacker v{version}' if platform=='win32' else 'MESC Hacker'
        assert calls['EXE']['name']==calls['COLLECT']['name']==expected
        assert any(target=='spike_qc_binary' for _,target in calls['Analysis']['datas'])==(platform=='win32')
        if platform=='darwin':assert calls['BUNDLE']['name']=='MESC Hacker.app'
    installer=(root/'packaging/windows_installer.iss').read_text()
    assert '#define AppStem AppName + " v" + AppVersion' in installer
    assert 'Source: "..\\dist\\{#AppStem}\\*"' in installer
    assert 'Filename: "{app}\\{#AppExe}"' in installer
