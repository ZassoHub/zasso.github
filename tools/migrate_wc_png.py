#!/usr/bin/env python3
"""Deterministic transparent WC pictogram and lossless shared ZIP migration."""
import argparse, base64, hashlib, io, json, math, pathlib, re, struct, zipfile, zlib

MEDIA="zassou-wc.png"
ENTRY="media/"+MEDIA
FIELDS={"mediaType":"image","mediaFile":MEDIA,"blackKey":False,"faceViewer":True,
        "sizeMode":"screen","screenSizeDp":72,"showDistance":True}

def icon_png():
    # Sprout + universally recognizable paired restroom figures, drawn with
    # integer RGBA geometry and 3x supersampling; transparent outside the sign.
    w=h=144; k=3; W=w*k; H=h*k
    pixels=bytearray(W*H*4)
    def paint(test,color):
        for y in range(H):
            for x in range(W):
                if test((x+.5)/k,(y+.5)/k):
                    i=(y*W+x)*4; pixels[i:i+4]=bytes(color)
    def ellipse(cx,cy,rx,ry,color):
        paint(lambda x,y: ((x-cx)/rx)**2+((y-cy)/ry)**2<=1,color)
    def rect(x0,y0,x1,y1,r,color):
        def test(x,y):
            if not(x0<=x<=x1 and y0<=y<=y1): return False
            xx=min(max(x,x0+r),x1-r); yy=min(max(y,y0+r),y1-r)
            return (x-xx)**2+(y-yy)**2<=r*r
        paint(test,color)
    def line(x0,y0,x1,y1,r,c):
        d=(x1-x0)**2+(y1-y0)**2
        def test(x,y):
            t=min(1,max(0,((x-x0)*(x1-x0)+(y-y0)*(y1-y0))/d))
            return (x-x0-t*(x1-x0))**2+(y-y0-t*(y1-y0))**2<=r*r
        paint(test,c)
    def polygon(points,c):
        def test(x,y):
            inside=False
            for (a,b),(u,v) in zip(points,points[1:]+points[:1]):
                if (b>y)!=(v>y) and x<(u-a)*(y-b)/(v-b)+a: inside=not inside
            return inside
        paint(test,c)
    white=(255,255,255,255); blue=(26,89,163,255); deep=(19,57,103,255)
    # Strong white edge is legible on both dark and light camera backgrounds.
    rect(15,40,129,135,19,white); rect(18,43,126,132,17,deep); rect(21,46,123,129,14,blue)
    # male silhouette
    ellipse(49,62,8,8,white); rect(40,73,58,103,5,white)
    line(41,77,34,96,3.5,white); line(57,77,64,96,3.5,white)
    line(45,99,45,119,4,white); line(53,99,53,119,4,white)
    # divider
    rect(70,56,73,120,1.5,(164,202,240,255))
    # female silhouette
    ellipse(95,62,8,8,white)
    polygon([(88,74),(102,74),(108,103),(82,103)],white)
    line(88,77,82,94,3.5,white); line(102,77,108,94,3.5,white)
    line(91,101,91,119,4,white); line(99,101,99,119,4,white)
    # sprout, outlined white and dark green
    green=(37,112,50,255); leaf=(81,180,59,255); bright=(143,210,92,255)
    line(72,48,72,21,6,white); line(72,48,72,21,3,green)
    def sprout_leaf(cx,cy,rx,ry,ang):
        co=math.cos(ang); si=math.sin(ang)
        def t(x,y,a,b):
            xx=(x-cx)*co+(y-cy)*si; yy=-(x-cx)*si+(y-cy)*co
            return (xx/a)**2+(yy/b)**2<=1
        paint(lambda x,y:t(x,y,rx+2,ry+2),white)
        paint(lambda x,y:t(x,y,rx,ry),green)
        paint(lambda x,y:t(x,y,rx-2,ry-2),leaf)
        line(cx-(rx-5)*co,cy-(rx-5)*si,cx+(rx-5)*co,cy+(rx-5)*si,1,bright)
    sprout_leaf(60,21,17,8,.60); sprout_leaf(85,15,19,8,-.50)
    # Alpha-weighted downsampling, leaving completely transparent pixels RGB=0.
    raw=bytearray()
    for y in range(h):
        raw.append(0)
        for x in range(w):
            a=0; sums=[0,0,0]
            for yy in range(k):
                for xx in range(k):
                    i=((y*k+yy)*W+x*k+xx)*4
                    alpha=pixels[i+3]; a+=alpha
                    for c in range(3):sums[c]+=pixels[i+c]*alpha
            raw.extend([round(v/a) if a else 0 for v in sums]+[round(a/(k*k))])
    assert 0 in raw and pixels[3]==0
    def chunk(kind,val):
        return struct.pack(">I",len(val))+kind+val+struct.pack(">I",zlib.crc32(kind+val)&0xffffffff)
    return b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",w,h,8,6,0,0,0))+chunk(b"IDAT",zlib.compress(raw,9))+chunk(b"IEND",b"")

