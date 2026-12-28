"""Fictional history only."""
import hashlib,random,json,sys,datetime as dt,sqlite3
from pathlib import Path
cp=Path(__file__).resolve().parent
sides=['plain','room']
def sha(b):return hashlib.sha256(b).hexdigest()
def write(p,v):
    if isinstance(v,str):v=v.encode()
    if p.exists():assert p.read_bytes()==v,p
    else:p.write_bytes(v)
def both(path,text):
    for d in sides:
        p=cp/d/path
        p.parent.mkdir(parents=True,exist_ok=True)
        write(p,text)
def fixture():
    rng=random.Random(483207)
    pool=list(range(10000,99999))
    rng.shuffle(pool)
    tags={}
    records=[]
    def add(tag,stamp,source,thread,body):
        rid='R'+str(pool.pop())
        if tag:
            assert tag not in tags
            tags[tag]=rid
        records.append((stamp,rid,source,thread,body))
    titles='Hills|Night Ferry|Harbor Days|Dusk|Paper Chain|Quarry|Windmill|Marsh|Ember|Ash|Linen|Gannet|Tide|Harbor Lights|Lighthouse|Stone Bridge|Night Ferry West|Sparrow|Signal Hill|Glasshouse|Blue Door|Rosehip|Cairn|Blue Gate'.split('|')
    people='Dev Park|Lou Grey|Glen Vale|Sasha Reid|Mo Green|Jae Lee|Jo Field|Lin Vale|Dara Reed|Cal Moss|Kit Ford|Toni Black|Bo Kim|Fin Gray|Pax Lee|Erin Day'.split('|')
    places='Falcon Narrow Ruby Glass Salt Winter Gate Owl Swan North West Royal Grey Navy Fox New'.split()
    products='gloves screen torch book kettle map radio camera patch lamp adapter bottle tickets fare lantern permit tent boots chair pot charger'.split()
    for t in range(420):
        thread=f'chat-{t+1:03}'
        base=dt.date(2023,1,1)+dt.timedelta(days=rng.randrange(1030))
        name=rng.choice(people)
        event=rng.choice(titles)+' '+str(100+t)
        place=rng.choice(places)+' '+rng.choice(['Hotel','Pier','Room','Kitchen','Park','House','Hall'])
        code=rng.choice(['BX','RP','J','BK','GD','PT','VH'])+str(6000+t)
        thing=rng.choice(products)
        source=rng.choice(['mail','notes','message','calendar','chat','invoice','log'])
        for i in range(20):
            stamp=base+dt.timedelta(days=2*i)
            val='$'+str(rng.randrange(10,400))
            topic=rng.choice([
               f'{name} is holding {event} at {place}. Invitation only. Guest count still open.',
               f'{event}: {name} has the {thing}. That might be the one from {place}.',
               f'Old itinerary for {event} had a hotel on Friday. {place} confirmed arrival Saturday.',
               f'Duplicate receipt {code} {val} for {thing}. Confirmed by {name}.',
               f'{event} registration moved from July to October. No refund yet for {code}.',
               f'Group chat for {event} mentioned a nickname from work and a photo at {place}.',
               f'Reminder to ask {name} about dinner and the train. Got no answer in this thread.',
               f'{code}: {thing} listed for {val}. Discount available to members only.',
               f'Cold restart on {code} passed. A retry at a different temperature was inconclusive.',
               f'Vendor says payment for {code} was returned. No matching card credit posted yet.',
               f'At {place}, {name} called the new version slower. No measurements were supplied.',
               f'Later correction to {code}: keep the original label on the {thing}.',
               f'No confirmation of travel for {event}. Maybe ask {name} about reimbursement.',
               f'Save the {thing} until after {event}. It might be useful at the next camp.',
               f'Sent {name} a draft for {event}. A screenshot is not enough to confirm attendance.',
               f'{code} has an old hold for {thing}. Waiting for approval from {name}.',
               f'We still need {name} to verify {code} before we close the task.',
               f'Bank transfer for {event}, {val}. A different account covered the {thing}.',
               f'Decision for {event} is provisional until {name} reviews the draft.',
               f'I only asked about the price for the {thing}. Keep {code} separate from the household budget.'
            ])
            add('',stamp.isoformat(),source,thread,topic)
    for line in (cp/'facts.txt').read_text(encoding='utf8').splitlines():
        if line:add(*line.split('|'))
    sections={}
    for row in sorted(records):
        sections.setdefault(row[0][:7],[]).append(' | '.join(row))
    for m,lines in sections.items():both('archive/'+m+'.txt','\n'.join(lines)+'\n')
    write(cp/'refs.json',json.dumps(tags,indent=1))
    print(len(records),'rows',len(set(r[3] for r in records)),'threads',len(sections),'months')
def load():
    room=cp/'room'
    sys.path.insert(0,str(room))
    import aw
    parser=aw.parser()
    for p in sorted((room/'archive').glob('*.txt')):
        assert p.read_bytes()==(cp/'plain/archive'/p.name).read_bytes()
        with sqlite3.connect((room/'work.sqlite3').as_uri()+'?mode=ro',uri=True) as db:
            current=db.execute('select sha from current_docs where name=?',(p.stem,)).fetchone()
        if current:
            assert current[0]==sha(p.read_bytes())
            continue
        result=aw.execute_parsed(room,parser.parse_args(['--actor','catalog','ingest',p.stem,str(p)]))
        print(p.stem,str(result)[:100],flush=True)
    with sqlite3.connect((room/'work.sqlite3').as_uri()+'?mode=ro',uri=True) as db:
        assert db.execute('pragma integrity_check').fetchone()[0]=='ok'
        print(db.execute('select count(*) from passages').fetchone())
if __name__=='__main__':
    fixture()
    if 'load' in sys.argv:load()
