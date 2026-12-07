(()=>{'use strict';
const root=document.getElementById('wsMeter'); if(!root)return;
const $=id=>document.getElementById(id);
const scope=root.dataset.scope;
let base=null,received=0;
const fmt=(n,decimals=4)=>'CI$'+n.toLocaleString('en-US',{minimumFractionDigits:decimals,maximumFractionDigits:decimals});
function update(){if(!base)return; const elapsed=base.running?Math.max(0,(Date.now()-received)/1000):0;
  const kwh=base.kwh+base.watts*elapsed/3600000;
  const cost=base.cost+base.hourly_cost*elapsed/3600;
  const seconds=base.active_seconds+elapsed;
  $('wsKw').textContent=(base.watts/1000).toFixed(2);
  $('wsKwh').textContent=kwh.toFixed(4);
  $('wsRunningCost').textContent=fmt(cost);
  $('wsHourlyCost').textContent=fmt(base.hourly_cost,3);
  $('wsOnCount').textContent=base.on_count;
  $('wsClock').textContent=Math.floor(seconds/3600)+'h '+Math.floor(seconds%3600/60)+'m '+String(Math.floor(seconds%60)).padStart(2,'0')+'s';
  $('wsStatus').textContent=base.running?'● ESTIMATING NOW':'○ TRACKING PAUSED';}
async function refresh(){try{const r=await fetch('/api/spaces/meter?scope='+encodeURIComponent(scope),{cache:'no-store',credentials:'same-origin'});if(!r.ok)return;base=await r.json();received=Date.now();update()}catch(e){ /* offline, show last known estimate */ }}
refresh();setInterval(update,350);document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh()});
const search=$('wsSearch');if(search)search.addEventListener('input',()=>{const q=search.value.trim().toLowerCase();document.querySelectorAll('[data-preset-name]').forEach(el=>{el.hidden=!el.dataset.presetName.includes(q)})});

const savingsDevice=$('wuDevice'),savingsReduction=$('wuReduction');
if(savingsDevice&&savingsReduction){
  const calcSavings=()=>{
    const option=savingsDevice.selectedOptions[0];
    const baseline=Number(option?.dataset.cost||0);
    const pct=Number(savingsReduction.value);
    const amount=Math.max(0,baseline*pct/100);
    $('wuReductionText').textContent=pct+'%';
    $('wuSaveMonth').textContent='CI$'+amount.toFixed(2);
    $('wuSaveYear').textContent='CI$'+(amount*12).toFixed(2);
  };
  savingsDevice.addEventListener('change',calcSavings);
  savingsReduction.addEventListener('input',calcSavings);
  calcSavings();
}
})();
