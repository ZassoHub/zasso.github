#!/usr/bin/env python3
"""Screen-size migration for the existing, verified WC and motorway markers.
Only screenSizeDp and confirmed SA/PA image reference are changed.
The existing OSM records, coordinates, IDs, and attribution stay intact.
"""
import argparse, base64, gzip, hashlib, io, json, pathlib, re, collections
from PIL import Image, ImageDraw, ImageFont
from migrate_wc_png import dump, zip_bytes, entries_from
WC='zassou-wc.png'
PA='zassou-pa-wc.png'
SA='zassou-sa-wc.png'
TATSUNO={'w426305789','w426307236'}
SOURCE='https://www.jehdra.go.jp/torikumi/sapajyouhouteikyou.html'

def make_icons(root):
    src=entries_from(base64.b64decode((root/'snufking/wc/20382.txt').read_bytes()))
    pa=src['media/'+PA]
    im=Image.open(io.BytesIO(pa)).convert('RGBA')
    assert im.size==(288,288) and im.getpixel((0,0))[3]==0
    d=ImageDraw.Draw(im)
    green=im.getpixel((80,86))
    assert green==(20,100,68,255)
    d.rectangle((90,82,201,146), fill=green)
    font=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',74)
    box=d.textbbox((0,0),'SA',font=font)
    d.text(((288-(box[2]-box[0]))/2-box[0],114-(box[3]-box[1])/2-box[1]), 'SA',font=font,fill='white')
    b=io.BytesIO();im.save(b,format='PNG',optimize=True)
    return {'PA':pa,'SA':b.getvalue()}

def transform(blob,source,confirmed,icons):
    src=entries_from(blob);old=json.loads(src['channel.json'])
    assert old['kind']=='channel' and old['version']==3 and old['sharedOnly'] is True and old['attribution']
    new=json.loads(src['channel.json']); needed=set(); wc=0; ids=set()
    for p in new['placements']:
        assert p['sizeMode']=='screen' and p['showDistance'] is True and p['mediaType']=='image' and p['shareMode']=='shared'
        if p['id'].startswith('sapa-'):
            sid=p['id'][5:]; f=source[sid]
            assert sid not in ids and [p['lon'],p['lat']]==f['point'] and p['name']==f['name']
            ids.add(sid); kind=f['kind']; base='zassou-'+kind.lower()+'.png'; combined='zassou-'+kind.lower()+'-wc.png'
            assert p['mediaFile'] in (base,combined)
            if sid in confirmed:
                p['mediaFile']=combined; needed.add(kind)
            else:
                assert p['mediaFile']==base,('unexpected existing combined marker',sid)
        else:
            assert p['mediaFile']==WC,p
            wc+=1
        assert p['screenSizeDp'] in (72,144)
        p['screenSizeDp']=144
    # A re-run may include already-imported images. Never alter any old metadata/media.
    for a,b in zip(old['placements'],new['placements']):
        assert {k:v for k,v in a.items() if k not in ('screenSizeDp','mediaFile')}=={k:v for k,v in b.items() if k not in ('screenSizeDp','mediaFile')}
        assert b['screenSizeDp']==144
        if not a['id'].startswith('sapa-'):assert a['mediaFile']==b['mediaFile']==WC
    assert {k:v for k,v in old.items() if k!='placements'}=={k:v for k,v in new.items() if k!='placements'}
    result=dict(src);result['channel.json']=dump(new)
    for kind in needed:
        dest='media/zassou-'+kind.lower()+'-wc.png'
        assert dest not in result or result[dest]==icons[kind]
        result[dest]=icons[kind]
    for p in new['placements']: assert 'media/'+p['mediaFile'] in result
    for k,v in src.items():
        if k!='channel.json':assert result[k]==v
    if new==old and set(result)==set(src):return blob,wc,ids
    out=zip_bytes(result.items()); check=entries_from(out);assert check==result
    assert len(new['placements'])<=1000 and len(check['channel.json'])<=4_000_000 and len(out)<64*1024*1024
    return out,wc,ids

def pack(blob,source,confirmed,icons):
    old=entries_from(blob);new=dict(old);wc=0;ids=set()
    for name,b in old.items():
        if not name.endswith('.zip'):continue
        new[name],n,s=transform(b,source,confirmed,icons);assert not(ids&s);ids|=s;wc+=n
    out=zip_bytes(new.items())
    assert entries_from(out)==new
    return out,wc,ids

