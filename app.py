"""Opportunity discovery, application review, and private receipt tracking."""
import os
import secrets
import sys
from datetime import date, timedelta
from urllib.parse import urlencode

from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import RedirectResponse
from core import db, e, page, bind_static, read_small_form, limit_submission

TITLE = 'Scholarship & Grant Portal'
app = FastAPI(title=TITLE, docs_url=None, redoc_url=None, openapi_url=None)
bind_static(app)
TYPES = ('Scholarship', 'Grant', 'Fellowship')
LEVELS = ('Secondary', 'TVET', 'Undergraduate', 'Postgraduate', 'Community')
STATUS = {'received': 'Received', 'under_review': 'Under review', 'accepted': 'Accepted', 'declined': 'Declined'}
JOIN = """FROM opportunities o LEFT JOIN opportunity_details d ON d.opportunity_id=o.id"""
FIELDS = """o.*,d.kind,d.level,d.deadline,d.funding,d.eligibility,d.requirements,d.provider_about,d.featured"""

def init():
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS opportunities(id INTEGER PRIMARY KEY, title TEXT NOT NULL, provider TEXT NOT NULL, description TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1)')
        c.execute('CREATE TABLE IF NOT EXISTS applications(id INTEGER PRIMARY KEY, opportunity_id INTEGER NOT NULL REFERENCES opportunities(id), token TEXT NOT NULL UNIQUE, applicant_alias TEXT NOT NULL, statement TEXT NOT NULL, status TEXT NOT NULL DEFAULT "received")')
        c.execute('''CREATE TABLE IF NOT EXISTS opportunity_details(
            opportunity_id INTEGER PRIMARY KEY REFERENCES opportunities(id), kind TEXT NOT NULL,
            level TEXT NOT NULL, deadline TEXT, funding TEXT NOT NULL, eligibility TEXT NOT NULL,
            requirements TEXT NOT NULL, provider_about TEXT NOT NULL, featured INTEGER NOT NULL DEFAULT 0)''')
        c.execute('CREATE INDEX IF NOT EXISTS opportunity_facets ON opportunity_details(kind,level,deadline)')

def seed_demo():
    """Populate an explicitly synthetic pilot database; safe to call again."""
    items = [
        ('Practice STEM Bursary', 'Fictional Learning Fund', 'Support for students taking their first step into science or engineering.', 'Scholarship', 'Undergraduate', 35, 'Illustrative first-year tuition contribution', 'Starting a first undergraduate STEM programme.\nAble to explain a learning goal.', 'A short statement of interest.\nUse a fictional alias for this test.', 1),
        ('Green Workshop Starter Award', 'Demo Skills Collective', 'Support for a small practical training project in repair, reuse or clean energy.', 'Grant', 'TVET', 18, 'Illustrative materials and equipment allowance', 'Enrolled in vocational training.\nA project that can be completed in one term.', 'One project idea and a rough materials budget.', 0),
        ('Young Readers Access Bursary', 'Sample Open Books Trust', 'A bursary to reduce the cost of books and school supplies.', 'Scholarship', 'Secondary', 24, 'Illustrative books and supplies support', 'Attending a secondary school programme.', 'A short description of what the supplies would help you learn.', 0),
        ('Community Learning Microgrant', 'Imaginary Neighbourhood Foundation', 'For small volunteer-led learning programmes and community classes.', 'Grant', 'Community', 42, 'Illustrative venue and materials support', 'Intended for a local volunteer-led group.', 'Describe the learners, a realistic schedule, and how you will measure progress.', 0),
        ('Public Interest Research Fellowship', 'Example Research Circle', 'Time and expenses for a short research project with a public-interest question.', 'Fellowship', 'Postgraduate', 51, 'Illustrative research expense contribution', 'Currently pursuing postgraduate study.', 'A research question, an outline, and one intended output.', 0),
        ('Night School Returner Award', 'Fictional Learning Fund', 'Support for returning learners taking a practical evening course.', 'Scholarship', 'TVET', -10, 'Illustrative course fee contribution', 'Returning to formal training after a break.', 'A brief statement explaining your plan to return.', 0),
    ]
    with db() as c:
        for title, provider, description, kind, level, days, funding, eligibility, requirements, featured in items:
            row = c.execute('SELECT id FROM opportunities WHERE title=? AND provider=? ORDER BY id LIMIT 1', (title, provider)).fetchone()
            oid = row['id'] if row else c.execute('INSERT INTO opportunities(title,provider,description) VALUES(?,?,?)', (title, provider, description)).lastrowid
            c.execute('INSERT OR IGNORE INTO opportunity_details VALUES(?,?,?,?,?,?,?,?,?)',
                      (oid, kind, level, (date.today()+timedelta(days=days)).isoformat(), funding, eligibility,
                       requirements, f'{provider} is a fictional provider created only for usability testing. No real awards are available through this preview.', featured))

