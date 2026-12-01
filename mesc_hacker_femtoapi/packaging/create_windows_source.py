# Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""Create a minimal, complete Windows source kit (no recordings/environments)."""
from pathlib import Path
import runpy
import zipfile

ROOT=Path(__file__).resolve().parents[1]


def create_archive(destination=None):
    identity=runpy.run_path(str(ROOT/'packaging/build_identity.py'))['build_identity'](ROOT)
    files=[ROOT/p for p in ('Build Windows.bat','pyproject.toml','uv.lock','.python-version',
                           'MANIFEST.in','README.md','docs/INSTALL.md','docs/VALIDATION.md',
                           'packaging/generate_icons.py','packaging/create_windows_source.py','packaging/build_identity.py',
                           'packaging/portable_payload.py','packaging/build_spike_qc_binary.py','packaging/MESCReader.spec','packaging/entry.py','packaging/windows_installer.iss')]
    for folder in ('src/mesc_reader_app','tests'):
        files.extend(p for p in (ROOT/folder).rglob('*') if p.is_file()
                     and '__pycache__' not in p.parts and (p.suffix in ('.py','.png','.ico','.svg','.icns') or (any(m in p.parts for m in ('spike_qc','cell_map')) and p.suffix in ('.md','.json'))))
    destination=Path(destination) if destination is not None else ROOT/'dist'/f"{identity['kit_stem']}.zip"
    destination.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(destination,'w',zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(files):
            relative=path.relative_to(ROOT)
            payload=path.read_bytes()
            if path.suffix=='.bat':
                payload=payload.replace(b'\r\n',b'\n').replace(b'\n',b'\r\n')
            archive.writestr(identity['kit_stem']+'/mesc_hacker_femtoapi/'+relative.as_posix(),payload)
        helper=runpy.run_path(str(ROOT/'packaging/portable_payload.py'))
        support=helper['support_root'](ROOT)
        for path,target in helper['payload'](ROOT):
            p=Path(path)
            if p.is_relative_to(support) and p.relative_to(support).parts[0] in ('fov_motion','control_v5','roi_relocation','stage_xy'):
                archive.write(p,identity['kit_stem']+'/'+p.relative_to(support).as_posix())
        wheel=ROOT/'.project_deps/websocket_client-1.9.0-py3-none-any.whl'
        if wheel.is_file():archive.write(wheel,identity['kit_stem']+'/mesc_hacker_femtoapi/.project_deps/'+wheel.name)
        archive.writestr(identity['kit_stem']+'/Build Windows.bat',
            '@echo off\r\nrem Mandatory: Do not modify ANY existing MES program, code, or installation file.\r\ncall "%~dp0mesc_hacker_femtoapi\\Build Windows.bat"\r\n')
        for name in ('PROJECT_MAP.md','AGENTS.md','BUILD_AND_CLEANUP_1.1.39.md','SPIKE_QC_1.2.1.md','SPIKE_QC_1.2.2.md','SPIKE_QC_1.2.3.md','SPIKE_QC_1.2.4.md','SPIKE_QC_1.2.5.md','SPIKE_QC_1.2.6.md','FEMTOAPI_BINARY_1.2.7.md','SPIKE_QC_1.2.8.md','CELL_MAP_1.2.9.md','CHESSBOARD_ROIS_1.2.10.md','CELL_MAP_ORIENTATION_1.2.11.md','QC_CELL_MAP_1.2.12.md','FEMTOAPI_NATIVE_TIMEOUT_1.2.13.md','COMPLETED_AUTO_QC_1.2.14.md','QC_AND_CELLMAP_1.2.15.md','AUTOMATIC_REFRESH_1.2.16.md','FEMTOAPI_SUPERVISED_PLAN_20261201.md','MESC_READING_OPTIONS.md'):
            path=support/name
            if path.is_file():archive.write(path,identity['kit_stem']+'/'+name)
        release=support/'CELL_MAP_MES_1.2.17.md'
        if release.is_file():archive.write(release,identity['kit_stem']+'/'+release.name)
        release=support/'CATALOG_QC_1.2.18.md'
        if release.is_file():archive.write(release,identity['kit_stem']+'/'+release.name)
        release=support/'AUTOMATIC_TARGET_QC_1.2.19.md'
        if release.is_file():archive.write(release,identity['kit_stem']+'/'+release.name)
        # Offline diagnostic tests load these default-off pure helpers. Include
        # their source, never their runtime evidence, environments or recordings.
        for name in ('femtoapi_idle_connection_trial.py','femtoapi_session_notification_trial.py',
                     'femtoapi_sdk_notification_trial.py','femtoapi_targeted_poll_trial.py'):
            path=support/'maintenance'/name
            if path.is_file():archive.write(path,identity['kit_stem']+'/maintenance/'+name)
    return destination


if __name__=='__main__':
    print(create_archive())
