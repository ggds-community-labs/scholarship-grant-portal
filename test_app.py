import os,tempfile
from pathlib import Path
from fastapi.testclient import TestClient
os.environ['APP_DB']=str(Path(tempfile.mkdtemp())/'test.db')
from app import app
from core import db

def test_opportunity_application():
 c=TestClient(app)
 assert 'No verified opportunities' in c.get('/').text
 with db() as x: x.execute('INSERT INTO opportunities(title,provider,description) VALUES(?,?,?)',('Education grant','Test nonprofit','For training'))
 assert 'Education grant' in c.get('/').text
 assert c.get('/apply/1').status_code==200
 r=c.post('/apply/1',data={'alias':'Sample Applicant','statement':'I am applying for community learning opportunities.'},follow_redirects=False)
 assert r.status_code==303
 assert 'received' in c.get(r.headers['location']).text
 assert c.get('/track/invalid').status_code==404
 assert c.post('/apply/99',data={'alias':'Sample','statement':'A longer description to make a valid statement.'}).status_code==404

def test_search_and_paginate_opportunities():
 c=TestClient(app)
 with db() as x:
  x.execute('INSERT INTO opportunities(title,provider,description) VALUES(?,?,?)',('Training 50% tuition','North Collective','Scholarship'))
  x.execute('INSERT INTO opportunities(title,provider,description) VALUES(?,?,?)',('Training 5000 tuition','North Collective','Other grant'))
  for idx in range(25):x.execute('INSERT INTO opportunities(title,provider,description) VALUES(?,?,?)',(f'Community study {idx}','Test organisation','Sample grant'))
 assert 'Training 50% tuition' in c.get('/?q=50%25').text
 assert 'Training 5000 tuition' not in c.get('/?q=50%25').text
 assert 'Next page' in c.get('/').text
 assert 'Previous page' in c.get('/?page_num=2').text
 assert c.get('/?page_num=-1').status_code==422
 assert c.get('/?q='+('a'*101)).status_code==422
 assert '<script>' not in c.get('/?q=%3Cscript%3E').text


def test_large_streamed_body_rejected_and_wrong_media_type():
    from urllib.parse import urlencode
    c=TestClient(app)
    payload=urlencode({'alias':'Test applicant','statement':'I am applying to support education and research in my community.'}).encode('utf-8')
    def chunks():
        yield payload
        yield b'&filler=' + b'x' * 21000
    resp=c.post('/apply/1', content=chunks(), headers={'Content-Type':'application/x-www-form-urlencoded'}, follow_redirects=False)
    assert resp.status_code == 413, resp.text
    resp=c.post('/apply/1', content=b'{"hello": "world"}', headers={'Content-Type':'application/json'})
    assert resp.status_code == 415
    invalid=c.post('/apply/1',content=b'%FF=invalid',headers={'Content-Type':'application/x-www-form-urlencoded'})
    assert invalid.status_code == 422


def test_submission_rate_limit_without_client_ip_storage():
    c=TestClient(app)
    from core import db
    with db() as conn:
        conn.execute('CREATE TABLE IF NOT EXISTS submission_limits(client_key TEXT NOT NULL,created_at INTEGER NOT NULL)')
        conn.execute('DELETE FROM submission_limits')
        conn.execute("INSERT OR REPLACE INTO opportunities(id,title,provider,description,active) VALUES(1,'Test award','Test provider','Test programme',1)")
    for _ in range(10):
        resp=c.post('/apply/1',data={'alias':'Test applicant','statement':'I am applying to support education and research in my community.'},follow_redirects=False)
        assert resp.status_code == 303, resp.text
    blocked=c.post('/apply/1',data={'alias':'Test applicant','statement':'I am applying to support education and research in my community.'},follow_redirects=False)
    assert blocked.status_code == 429
    assert blocked.headers.get('retry-after') == '3600'
    with db() as conn:
        keys=conn.execute('SELECT DISTINCT client_key FROM submission_limits').fetchall()
        assert len(keys)==1 and len(keys[0][0])==64
        assert 'testclient' not in keys[0][0]