init()
if os.environ.get('APP_DEMO_CATALOG') == '1':
    seed_demo()

def catalog_url(**query):
    values = {key: val for key, val in query.items() if val and not (key == 'page_num' and val == 1)}
    return '/?' + e(urlencode(values)) if values else '/'

def date_label(value):
    if not value:
        return 'Not published'
    day = date.fromisoformat(value)
    return f'<time datetime="{e(value)}">{day.day} {day:%b %Y}</time>'

def is_closed(row):
    return bool(row['deadline'] and row['deadline'] < date.today().isoformat())

def status_tag(row):
    if is_closed(row):
        return '<span class="ggds-tag ggds-tag--warning">Closed</span>'
    if row['deadline']:
        return '<span class="ggds-tag ggds-tag--success">Open</span>'
    return '<span class="ggds-tag ggds-tag--info">No deadline listed</span>'

def options(values, value, label):
    return f'<option value="">{e(label)}</option>' + ''.join(
        f'<option{" selected" if x == value else ""}>{e(x)}</option>' for x in values)

def opportunity(oid):
    with db() as c:
        row = c.execute(f'SELECT {FIELDS} {JOIN} WHERE o.id=? AND o.active=1', (oid,)).fetchone()
    if not row:
        raise HTTPException(404, 'This opportunity could not be found.')
    return row

def card(row):
    oid = row['id']
    return f'''<article class="ggds-card opportunity-card">
      <p class="award-meta">{e(row['kind'] or 'Opportunity')} · {e(row['level'] or 'All study levels')}</p>
      <h3 class="ggds-card__title"><a class="ggds-card__link" href="/opportunities/{oid}">{e(row['title'])}</a></h3>
      <p class="provider">{e(row['provider'])}</p>
      <p class="ggds-card__body">{e(row['description'])}</p>
      <div class="card-meta">{status_tag(row)} <span>Deadline: {date_label(row['deadline'])}</span></div>
    </article>'''

