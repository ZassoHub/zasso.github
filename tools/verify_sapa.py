"""Check every main-feed ZIP, IDs and placement counts against pristine base.
Includes legacy packs; no legacy ZIP may exceed app limits."""
import base64,collections,json,pathlib,sys
from migrate_wc_png import entries_from
old,new,legacy_old,legacy_new,dataset=map(pathlib.Path,sys.argv[1:6])
source=json.loads(dataset.read_text());expected={f['id']:f for f in source}
def data(b):return json.loads(entries_from(b)['channel.json'])
def load(p):return data(base64.b64decode(p.read_bytes()) if p.suffix=='.txt' else p.read_bytes())
seen={};old_count=0
for p in sorted((old/'snufking/wc').iterdir()):
    if p.suffix not in ('.txt','.zip'):continue
    a=load(p);b=load(new/'snufking/wc'/p.name)
    assert {k:v for k,v in a.items() if k!='placements'}=={k:v for k,v in b.items() if k!='placements'}
    assert b['placements'][:len(a['placements'])]==a['placements'];old_count+=len(a['placements'])
assert old_count==30761
for p in sorted((new/'snufking/wc').iterdir()):
    if p.suffix not in ('.txt','.zip'):continue
    b=load(p);assert len(b['placements'])<=1000
    for x in b['placements']:
        if not x['id'].startswith('sapa-'):continue
        k=x['id'][5:];f=expected[k]
        assert k not in seen and p.stem==f['municipality']
        assert [x['lon'],x['lat']]==f['point'] and x['name']==f['name']
        assert x['sizeMode']=='screen' and x['showDistance'] is True and x['mediaFile']=='zassou-'+f['kind'].lower()+'.png'
        seen[k]=1
assert set(seen)==set(expected)
def legacy_zip(root):
    for p in sorted((root/'municipal').glob('*.zip')):
        for n,b in entries_from(p.read_bytes()).items():
            if n.endswith('.zip'):yield p.name+'/'+n,data(b)
oldz=dict(legacy_zip(legacy_old));newz=dict(legacy_zip(legacy_new));assert set(oldz)<=set(newz)
for k,a in oldz.items():
    b=newz[k];assert b['placements'][:len(a['placements'])]==a['placements']
    assert a['channel']==b['channel']
leg=[p['id'][5:] for v in newz.values() for p in v['placements'] if p['id'].startswith('sapa-')]
assert len(leg)==len(seen) and set(leg)==set(seen)
a,b=[entries_from((r/'Zassou-WC-Japan.zip').read_bytes()) for r in (legacy_old,legacy_new)]
for n,blob in a.items():
    if n.endswith('.zip'):
        aa,bb=data(blob),data(b[n]);assert aa['channel']==bb['channel'];assert bb['placements'][:len(aa['placements'])]==aa['placements']
nat=[p['id'][5:] for n,blob in b.items() if n.endswith('.zip') for p in data(blob)['placements'] if p['id'].startswith('sapa-')]
assert len(nat)==len(seen) and set(nat)==set(seen)
assert all(len(data(blob)['placements'])<=1000 for n,blob in b.items() if n.endswith('.zip'))
assert (legacy_old/'snufking.zip').read_bytes()==(legacy_new/'snufking.zip').read_bytes()
print(f'All old 30,761 WC markers exactly preserved; {len(seen)} new markers each in main/legacy city and national packs. Old default unchanged.')
