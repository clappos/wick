(() => {
  const input = document.getElementById('bill_file');
  if (input) {
    const feedback = document.getElementById('upload-feedback');
    const label = document.querySelector('.dropzone strong');
    input.addEventListener('change', async () => {
      const file = input.files?.[0];
      if (!file) return;
      label.textContent = `Selected: ${file.name}`;
      if (file.size > 6 * 1024 * 1024) { feedback.textContent = 'File exceeds 6 MB.';return; }
      feedback.textContent = 'Reading the bill and looking for values…';
      const fd = new FormData(); fd.append('file', file);
      try {
        const res = await fetch('/api/extract', {method:'POST',body:fd,headers:{'X-CSRF-Token':document.querySelector('meta[name="csrf-token"]').content}});
        const data = await res.json();
        if (!res.ok) throw Error(data.detail || 'Extraction failed');
        let count = 0;
        for (const key of ['usage_kwh','total_kyd','period_start','period_end','demand_kw','energy_charge','fuel_charge']) {
          const field = document.querySelector(`#bill-form [name="${key}"]`);
          if (field && data[key] !== null && data[key] !== undefined) { field.value = data[key]; count++; }
        }
        const d = document.querySelector('.details');
        if (d && (data.demand_kw !== null || data.energy_charge !== null || data.fuel_charge !== null)) d.open=true;
        feedback.innerHTML = count ? `✓ Suggested ${count} field(s). <b>Verify all figures against your bill before saving.</b>` : 'No values detected. Enter the information manually below. Your document will still be attached.';
      } catch (err) { feedback.textContent = `${err.message}. You can still enter figures manually.`; }
    });
  }
  const ai = document.getElementById('ai-summary-btn');
  if (ai) ai.addEventListener('click',async () => {
    const out=document.getElementById('ai-summary-output');
    ai.disabled=true;out.textContent='Preparing an optional AI narrative from your aggregated bills…';
    try {
      const r=await fetch('/api/ai-summary',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':document.querySelector('meta[name="csrf-token"]').content},body:JSON.stringify({building_id:ai.dataset.building})});
      const data=await r.json(); if(!r.ok)throw Error(data.detail||'Request failed');out.textContent=data.summary;
    } catch(e){out.textContent=e.message} finally{ai.disabled=false}
  });
})();

/* Device library: instant filtering and transparent live cost previews. */
document.addEventListener('DOMContentLoaded',()=>{
  const tabs=[...document.querySelectorAll('[data-segment]')].filter(x=>x.classList.contains('segment-button'));
  const cards=[...document.querySelectorAll('.device-catalog-card')];
  const search=document.querySelector('#deviceSearch');
  if(tabs.length){
    let segment='Home';
    const filter=()=>{
      const term=(search?.value||'').toLowerCase().trim();
      cards.forEach(c=>{c.hidden=(c.dataset.segment!==segment)||!c.dataset.search.includes(term)});
    };
    tabs.forEach(tab=>tab.addEventListener('click',()=>{
      segment=tab.dataset.segment;
      tabs.forEach(t=>t.classList.toggle('is-active',t===tab));
      filter();
    }));
    search?.addEventListener('input',filter);
    filter();
  }
  const display=amount=>'CI$'+amount.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});
  document.querySelectorAll('.device-calc-form').forEach(form=>{
    const value=k=>Number(form.querySelector(`[data-calc="${k}"]`)?.value||0);
    const preview=()=>{
      const kwh=value('watts')*value('hours')*value('days')*value('quantity')*value('duty')/100000;
      const rate=Number(form.dataset.rate)||0;
      const result=form.querySelector('[data-calc-result]');
      if(result)result.textContent=display(Math.max(0,kwh*rate));
    };
    form.querySelectorAll('[data-calc]').forEach(input=>input.addEventListener('input',preview));
    preview();
  });
});