@app.get('/')
def home(q: str = '', kind: str = '', level: str = '', availability: str = '', page_num: int = 1):
    if (len(q) > 100 or kind not in ('', *TYPES) or level not in ('', *LEVELS)
            or availability not in ('', 'Open', 'Closed') or not 1 <= page_num <= 10000):
        raise HTTPException(422, 'Invalid search, filters or page.')
    today = date.today().isoformat()
    where = ['o.active=1']
    args = []
    q = q.strip()
    if q:
        pattern = '%' + q.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
        where.append("(o.title LIKE ? ESCAPE '\\' OR o.provider LIKE ? ESCAPE '\\' OR o.description LIKE ? ESCAPE '\\')")
        args.extend([pattern] * 3)
    if kind:
        where.append('d.kind=?')
        args.append(kind)
    if level:
        where.append('d.level=?')
        args.append(level)
    if availability:
        where.append('d.deadline>=?' if availability == 'Open' else 'd.deadline<?')
        args.append(today)
    condition = ' AND '.join(where)
    with db() as c:
        total = c.execute(f'SELECT COUNT(*) {JOIN} WHERE {condition}', args).fetchone()[0]
        rows = c.execute(f'''SELECT {FIELDS} {JOIN} WHERE {condition}
            ORDER BY COALESCE(d.featured,0) DESC, CASE WHEN d.deadline>=? THEN 0 WHEN d.deadline IS NULL THEN 1 ELSE 2 END,
            d.deadline, o.id DESC LIMIT 20 OFFSET ?''', (*args, today, (page_num - 1) * 20)).fetchall()
    params = dict(q=q, kind=kind, level=level, availability=availability)
    featured = next((row for row in rows if row['featured'] and not is_closed(row)), None) if page_num == 1 and not any(params.values()) else None
    spotlight = ''
    if featured:
        oid = featured['id']
        spotlight = f'''<aside class="spotlight" aria-labelledby="featured-title">
           <p class="section-label">Featured opportunity</p>
           <h2 id="featured-title">{e(featured['title'])}</h2>
           <p>{e(featured['funding'])}</p>
           <a class="ggds-button action" href="/apply/{oid}">Apply</a>
           <a class="secondary-link" href="/opportunities/{oid}">Read eligibility</a>
        </aside>'''
    prev = f'<a href="{catalog_url(**params, page_num=page_num-1)}">Previous page</a>' if page_num > 1 else ''
    nxt = f'<a href="{catalog_url(**params, page_num=page_num+1)}">Next page</a>' if page_num * 20 < total else ''
    paging = f'<nav class="pagination" aria-label="Opportunity result pages">{prev}{nxt}</nav>' if prev or nxt else ''
    results = '<div class="award-grid">' + ''.join(map(card, rows)) + '</div>' if rows else (
        '<div class="panel empty"><h3>No verified opportunities match your search yet</h3>'
        '<p>Try fewer filters or a broader keyword.</p><a href="/">Clear filters</a></div>')
    body = f'''<section class="opportunity-hero{' has-featured' if featured else ''}">
       <div><p class="section-label">Education funding directory</p><h1>Scholarships and grants</h1>
       <p>Find funding that fits your next step. Compare eligibility, deadlines and what each award covers before applying.</p>
       <p class="process-note">Browse <span aria-hidden="true">→</span> Check eligibility <span aria-hidden="true">→</span> Apply</p></div>
       {spotlight}
    </section>
    <form method="get" class="panel catalog-filter" aria-label="Filter opportunities">
      <div class="search-field"><label class="ggds-label" for="q">Search opportunities</label><input class="ggds-input" id="q" name="q" value="{e(q)}" maxlength="100" placeholder="E.g. tuition or skills"></div>
      <div><label class="ggds-label" for="kind">Funding type</label><select class="ggds-select" id="kind" name="kind">{options(TYPES,kind,'All types')}</select></div>
      <div><label class="ggds-label" for="level">Study level</label><select class="ggds-select" id="level" name="level">{options(LEVELS,level,'All levels')}</select></div>
      <div><label class="ggds-label" for="availability">Application status</label><select class="ggds-select" id="availability" name="availability">{options(('Open','Closed'),availability,'Any status')}</select></div>
      <button class="ggds-button" type="submit">Find opportunities</button>
    </form>
    <section aria-labelledby="results"><div class="section-head"><div><p class="section-label">Funding directory</p><h2 id="results">Explore opportunities</h2></div>
    <p>{total} matching {'opportunity' if total == 1 else 'opportunities'} · Page {page_num}</p></div>
    {results}{paging}</section>'''
    return page('Find opportunities', body, app_title=TITLE)

def bullet_list(value, fallback):
    return '<ul>' + ''.join(f'<li>{e(line)}</li>' for line in (value or fallback).splitlines() if line) + '</ul>'

@app.get('/opportunities/{id}')
def detail(id: int):
    row = opportunity(id)
    eligible = bullet_list(row['eligibility'], 'Contact the provider for eligibility information.')
    required = bullet_list(row['requirements'], 'Contact the provider for application requirements.')
    action = ('<p class="result-state"><strong>Applications are closed.</strong> This listing remains available for reference.</p>'
              if is_closed(row) else f'<a class="ggds-button action" href="/apply/{id}">Apply</a>')
    body = f'''<p><a href="/">All opportunities</a></p><section class="detail-hero">
      <p class="section-label">{e(row['kind'] or 'Opportunity')}</p><h1>{e(row['title'])}</h1>
      <p>{e(row['description'])}</p><p class="provider">{e(row['provider'])}</p></section>
      <div class="detail-layout"><div>
      <section aria-labelledby="eligibility"><h2 id="eligibility">Who can apply</h2>{eligible}</section>
      <section aria-labelledby="requirements"><h2 id="requirements">What to prepare</h2>{required}</section>
      <section aria-labelledby="provider"><h2 id="provider">About the provider</h2><p>{e(row['provider_about'] or row['provider'])}</p></section>
      </div><aside class="panel detail-aside" aria-labelledby="at-a-glance"><h2 id="at-a-glance">At a glance</h2>
      <dl class="fact-list"><div><dt>Stage</dt><dd>{status_tag(row)}</dd></div>
      <div><dt>Deadline</dt><dd>{date_label(row['deadline'])}</dd></div>
      <div><dt>Study level</dt><dd>{e(row['level'] or 'Not published')}</dd></div>
      <div><dt>What it funds</dt><dd>{e(row['funding'] or 'Not published')}</dd></div></dl>{action}</aside></div>'''
    return page('Opportunity details', body, app_title=TITLE)

