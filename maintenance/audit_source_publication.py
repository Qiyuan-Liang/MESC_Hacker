"""Audit staged Git blobs before a source-only push. Never prints secret values."""
from pathlib import Path,PurePosixPath
import hashlib
import json
import re
import subprocess

ROOT=Path(__file__).resolve().parents[1]
ALLOWED_SUFFIXES={'.py','.m','.ps1','.md','.toml','.lock','.bat','.spec','.iss','.svg','.json','.yaml','.yml','.in'}
ICONS={'mesc_hacker_femtoapi/src/mesc_reader_app/assets/'+name for name in ('smile.png','smile.ico','smile.icns')}
JSON_FILES={'mesc_hacker_femtoapi/src/mesc_reader_app/'+name for name in ('cell_map/UPSTREAM.json','spike_qc/UPSTREAM.json')}
JSON_FILES.add('fov_motion/operator_config.example.json')
SENSITIVE_PARTS={'runtime','dist','build','.venv','.project_deps','References','sample_data','__pycache__','.git'}
SECRET_PATTERNS=[re.compile(p) for p in (
    r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----',
    r'\bgh[pousr]_[A-Za-z0-9]{25,}\b',r'\bgithub_pat_[A-Za-z0-9_]{40,}\b',
    r'\bAKIA[0-9A-Z]{16}\b',r'https?://[^\s/@:]+:[^\s/@]+@')]


def git(*args):return subprocess.check_output(['git',*args],cwd=ROOT)


def main():
    entries=list(filter(None,git('ls-files','--stage','-z').split(b'\0')));files={};errors=[]
    ids=[entry.split(b'\t',1)[0].split()[1] for entry in entries]
    packed=subprocess.check_output(['git','cat-file','--batch'],cwd=ROOT,input=b'\n'.join(ids)+b'\n')
    blobs={};offset=0
    for object_id in ids:
        end=packed.index(b'\n',offset);header=packed[offset:end].split();size=int(header[2])
        if header[:2]!=[object_id,b'blob']:raise ValueError('Unexpected staged object')
        blobs[object_id]=packed[end+1:end+1+size];offset=end+size+2
    for entry in filter(None,entries):
        header,raw=entry.split(b'\t',1);mode,object_id,stage=header.split();name=raw.decode('utf-8');path=PurePosixPath(name)
        if mode not in (b'100644',b'100755') or stage!=b'0':errors.append((name,'nonregular/unmerged entry'));continue
        if any(part in SENSITIVE_PARTS for part in path.parts):errors.append((name,'private/generated directory'))
        if path.suffix not in ALLOWED_SUFFIXES and name not in ICONS and path.name not in {'.gitignore','.gitattributes','.python-version'}:
            errors.append((name,'not an allowlisted source/icon type'))
        if path.suffix=='.json' and name not in JSON_FILES:errors.append((name,'private JSON/report/config'))
        if path.suffix=='.lock' and path.name!='uv.lock':errors.append((name,'runtime lock'))
        data=blobs[object_id]
        if len(data)>3*1024*1024:errors.append((name,'unexpected large source blob'))
        if name not in ICONS:
            if b'\0' in data:errors.append((name,'unexpected binary content'));continue
            text=data.decode('utf-8-sig')
            for number,line in enumerate(text.splitlines(),1):
                if any(p.search(line) for p in SECRET_PATTERNS):errors.append((name,f'suspected credential at line {number}; value withheld'))
        files[name]=dict(bytes=len(data),sha256=hashlib.sha256(data).hexdigest())
    report=dict(passed=not errors,files=len(files),totalBytes=sum(v['bytes'] for v in files.values()),
        allowedBinaryAssets=sorted(ICONS.intersection(files)),errors=errors,sourceManifest=files)
    output=ROOT/'maintenance/source_publication_1220_audit.json';output.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k!='sourceManifest'}))
    if errors:raise SystemExit(1)


if __name__=='__main__':main()
