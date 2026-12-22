"""Append OSM SA/PA markers without changing any existing WC placement or ZIP ID.
Run on main & legacy branch checkouts after verifying source date and dataset.
"""
import argparse, base64, collections, hashlib, io, json, pathlib, re
from migrate_wc_png import dump, zip_bytes, entries_from, ENTRY
from PIL import Image, ImageDraw, ImageFont

ATTR='© OpenStreetMap contributors · ODbL 1.0 osm.org/copyright'
DATE='2026-12-21'
MEDIA={'SA':'zassou-sa.png','PA':'zassou-pa.png'}

def icon(wc_png,kind):
    # Use the existing sprout; retain transparent corners. Green motorway marker.
    im=Image.new('RGBA',(432,432));d=ImageDraw.Draw(im)
    d.rounded_rectangle((45,120,387,405),radius=57,fill=(255,255,255,255))
    d.rounded_rectangle((54,129,378,396),radius=51,fill=(16,84,58,255))
    d.rounded_rectangle((63,138,369,387),radius=42,fill=(24,128,79,255) if kind=='SA' else (35,110,72,255))
    font=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',150)
    b=d.textbbox((0,0),kind,font=font);x=(432-(b[2]-b[0]))/2-b[0];y=(260-(b[3]-b[1])/2)-b[1]
    d.text((x,y),kind,fill='white',font=font)
    im=im.resize((144,144),Image.Resampling.LANCZOS)
    old=Image.open(io.BytesIO(wc_png)).convert('RGBA')
    # Existing logo area above sign plus narrow stem over sign.
    im.alpha_composite(old.crop((43,0,106,39)),(43,0))
    b=io.BytesIO(); im.save(b,format='PNG',optimize=True);return b.getvalue()

def placement(f):
    lon,lat=f['point'];k=f['kind']
    return {'id':'sapa-'+f['id'],'lat':lat,'lon':lon,'name':f['name'],
      'mediaType':'image','noteText':f['name'],'noteColor':2,'widthM':2.5,'heightM':2.0,
      'faceViewer':True,'appearRadiusM':500,'shareMode':'shared','mediaFile':MEDIA[k],
      'blackKey':False,'sizeMode':'screen','screenSizeDp':72,'showDistance':True}

def add(b,fs,pngs):
    src=entries_from(b); old=json.loads(src['channel.json'])
    assert old['kind']=='channel' and old['sharedOnly'] is True and old['version']==3 and old['attribution']
    assert all(p['mediaType']=='image' and p['mediaFile']=='zassou-wc.png' for p in old['placements'])
    assert len(old['placements'])+len(fs)<=1000
    if not fs:return b
    new=json.loads(src['channel.json']);new['placements'].extend(map(placement,fs))
    assert len({p['id'] for p in new['placements']})==len(new['placements'])
    assert new['placements'][:len(old['placements'])]==old['placements']
    entries=[('channel.json',dump(new))]+[(k,v) for k,v in src.items() if k!='channel.json']
    entries += [('media/'+MEDIA[k],pngs[k]) for k in sorted({f['kind'] for f in fs})]
    result=zip_bytes(entries);checked=entries_from(result)
    assert json.loads(checked['channel.json'])==new
    assert all(checked[k]==v for k,v in src.items() if k!='channel.json')
    assert len(checked['channel.json'])<=4_000_000 and len(result)<64*1024*1024
    return result

def extra_channel(template,fs,pngs,new_id,name):
    src=entries_from(template);data=json.loads(src['channel.json'])
    data['channel']={'id':new_id,'name':name+' | '+ATTR};data['placements']=[]
    return add(zip_bytes([('channel.json',dump(data)),(ENTRY,src[ENTRY])]),fs,pngs)

def main_tree(root,groups,pngs):
    base=root/'snufking';r=base/'regions.json';rs=json.loads(r.read_text())
    assert sum(x[2] for _,cs in rs for x in cs)==30761
    assigned=set()
    template=(base/'wc/10203.zip').read_bytes()
    for pref,cs in rs:
        existing={x[0] for x in cs}
        for code,fs in sorted(groups.items()):
            if fs[0]['prefecture']!=pref or code in existing:continue
            name=fs[0]['municipalityName'];nb=extra_channel(template,fs,pngs,'wc-jp-'+code,'🌱🚻 高速SA/PA '+pref+name)
            (base/'wc'/f'{code}.txt').write_bytes(base64.b64encode(nb));cs.append([code,name,len(fs),len(fs)]);assigned.add(code)
        cs.sort(key=lambda x:x[0])
        for x in cs:
            if len(x)==4:continue
            code,name,n=x;fs=groups.get(code,[])
            if not fs:continue
            p=base/'wc'/('10203.zip' if code=='10203' else code+'.txt')
            assert p.is_file(),p
            old=p.read_bytes();b=base64.b64decode(old.strip(),validate=True) if p.suffix=='.txt' else old
            assert len(json.loads(entries_from(b)['channel.json'])['placements'])==n
            nb=add(b,fs,pngs);p.write_bytes(base64.b64encode(nb) if p.suffix=='.txt' else nb)
            x[2]+=len(fs);x.append(len(fs));assigned.add(code)
    assert assigned==set(groups)
    r.write_bytes(dump(rs))
    hp=base/'index.html';html=hp.read_text()
    assert 'function city([code,name,n],prefix=' in html
    html=html.replace('function city([code,name,n],prefix=', 'function city([code,name,n,sapa=0],prefix=')
    html=html.replace("n+'地点 · ZIP'", "n+'地点'+(sapa?'（SA・PA '+sapa+'）':'')+' · ZIP'")
    html=html.replace('🚻 トイレ全国','🚻 トイレ・高速SA/PA全国').replace('トイレ全国','トイレ・高速SA/PA全国')
    html=html.replace('利用時間や通行条件は現地でご確認ください。','SA・PAは2026年12月21日のOSMデータから追加。施設位置の目印であり、距離は直線距離です。上下線・進入口・利用時間や通行条件は現地でご確認ください。')
    hp.write_text(html)
    print('Main preserved 30,761 WC; appended',sum(map(len,groups.values())),'SA/PA markers in',len(groups),'municipalities',flush=True)

