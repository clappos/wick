import pytest
from app import weather,spaces
from tests.conftest import register

def test_weather_validate_and_parse(monkeypatch):
    def mock(url):
        assert 'latitude=19.3' in url
        return {'current':{'temperature_2m':31.4,'relative_humidity_2m':78,'time':'2026-12-07T10:00'}}
    monkeypatch.setattr(weather,'_json',mock)
    w=weather.current('19.3','-81.4')
    assert w['temperature_c']==31.4 and w['humidity_pct']==78
    assert w['is_live_weather'] is True
    for lat,lon in [('nan','-81'),('91','0'),('0','-181'),('abc','123')]:
        with pytest.raises(ValueError):weather.current(lat,lon)

def test_city_search(monkeypatch):
    monkeypatch.setattr(weather,'_json',lambda u:{'results':[
      {'name':'George Town','admin1':'George Town','country':'Cayman Islands','latitude':19.2869,'longitude':-81.3674},
      {'name':'Wrong location','latitude':999,'longitude':500}
    ]})
    results=weather.search('George')
    assert len(results)==1 and results[0]['country']=='Cayman Islands'
    with pytest.raises(ValueError):weather.search('x')

def test_weather_login_and_errors(client,monkeypatch):
    assert client.get('/api/weather/current?lat=19.3&lon=-81.4').status_code==401
    register(client)
    spaces.init()
    monkeypatch.setattr(weather,'current',lambda lat,lon:{'temperature_c':31.2,'source':'test'})
    monkeypatch.setattr(weather,'search',lambda q:[{'name':'George Town','country':'Cayman Islands','lat':19.29,'lon':-81.36}])
    assert client.get('/api/weather/current?lat=19.3&lon=-81.4').json()['temperature_c']==31.2
    assert client.get('/api/weather/search?q=George').json()['locations'][0]['country']=='Cayman Islands'
    monkeypatch.setattr(weather,'current',lambda lat,lon:(_ for _ in ()).throw(ValueError('Invalid coordinates')))
    assert client.get('/api/weather/current?lat=bad&lon=123').status_code==422
    page=client.get('/spaces?scope=industry')
    assert 'Use my location' in page.text and 'Search a city' in page.text
    assert 'Wick' in client.get('/spaces').text
