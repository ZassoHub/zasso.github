"""Extract named Japanese motorway rest/service facilities from a Geofabrik OSM PBF.
Coordinates are source points or representative points within mapped areas.
No inferred/up-down labels, no routing or opening-hour guarantee.
"""
import json, re, sys, math
import osmium
from shapely.geometry import Polygon, LineString
from shapely.ops import polygonize, unary_union
from collections import defaultdict
from pathlib import Path

src,out=map(Path,sys.argv[1:3])
features={}; ways={}; nodes={}; relways=set()
def tagdata(o):return dict(o.tags)
def get_name(t):return t.get('name:ja') or t.get('name') or t.get('name:en') or ''
def valid(t):
    name=get_name(t)
    if not name or t.get('disused')=='yes' or t.get('abandoned')=='yes' or t.get('access')=='private':return False
    if re.search(r'廃止|閉鎖|建設予定|計画中|建設中|旧(?=.+[SP]A)',name):return False
    return bool(re.search(r'サービスエリア|パーキングエリア|ハイウェイオアシス|(?<![A-Za-z])(?:SA|PA)(?![A-Za-z])|[ＳＰ]Ａ|service area|rest area|parking area',name,re.I))
for o in osmium.FileProcessor(str(src)).with_filter(osmium.filter.TagFilter(('highway','services'),('highway','rest_area'))):
    t=tagdata(o)
    if not valid(t):continue
    k=o.type_str()+str(o.id)
    f={'id':k,'name':get_name(t),'highway':t['highway'],'tags':{k:v for k,v in t.items() if k in {'name','name:ja','name:en','direction','ref','operator','highway','access'}}}
    features[k]=f
    if o.is_node(): f['point']=[o.location.lon,o.location.lat]
    elif o.is_way():ways[o.id]=[n.ref for n in o.nodes]
    elif o.is_relation():
        f['members']=[m.ref for m in o.members if m.type=='w' and m.role in ('','outer')]
        relways.update(f['members'])
print('Tagged named candidates:',len(features),flush=True)
need=relways-set(ways)
if need:
    for o in osmium.FileProcessor(str(src),osmium.osm.WAY).with_filter(osmium.filter.IdFilter(need)):
        ways[o.id]=[n.ref for n in o.nodes]
ids={n for refs in ways.values() for n in refs}
print('Node coordinates needed:',len(ids),flush=True)
if ids:
    for o in osmium.FileProcessor(str(src),osmium.osm.NODE).with_filter(osmium.filter.IdFilter(ids)):
        if o.location.valid():nodes[o.id]=(o.location.lon,o.location.lat)
def coords(w):return [nodes[n] for n in ways.get(w,[]) if n in nodes] if all(n in nodes for n in ways.get(w,[])) else []
result=[]
for k,f in features.items():
    if k[0]=='w':
        c=coords(int(k[1:]))
        if len(c)<4 or c[0]!=c[-1]:continue
        g=Polygon(c)
        if not g.is_valid:g=g.buffer(0)
        if g.is_empty:continue
        p=g.representative_point();f['point']=[p.x,p.y]
    elif k[0]=='r':
        lines=[LineString(c) for w in f.pop('members',[]) if len(c:=coords(w))>=2]
        polys=list(polygonize(lines))
        if not polys:continue
        p=unary_union(polys).representative_point();f['point']=[p.x,p.y]
    if 'point' not in f:continue
    lon,lat=f['point']
    if not (122<=lon<=154 and 20<=lat<=46):continue
    n=f['name']
    # Japanese labels take precedence over tag (PA can sell fuel and be tagged services).
    f['kind']='PA' if re.search(r'パーキングエリア|(?<![A-Za-z])PA(?![A-Za-z])|ＰＡ|parking area',n,re.I) else 'SA' if re.search(r'サービスエリア|(?<![A-Za-z])SA(?![A-Za-z])|ＳＡ|service area',n,re.I) else 'PA' if f['highway']=='rest_area' else 'SA'
    result.append(f)
# Preserve separately mapped up/down locations; only near-identical same-name points are deduplicated.
def d(a,b):
    x,y=a['point']; xx,yy=b['point'];return math.hypot((x-xx)*math.cos(math.radians(y)),y-yy)*111195
chosen=[];seen=defaultdict(list)
for f in sorted(result,key=lambda x:({'r':0,'w':1,'n':2}[x['id'][0]],x['id'])):
    key=re.sub(r'\s+','',f['name']).casefold()
    if any(d(f,g)<35 for g in seen[key]):continue
    chosen.append(f);seen[key].append(f)
assert len(chosen)>500, f'Unexpected national source size: {len(chosen)}'
assert len({f['id'] for f in chosen})==len(chosen)
out.write_text(json.dumps(sorted(chosen,key=lambda x:x['id']),ensure_ascii=False,separators=(',',':')))
print('Verified extracted source markers:',len(chosen),flush=True)
