# Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""Versioned Windows artifact names, without importing Qt or the application."""
from pathlib import Path
import argparse
import ast
import json
import re
import tomllib


def build_identity(root=None):
    root = Path(root) if root is not None else Path(__file__).resolve().parents[1]
    project = tomllib.loads((root/'pyproject.toml').read_text(encoding='utf-8'))
    values = {}
    module = ast.parse((root/'src/mesc_reader_app/__init__.py').read_text(encoding='utf-8'))
    for node in module.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in ('APP_NAME', '__version__'):
                    values[target.id] = ast.literal_eval(node.value)
    software = values['APP_NAME']
    version = project['project']['version'].removeprefix('v')
    if values['__version__'].removeprefix('v') != version:
        raise ValueError('Application and pyproject.toml versions disagree; update both before building.')
    for label, value in (('software name', software), ('version', version)):
        if not value or value != value.strip() or value.endswith('.') or re.search(r'[<>:"/\\|?*\x00-\x1f]', value):
            raise ValueError(f'Invalid Windows artifact {label}: {value!r}')
    stem = f'{software} v{version}'
    return dict(software_name=software, version=version, executable_stem=stem,
                kit_stem=f'{software}_v{version}_build', installer_stem=f'{stem} Setup')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--batch', action='store_true', help='Emit the Windows BAT build variables')
    args = parser.parse_args()
    identity = build_identity()
    if args.batch:
        fields = {'TASK_APP_NAME': 'software_name', 'TASK_APP_VERSION': 'version',
                  'TASK_EXE_STEM': 'executable_stem', 'TASK_KIT_STEM': 'kit_stem',
                  'TASK_INSTALLER_STEM': 'installer_stem'}
        print('\n'.join(f'{key}={identity[field]}' for key, field in fields.items()))
    else:
        print(json.dumps(identity, indent=2))
