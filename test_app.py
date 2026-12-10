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
