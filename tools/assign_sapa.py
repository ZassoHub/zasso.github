"""Assign OSM markers to the same municipality IDs used by the WC feed."""
import json,sys,zipfile,pathlib
from collections import defaultdict
import shapefile
from shapely.geometry import Point,shape
from shapely.strtree import STRtree
from shapely import box
src,boundaries,regions,out=map(pathlib.Path,sys.argv[1:5])
items=json.loads(src.read_text()); data=json.loads(regions.read_text())
codes={code:(pref,name) for pref,cs in data for code,name,n in cs}
pts=[Point(f['point']) for f in items]; idx=STRtree(pts); matches=defaultdict(set)
with zipfile.ZipFile(boundaries) as z:
    names=z.namelist(); shp=next(n for n in names if n.lower().endswith('.shp') and 'prefecture' not in n.lower())
    dbf=next(n for n in names if n.lower()==shp[:-4].lower()+'.dbf')
    shx=next(n for n in names if n.lower()==shp[:-4].lower()+'.shx')
    root=boundaries.parent/'n03_shapes';root.mkdir(exist_ok=True)
    for n in (shp,dbf,shx):
        target=root/pathlib.Path(n).name
        if not target.exists():
            with z.open(n) as a, target.open('wb') as b:
                import shutil;shutil.copyfileobj(a,b)
    rd=shapefile.Reader(str(root/pathlib.Path(shp).name),encoding='utf-8')
    print('Boundary records',len(rd),'fields',rd.fields,flush=True)
    for rec in rd.iterShapeRecords(fields=['N03_001','N03_004','N03_005','N03_007']):
        pref,city,ward,raw=rec.record
        if not raw or not str(raw).isdigit():continue
        code=str(raw).zfill(5)
        codes.setdefault(code,(pref,(city or '')+(ward or '')))
        if not codes[code][1]:continue
        s=rec.shape
        if not s.bbox:continue
        cand=idx.query(box(*s.bbox))
        if len(cand)==0:continue
        g=shape(s.__geo_interface__)
        if not g.is_valid:g=g.buffer(0)
        for i in cand:
            if g.covers(pts[i]):matches[int(i)].add(code)
selected=[];rejected=[]
for i,f in enumerate(items):
    c=matches[i]
    if len(c)!=1:
        rejected.append({'id':f['id'],'name':f['name'],'point':f['point'],'reason':sorted(c)});continue
    f['municipality']=next(iter(c));f['prefecture'],f['municipalityName']=codes[f['municipality']]; selected.append(f)
print('Assigned',len(selected),'unassigned/ambiguous',len(rejected), 'municipalities', len({f['municipality'] for f in selected}),flush=True)
print('Unassigned samples',rejected[:10],flush=True)
assert len(selected)>=.95*len(items) and len(selected)>500
out.write_text(json.dumps(selected,ensure_ascii=False,separators=(',',':')))
(out.parent/'sapa-unassigned.json').write_text(json.dumps(rejected,ensure_ascii=False,indent=2))