def closed_page(id):
    response = page('Applications closed', f'<p><a href="/opportunities/{id}">Back to opportunity</a></p><h1>Applications are closed</h1><p>You cannot submit an application for this opportunity. You can still explore other funding.</p><a class="ggds-button action" href="/">Explore opportunities</a>', app_title=TITLE)
    response.status_code = 409
    return response

def form_values(form):
    return tuple(str(form.get(key, '')).strip() for key in ('alias', 'statement'))

def validation(alias, statement):
    errors = {}
    if not 2 <= len(alias) <= 80:
        errors['alias'] = 'Enter a fictional reference name between 2 and 80 characters.'
    if not 30 <= len(statement) <= 2000:
        errors['statement'] = 'Enter a statement between 30 and 2,000 characters.'
    return errors

def step_list(step):
    entries = []
    for n, label in enumerate(('Write', 'Review', 'Receipt'), 1):
        current = ' aria-current="step"' if n == step else ''
        entries.append(f'<li{current}>{label}</li>')
    return '<ol class="steps" aria-label="Application steps">' + ''.join(entries) + '</ol>'

def application_page(id, row, alias='', statement='', errors=None):
    errors = errors or {}
    summary = ''
    if errors:
        links = ''.join(f'<li><a href="#{field}">{e(message)}</a></li>' for field, message in errors.items())
        summary = f'<section class="ggds-error-summary" role="alert" aria-labelledby="error-title"><h2 class="ggds-error-summary__title" id="error-title">Check your application</h2><ul class="ggds-error-summary__list">{links}</ul></section>'
    def attrs(field, hint):
        if field in errors:
            return f' aria-invalid="true" aria-describedby="{hint} {field}-error"'
        return f' aria-describedby="{hint}"'
    def error(field):
        return f'<p class="ggds-error-message" id="{field}-error">{e(errors[field])}</p>' if field in errors else ''
    body = f'''<p><a href="/opportunities/{id}">Back to opportunity</a></p><p class="section-label">Application · Step 1 of 2</p>
    <h1>Apply for {e(row['title'])}</h1>{step_list(1)}{summary}<div class="detail-layout">
    <form action="/apply/{id}/review" method="post" class="panel stack">
      <div><label class="ggds-label" for="alias">Applicant reference name</label>
      <p class="hint" id="alias-hint">Use a fictional name. Do not enter your real name or personal details.</p>{error('alias')}
      <input class="ggds-input" id="alias" name="alias" value="{e(alias[:80])}" minlength="2" maxlength="80" autocomplete="off" required{attrs('alias','alias-hint')}></div>
      <div><label class="ggds-label" for="statement">Why are you applying?</label><p class="hint" id="statement-hint">30 to 2,000 characters. Use fictional information for testing.</p>{error('statement')}
      <textarea class="ggds-textarea" id="statement" name="statement" minlength="30" maxlength="2000" required{attrs('statement','statement-hint')}>{e(statement[:2000])}</textarea></div>
      <button class="ggds-button" type="submit">Preview application</button>
    </form><aside class="panel detail-aside"><h2>Before you continue</h2><p>{e(row['provider'])}</p><p>Deadline: {date_label(row['deadline'])}</p>
     <p>Your details are not saved until you submit your application.</p></aside></div>'''
    response = page('Apply', body, app_title=TITLE)
    if errors:
        response.status_code = 422
    return response

@app.get('/apply/{id}')
def application_form(id: int):
    row = opportunity(id)
    return closed_page(id) if is_closed(row) else application_page(id, row)

@app.post('/apply/{id}/edit')
async def edit(id: int, request: Request):
    row = opportunity(id)
    if is_closed(row):
        return closed_page(id)
    alias, statement = form_values(await read_small_form(request))
    return application_page(id, row, alias, statement)

