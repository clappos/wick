(()=>{'use strict';
 const root=document.querySelector('[data-wu-weather]');if(!root)return;
 const el=id=>document.getElementById(id),status=el('wuWeatherStatus'),results=el('wuCityResults');
 const canApply=!el('wuUseLocation').disabled;
 function message(t){status.textContent=t}
 async function json(url){const r=await fetch(url,{credentials:'same-origin',cache:'no-store'});
  const d=await r.json(); if(!r.ok)throw Error(d.detail||'Weather lookup failed');return d}
 async function pick(lat,lon,name){
  message('Checking weather…');results.replaceChildren();
  try{const d=await json('/api/weather/current?lat='+encodeURIComponent(lat)+'&lon='+encodeURIComponent(lon));
   const t=Number(d.temperature_c); if(!Number.isFinite(t))throw Error('No valid temperature received');
   const input=el('climateLab').querySelector('[name=weather_temp_c]');
   const month=el('climateLab').querySelector('[name=weather_month]');
   if(t<15||t>42){message(`${name}: ${t.toFixed(1)}°C is outside model range (15–42°C). Manual adjustment required.`);return;}
   if(canApply){input.value=t.toFixed(1);month.value='0';}
   message(`${name} · ${t.toFixed(1)}°C${d.humidity_pct!=null?' · '+d.humidity_pct+'% humidity':''} · updated ${d.observed_at||'recently'}. ${canApply?'Tap Apply climate to save this temperature.':'Read-only: ask an editor to apply the temperature.'}`);
  }catch(e){message('Unable to load weather: '+e.message)}
 }
 el('wuUseLocation').addEventListener('click',()=>{
   if(!navigator.geolocation){message('Your browser does not support geolocation. Search for a city instead.');return}
   message('Asking for location permission…');
   navigator.geolocation.getCurrentPosition(p=>pick(p.coords.latitude,p.coords.longitude,'Your location'),
    e=>message('Location unavailable or permission denied. Search for a city instead.'),
    {enableHighAccuracy:false,timeout:12000,maximumAge:20*60*1000});
 });
 el('wuCitySearch').addEventListener('click',async()=>{const q=el('wuCityQuery').value.trim();
  if(q.length<2){message('Enter at least 2 letters of your city.');return}message('Searching for cities…');
  try{const d=await json('/api/weather/search?q='+encodeURIComponent(q));results.replaceChildren();
   if(!d.locations.length){message('No cities found. Try a nearby town.');return}
   d.locations.forEach(x=>{const b=document.createElement('button');b.type='button';
    b.textContent=[x.name,x.region,x.country].filter(Boolean).join(', ');
    b.addEventListener('click',()=>pick(x.lat,x.lon,b.textContent));results.appendChild(b)});message('Choose a matching location below.');
  }catch(e){message('Search failed: '+e.message)}
 });
 el('wuCityQuery').addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();el('wuCitySearch').click()}});
})();