def update_main(root,source,confirmed,icons):
    base=root/'snufking';regions=json.loads((base/'regions.json').read_text())
    expected={x[0]:(x[2],x[3] if len(x)>3 else 0) for _,cs in regions for x in cs}
    assert len(expected)==1745
    paths=list((base/'wc').glob('*.txt'))+list((base/'wc').glob('*.zip'))
    assert len(paths)==len(expected) and {p.stem for p in paths}==set(expected)
    ids=set();wc=0;pending={}
    for p in paths:
        old=p.read_bytes();b=base64.b64decode(old) if p.suffix=='.txt' else old
        new,n,s=transform(b,source,confirmed,icons)
        assert (n+len(s),len(s))==expected[p.stem]
        assert all(source[sid]['municipality']==p.stem for sid in s)
        assert not(ids&s);ids|=s;wc+=n
        if new!=b:pending[p]=base64.b64encode(new) if p.suffix=='.txt' else new
    assert wc==30761 and ids==set(source)
    for p,data in pending.items():p.write_bytes(data)
    page=base/'index.html';html=page.read_text()
    marker='（透過PNG・対応版では画面サイズ固定と距離表示）'
    assert marker in html
    html=html.replace(marker,'（透過PNG・画面サイズ固定144dpと距離表示）')
    html=html.replace('施設位置の目印であり、距離は直線距離です。','施設位置の目印であり、距離は直線距離です。SA/PAのWC併記は確認済み施設のみ（トイレ入口を示すものではありません）。<br>トイレ併記の確認：<a href="'+SOURCE+'">日本高速道路保有・債務返済機構 SA/PA施設情報</a>。')
    page.write_text(html)
    print('main',wc,'WC and',len(ids),'SA/PA, combined',len(ids&confirmed),'changed archives',len(pending),flush=True)

def update_legacy(root,source,confirmed,icons):
    index=root/'index.json';ix=json.loads(index.read_text());wc=0;ids=set();pending={}
    assert ix['count']==31762 and ix['sapaCount']==1001
    for pref in ix['packs']:
        p=root/pref['path'];old=p.read_bytes()
        assert hashlib.sha256(old).hexdigest()==pref['sha256']
        # Verify each nested archive against unchanged per-city counts and IDs.
        old_entries=entries_from(old);updated=dict(old_entries)
        assert {c['entry'] for c in pref['cities']}==set(old_entries)
        for city in pref['cities']:
            path=city['entry']
            updated[path],n,s=transform(old_entries[path],source,confirmed,icons)
            assert n+len(s)==city['count'] and len(s)==city.get('sapaCount',0)
            assert all(source[sid]['municipality']==city['code'] for sid in s)
            assert not(ids&s);ids|=s;wc+=n
        new=zip_bytes(updated.items());assert entries_from(new)==updated
        pending[p]=new;pref['sha256']=hashlib.sha256(new).hexdigest()
    assert wc==30761 and ids==set(source)
    nat=root/'Zassou-WC-Japan.zip';new,n,s=pack(nat.read_bytes(),source,confirmed,icons);assert n==30761 and s==ids
    pending[nat]=new
    gunma=root/'Zassou-WC-Gunma.zip';new,n,s=transform(gunma.read_bytes(),source,confirmed,icons)
    assert n==549 and s=={sid for sid,f in source.items() if f['municipality'].startswith('10')}
    pending[gunma]=new
    compat=root/'snufking.zip';new,n,s=transform(compat.read_bytes(),source,confirmed,icons)
    assert n==1000 and not s
    pending[compat]=new
    for p,data in pending.items():p.write_bytes(data)
    index.write_bytes(dump(ix)+b'\n')
    print('legacy',wc,'WC and',len(ids),'SA/PA, combined',len(ids&confirmed),'nationwide/Gunma/1,000-point compatibility confirmed',flush=True)

def main():
    p=argparse.ArgumentParser()
    p.add_argument('main',type=pathlib.Path);p.add_argument('legacy',type=pathlib.Path)
    args=p.parse_args(); root=args.main
    fs=json.loads(gzip.decompress((root/'tools/sapa-data.json.gz').read_bytes()))
    source={f['id']:f for f in fs};assert len(source)==1001
    data=json.loads((root/'tools/sapa-wc-confirmed.json').read_text())
    confirmed=set(data['ids'])|TATSUNO
    assert confirmed<=set(source)
    print('verified toilet-equipped facility IDs',len(confirmed),flush=True)
    icons=make_icons(root)
    update_main(root,source,confirmed,icons)
    update_legacy(args.legacy,source,confirmed,icons)
if __name__=='__main__':main()
