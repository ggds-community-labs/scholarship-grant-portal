"""Public opportunities, applications and private receipt tracking.

Administrator creates opportunities via CLI only until role-based auth is implemented.
"""
import secrets
import sys
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import RedirectResponse
from core import db, e, page, bind_static, read_small_form, limit_submission
TITLE='Scholarship & Grant Portal'
app=FastAPI(title=TITLE,docs_url=None,redoc_url=None,openapi_url=None)
bind_static(app)

def init():
 with db() as c:
  c.execute('CREATE TABLE IF NOT EXISTS opportunities(id INTEGER PRIMARY KEY, title TEXT NOT NULL, provider TEXT NOT NULL, description TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1)')
  c.execute('CREATE TABLE IF NOT EXISTS applications(id INTEGER PRIMARY KEY, opportunity_id INTEGER NOT NULL REFERENCES opportunities(id), token TEXT NOT NULL UNIQUE, applicant_alias TEXT NOT NULL, statement TEXT NOT NULL, status TEXT NOT NULL DEFAULT "received")')
init()

@app.get('/')
def home(q:str='', page_num:int=1):
 from urllib.parse import urlencode
 if len(q)>100 or page_num<1 or page_num>10000:raise HTTPException(422,'Invalid search or page.')
 pattern='%'+q.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%'
 with db() as c:
  args=(pattern,pattern)
  where="active=1 AND (title LIKE ? ESCAPE '\\' OR provider LIKE ? ESCAPE '\\')"
  total=c.execute('SELECT COUNT(*) FROM opportunities WHERE '+where,args).fetchone()[0]
  rows=c.execute('SELECT * FROM opportunities WHERE '+where+' ORDER BY id DESC LIMIT 20 OFFSET ?',(*args,(page_num-1)*20)).fetchall()
 cards=''.join(f'<article class="panel"><h2>{e(x["title"])}</h2><p>{e(x["provider"])}</p><p>{e(x["description"])}</p><a class="ggds-button action" href="/apply/{x["id"]}">Apply</a></article>' for x in rows)
 prev=f'<a href="/?{e(urlencode({"q":q,"page_num":page_num-1}))}">Previous page</a>' if page_num>1 else ''
 nxt=f'<a href="/?{e(urlencode({"q":q,"page_num":page_num+1}))}">Next page</a>' if page_num*20<total else ''
 body=f'<h1>Scholarships and grants</h1><p>Explore opportunities published by participating organisations. Not a government scholarship service.</p><form method="get" class="panel"><label class="ggds-label" for="q">Search opportunities</label><input class="ggds-input" id="q" name="q" value="{e(q)}" maxlength="100"><button class="ggds-button" type="submit">Find opportunities</button></form><p>{total} matching opportunities. Page {page_num}.</p>'
 body+=('<div class="grid">'+cards+'</div>' if rows else '<p>No verified opportunities match your search yet.</p>')
 body+=f'<nav aria-label="Opportunity result pages">{prev} &nbsp; {nxt}</nav>' if prev or nxt else ''
 return page('Find opportunities',body,app_title=TITLE)

@app.get('/apply/{id}')
def application_form(id:int):
 with db() as c: op=c.execute('SELECT * FROM opportunities WHERE id=? AND active=1',(id,)).fetchone()
 if not op: raise HTTPException(404)
 return page('Apply',f'''<h1>Apply for {e(op['title'])}</h1><p>{e(op['provider'])}</p><form action="/apply/{id}" method="post" class="panel stack">
 <label class="ggds-label" for="alias">Applicant reference name</label><input class="ggds-input" id="alias" name="alias" minlength="2" maxlength="80" autocomplete="off" required>
 <p class="hint">During this development stage, do not submit your real name or sensitive information.</p>
 <label class="ggds-label" for="statement">Why are you applying?</label><textarea class="ggds-textarea" id="statement" name="statement" minlength="30" maxlength="2000" required></textarea>
 <button class="ggds-button" type="submit">Send application</button></form>''',app_title=TITLE)

@app.post('/apply/{id}')
async def apply(id:int,request:Request):
 f=await read_small_form(request)
 alias=str(f.get('alias','')).strip();statement=str(f.get('statement','')).strip()
 if not (2<=len(alias)<=80) or not (30<=len(statement)<=2000): raise HTTPException(422,'Provide a reference name and a statement of at least 30 characters.')
 limit_submission(request, "apply")
 token=secrets.token_urlsafe(24)
 with db() as c:
  if not c.execute('SELECT 1 FROM opportunities WHERE id=? AND active=1',(id,)).fetchone(): raise HTTPException(404)
  c.execute('INSERT INTO applications(opportunity_id,token,applicant_alias,statement) VALUES(?,?,?,?)',(id,token,alias,statement))
 return RedirectResponse('/track/'+token,status_code=303)

@app.get('/track/{token}')
def track(token:str):
 if len(token)>100: raise HTTPException(404)
 with db() as c: row=c.execute('SELECT a.*,o.title AS title FROM applications a JOIN opportunities o ON o.id=a.opportunity_id WHERE a.token=?',(token,)).fetchone()
 if not row: raise HTTPException(404)
 return page('Application status',f'<h1>Application received</h1><p>Keep this private link to check your application. This is not an official submission to any ministry.</p><div class="panel"><h2>{e(row["title"])}</h2><p><strong>Reference name:</strong> {e(row["applicant_alias"])}</p><p><strong>Status:</strong> {e(row["status"])}</p></div>',app_title=TITLE)

if __name__=='__main__' and len(sys.argv)>=2:
 if sys.argv[1]=='add' and len(sys.argv)==5:
  with db() as c: c.execute('INSERT INTO opportunities(title,provider,description) VALUES(?,?,?)',tuple(sys.argv[2:5]));print('Opportunity added')
 elif sys.argv[1]=='review' and len(sys.argv)==4:
  if sys.argv[3] not in {'received','under_review','accepted','declined'}: raise SystemExit('Invalid status')
  with db() as c: c.execute('UPDATE applications SET status=? WHERE id=?',(sys.argv[3],int(sys.argv[2])));print('Status updated')
 else: print('Usage: python app.py add TITLE PROVIDER DESCRIPTION | review APPLICATION_ID STATUS')