def legacy_tree(root,groups,pngs):
    ip=root/'index.json';ix=json.loads(ip.read_text())
    assert ix['count']==30761
    by_pref=collections.defaultdict(list)
    for code,fs in groups.items():by_pref[code[:2]].extend(fs)
    all_added=0
    for pack in ix['packs']:
        code=pack['path'].split('/')[-1][:2];src=root/pack['path']
        old=src.read_bytes();assert hashlib.sha256(old).hexdigest()==pack['sha256']
        if code not in by_pref:continue
        entries=entries_from(old)
        existing={c['code'] for c in pack['cities']}
        template=next(v for n,v in entries.items() if n.endswith('.zip'))
        for citycode,fs in sorted(groups.items()):
            if citycode[:2]!=code or citycode in existing:continue
            name=fs[0]['municipalityName'];entry=citycode+'.zip'
            entries[entry]=extra_channel(template,fs,pngs,'wc-jp-'+citycode,'🌱🚻 高速SA/PA '+fs[0]['prefecture']+name)
            xs,ys=zip(*(f['point'] for f in fs))
            pack['cities'].append({'code':citycode,'name':name,'count':len(fs),'entry':entry,'bbox':[min(xs),min(ys),max(xs),max(ys)],'wcCount':0,'sapaCount':len(fs)})
            all_added+=len(fs)
        pack['cities'].sort(key=lambda c:c['code'])
        for c in pack['cities']:
            if c.get('wcCount')==0:continue
            fs=groups.get(c['code'],[])
            if not fs:continue
            n=c['count'];b=entries[c['entry']]
            assert len(json.loads(entries_from(b)['channel.json'])['placements'])==n
            entries[c['entry']]=add(b,fs,pngs);c['wcCount']=n;c['sapaCount']=len(fs);c['count']+=len(fs)
            if c.get('bbox'):
                x,y,X,Y=c['bbox'];pts=[f['point'] for f in fs];c['bbox']=[min([x]+[p[0] for p in pts]),min([y]+[p[1] for p in pts]),max([X]+[p[0] for p in pts]),max([Y]+[p[1] for p in pts])]
            all_added+=len(fs)
        nb=zip_bytes(entries.items());src.write_bytes(nb);pack['sha256']=hashlib.sha256(nb).hexdigest()
    assert all_added==sum(map(len,groups.values()))
    ix['wcCount']=30761;ix['sapaCount']=all_added;ix['count']+=all_added
    ix['name']='トイレ・高速SA/PA全国';ix['sapaSourceDate']=DATE
    ip.write_bytes(dump(ix)+b'\n')
    jp=root/'Zassou-WC-Japan.zip';old=entries_from(jp.read_bytes());new=dict(old);total=0
    for code,fs in by_pref.items():
        q=list(fs);entries=sorted(n for n in old if n.startswith(code+'-') and n.endswith('.zip'))
        assert entries
        for n in entries:
            b=old[n];count=len(json.loads(entries_from(b)['channel.json'])['placements'])
            chunk=q[:1000-count];q=q[len(chunk):]
            new[n]=add(b,chunk,pngs);total+=len(chunk)
        j=len(entries)+1
        while q:
            chunk=q[:1000];q=q[len(chunk):]
            pref=entries[0].split('-',2)[2].removesuffix('.zip')
            n=f'{code}-{j:02d}-{pref}.zip';assert n not in new
            new[n]=extra_channel(old[entries[0]],chunk,pngs,f'wc-jp-{code}-{j:02d}',f'{pref} {j:02d} 🌱高速SA/PA')
            total+=len(chunk);j+=1
    assert total==all_added
    jp.write_bytes(zip_bytes(new.items()))
    gunma=root/'Zassou-WC-Gunma.zip';gunma.write_bytes(add(gunma.read_bytes(),by_pref.get('10',[]),pngs))
    # snufking.zip is an old 1,000-placement compatibility channel; no room for additions.
    assert len(json.loads(entries_from((root/'snufking.zip').read_bytes())['channel.json'])['placements'])==1000
    print('Legacy preserved 30,761 WC; appended',all_added,'SA/PA markers; old 1000-entry default ZIP unchanged',flush=True)

def main():
    p=argparse.ArgumentParser();p.add_argument('kind',choices=('main','legacy'));p.add_argument('root',type=pathlib.Path);p.add_argument('dataset',type=pathlib.Path);a=p.parse_args()
    fs=json.loads(a.dataset.read_text());assert len(fs)>500 and len({f['id'] for f in fs})==len(fs)
    groups=collections.defaultdict(list)
    for f in fs:groups[f['municipality']].append(f)
    if a.kind=='main': wc=entries_from((a.root/'snufking/wc/10203.zip').read_bytes())[ENTRY]
    else:wc=entries_from((a.root/'Zassou-WC-Gunma.zip').read_bytes())[ENTRY]
    pngs={k:icon(wc,k) for k in MEDIA}
    (main_tree if a.kind=='main' else legacy_tree)(a.root,groups,pngs)
if __name__=='__main__':main()