def dump(obj):
    return json.dumps(obj,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode("utf-8")

def zip_bytes(entries):
    b=io.BytesIO()
    with zipfile.ZipFile(b,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for name,content in entries:
            zi=zipfile.ZipInfo(name,(1980,1,1,0,0,0))
            zi.compress_type=zipfile.ZIP_DEFLATED
            zi.external_attr=0o644<<16
            z.writestr(zi,content,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
    return b.getvalue()

def entries_from(b):
    with zipfile.ZipFile(io.BytesIO(b)) as z:
        assert len(z.namelist())==len(set(z.namelist())),"duplicate ZIP entry"
        assert z.testzip() is None,"invalid source ZIP"
        return {name:z.read(name) for name in z.namelist()}

def convert_channel(b,png):
    src=entries_from(b)
    assert "channel.json" in src and set(src)<= {"channel.json",ENTRY},list(src)
    old=json.loads(src["channel.json"])
    assert old["app"]=="ZassouWorldAR" and old["kind"]=="channel" and old["version"]==3 and old["sharedOnly"] is True
    assert old.get("attribution") and old.get("license")
    assert 0<=len(old["placements"])<=1000
    new=json.loads(src["channel.json"])
    for p in new["placements"]:
        assert p["shareMode"]=="shared" and p["mediaType"] in ("note","image"),p
        assert p.get("mediaType")!="note" or ("🚻" in p.get("noteText","")),p
        if p["mediaType"]=="image":assert p.get("mediaFile")==MEDIA,p
        p.update(FIELDS)
    # Keep all preexisting keys and coordinate/metadata values except intended fields.
    for a,bp in zip(old["placements"],new["placements"]):
        assert {k:v for k,v in a.items() if k not in FIELDS}=={k:v for k,v in bp.items() if k not in FIELDS}
        assert all(bp[k]==v for k,v in FIELDS.items())
    assert {k:v for k,v in old.items() if k!="placements"}=={k:v for k,v in new.items() if k!="placements"}
    result=zip_bytes([("channel.json",dump(new)),(ENTRY,png)])
    validated=entries_from(result)
    assert validated[ENTRY]==png and json.loads(validated["channel.json"])==new
    # App feed caps: <=1,000 placements, small channel JSON, <=64MB ZIP.
    assert len(validated["channel.json"])<=4_000_000 and len(result)<=64*1024*1024
    return result,len(new["placements"])

def convert_pack(b,png):
    src=entries_from(b);out=[];counts={}
    for name,content in src.items():
        if name.endswith(".zip"):
            converted,n=convert_channel(content,png);out.append((name,converted)); counts[name]=n
        else:out.append((name,content))
    result=zip_bytes(out)
    checked=entries_from(result)
    assert set(checked)==set(src)
    assert all(checked[name]==value for name,value in src.items() if not name.endswith('.zip'))
    return result,counts

def main_tree(root,png):
    base=root/"snufking"; regions=json.loads((base/"regions.json").read_text())
    expected={str(code):n for _,cities in regions for code,_,n in cities}
    assert len(regions)==47 and len(expected)==1734 and sum(expected.values())==30761
    wc=base/"wc";files=list(wc.glob("*.txt"))+list(wc.glob("*.zip"))
    assert {p.stem for p in files}==set(expected) and len(files)==len(expected)
    converted={}
    for file in sorted(files):
        old=file.read_bytes()
        b=base64.b64decode(old.strip(),validate=True) if file.suffix==".txt" else old
        out,n=convert_channel(b,png)
        assert n==expected[file.stem],(file,n)
        converted[file]=base64.b64encode(out) if file.suffix==".txt" else out
    for f,b in converted.items():f.write_bytes(b)
    print("Main: verified",len(regions),"prefectures,",len(expected),"municipalities,",sum(expected.values()),"placements; Kiryu",expected["10203"])

def legacy_tree(root,png):
    index_file=root/"index.json"; index=json.loads(index_file.read_text())
    expected={c["code"]:c["count"] for p in index["packs"] for c in p["cities"]}
    assert len(index["packs"])==47 and len(expected)==1734 and sum(expected.values())==index["count"]==30761
    files={}
    all_counts={}
    for pack in index["packs"]:
        f=root/pack["path"];old=f.read_bytes()
        assert hashlib.sha256(old).hexdigest()==pack["sha256"],f
        new,n=convert_pack(old,png)
        assert n=={c["entry"]:c["count"] for c in pack["cities"]},f
        all_counts.update({name[:-4]:v for name,v in n.items()})
        files[f]=new;pack["sha256"]=hashlib.sha256(new).hexdigest()
    assert all_counts==expected
    japan=root/"Zassou-WC-Japan.zip"
    new,n=convert_pack(japan.read_bytes(),png);assert len(n)==59 and sum(n.values())==30761
    files[japan]=new
    for filename,count in [("Zassou-WC-Gunma.zip",549),("snufking.zip",1000)]:
        f=root/filename;out,n=convert_channel(f.read_bytes(),png);assert n==count
        files[f]=out
    for f,b in files.items():f.write_bytes(b)
    index_file.write_bytes(dump(index)+b"\n")
    print("Legacy: verified",len(index["packs"]),"prefecture packs,",len(expected),"municipalities,",sum(expected.values()),"placements; nationwide 59 packs, Gunma 549, legacy snufking 1000")

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("kind",choices=("main","legacy"));p.add_argument("root",type=pathlib.Path);a=p.parse_args()
    (main_tree if a.kind=="main" else legacy_tree)(a.root,icon_png())