@app.post('/apply/{id}/review')
async def review(id: int, request: Request):
    row = opportunity(id)
    if is_closed(row):
        return closed_page(id)
    alias, statement = form_values(await read_small_form(request))
    errors = validation(alias, statement)
    if errors:
        return application_page(id, row, alias, statement, errors)
    hidden = f'<input type="hidden" name="alias" value="{e(alias)}"><input type="hidden" name="statement" value="{e(statement)}">'
    body = f'''<p class="section-label">Application · Step 2 of 2</p><h1>Review your application</h1>
      {step_list(2)}<section class="panel application-summary"><h2>{e(row['title'])}</h2>
      <dl class="fact-list"><div><dt>Applicant reference name</dt><dd>{e(alias)}</dd></div>
      <div><dt>Why you’re applying</dt><dd class="preserve-lines">{e(statement)}</dd></div></dl>
      <p>Your preview is not a submission. Send it only when the details are right.</p>
      <div class="form-actions"><form method="post" action="/apply/{id}">{hidden}<button class="ggds-button" type="submit">Send application</button></form>
      <form method="post" action="/apply/{id}/edit">{hidden}<button class="ggds-button ggds-button--secondary" type="submit">Edit application</button></form></div></section>'''
    return page('Review application', body, app_title=TITLE)

@app.post('/apply/{id}')
async def apply(id: int, request: Request):
    alias, statement = form_values(await read_small_form(request))
    row = opportunity(id)
    if is_closed(row):
        return closed_page(id)
    errors = validation(alias, statement)
    if errors:
        return application_page(id, row, alias, statement, errors)
    limit_submission(request, 'apply')
    token = secrets.token_urlsafe(24)
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        current = c.execute(f'SELECT {FIELDS} {JOIN} WHERE o.id=? AND o.active=1', (id,)).fetchone()
        if not current:
            raise HTTPException(404)
        if is_closed(current):
            return closed_page(id)
        c.execute('INSERT INTO applications(opportunity_id,token,applicant_alias,statement) VALUES(?,?,?,?)',
                  (id, token, alias, statement))
    return RedirectResponse('/track/' + token, status_code=303)

@app.get('/track/{token}')
def track(token: str):
    if len(token) > 100:
        raise HTTPException(404)
    with db() as c:
        row = c.execute('SELECT a.applicant_alias,a.status,o.title FROM applications a JOIN opportunities o ON o.id=a.opportunity_id WHERE a.token=?', (token,)).fetchone()
    if not row:
        raise HTTPException(404)
    label = STATUS.get(row['status'], 'Status unavailable')
    title = 'Application received' if row['status'] == 'received' else 'Application status'
    body = f'''<p class="section-label">Application receipt</p><h1>{title}</h1>{step_list(3)}
     <p>Keep this private link to check your application. This is not an official submission to any ministry.</p>
     <section class="panel application-summary"><h2>{e(row['title'])}</h2>
     <dl class="fact-list"><div><dt>Reference name</dt><dd>{e(row['applicant_alias'])}</dd></div>
     <div><dt>Status</dt><dd><span class="ggds-tag ggds-tag--info">{e(label)}</span></dd></div></dl>
     <p>{'Your application is in the queue. Check here later for an updated status.' if row['status']=='received' else 'The status shown above is the latest available.'}</p><a href="/">Explore more opportunities</a></section>'''
    return page('Application status', body, app_title=TITLE)

if __name__ == '__main__' and len(sys.argv) >= 2:
    if sys.argv[1] == 'add' and len(sys.argv) == 5:
        with db() as c:
            c.execute('INSERT INTO opportunities(title,provider,description) VALUES(?,?,?)', tuple(sys.argv[2:5]))
        print('Opportunity added')
    elif sys.argv[1] == 'review' and len(sys.argv) == 4 and sys.argv[3] in STATUS:
        with db() as c:
            c.execute('UPDATE applications SET status=? WHERE id=?', (sys.argv[3], int(sys.argv[2])))
        print('Status updated')
    elif sys.argv[1] == 'seed-demo' and len(sys.argv) == 2:
        seed_demo()
        print('Synthetic catalogue ready')
    else:
        print('Usage: python app.py add TITLE PROVIDER DESCRIPTION | review APPLICATION_ID STATUS | seed-demo')
