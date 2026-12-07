(() => {
  const welcome = document.querySelector('[data-greeting]');
  if (welcome) {
    const hour = new Date().getHours();
    welcome.textContent = hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening';
  }
  const data = document.getElementById('meter-initial');
  const root = document.querySelector('[data-running-meter]');
  if (!root || !data) return;
  let model;
  try { model = JSON.parse(data.textContent); } catch (_) { return; }
  const startPerf = performance.now();
  const maxWatts = Number(root.dataset.maxWatts) || 0;
  const el = id => document.getElementById(id);
  const compact = n => Number(n).toLocaleString('en-US',{minimumFractionDigits:4,maximumFractionDigits:4});
  const duration = secs => {
    const s = Math.max(0, Math.floor(secs));
    const h = Math.floor(s / 3600);
    const m = Math.floor(s / 60) % 60;
    const ss = s % 60;
    return h > 0 ? `${h}h ${String(m).padStart(2,'0')}m` : `${m}m ${String(ss).padStart(2,'0')}s`;
  };
  const paint = () => {
    const seconds = model.running ? (performance.now() - startPerf) / 1000 : 0;
    const watts = Number(model.watts) || 0;
    const kwh = Number(model.kwh) + (seconds * watts / 3600000);
    const cost = Number(model.cost) + (seconds * watts / 3600000 * Number(model.rate));
    el('meter-kw').textContent = (watts / 1000).toFixed(2);
    el('meter-hourly').textContent = 'CI$' + (watts / 1000 * Number(model.rate)).toFixed(3);
    el('meter-kwh').innerHTML = compact(kwh) + ' <small>kWh</small>';
    el('meter-cost').textContent = 'CI$' + compact(cost);
    el('meter-elapsed').textContent = duration(Number(model.active_seconds) + seconds);
    const pct = maxWatts > 0 ? Math.min(100,watts / maxWatts * 100) : 0;
    el('meter-pct').textContent = Math.round(pct) + '%';
    root.querySelector('.meter-dial')?.style.setProperty('--meter-fill', pct + '%');
  };
  paint();
  const interval = setInterval(() => { if (!document.hidden) paint(); }, 250);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) paint(); });
  window.addEventListener('pagehide', () => clearInterval(interval), {once:true});
})();
