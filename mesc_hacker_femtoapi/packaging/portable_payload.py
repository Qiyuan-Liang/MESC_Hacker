"""Project-local portable payload; never include historical runtime or vendor files.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
from pathlib import Path
import json

def support_root(app):
    app=Path(app)
    return app/'_project' if (app/'_project').is_dir() else app.parent

def payload(app):
    app=Path(app);project=support_root(app);items=[]
    def add(path,relative):
        if not path.is_file():raise FileNotFoundError(path)
        items.append((str(path),str(Path('project')/relative.parent)))
    for p in (app/'src/mesc_reader_app').rglob('*'):
        if p.is_file() and '__pycache__' not in p.parts and (p.suffix in ('.py','.png','.ico','.svg','.icns') or (any(m in p.parts for m in ('spike_qc','cell_map')) and p.suffix in ('.md','.json'))):
            add(p,Path('mesc_hacker_femtoapi/src')/p.relative_to(app/'src'))
    for module in ('fov_motion','control_v5','roi_relocation','stage_xy'):
        for p in (project/module).rglob('*'):
            rel=p.relative_to(project)
            if p.is_file() and 'runtime' not in rel.parts and '__pycache__' not in rel.parts and p.suffix in ('.py','.m','.ps1','.json'):
                add(p,rel)
    config=project/'fov_motion/operator_config.json'
    if config.is_file():
        calibration=(project/'fov_motion'/json.loads(config.read_text())['calibrationFile']).resolve()
        if not calibration.is_relative_to((project/'fov_motion/runtime').resolve()):raise ValueError('Calibration outside expected runtime')
        if calibration.is_file():add(calibration,calibration.relative_to(project))
    wheel=app/'.project_deps/websocket_client-1.9.0-py3-none-any.whl'
    if wheel.is_file():
        add(wheel,Path('mesc_hacker_femtoapi/.project_deps')/wheel.name)
        add(wheel,Path('.project_deps')/wheel.name)
    return items
