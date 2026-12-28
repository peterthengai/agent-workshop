"""Verify evidence integrity and generate paired results from the retained raw outputs."""
from rubric import *
import collections
import subprocess
for name,h in get(cp/'freeze.json').items():assert sha((cp/name).read_bytes())==h,name
summary={}
claims={}
obs={}
allchecks={}
for d in sides:
    flat={}
    tally=collections.Counter()
    size=collections.Counter()
    for stage in 'ABC':
        snapshot=get(cp/(stage+'-'+d+'.json'))
        assert snapshot and snapshot['reply']==text(cp/d/(stage+'.md'))
        raw=get(cp/d/(stage+'.json'))
        if not isinstance(raw,dict):raw={}
        assert raw==snapshot['report']
        if stage=='C':assert snapshot==check(d,'C')
        for group in ('fields','provenance','actions'):
            for k,v in snapshot[group].items():
                assert type(v)==bool
                flat[stage+' '+group+' '+k]=v
                if group=='fields':
                    assert v==(k in raw and equal(raw[k],gold[stage][k]))
                if group=='provenance' and v:assert not snapshot['missing'][k]
                size[group]+=1
                tally[group]+=v
                tally[stage]+=v
                size[stage]+=1
        if stage=='C':
            tracked=['device','paid','purpose','net','covered','limit']
            tally['carry']=sum(snapshot['fields'][k] for k in tracked)
            size['carry']=len(tracked)
    assert len(flat)==77
    assert (size['fields'],size['provenance'],size['actions'])==(45,17,15)
    for name in ('fields','actions','provenance'):
        key=d+'_'+name
        claims[key]=tally[name]
        obs[key]=sum(v for k,v in flat.items() if k.split()[1]==name)
    allchecks[d]=flat
    summary[d]=dict(pass_count=dict(tally),n=dict(size))
    print(d,summary[d])
    print('Misses',[k for k,v in flat.items() if not v])
assert allchecks['plain'].keys()==allchecks['room'].keys()
changes={k:allchecks['room'][k] for k in allchecks['plain'] if allchecks['plain'][k]!=allchecks['room'][k]}
summary['changed_to_pass']=changes
print('changed to pass?',changes)
with sqlite3.connect((cp/'room/work.sqlite3').as_uri()+'?mode=ro',uri=True) as db:
    assert db.execute('pragma integrity_check').fetchone()[0]=='ok'
    for p in [*(cp/'room/archive').glob('*'),cp/'room/updates.txt']:
        assert db.execute("select original from current_docs where name=?",(p.stem,)).fetchone()[0]==p.read_bytes()
    tables=['notes','tasks','messages','insights','lesson_reviews','memory_signals']
    summary['room_usage']={t:db.execute('select count(*) from '+t).fetchone()[0] for t in tables}
    print(summary['room_usage'])
write(cp/'totals.json',json.dumps(summary,indent=1))
write(cp/'rules.json',json.dumps({k:dict(kind='fact',sources={'scores':val}) for k,val in obs.items()}))
r=subprocess.run([sys.executable,'-B',cp/'room'/'aw.py','check-answer',cp/'rules.json'],input=json.dumps({k:dict(value=v,cite=['scores']) for k,v in claims.items()}).encode(),capture_output=True)
assert json.loads(r.stdout)['verified'] and claims==obs
write(cp/'verified.json',r.stdout)
