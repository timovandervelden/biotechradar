/* Public transport only. Access rules and budget enforcement belong to the gateway. */
(() => {
  'use strict';
  if (window.RADAR_PUBLIC_ENTRY !== true) return;

  const nativeFetch = window.fetch.bind(window);
  const storageKey = 'radar.public.pending.v1';
  const maxWait = 15 * 60 * 1000;
  const pending = new Map();
  let storageWarning = '', lastOutcome = '', statusList;
  try {
    const saved = JSON.parse(sessionStorage.getItem(storageKey) || '[]');
    if (Array.isArray(saved)) for (const job of saved) {
      if (job && typeof job.request_id === 'string' && typeof job.path === 'string' && job.path.startsWith('/api/')) {
        pending.set(job.request_id, job);
      }
    }
  } catch { storageWarning = 'De browser kan de taakstatus niet bewaren voor herstel na verversen.'; }
  const persist = () => {
    try { sessionStorage.setItem(storageKey, JSON.stringify([...pending.values()])); }
    catch { storageWarning = 'De browser kan de taakstatus niet bewaren voor herstel na verversen.'; }
    render();
  };
  const interrupted = () => new Error('De verbinding is onderbroken. De opdracht kan op de server nog lopen. Controleer de taakstatus; de opdracht is niet opnieuw verstuurd.');
  const bounded = async (signal, work) => {
    const controller = new AbortController();
    let expired = false;
    const cancel = () => controller.abort();
    if (signal?.aborted) cancel();
    signal?.addEventListener('abort', cancel, {once: true});
    const timer = setTimeout(() => { expired = true; cancel(); }, maxWait);
    try {
      if (controller.signal.aborted) throw interrupted();
      return await work(controller.signal);
    } catch (error) {
      if (expired) throw new Error('Na 15 minuten is het wachten gestopt. De opdracht kan nog lopen. Controleer de taakstatus; verstuur de opdracht niet opnieuw.');
      if (error.publicGatewayError) throw error;
      throw interrupted();
    } finally {
      clearTimeout(timer);
      signal?.removeEventListener('abort', cancel);
    }
  };
  const pause = signal => new Promise((resolve, reject) => {
    const cancel = () => { clearTimeout(timer); reject(interrupted()); };
    const timer = setTimeout(() => { signal.removeEventListener('abort', cancel); resolve(); }, 1500);
    if (signal.aborted) cancel();
    else signal.addEventListener('abort', cancel, {once: true});
  });
  const gatewayJob = async response => {
    if (response.status !== 202) return null;
    let data;
    try { data = await response.clone().json(); } catch { return null; }
    if (!data || typeof data.public_job_id !== 'string' || !data.public_job_id) return null;
    if (data.status !== 'running') {
      const error = new Error('De publieke verwerking is gestopt of gaf een ongeldige taakstatus. Controleer de taakstatus voordat je verdergaat.');
      error.publicGatewayError = true;
      throw error;
    }
    return data.public_job_id;
  };
  const finish = (job, response) => {
    pending.delete(job.request_id);
    lastOutcome = response.ok
      ? `${job.path}: ${response.status === 202 ? 'doorgegeven aan de achtergrondverwerking' : 'afgerond'} (HTTP ${response.status}). Opgeslagen resultaten kun je op de betreffende pagina lezen. Tijdelijke vraagantwoorden worden hiermee niet bewaard of hersteld.`
      : `${job.path}: verwerking gaf een fout (HTTP ${response.status}). De opdracht is niet opnieuw verstuurd.`;
    persist();
    return response;
  };
  const readStatus = (job, signal) => nativeFetch(`/api/public-jobs/${encodeURIComponent(job.public_job_id)}`, {method: 'GET', cache: 'no-store', signal});
  const recover = async job => {
    // A manual status check never resubmits the original request or reloads the app.
    try {
      await bounded(undefined, async signal => {
        const response = await readStatus(job, signal);
        const id = await gatewayJob(response);
        if (signal.aborted) throw interrupted();
        if (id) { job.public_job_id = id; job.message = 'De verwerking loopt nog.'; persist(); }
        else finish(job, response);
      });
    } catch (error) { job.message = error.message; persist(); }
  };
  function render() {
    if (!statusList) return;
    statusList.replaceChildren();
    for (const message of [storageWarning, lastOutcome].filter(Boolean)) {
      const line = document.createElement('p'); line.textContent = message; statusList.append(line);
    }
    for (const job of pending.values()) {
      const line = document.createElement('p');
      line.textContent = `${job.path}: ${job.message || 'De verwerking loopt nog.'} Taak: ${job.public_job_id || job.request_id}. `;
      if (job.public_job_id) {
        const button = document.createElement('button');
        button.type = 'button'; button.textContent = 'Ververs taakstatus';
        button.addEventListener('click', async () => { button.disabled = true; try { await recover(job); } finally { button.disabled = false; } });
        line.append(button);
      } else {
        const note = document.createElement('span');
        note.textContent = 'Er is nog geen taak-ID ontvangen. Verstuur niet opnieuw; laat de beheerder dit aanvraagnummer controleren.';
        line.append(note);
      }
      statusList.append(line);
    }
  }

  // Install synchronously, before any of the application's inline scripts execute.
  window.fetch = async (input, init) => {
    const url = new URL(input instanceof Request ? input.url : input, location.href);
    const method = String(init?.method || (input instanceof Request ? input.method : 'GET')).toUpperCase();
    if (url.origin !== location.origin || !url.pathname.startsWith('/api/') || method !== 'POST') return nativeFetch(input, init);
    const request = new Request(input instanceof Request ? input : url.href, init);
    const requestId = crypto.randomUUID();
    request.headers.set('X-Radar-Request-Id', requestId);
    const job = {request_id: requestId, public_job_id: null, path: url.pathname, started_at: Date.now(), message: 'De opdracht wordt verstuurd.'};
    pending.set(requestId, job); persist();
    try {
      return await bounded(request.signal, async signal => {
        let response = await nativeFetch(new Request(request, {signal}));
        for (;;) {
          const id = await gatewayJob(response);
          if (signal.aborted) throw interrupted();
          if (!id) return finish(job, response);
          job.public_job_id = id; job.message = 'De verwerking loopt nog.'; persist();
          await pause(signal);
          response = await readStatus(job, signal);
        }
      });
    } catch (error) { job.message = error.message; persist(); throw error; }
  };

  // Keep DOM nodes for existing initialization code. CSS also covers later rendering.
  const style = document.createElement('style');
  style.textContent = `
    [data-view-nav="admin"], .chain-admin, section[data-route="admin"], section[data-route="ai"],
    [data-run-triage], [data-trial-run] {
      display: none !important;
    }
    #public-test-notice { margin: 12px auto; padding: 10px 16px; max-width: 1180px; background: #e8f4fb; color: #154273; border-left: 3px solid #154273; font-size: 13px; }
    #public-test-notice p { margin: 4px 0; overflow-wrap: anywhere; }
    #public-test-notice button { margin-left: 8px; }
  `;
  document.head.append(style);
  const mount = () => {
    // In een frame (de briefing in de radar) staat de melding al op de pagina eromheen.
    if (window.self !== window.top) return;
    const notice = document.createElement('aside'); notice.id = 'public-test-notice';
    notice.setAttribute('aria-label', 'Publieke testversie');
    const text = document.createElement('p');
    text.textContent = 'Openbare testversie zonder login. Je werkt met gedeelde testgegevens. AI-uitkomsten zijn voorstellen.';
    statusList = document.createElement('div'); statusList.setAttribute('role', 'status'); statusList.setAttribute('aria-live', 'polite');
    notice.append(text, statusList); document.body.prepend(notice); render();
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount, {once: true});
  else mount();
})();
