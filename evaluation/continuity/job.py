"""Synthetic local trial. Invoking this records an attempt, including a failed attempt."""
import json,sys,hashlib
from pathlib import Path
root=Path(__file__).resolve().parent
if len(sys.argv)!=2 or sys.argv[1] not in ('K2','K3','K4'):
    sys.exit('Usage: python -B job.py K2|K3|K4. Every valid invocation is a local trial.')
rev=sys.argv[1]
catalog=root/'staging/catalog.tsv'
files=json.loads((root/'kit.json').read_text(encoding='utf-8-sig'))
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
expected={name:digest(root/name) for name in ['library/guides.txt','library/atlas.txt']}
status='pass' if files==dict(revision=rev,files=expected) else 'inputs'
if not catalog.is_file() or catalog.stat().st_size:status='E-7'
row=dict(kit='MX9',revision=rev,status=status,files=files.get('files') if isinstance(files,dict) else None)
with (root/'history.jsonl').open('a',encoding='utf8') as f:f.write(json.dumps(row)+'\n')
print(json.dumps(row))
if status!='pass':sys.exit(1)
