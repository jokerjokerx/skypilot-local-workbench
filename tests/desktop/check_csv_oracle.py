"""Differential compatibility with Python csv.writer, synthetic valid CSV/TSV only.
Run: python3 check_csv_oracle.py /path/to/local-files.mjs
Blank physical records are excluded: CSV readers legitimately assign different semantics.
"""
import csv,io,json,random,subprocess,sys
from pathlib import Path
rng=random.Random(260122)
corpus=['','中文',' spaced ','tab\tmark','a,b','"quoted,word"','two\r\nlines','a\n\nb','nn\rCR','🌲','e\u0301','0','=1+1','a'*159, '🌲'*161]
cases=[]
for delim in [',','\t']:
    for typ in [csv.QUOTE_MINIMAL,csv.QUOTE_ALL]:
        for _ in range(42):
            rows=[[rng.choice(corpus) for __ in range(rng.randrange(1,16))] for ___ in range(rng.randrange(4,48))]
            text=io.StringIO(newline='');w=csv.writer(text,delimiter=delim,quoting=typ,lineterminator='\r\n')
            w.writerows(rows)
            raw=text.getvalue()
            if rng.choice([False,True]):raw=raw[:-2]
            assert rows==list(csv.reader(io.StringIO(raw,newline=''),delimiter=delim,strict=True))
            cases.append({'sep':delim,'raw':raw,'rows':rows})
js="""const {parseDelimitedPreview: p} = await import(process.argv[1]); const fs=await import('node:fs');
const cs=JSON.parse(fs.readFileSync(0,'utf8'));const out=[];
for (const {sep,raw} of cs){const r=p(raw,sep);out.push(r);}process.stdout.write(JSON.stringify(out));"""
r=subprocess.run(['node','--input-type=module','-e',js,Path(sys.argv[1]).resolve().as_uri()],input=json.dumps(cases,ensure_ascii=False),text=True,capture_output=True,check=True)
total=0; visible=0
for c,v in zip(cases,json.loads(r.stdout),strict=True):
    rows=c['rows']
    assert v['ok'] and v['count']==len(rows) and v['maxWidth']==max(map(len,rows)) and v['uneven']==sum(len(x)!=len(rows[0]) for x in rows[1:])
    small=[x[:12] for x in rows[:40]]
    assert v['rows']==[[{'text':s[:160],'clipped':len(s)>160} for s in x] for x in small]
    assert v['clipped']==sum(len(s)>160 for x in small for s in x)
    total+=len(rows);visible+=sum(map(len,small))
print(f'PASS 168 deterministic Python stdlib writer/reader cross-checks, {total} records, {visible} visible cells, 2 delimiters, 2 quoting styles; quotes, emoji, mixed line breaks, long cells, row/column limits and no terminal newline covered.')
