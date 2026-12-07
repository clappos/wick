(()=>{
 const city=document.querySelector('#flCity');if(!city)return;
 const search=document.querySelector('#flCityBtn'), locate=document.querySelector('#flLocate'),
       results=document.querySelector('#flCities'),status=document.querySelector('#flWeatherStatus'),
       lat=document.querySelector('#flLat'),lon=document.querySelector('#flLon'),submit=document.querySelector('#flSync');
 const choose=(latitude,longitude,label)=>{lat.value=latitude;lon.value=longitude;submit.disabled=false;status.textContent=`Selected ${label}. Matching will retrieve average historical temperatures for your bills. Coordinates are not stored.`;results.replaceChildren();};
 search.addEventListener('click',async()=>{
   if(city.value.trim().length<2){status.textContent='Enter at least 2 characters.';return;}
   results.textContent='Searching cities…';
   try{const res=await fetch(`/api/weather/search?q=${encodeURIComponent(city.value.trim())}`);if(!res.ok)throw Error('Search unavailable');
     const places=await res.json();results.replaceChildren();
     for(const row of (Array.isArray(places)?places:places.results||[])){
       const b=document.createElement('button');b.type='button';b.className='fl-place';b.textContent=[row.name,row.region,row.country].filter(Boolean).join(', ');
       b.addEventListener('click',()=>choose(row.lat,row.lon,b.textContent));results.appendChild(b);
     }
     if(!results.childNodes.length)results.textContent='No matching locations found.';
   }catch(err){results.textContent='City search is unavailable. You may enter the period temperature manually on a bill.';}
 });
 locate.addEventListener('click',()=>{
   if(!navigator.geolocation){status.textContent='This browser cannot access location. Search for a city instead.';return;}
   status.textContent='Requesting location permission…';
   navigator.geolocation.getCurrentPosition(p=>choose(p.coords.latitude,p.coords.longitude,'your current location'),
     ()=>status.textContent='Location access was unavailable. Search for a city instead.',{timeout:10000,maximumAge:0});
 });
})();
