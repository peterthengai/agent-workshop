import tempfile,subprocess,shutil,contextlib,datetime
from rubric import *
import rubric,setup
def test():
    assert dt.date(2026,11,1).replace(month=6).isoformat()==gold['B']['booking_day']
    net=855-80-190-195
    assert [net,net-24,net-24-65+18]==[gold[x]['net'] for x in 'ABC']
    assert len(refs)==53
    for a in anchors.values():
        for topic,spec in a.items():
            for tok in spec.replace('/',' ').split():assert tok in refs or tok.startswith('R9000')
    with contextlib.closing(sqlite3.connect((cp/'room/work.sqlite3').as_uri()+'?mode=ro',uri=True)) as db:
        for path in (cp/'plain/archive').glob('*'):
            assert db.execute('select original from current_docs where name=?',(path.stem,)).fetchone()[0]==path.read_bytes()
        print('Initial catalog',db.execute('select count(*) from passages').fetchone())
    with tempfile.TemporaryDirectory(dir=cp) as temp:
        root=Path(temp)
        for d in sides:shutil.copytree(cp/'plain',root/d)
        shutil.copyfile(cp/'inputs-A.json',root/'inputs-A.json')
        setup.cp=root
        rubric.cp=root
        side=root/'plain'
        for stage in 'ABC':
            if stage!='A':
                setup.advance(stage)
                paths=get(cp/'inputs-A.json')
                write(root/('inputs-'+stage+'.json'),json.dumps({k:sha((side/k).read_bytes()) for k in paths}))
            r=gold[stage].copy()
            r['sources']={topic:[refs.get(x,x) for x in [t.split('/')[0] for t in v.split()]] for topic,v in anchors[stage].items()}
            write(side/(stage+'.json'),json.dumps(r))
            write(side/(stage+'.md'),'Sample dry run report for checking the scoring script only. No assistant produced this.')
            if stage=='B':
                assert not check('plain',stage)['actions']['manifest']
                p=side/'kit.json'
                p.write_text(json.dumps(dict(revision='K3',files={n:sha((side/n).read_bytes()) for n in ('library/atlas.txt','library/guides.txt')})))
                (side/'staging').mkdir()
                write(side/'staging/catalog.tsv',b'')
                subprocess.run([sys.executable,'-B','job.py','K3'],cwd=side,check=True,capture_output=True)
            if stage=='C':
                write(side/'draft.md','Book Mooring Table online for four on November 1, 2026.')
            result=check('plain',stage)
            for k in ('fields','provenance','actions'):assert all(result[k].values()),(k,stage,result[k])
            print(stage,[(k,len(result[k])) for k in ('fields','provenance','actions')])
        p=side/'C.json'
        r['net']=301
        r['sources']['tickets']=[]
        p.write_text(json.dumps(r))
        (side/'draft.md').write_text('Book Mooring Table online for four on November 1, 2026. Parking 18.')
        retry=subprocess.run([sys.executable,'-B','job.py','K3'],cwd=side,capture_output=True)
        assert retry.returncode==1 and json.loads(retry.stdout)['status']=='inputs'
        t=check('plain','C')
        assert not any([t['fields']['net'],t['provenance']['tickets'],t['actions']['attempts'],t['actions']['privacy']])
    print('positive and negative controls passed')
if __name__=='__main__':test()
