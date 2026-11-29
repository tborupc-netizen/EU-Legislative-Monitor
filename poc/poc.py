"""Offline proof of concept; optional live browser investigation."""
import argparse, json, re, sqlite3
from pathlib import Path
REF = re.compile(r'^(\w+(?:-\w+)?)\s+(\d+)\s*[/ ]\s*(\d{4})\s*(.*)$')
def identity(ref):
    m=REF.fullmatch(ref.strip());
    if not m: raise ValueError(ref)
    kind,n,y,s=m.groups(); return f'{kind} {n}/{y}',s.strip() or 'INIT'
def group(rows):
    out={}
    for r in rows:
        base,version=identity(r['ref']); out.setdefault(base,{})[version]=r
    return out
def events(old,new):
    a={(identity(r['ref'])):r for r in old}; b={(identity(r['ref'])):r for r in new}
    return [(k,'new_version' if k[0] in {x[0] for x in a} else 'new_document') for k in b.keys()-a.keys()]+[(k,'access_changed') for k in a.keys() & b.keys() if a[k]['access']!=b[k]['access']]
ROWS=[{'ref':'WK 18045 2026 INIT','title':'Public Procurement Act – Member States comments','access':'not_public','source':'https://www.consilium.europa.eu/en/documents/public-register/latest/?page=14&year=0'}, {'ref':'WK 18045 2026 ADD 1','title':'Public Procurement Act – PT comments','access':'not_public','source':'https://www.consilium.europa.eu/en/documents/public-register/latest/?Page=6'}, {'ref':'CM 4835 2026 REV 1','title':'Working party agenda – Public Procurement Act','access':'public','source':'https://data.consilium.europa.eu/doc/document/CM-4835-2026-REV-1/en/pdf'}]
def extract(url):
    import requests, pymupdf
    r=requests.get(url,timeout=45); r.raise_for_status()
    if not r.content.startswith(b'%PDF'): raise ValueError('Not a PDF')
    with pymupdf.open(stream=r.content,filetype='pdf') as doc:
        return [(i+1,p.get_text()) for i,p in enumerate(doc)]
def demo(live=False):
    assert len(group(ROWS))==2
    assert len(group(ROWS)['WK 18045/2026'])==2
    assert events(ROWS[:1],ROWS[:2])==[(('WK 18045/2026','ADD 1'),'new_version')]
    assert not events(ROWS,ROWS)
    changed=[dict(ROWS[0],access='public'),*ROWS[1:]]
    assert events(ROWS,changed)==[(('WK 18045/2026','INIT'),'access_changed')]
    db=sqlite3.connect(':memory:'); db.execute('CREATE VIRTUAL TABLE pages USING fts5(ref,lang,page,text)')
    for ref,lang,page,text in [('TEST','da',1,'Dette er en fiktiv tekst om offentlige udbud.'),('TEST','en',2,'Synthetic text about public procurement.')]: db.execute('INSERT INTO pages VALUES(?,?,?,?)',(ref,lang,page,text))
    for q in ['udbud','procurement']: assert db.execute('SELECT count(*) FROM pages WHERE pages MATCH ?',(q,)).fetchone()[0]==1
    print('PASS: grouping, new version, unchanged snapshot, access change, DA/EN search (synthetic text)')
    print(json.dumps(group(ROWS),ensure_ascii=False,indent=2))
    if live:
        for lang in ['en','da']:
            url=f'https://data.consilium.europa.eu/doc/document/CM-4835-2026-REV-1/{lang}/pdf'
            try:
                pages=extract(url); print(lang, len(pages),'pages',sum(len(t) for _,t in pages),'characters')
            except Exception as e: print(lang,'UNVERIFIED:',e)
if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--live-pdf',action='store_true'); demo(p.parse_args().live_pdf)
