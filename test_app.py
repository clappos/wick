import re
from app import db
from tests.conftest import csrf,register,add_building


def test_register_and_dashboard(client):
    assert client.get('/dashboard',follow_redirects=False).status_code==401
    register(client)
    add_building(client)
    result=client.get('/dashboard')
    assert result.status_code==200
    assert 'Sample Property' in result.text


def test_add_bills_pdf_csv_and_report(client):
    register(client);token=add_building(client)
    for i in range(1,4):
        r=client.post('/bills',data={'csrf':token,'building_id':1,'period_start':f'2026-0{i}-01',
           'period_end':f'2026-0{i}-27','usage_kwh':str(i*4000),'total_kyd':str(i*1000)})
        assert r.status_code==200
    assert '4,000' in client.get('/bills').text
    assert 'Next-month forecast' in client.get('/dashboard').text
    pdf=client.get('/reports/pdf')
    assert pdf.status_code==200 and pdf.content.startswith(b'%PDF')
    csv=client.get('/reports/csv')
    assert csv.status_code==200 and b'usage_kwh' in csv.content


def test_csrf_required(client):
    register(client)
    r=client.post('/buildings',data={'name':'bad','building_type':'Office','location':'George Town'})
    assert r.status_code==403


def test_company_data_isolation(client):
    register(client);token=add_building(client)
    client.post('/bills',data={'csrf':token,'building_id':'1','period_start':'2026-01-01','period_end':'2026-01-31','usage_kwh':'1000','total_kyd':'350'})
    client.post('/logout',data={'csrf':token})
    register(client,email='second@example.com',company='Other Co',name='Second')
    assert db.get_bill(2,1) is None
    assert db.get_building(2,1) is None
    assert client.get('/bills/1/file').status_code==404
    assert client.get('/bills/1/edit').status_code==404
    assert client.get('/reports/csv').status_code==404


def test_demo_bill_injection(client):
    register(client);token=add_building(client)
    r=client.post('/demo/load',data={'csrf':token,'building_id':'1'})
    assert r.status_code==200
    assert len(db.bills_for(1,1))==12
    r=client.get('/insights')
    assert r.status_code==200 and 'Recommended actions' in r.text
    assert b'%PDF' == client.get('/reports/pdf').content[:4]


def test_invalid_date_rejected(client):
    register(client);token=add_building(client)
    r=client.post('/bills',data={'csrf':token,'building_id':1,'period_start':'2026-02-30',
        'period_end':'2026-03-10','usage_kwh':'1500','total_kyd':'500'})
    assert r.status_code==422


def test_upload_extraction_requires_csrf(client):
    register(client);add_building(client)
    r=client.post('/api/extract',files={'file':('sample.txt',b'text','text/plain')})
    assert r.status_code==403


def test_pdf_upload_and_authorized_download(client):
    from io import BytesIO
    from reportlab.pdfgen import canvas
    register(client);token=add_building(client)
    buf=BytesIO();c=canvas.Canvas(buf);c.drawString(70,700,'Total consumption: 4,521 kWh');c.drawString(70,680,'Amount Due: CI$1,605.50');c.showPage();c.save()
    filebytes=buf.getvalue()
    preview=client.post('/api/extract',files={'file':('cuc_sample.pdf',filebytes,'application/pdf')},headers={'X-CSRF-Token':token})
    assert preview.status_code==200,preview.text
    assert preview.json()['usage_kwh']==4521
    assert preview.json()['total_kyd']==1605.5
    result=client.post('/bills',data={'csrf':token,'building_id':'1','period_start':'2026-01-01',
      'period_end':'2026-01-31','usage_kwh':'4521','total_kyd':'1605.5'},
      files={'bill_file':('cuc_sample.pdf',filebytes,'application/pdf')})
    assert result.status_code==200
    r=client.get('/bills/1/file')
    assert r.status_code==200 and r.content==filebytes


def test_team_viewer_is_read_only(client):
    register(client);token=add_building(client)
    r=client.post('/team/invite',data={'csrf':token,'email':'viewer@example.com','role':'viewer'})
    assert r.status_code==200
    # Owner sees one-time link on Settings page
    match=re.search(r'value="([^"]+/join/[^\"]+)"',r.text)
    assert match
    url=match.group(1)
    from urllib.parse import urlparse
    path=urlparse(url).path
    r=client.get(path)
    assert r.status_code==200
    accepted=client.post(path,data={'csrf':token,'name':'Read Only','password':'viewer-password-123'})
    assert accepted.status_code==200
    assert 'readonly' not in accepted.text
    assert client.get('/dashboard').status_code==200
    assert client.get('/bills/1/edit').status_code==403
    assert client.post('/buildings',data={'csrf':token,'name':'No','building_type':'Office','location':'Grand Cayman'}).status_code==403
