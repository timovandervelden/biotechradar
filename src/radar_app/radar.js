    const apiUrl = path => path;
    // Een gegenereerde kaarttitel eindigt op de status, bijvoorbeeld "(realized)". In lijsten is dat ruis; de status staat bij de gebeurtenis.
    const cleanSignalTitle = value => String(value ?? '').replace(/\s*\((realized|planned|announced|ongoing|cancelled|denied|uncertain|unknown|gerealiseerd|gepland|aangekondigd|lopend)\)\s*$/i, '');
    const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, character => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[character]));
    // Ieder signaal heeft een eigen adres: /signalen/<id>. Een titel opent de signaalpagina in een nieuw tabblad; 'bron' opent het artikel.
    const signalPageHref = id => `/signalen/${encodeURIComponent(id)}`;
    const signalTitleLink = (id, title, url) => {
      const text = escapeHtml(cleanSignalTitle(title) || id || 'Signaal');
      const main = id ? `<a href="${escapeHtml(signalPageHref(id))}" target="_blank" rel="noopener" title="Open het signaal in een nieuw tabblad">${text}</a>` : text;
      return url ? `${main} <a class="source-link small" href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer" title="Open het artikel">bron ↗</a>` : main;
    };
    const valueOf = field => typeof field === 'object' && field !== null ? (field.value ?? (field.availability === 'not_applicable' ? 'Niet van toepassing' : 'UNKNOWN')) : (field ?? 'UNKNOWN');
    const jsonText = value => escapeHtml(JSON.stringify(value ?? {}, null, 2));
    const renderProcedure = procedure => {
      if (!procedure) return '<p class="muted">Geen afzonderlijke procedure gekoppeld.</p>';
      return `<p class="small"><strong>Procedure-identiteit:</strong> <code>${escapeHtml(procedure.procedure_id)}</code><br>
        <strong>Procedure:</strong> ${escapeHtml(procedure.procedure_key)}<br>
        <strong>Actieve procedureversie:</strong> <code>${escapeHtml(procedure.procedure_version_id)}</code> (versie ${escapeHtml(procedure.version_number)})<br>
        <strong>Promptversie:</strong> <code>${escapeHtml(procedure.prompt_version_id || 'niet van toepassing')}</code></p>
        ${procedure.task_text ? `<p><strong>Contracttaaktekst:</strong> ${escapeHtml(procedure.task_text)}</p>` : ''}
        <p><strong>Vaste instructies:</strong> ${escapeHtml(procedure.fixed_instructions)}</p>
        <div class="grid small">
          <div><strong>Schema ${escapeHtml(procedure.schema_version)}</strong><pre>${jsonText(procedure.schema)}</pre></div>
          <div><strong>Toegestane tools</strong><pre>${jsonText(procedure.allowed_tools)}</pre></div>
          <div><strong>Bewijsvalidatie</strong><pre>${jsonText(procedure.evidence_validation)}</pre></div>
        </div>
        <p class="small"><strong>Procedurehistorie:</strong></p><ul class="small">${renderHistory(procedure.versions)}</ul>`;
    };
    const renderHistory = versions => (versions || []).map(version => `<li><details><summary>Versie ${escapeHtml(version.version_number)}: <code>${escapeHtml(version.version_id || version.procedure_version_id)}</code>${version.is_current ? ' (actueel)' : ''}</summary>${version.editable_text !== undefined ? `<p>${escapeHtml(version.editable_text)}</p>` : `<pre>${jsonText(version)}</pre>`}</details></li>`).join('');
    const modelStatusLabel = status => ({configured: 'Geconfigureerd', not_configured: 'Nog niet ingesteld', blocked: 'Geblokkeerd', compatible: 'Compatibel', incompatible: 'Niet compatibel', unknown: 'Onbekend'}[status] || status || 'Onbekend');
    const providerRouteLabel = route => ({chat_completions: 'Chat Completions', alpha_decisions: 'Jev Decisions'}[route] || route || 'Route onbekend');
    const modelFieldLabel = key => ({
      model_id: 'Model-ID',
      provider_slug: 'Providerroute',
      input_price_eur_per_million: 'Prijs invoer per miljoen tokens (EUR)',
      output_price_eur_per_million: 'Prijs uitvoer per miljoen tokens (EUR)',
      reasoning_price_eur_per_million: 'Prijs redeneren per miljoen tokens (EUR)',
      max_input_tokens: 'Maximale invoer (tokens)',
      max_output_tokens: 'Maximale uitvoer (tokens)',
      max_reasoning_tokens: 'Maximaal redeneren (tokens)',
      currency_rate_eur: 'Wisselkoers naar EUR',
      surcharge_ratio: 'Toeslagfactor',
      timeout_seconds: 'Time-out (seconden)',
      max_retries: 'Maximaal aantal retries',
      supports_json_schema: 'JSON Schema-uitvoer',
    }[key] || key);
    const modelInput = (step, key, value, type = 'text', extra = '') => `<label>${escapeHtml(modelFieldLabel(key))}<input data-model-field="${escapeHtml(step)}-${escapeHtml(key)}" type="${type}" value="${escapeHtml(value ?? '')}" ${extra}></label>`;
    const renderModelStep = item => {
      const profile = item.model_profile || {};
      const configured = Boolean(profile.model_id && profile.status !== 'not_configured');
      const status = item.status || profile.status || (configured ? 'configured' : 'not_configured');
      return `<details class="card"><summary><strong>${escapeHtml(item.label)}</strong> · <span class="status">${escapeHtml(modelStatusLabel(status))}</span> · ${escapeHtml(profile.model_id || 'Nog geen model gekozen')}</summary>
        <p class="small">Modelinstellingen voor nieuwe runs. Opslaan maakt een nieuwe versie en start geen modelcall.</p>
        <div class="grid small">
          ${modelInput(item.step, 'model_id', profile.model_id || '')}
          ${modelInput(item.step, 'provider_slug', profile.provider_slug || 'deepinfra')}
          <label>provider_allow_fallbacks<select data-model-field="${escapeHtml(item.step)}-provider_allow_fallbacks"><option value="false" ${profile.provider_allow_fallbacks === true ? '' : 'selected'}>Niet toestaan</option><option value="true" ${profile.provider_allow_fallbacks === true ? 'selected' : ''}>Toestaan</option></select></label>
          <label>Compatibiliteit<select data-model-field="${escapeHtml(item.step)}-compatibility_status"><option value="compatible" ${profile.compatibility_status === 'compatible' ? 'selected' : ''}>Compatibel</option><option value="unknown" ${profile.compatibility_status === 'unknown' ? 'selected' : ''}>Onbekend</option><option value="incompatible" ${profile.compatibility_status === 'incompatible' ? 'selected' : ''}>Niet compatibel</option></select></label>
          <label>JSON Schema door model/provider ondersteund<select data-model-field="${escapeHtml(item.step)}-supports_json_schema"><option value="false" ${profile.supports_json_schema === true ? '' : 'selected'}>Niet bevestigd</option><option value="true" ${profile.supports_json_schema === true ? 'selected' : ''}>Bevestigd</option></select></label>
          ${modelInput(item.step, 'input_price_eur_per_million', profile.input_price_eur_per_million || '0', 'number', 'step="0.000001" min="0"')}
          ${modelInput(item.step, 'output_price_eur_per_million', profile.output_price_eur_per_million || '0', 'number', 'step="0.000001" min="0"')}
          ${modelInput(item.step, 'reasoning_price_eur_per_million', profile.reasoning_price_eur_per_million || '0', 'number', 'step="0.000001" min="0"')}
          ${modelInput(item.step, 'max_input_tokens', profile.max_input_tokens || 4000, 'number', 'min="1"')}
          ${modelInput(item.step, 'max_output_tokens', profile.max_output_tokens || 1000, 'number', 'min="1"')}
          ${modelInput(item.step, 'max_reasoning_tokens', profile.max_reasoning_tokens || 0, 'number', 'min="0"')}
          ${modelInput(item.step, 'currency_rate_eur', profile.currency_rate_eur || '1', 'number', 'step="0.000001" min="0.000001"')}
          ${modelInput(item.step, 'surcharge_ratio', profile.surcharge_ratio || '0', 'number', 'step="0.000001" min="0"')}
          ${modelInput(item.step, 'timeout_seconds', profile.timeout_seconds || 90, 'number', 'min="1" max="300"')}
          ${modelInput(item.step, 'max_retries', profile.max_retries ?? 1, 'number', 'min="0" max="1"')}
        </div>
        <p class="small">Provider: OpenRouter · route: Chat Completions · standaardendpoint: ${escapeHtml(profile.provider_slug || 'deepinfra')} · fallback: ${profile.provider_allow_fallbacks === true ? 'toegestaan' : 'uit'} · JSON-object, temperature=0, max_tokens en provider.require_parameters zijn vaste compatibiliteitscontroles.</p>
        <button type="button" data-save-model-profile="${escapeHtml(item.step)}">Bewaar nieuwe modelversie</button><span class="small" data-model-status="${escapeHtml(item.step)}"> Actieve configversie: ${escapeHtml(profile.configuration_version || 'geen')}</span>
        <details><summary>Historie</summary><ul class="small">${(item.history || []).map(version => `<li>versie ${escapeHtml(version.version_number)} · ${escapeHtml(version.model_profile?.model_id || 'geen model')} · config ${escapeHtml(version.model_profile?.configuration_version || 'geen')}</li>`).join('') || '<li>Geen historie.</li>'}</ul></details>
      </details>`;
    };
    const renderExtractionContractChoice = section => {
      const choices = section.supported_contracts || [];
      if (!choices.length) return '';
      const active = section.procedure?.schema_version || choices[0].schema_version;
      return `<label for="admin-contract-version">Vast extractiecontract voor een nieuwe run
        <select id="admin-contract-version">${choices.map(choice => `<option value="${escapeHtml(choice.schema_version)}" data-task-text="${escapeHtml(choice.task_text)}" ${choice.schema_version === active ? 'selected' : ''}>${escapeHtml(choice.label)}</option>`).join('')}</select>
      </label><p class="small muted">Procedure en schema worden samen uit deze ondersteunde keuze bewaard. Ze zijn niet vrij te bewerken.</p>`;
    };
    const settingsLabel = key => ({
      max_input_tokens: 'Max. invoertokens', max_output_tokens: 'Max. uitvoertokens', max_reasoning_tokens: 'Max. redeneertokens',
      timeout_seconds: 'Time-out', max_retries: 'Retries', provider_slug: 'Providerroute', provider_allow_fallbacks: 'Providerfallbacks',
    }[key] || key);
    const costLabel = key => ({input_price_eur_per_million: 'Invoer per miljoen tokens (EUR)', output_price_eur_per_million: 'Uitvoer per miljoen tokens (EUR)', reasoning_price_eur_per_million: 'Redeneren per miljoen tokens (EUR)', currency_rate_eur: 'Wisselkoers naar EUR', surcharge_ratio: 'Toeslagfactor'}[key] || key);
    const renderCompactList = values => Array.isArray(values) ? (values.length ? values.map(escapeHtml).join(', ') : 'Geen') : escapeHtml(values || 'Onbekend');
    const renderAiOverview = data => {
      const steps = data.steps || [];
      if (!steps.length) return '<p class="ai-overview-state">Er zijn nog geen AI-stappen met configuratie gevonden.</p>';
      return `<div class="ai-overview-head" aria-hidden="true"><span>AI-stap</span><span>Opdracht</span><span>Model</span></div>
        <div class="ai-overview" role="list">${steps.map(item => {
          const promptText = item.task_text || '';
          const promptSummary = promptText ? (promptText.length > 155 ? `${promptText.slice(0, 152)}...` : promptText) : 'Geen afzonderlijke taaktekst geregistreerd.';
          const model = item.model_id || 'Nog niet ingesteld';
          const settings = Object.entries(item.settings || {}).filter(([, value]) => value !== null && value !== undefined && value !== '');
          const costs = Object.entries(item.cost_settings || {}).filter(([, value]) => value !== null && value !== undefined && value !== '');
          const fixed = item.fixed_settings || {};
          const evidence = item.evidence_validation || {};
          return `<article class="ai-overview-row" role="listitem">
            <div><span class="ai-overview-label">${escapeHtml(item.label)}</span><span class="small muted">${escapeHtml(item.procedure_key || 'Procedure niet geregistreerd')}</span></div>
            <div class="ai-overview-prompt"><p class="small">${escapeHtml(promptSummary)}</p><details><summary>Opdracht en vaste grenzen</summary>
              ${promptText ? `<p><strong>Taaktekst, versie ${escapeHtml(item.prompt_version || 'onbekend')}</strong><br>${escapeHtml(promptText)}</p>` : ''}
              ${(item.prompt_variants || []).map(variant => `<section><p><strong>${escapeHtml(variant.label || 'Contextsoort')}</strong></p>${variant.task_profile ? `<p><strong>Taak voor deze context</strong><br>${escapeHtml(variant.task_profile)}</p>` : ''}<ul>${(variant.questions || []).map(question => `<li>${escapeHtml(question.text || 'Vraagtekst ontbreekt')} <span class="muted">(vraagversie ${escapeHtml(question.version || 'onbekend')})</span></li>`).join('') || '<li>Geen actieve vragen beschikbaar.</li>'}</ul></section>`).join('')}
              ${item.fixed_instructions ? `<p><strong>Vaste instructies</strong><br>${escapeHtml(item.fixed_instructions)}</p>` : '<p class="small muted">Geen aparte vaste instructietekst beschikbaar.</p>'}
              <p class="small"><strong>Procedureversie:</strong> ${escapeHtml(item.procedure_version || 'Onbekend')} · <strong>uitvoerschema:</strong> ${escapeHtml(item.schema_version || 'Onbekend')} · <strong>verplichte velden:</strong> ${renderCompactList(item.schema_required_fields)}</p>
              <p class="small"><strong>Bewijsregels:</strong> ${Object.entries(evidence).map(([key, value]) => `${escapeHtml(key)}: ${escapeHtml(value)}`).join(' · ') || 'Niet afzonderlijk geregistreerd'}</p>
              <p class="small"><strong>Toegestane tools:</strong> ${renderCompactList(item.allowed_tools)}</p>
            </details></div>
            <div><span class="ai-overview-model">${escapeHtml(model)}</span><br><span class="small muted">${escapeHtml(modelStatusLabel(item.model_status || (item.model_id ? 'configured' : 'not_configured')))} · config ${escapeHtml(item.configuration_version || 'geen versie')}</span>
              <div class="ai-overview-meta"><span>${escapeHtml(item.provider || 'Provider onbekend')}</span><span>${escapeHtml(providerRouteLabel(item.provider_route))}</span></div>
              <details class="ai-overview-controls"><summary>Modelinstellingen en vaste regels</summary><dl>${settings.map(([key, value]) => `<dt>${escapeHtml(settingsLabel(key))}</dt><dd>${key === 'provider_allow_fallbacks' ? (value ? 'Toegestaan' : 'Uit') : escapeHtml(value)}</dd>`).join('')}
                ${costs.map(([key, value]) => `<dt>${escapeHtml(costLabel(key))}</dt><dd>${escapeHtml(value)}</dd>`).join('')}
                <dt>Temperatuur</dt><dd>${escapeHtml(fixed.temperature)}</dd><dt>Uitvoer</dt><dd>${escapeHtml(fixed.response_format)}</dd><dt>Providercontrole</dt><dd>${fixed.provider_require_parameters ? 'Verplicht' : 'Niet verplicht'}</dd></dl></details>
            </div>
          </article>`;
        }).join('')}</div>`;
    };
    const renderAdmin = data => `${data.sections.filter(section => section.kaart_in_beheer).map(section => {
      const editor = section.key === 'prompts_procedures' ? `
        <details open><summary>Extractie-instructie bekijken en bewaren</summary>
          ${renderProcedure(section.procedure)}
          ${section.key === 'prompts_procedures' ? renderExtractionContractChoice(section) : ''}
          <label for="admin-${escapeHtml(section.key)}">Taaktekst voor een nieuwe run</label>
          <textarea id="admin-${escapeHtml(section.key)}">${escapeHtml(section.editable_text)}</textarea>
          <button type="button" data-save-admin="${escapeHtml(section.key)}">Bewaar nieuwe taaktekstversie</button>
          <span> Huidige tekstversie: ${escapeHtml(section.version_number)}</span>
          <div class="small muted">Historie:<ul>${renderHistory(section.versions)}</ul></div>
        </details>` : `<details><summary>Vaste beheergrenzen en historie</summary>${renderProcedure(section.procedure)}<div class="small">Tekstversies:<ul>${renderHistory(section.versions)}</ul></div></details>`;
      return `<div class="card"><p><strong>${escapeHtml(section.label)}</strong>: <span class="status">${escapeHtml(section.status)}</span></p>${editor}</div>`;
      }).join('')}
    <div class="card"><h3>Uitvoering</h3>
      <div class="grid small">
        <div><strong>Budget</strong><pre>${jsonText(data.execution.budget)}</pre></div>
        <div><strong>Runs</strong><pre>${jsonText(data.execution.runs)}</pre></div>
      </div>
      <h4>Modelinstellingen per AI-stap</h4>
      ${(data.execution.model_steps || []).map(renderModelStep).join('') || '<p class="muted">Geen modelstappen geregistreerd.</p>'}
      <label for="admin-batch-size">Batchomvang voor een volgende batch</label>
      <input id="admin-batch-size" type="number" min="${escapeHtml(data.execution.supported_settings.batch_size.min)}" max="${escapeHtml(data.execution.supported_settings.batch_size.max)}" value="${escapeHtml(data.execution.settings.batch_size)}">
      <label for="admin-max-retries">Maximaal aantal technische retries</label>
      <input id="admin-max-retries" type="number" min="${escapeHtml(data.execution.supported_settings.max_retries.min)}" max="${escapeHtml(data.execution.supported_settings.max_retries.max)}" value="${escapeHtml(data.execution.settings.max_retries)}">
      <button type="button" id="save-execution-settings">Bewaar uitvoeringsinstellingen</button>
      <span id="execution-save-status" class="small"> Actieve versie: ${escapeHtml(data.execution.settings.version_id)}</span>
    </div>`;
    const contextRequest = async (path, body) => {
      const response = await fetch(apiUrl(path), body === undefined ? {} : {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || 'Contextbeheer mislukt.');
      return result;
    };
    const loadAiOverview = async () => {
      const target = document.getElementById('ai-overview');
      if (window.location.protocol === 'file:') {
        target.innerHTML = '<p class="error" role="alert">Deze pagina is rechtstreeks als bestand geopend. Actieve prompts en modelkeuzes staan in de Radar-runtime en zijn vanuit dit bestand niet op te halen. Open Beheer via de draaiende Radar-app.</p>';
        return;
      }
      target.textContent = 'AI-stappen laden...';
      try {
        const response = await fetch(apiUrl('/api/ai-overview'), {cache: 'no-store'});
        const data = await response.json();
        if (!response.ok || data.status !== 'ready') throw new Error(data.error || 'AI-overzicht niet beschikbaar. Meld u aan als tester.');
        target.innerHTML = renderAiOverview(data);
      } catch (error) {
        target.innerHTML = `<p class="error" role="alert">${escapeHtml(error.message || 'AI-overzicht kon niet worden geladen.')}</p>`;
      }
    };
    const renderDuidingModel = (presets, admin) => {
      const active = ((admin.execution?.model_steps || []).find(item => item.step === presets.step) || {}).model_profile || {};
      const isActive = profile => profile.model_id === active.model_id && (profile.provider_slug || null) === (active.provider_slug || null);
      const measured = profile => profile.gemeten ? `mediaan ${escapeHtml(profile.gemeten.mediaan_seconden)} s over ${escapeHtml(profile.gemeten.runs)} runs` : 'nog niet gemeten';
      const eur = (value, digits) => '€' + Number(value).toLocaleString('nl-NL', {minimumFractionDigits: digits, maximumFractionDigits: digits});
      const cost = profile => {
        const k = profile.kosten;
        const price = `${eur(k.invoer_eur_per_miljoen, 2)} in / ${eur(k.uitvoer_eur_per_miljoen, 2)} uit per miljoen tokens`;
        return k.per_duiding_eur === null ? price : `${price} · ca. ${eur(k.per_duiding_eur, 4)} per duiding · ${eur(k.per_duiding_eur * 1000, 2)} per 1.000 duidingen`;
      };
      const usage = presets.tokens.runs ? `Gebruik per duiding: mediaan ${presets.tokens.mediaan_invoer.toLocaleString('nl-NL')} tokens in en ${presets.tokens.mediaan_uitvoer.toLocaleString('nl-NL')} tokens uit (${presets.tokens.runs} eerdere duidingen).` : 'Nog geen tokengebruik gemeten.';
      return `<div>
        <p class="small">${escapeHtml(presets.uitleg)}</p>
        <p class="small">Nu actief: <strong>${escapeHtml(active.model_id || 'geen model')}</strong> · ${escapeHtml(active.provider_slug || 'geen providerroute')}</p>
        <ul class="small">${presets.profielen.map(profile => `<li><strong>${escapeHtml(profile.label)}</strong>${profile.ongetest ? ' · <span class="status">ongetest</span>' : ''}<br>${escapeHtml(profile.toelichting)}<br>${measured(profile)}<br>${cost(profile)}<br>
          <button type="button" data-use-model-preset="${escapeHtml(profile.id)}" ${isActive(profile) ? 'disabled' : ''}>${isActive(profile) ? 'Actief' : 'Gebruik dit profiel'}</button></li>`).join('')}</ul>
        <p class="small muted">${escapeHtml(usage)} ${escapeHtml(presets.kosten_uitleg)}</p><p class="small muted">${escapeHtml(presets.tijd_uitleg)}</p><p class="small" id="duiding-model-status" role="status"></p></div>`;
    };
    const loadDuidingModel = async admin => {
      const root = document.getElementById('duiding-model');
      try {
        const presets = await fetch(apiUrl('/api/admin/model-presets')).then(response => response.json());
        if (!presets.profielen) throw new Error(presets.error || 'Modelprofielen niet beschikbaar.');
        root.innerHTML = renderDuidingModel(presets, admin);
        root.onclick = async event => {
          const button = event.target.closest('[data-use-model-preset]');
          if (!button) return;
          const profile = presets.profielen.find(item => item.id === button.dataset.useModelPreset);
          const status = document.getElementById('duiding-model-status');
          button.disabled = true;
          try {
            const response = await fetch(apiUrl(`/api/admin/model-profiles/${encodeURIComponent(presets.step)}/versions`), {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(profile.payload)});
            const result = await response.json();
            if (!response.ok) throw new Error(result.error || 'Opslaan mislukt.');
            const refreshed = await fetch(apiUrl('/api/admin')).then(reply => reply.json());
            document.getElementById('admin').innerHTML = renderAdmin(refreshed);
            await loadDuidingModel(refreshed);
            document.getElementById('duiding-model-status').textContent = `${profile.label} is actief als config ${result.model_profile?.configuration_version || ''}. Geen modelcall gestart.`;
          } catch (error) { status.textContent = error.message; button.disabled = false; }
        };
      } catch (error) { root.textContent = error.message; }
    };
    fetch(apiUrl('/api/admin')).then(response => response.json()).then(data => {
      if (!data.sections) throw new Error(data.error || 'Beheer niet beschikbaar.');
      document.getElementById('admin').innerHTML = renderAdmin(data);
      loadDuidingModel(data);
      // Beheer tekent #admin opnieuw na sommige opslagacties. Luister daarom op #admin zelf, niet op de knoppen.
      const adminRoot = document.getElementById('admin');
      const saveContextQuestion = async button => {
        const type = button.dataset.adminContextQuestionSave || button.dataset.adminContextQuestionToggle;
        const slot = button.dataset.adminContextQuestionSlot;
        const editor = document.querySelector(`[data-admin-context-question-editor="${type}-${slot}"]`);
        const active = button.dataset.adminContextQuestionToggle ? button.dataset.adminContextQuestionActive !== 'true' : undefined;
        const payload = {text: editor.value, expected_version_id: button.dataset.adminContextQuestionVersion, changed_by: 'lokale conceptbeheerder'};
        if (active !== undefined) payload.active = active;
        try {
          await contextRequest(`/api/admin/context/questions/${encodeURIComponent(type)}/${slot}/versions`, payload);
          const refreshed = await fetch(apiUrl('/api/admin')).then(response => response.json());
          adminRoot.innerHTML = renderAdmin(refreshed);
        } catch (error) { window.alert(error.message); }
      };
      const saveAdminText = async button => {
        const key = button.dataset.saveAdmin;
        const text = document.getElementById(`admin-${key}`).value;
        try {
          const payload = {editable_text: text};
          if (key === 'prompts_procedures') payload.contract_version = document.getElementById('admin-contract-version').value;
          const response = await fetch(apiUrl(`/api/admin/${encodeURIComponent(key)}/versions`), { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload) });
          const result = await response.json();
          const contractNote = key === 'prompts_procedures' && result.schema_version ? ` · contract ${result.schema_version}` : '';
          button.nextElementSibling.textContent = response.ok ? ` Opgeslagen als versie ${result.version_number}${contractNote}.` : ` ${result.error || 'Opslaan mislukt.'}`;
        } catch (error) { button.nextElementSibling.textContent = ' Opslaan mislukt.'; }
      };
      const saveExecutionSettings = async () => {
        const status = document.getElementById('execution-save-status');
        try {
          const response = await fetch(apiUrl('/api/admin/execution/versions'), { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({batch_size: Number(document.getElementById('admin-batch-size').value), max_retries: Number(document.getElementById('admin-max-retries').value)}) });
          const result = await response.json();
          status.textContent = response.ok ? ` Opgeslagen als procedureversie ${result.version_number}.` : ` ${result.error || 'Opslaan mislukt.'}`;
        } catch (error) { status.textContent = ' Opslaan mislukt.'; }
      };
      const saveModelProfile = async button => {
        const step = button.dataset.saveModelProfile;
        const value = (key, type = 'text') => {
          const field = document.querySelector(`[data-model-field="${step}-${key}"]`);
          if (type === 'number') return Number(field.value);
          if (type === 'boolean') return field.value === 'true';
          return field.value;
        };
        const payload = {
          provider: 'OpenRouter', provider_route: 'chat_completions', provider_slug: value('provider_slug'), provider_allow_fallbacks: value('provider_allow_fallbacks', 'boolean'), model_id: value('model_id'), compatibility_status: value('compatibility_status'),
          supports_json_object: true, supports_json_schema: value('supports_json_schema', 'boolean'), supports_temperature: true, supports_max_tokens: true, supports_provider_require_parameters: true,
          input_price_eur_per_million: value('input_price_eur_per_million', 'number'), output_price_eur_per_million: value('output_price_eur_per_million', 'number'), reasoning_price_eur_per_million: value('reasoning_price_eur_per_million', 'number'),
          max_input_tokens: value('max_input_tokens', 'number'), max_output_tokens: value('max_output_tokens', 'number'), max_reasoning_tokens: value('max_reasoning_tokens', 'number'),
          currency_rate_eur: value('currency_rate_eur', 'number'), surcharge_ratio: value('surcharge_ratio', 'number'), timeout_seconds: value('timeout_seconds', 'number'), max_retries: value('max_retries', 'number')
        };
        const status = document.querySelector(`[data-model-status="${step}"]`);
        try {
          const response = await fetch(apiUrl(`/api/admin/model-profiles/${encodeURIComponent(step)}/versions`), {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload)});
          const result = await response.json();
          status.textContent = response.ok ? ` Opgeslagen als config ${result.model_profile?.configuration_version || result.procedure_version_number}. Geen modelcall gestart.` : ` ${result.error || 'Opslaan mislukt.'}`;
          if (response.ok) { const refreshed = await fetch(apiUrl('/api/admin')); const admin = await refreshed.json(); adminRoot.innerHTML = renderAdmin(admin); loadDuidingModel(admin); }
        } catch (error) { status.textContent = ` ${error.message}`; }
      };
      adminRoot.addEventListener('click', async event => {
        const button = event.target.closest('button');
        if (!button) return;
        let save = null;
        if (button.dataset.adminContextQuestionSave || button.dataset.adminContextQuestionToggle) save = saveContextQuestion;
        else if (button.dataset.saveAdmin) save = saveAdminText;
        else if (button.id === 'save-execution-settings') save = saveExecutionSettings;
        else if (button.dataset.saveModelProfile) save = saveModelProfile;
        if (!save) return;
        button.disabled = true;
        try { await save(button); } finally { button.disabled = false; }
      });
      adminRoot.addEventListener('change', event => {
        if (event.target.id !== 'admin-contract-version') return;
        const task = event.target.selectedOptions[0]?.dataset.taskText;
        if (task) document.getElementById('admin-prompts_procedures').value = task;
      });
    }).catch(() => { document.getElementById('admin').textContent = 'Onderzoeksopslag niet beschikbaar.'; });

    const savedReviewSummary = review => {
      const labels = {correct: 'Oorspronkelijk voorstel correct beoordeeld', correction_needed: 'Correctie vastgelegd', not_assessable: 'Nog niet te beoordelen'};
      const correction = review?.correction;
      const correctionValue = Array.isArray(correction?.value) ? correction.value.join(' · ') : (correction?.value && typeof correction.value === 'object' ? JSON.stringify(correction.value) : correction?.value);
      return `<section class="saved-review-summary" aria-live="polite"><h5>Opgeslagen menselijke beoordeling</h5><p><strong>${escapeHtml(labels[review?.decision] || 'Beoordeling opgeslagen')}</strong></p>${correction ? `<p>${escapeHtml(humanFieldLabel(correction.field))}: ${escapeHtml(correctionValue || 'Geen correctietekst opgeslagen.')}</p><p>Toelichting: ${escapeHtml(correction.reason || 'Niet opgegeven.')}</p>` : ''}${review?.decision === 'not_assessable' ? `<p>Ontbrekende informatie: ${escapeHtml(review.missing_information || 'Niet opgegeven.')}</p>` : ''}</section>`;
    };
    const humanFieldLabel = field => ({title: 'Titel', summary: 'Samenvatting', change_sentence: 'Veranderingszin', coherence: 'Samenhang', direction: 'Richting', pace: 'Tempo', development_types: 'Inhoudelijke typen', lasting_status_change: 'Blijvende statusverandering', lasting_status_change_reason: 'Toelichting statusverandering', counterevidence: 'Tegenbewijs', unknowns: 'Onbekenden', alternative_explanations: 'Alternatieve verklaringen', decision_reason: 'Reden', change_reason: 'Reden van wijziging', proposal_kind: 'Uitkomsttype', source_assessment: 'Bronsoort en inhoud'}[field] || field.replaceAll('_', ' '));
    const reviewFieldOptions = (subjectType, content) => {
      const fields = [];
      const visit = (value, path, depth = 0) => {
        if (depth > 2 || value === null || value === undefined || ['provenance', 'evidence_refs', 'context_refs', 'event_links', 'claim_links'].some(part => path.includes(part))) return;
        if (Array.isArray(value)) {
          if (value.every(item => typeof item === 'string')) fields.push({path, label: humanFieldLabel(path.split('.')[path.split('.').length - 1]), value});
          return;
        }
        if (typeof value === 'object') {
          Object.entries(value).forEach(([key, child]) => visit(child, path ? `${path}.${key}` : key, depth + 1));
          return;
        }
        if (path && !path.endsWith('id') && !path.includes('_version')) fields.push({path, label: humanFieldLabel(path.split('.')[path.split('.').length - 1]), value});
      };
      visit(content || '', '');
      if (subjectType === 'signal_card') {
        fields.unshift({path: 'source_assessment', label: humanFieldLabel('source_assessment'), value: content?.source_assessment && typeof content.source_assessment === 'object' ? content.source_assessment : {
          document_type: {value: 'unknown', evidence_refs: []}, content_types: [], original_sources: [], status: 'human_review_needed'
        }});
      }
      const unique = new Map(fields.map(item => [item.path, item]));
      return [...unique.values()].slice(0, 8);
    };
    const inlineReviewMarkup = (inspection, mount) => {
      const options = reviewFieldOptions(inspection.subject_type, inspection.current?.content || {});
      const optionHtml = options.map(option => `<option value="${escapeHtml(option.path)}">${escapeHtml(option.label)}</option>`).join('');
      const reviewable = inspection.current?.content?.reviewability?.status === 'reviewable';
      const decisionHtml = reviewable
        ? '<option value="correct">Oorspronkelijk voorstel is correct</option><option value="correction_needed">Correctie nodig</option><option value="not_assessable">Nog niet te beoordelen</option>'
        : '<option value="correction_needed">Correctie nodig</option><option value="not_assessable" selected>Nog niet te beoordelen</option><option value="correct" disabled>Oorspronkelijk voorstel is correct (onderbouwing ontbreekt)</option>';
      mount.innerHTML = `${(inspection.reviews || []).map(savedReviewSummary).join('')}<div class="inline-review"><h4>Menselijke beoordeling</h4><p class="review-help">Beoordeel de oorspronkelijke AI-inhoud. Bij een correctie schrijft u de juiste tekst in gewone taal; het origineel blijft bewaard.</p><label>Oordeel<select data-inline-review-decision>${decisionHtml}</select></label><div data-inline-review-correction hidden><label>Wat moet worden aangepast?<select data-inline-review-field>${optionHtml || '<option value="">Geen bewerkbaar tekstveld gevonden</option>'}</select></label><label>Juiste tekst<textarea data-inline-review-value placeholder="Schrijf de juiste tekst. Gebruik voor een lijst één punt per regel."></textarea></label><label>Waarom is deze correctie nodig?<textarea data-inline-review-reason placeholder="Beschrijf kort wat de bron of uw beoordeling ondersteunt."></textarea></label></div><label data-inline-review-missing hidden>Wat ontbreekt?<textarea data-inline-review-missing-value placeholder="Beschrijf kort waarom dit nu niet te beoordelen is."></textarea></label><div class="actions"><button type="button" data-inline-review-save>Beoordeling opslaan</button></div><p class="status-line" data-inline-review-status role="status">Nog niet opgeslagen.</p><div data-inline-review-saved></div></div>`;
      const decision = mount.querySelector('[data-inline-review-decision]');
      const correction = mount.querySelector('[data-inline-review-correction]');
      const missing = mount.querySelector('[data-inline-review-missing]');
      const fieldSelect = mount.querySelector('[data-inline-review-field]');
      const valueInput = mount.querySelector('[data-inline-review-value]');
      const setCorrectionPlaceholder = () => {
        const option = options.find(item => item.path === fieldSelect?.value);
        const isSourceAssessment = option?.path === 'source_assessment';
        valueInput.placeholder = isSourceAssessment
          ? 'Pas het JSON-object aan. Behoud bewijsverwijzingen naar opgeslagen passages.'
          : 'Schrijf de juiste tekst. Gebruik voor een lijst één punt per regel.';
        if (isSourceAssessment && !valueInput.value.trim()) valueInput.value = JSON.stringify(option.value, null, 2);
      };
      fieldSelect?.addEventListener('change', setCorrectionPlaceholder);
      setCorrectionPlaceholder();
      const update = () => { correction.hidden = decision.value !== 'correction_needed'; missing.hidden = decision.value !== 'not_assessable'; };
      decision.addEventListener('change', update);
      mount.querySelector('[data-inline-review-save]').addEventListener('click', async event => {
        const button = event.currentTarget;
        const status = mount.querySelector('[data-inline-review-status]');
        const field = mount.querySelector('[data-inline-review-field]')?.value;
        const rawValue = mount.querySelector('[data-inline-review-value]')?.value.trim() || '';
        const correctionReason = mount.querySelector('[data-inline-review-reason]')?.value.trim() || '';
        const missingInformation = mount.querySelector('[data-inline-review-missing-value]')?.value.trim() || '';
        if (decision.value === 'correction_needed' && !rawValue) { status.className = 'status-line error'; status.textContent = 'Schrijf eerst de juiste tekst.'; return; }
        if (decision.value === 'correction_needed' && !field) { status.className = 'status-line error'; status.textContent = 'Kies eerst welk tekstveld u corrigeert.'; return; }
        if (decision.value === 'correction_needed' && !correctionReason) { status.className = 'status-line error'; status.textContent = 'Beschrijf eerst waarom deze correctie nodig is.'; return; }
        if (decision.value === 'not_assessable' && !missingInformation) { status.className = 'status-line error'; status.textContent = 'Beschrijf eerst wat ontbreekt.'; return; }
        const fieldOption = options.find(option => option.path === field);
        let value = rawValue;
        if (Array.isArray(fieldOption?.value)) value = rawValue.split(/\r?\n/).map(item => item.trim()).filter(Boolean);
        if (fieldOption?.path === 'source_assessment') {
          try { value = JSON.parse(rawValue); }
          catch (_) { status.className = 'status-line error'; status.textContent = 'De bronclassificatie is geen geldige JSON. Controleer de accolades, komma’s en aanhalingstekens.'; return; }
          if (!value || Array.isArray(value) || typeof value !== 'object') { status.className = 'status-line error'; status.textContent = 'De bronclassificatie moet een JSON-object zijn.'; return; }
        }
        button.disabled = true;
        status.className = 'status-line';
        status.textContent = 'Beoordeling opslaan...';
        try {
          const result = await api('/api/research/reviews', {subject_type: inspection.subject_type, subject_id: inspection.subject_id, subject_version_id: inspection.current.version_id, expected_revision: inspection.current_revision, decision: decision.value, correction: decision.value === 'correction_needed' ? {field, value, reason: correctionReason} : undefined, missing_information: decision.value === 'not_assessable' ? missingInformation : undefined});
          // Een volgende beoordeling bouwt voort op deze: neem de nieuwe revisie en versie over.
          Object.assign(inspection, {current: result.current, current_revision: result.review.review_revision});
          status.textContent = 'Beoordeling opgeslagen. De oorspronkelijke inhoud blijft terugleesbaar.';
          mount.querySelector('[data-inline-review-saved]').innerHTML = savedReviewSummary(result.review || {decision: decision.value, correction: decision.value === 'correction_needed' ? {field: fieldOption?.label || field, value, reason: correctionReason} : undefined, missing_information: missingInformation});
          button.disabled = false;
        } catch (error) { status.className = 'status-line error'; status.textContent = error.message; button.disabled = false; }
      });
      update();
    };
    const openInlineReview = async (subjectType, subjectId, mount) => {
      mount.innerHTML = '<div class="inline-review"><p class="status-line">Reviewversie laden...</p></div>';
      try {
        const inspection = await api(`/api/research/inspections/${encodeURIComponent(subjectType)}/${encodeURIComponent(subjectId)}`);
        inlineReviewMarkup(inspection, mount);
      }
      catch (error) { mount.innerHTML = `<div class="inline-review"><p class="status-line error">${escapeHtml(error.message)}</p></div>`; }
    };

    const api = async (path, body) => {
      const response = await fetch(apiUrl(path), body === undefined ? {} : {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
      const raw = await response.text();
      let data;
      try { data = raw ? JSON.parse(raw) : {}; } catch { throw new Error(`De onderzoeksserver gaf geen leesbaar antwoord (HTTP ${response.status}).`); }
      if (!response.ok) { const error = new Error(data.error || 'Verzoek mislukt.'); error.status = response.status; throw error; }
      return data;
    };
    const crossLabel = (kind, value) => ({
      object: {organization: 'organisatie', technology: 'technologie'},
      knowledge: {candidate: 'kandidaat', known: 'bekend', all: 'alle'},
      review: {confirmed: 'inhoudelijk bevestigd', reviewed_candidate: 'beoordeeld kandidaatvoorstel', corrected_candidate: 'gecorrigeerd kandidaatvoorstel', not_reviewed: 'nog niet beoordeeld'},
      identity: {confirmed: 'bevestigde identiteit', confirmed_identity_record: 'opgeslagen identiteit', candidate: 'kandidaatidentiteit', unresolved: 'identiteit onbekend', detached: 'losgemaakte koppeling', rejected: 'afgewezen koppeling'},
      role: {producer: 'producent', investor: 'investeerder', recipient: 'ontvanger', owner: 'eigenaar', partner: 'partner', researcher: 'onderzoeker', regulator: 'toezichthouder', implementer: 'uitvoerder', technology_in_event: 'technologie bij event'},
      evidence: {supporting: 'ondersteunt', contradicting: 'spreekt tegen', nuancing: 'nuanceert', repetition: 'herhaling', context: 'context', insufficient_information: 'onvoldoende informatie'},
      event: {production: 'productie', financing: 'financiering', facility_announcement: 'aangekondigde faciliteit', partnership: 'samenwerking', research: 'onderzoek', acquisition: 'overname', launch: 'introductie', regulatory: 'regelgeving', other: 'overig'},
      statement_status: {reported: 'gemeld', announced: 'aangekondigd', planned: 'gepland', ongoing: 'lopend', realized: 'gerealiseerd', cancelled: 'geannuleerd', denied: 'afgewezen', withdrawn: 'ingetrokken', uncertain: 'onzeker', unknown: 'onbekend'},
      claim: {event: 'gebeurtenis', state: 'toestand', source_fact: 'bronfeit', condition: 'voorwaarde', barrier: 'barrière', expectation: 'verwachting', counterargument: 'tegenargument', counterevidence: 'tegenbewijs', named_instrument: 'genoemd instrument', context: 'context', non_event: 'niet-eventclaim'}
    }[kind]?.[value] || 'Onbekend');
    const signalCardCatalogState = {cards: [], selectedRunId: null, requestVersion: 0};
    const fieldEvidenceRefs = field => Array.isArray(field?.evidence_refs) ? field.evidence_refs : [];
    const displayGeneratedTitle = value => String(value ?? 'UNKNOWN').replace(/\((realized|planned)\)/gi, (_, status) => `(${crossLabel('statement_status', status.toLowerCase())})`);
    const signalCardTitle = card => {
      const generated = valueOf(card.title).replace(/\s*\((realized|planned|announced|ongoing|gerealiseerd|gepland|aangekondigd|lopend)\)\s*$/i, '');
      const title = generated !== 'UNKNOWN' && generated.length < 160 ? generated : valueOf(card.source?.title);
      return displayGeneratedTitle(title).replace(/\s*\((gerealiseerd|gepland)\)\s*$/i, '');
    };
    const signalCardStatus = card => card.knowledge_status === 'ai_hypothese_wacht_op_menselijke_beoordeling' ? 'AI-hypothese · wacht op beoordeling' : card.knowledge_status || 'Onbevestigd';
    const signalCardReviewLabel = review => ({correct: 'Beoordeeld als correct', correction_needed: 'Gecorrigeerd door review', not_assessable: 'Niet beoordeelbaar'}[review?.decision] || null);
    const signalCardDisplayStatus = (card, review) => signalCardReviewLabel(review) || signalCardStatus(card);
    const signalCardReviewNote = review => {
      if (review?.decision === 'correct') return '<p class="review-note"><strong>Beoordeeld als correct:</strong> de reviewer vond de beoordeelde kaartversie correct. De oorspronkelijke AI-versie blijft apart zichtbaar.</p>';
      if (review?.decision === 'correction_needed') return '<p class="review-note"><strong>Gecorrigeerd door review:</strong> de actuele kaartinhoud volgt de menselijke correctie. Het oorspronkelijke AI-voorstel blijft hieronder apart zichtbaar.</p>';
      if (review?.decision === 'not_assessable') return '<p class="review-note"><strong>Niet beoordeelbaar:</strong> de reviewer kon het voorstel nog niet beoordelen. De oorspronkelijke AI-inhoud blijft zichtbaar als onbevestigd.</p>';
      // Zonder menselijk oordeel geen extra blok: het AI-label staat al bij iedere stap.
      return '';
    };
    const compactText = (value, length = 360) => {
      const text = String(value ?? '');
      return text.length > length ? `${text.slice(0, length).trim()}…` : text;
    };
    const signalFieldText = field => {
      const value = valueOf(field);
      if (value === null || value === undefined || value === '' || ['UNKNOWN', 'unknown'].includes(String(value))) return null;
      return typeof value === 'string' ? value.trim() : String(value);
    };
    const signalEvidenceMarkup = (field, passages) => {
      const refs = [...new Set(fieldEvidenceRefs(field).map(String))];
      if (!refs.length) return '';
      return `<span class="signal-evidence-refs">Bronbewijs: ${refs.map(ref => {
        const passageIndex = passages.findIndex(passage => String(passage.id) === String(ref));
        return passageIndex >= 0
          ? `<a href="#signal-source-passage-${passageIndex}" data-source-passage="${passageIndex}">${/^a\d+$/.test(ref) ? 'Alinea' : 'Passage'} ${escapeHtml(ref)}</a>`
          : `${/^a\d+$/.test(ref) ? 'Alinea' : 'Passage'} ${escapeHtml(ref)}`;
      }).join('')}</span>`;
    };
    const signalEvidenceForFields = (fields, passages) => signalEvidenceMarkup({evidence_refs: [...new Set(fields.flatMap(fieldEvidenceRefs))]}, passages);
    const signalEventField = (label, field, passages, {showUnknown = false} = {}) => {
      const value = signalFieldText(field);
      if (!value && !showUnknown) return '';
      const refs = signalEvidenceMarkup(field, passages);
      return `<div><dt>${escapeHtml(label)}</dt><dd>${escapeHtml(value || 'Onbekend')}${refs}</dd></div>`;
    };
    const signalEnumLabel = (labels, value) => {
      const text = signalFieldText(value);
      if (!text) return null;
      return labels[text] || text.replaceAll('_', ' ');
    };
    const signalEnumField = (field, labels) => {
      const text = signalFieldText(field);
      if (!text) return field;
      return {...(field && typeof field === 'object' ? field : {}), value: signalEnumLabel(labels, text), availability: field?.availability || 'present'};
    };
    const signalRoleLabels = {investor: 'investeerder', recipient: 'ontvanger', owner: 'eigenaar', producer: 'producent', partner: 'partner', researcher: 'onderzoeker', regulator: 'toezichthouder', other: 'anders', unknown: 'onbekend'};
    const signalDirectionLabels = {start: 'start', growth: 'groei', contraction: 'krimp', stop: 'stop', delay: 'vertraging', blockage: 'blokkade', unknown: 'onbekend', not_applicable: 'niet van toepassing'};
    const signalMechanismLabels = {regulatory: 'regelgeving', money: 'geld', physical: 'fysiek', market: 'markt', people: 'mensen', organization: 'organisatie', knowledge: 'kennis', unknown: 'onbekend', not_applicable: 'niet van toepassing'};
    const signalStatusLabels = {announced: 'aangekondigd', planned: 'gepland', ongoing: 'lopend', realized: 'gerealiseerd', cancelled: 'geannuleerd', denied: 'ontkend', withdrawn: 'ingetrokken', uncertain: 'onzeker', unknown: 'onbekend', reported: 'gemeld'};
    const signalEventTypeLabels = {financing: 'financiering', facility_announcement: 'aankondiging van een faciliteit', production: 'productie', research: 'onderzoek', partnership: 'samenwerking', acquisition: 'overname', launch: 'introductie', regulatory: 'regelgeving', other: 'overig'};
    const signalSubjectKindLabels = {organization: 'organisatie', technology: 'technologie', application: 'toepassing', geography: 'gebied', scale: 'omvang', topic: 'onderwerp'};
    const renderSignalCardEvent = (event, index, card) => {
      const passages = card.passages || [];
      const missingPrefix = `event_mentions[${index}]`;
      const eventMissing = (card.missing_fields || []).filter(item => String(item.target || '').startsWith(`${missingPrefix}.`));
      const status = signalEnumLabel(signalStatusLabels, event.statement_status) || 'onbekend';
      const eventType = signalEnumLabel(signalEventTypeLabels, event.event_type) || 'gebeurtenis';
      const mechanisms = (event.mechanism || []).map(item => {
        const kind = signalEnumLabel(signalMechanismLabels, item.kind) || 'mechanisme';
        const cause = signalFieldText(item.cause);
        return `<li><strong>${escapeHtml(kind)}:</strong> ${escapeHtml(cause || 'Oorzaak onbekend')}${signalEvidenceMarkup(item, passages)}</li>`;
      }).join('');
      const organizations = (event.organizations || []).map(actor => {
        const name = signalFieldText(actor.name || actor.original_name) || 'Organisatienaam onbekend';
        const role = signalEnumLabel(signalRoleLabels, actor.role) || 'rol onbekend';
        const jurisdiction = signalFieldText(actor.actor_jurisdiction);
        const jurisdictionKind = actor.actor_jurisdiction?.kind;
        const jurisdictionLabels = {legal_establishment: 'juridische vestiging', holding: 'holding', explicit_other: 'anders genoemd'};
        const dutchInvolvement = signalFieldText(actor.dutch_involvement);
        const actorEvidenceRefs = [...(actor.evidence_refs || []), ...(actor.role_evidence_refs || []), ...fieldEvidenceRefs(actor.actor_jurisdiction), ...fieldEvidenceRefs(actor.dutch_involvement)];
        return `<li><strong>${escapeHtml(name)}</strong> · ${escapeHtml(role)}${jurisdiction ? `<br>${escapeHtml(jurisdictionLabels[jurisdictionKind] || 'Vestiging/rechtsgebied')}: ${escapeHtml(jurisdiction)}` : ''}${dutchInvolvement ? `<br>Nederlandse betrokkenheid: ${escapeHtml(dutchInvolvement)}` : ''}${signalEvidenceMarkup({evidence_refs: actorEvidenceRefs}, passages)}</li>`;
      }).join('');
      const organizationSummary = (event.organizations || []).map(actor => {
        const name = signalFieldText(actor.name || actor.original_name) || 'Organisatienaam onbekend';
        const role = signalEnumLabel(signalRoleLabels, actor.role) || 'rol onbekend';
        return `${name} (${role})`;
      }).join('; ');
      const technologies = (event.technologies || []).map(technology => {
        const name = signalFieldText(technology.term || technology.name || technology.original_term) || 'Technologienaam onbekend';
        const explanation = signalFieldText(technology.explanation);
        const trl = signalFieldText(technology.trl);
        return `<li><strong>${escapeHtml(name)}</strong>${explanation ? `<br>${escapeHtml(explanation)}` : ''}${trl ? `<br>TRL, zoals genoemd in de bron: ${escapeHtml(trl)}` : ''}${signalEvidenceForFields([technology.term, technology.explanation, technology.trl, technology], passages)}</li>`;
      }).join('');
      const technologySummary = (event.technologies || []).map(technology => signalFieldText(technology.term || technology.name || technology.original_term)).filter(Boolean).join('; ');
      const productsById = new Map((event.products || []).map(product => [String(product.product_id || product.id || ''), product]));
      const products = (event.products || []).map(product => {
        const name = signalFieldText(product.name) || 'Product onbekend';
        const use = signalFieldText(product.function);
        return `<li><strong>${escapeHtml(name)}</strong>${use ? `<br>Functie: ${escapeHtml(use)}` : ''}${signalEvidenceForFields([product.name, product.function], passages)}</li>`;
      }).join('');
      const applications = (event.applications || []).map(application => {
        const use = signalFieldText(application.use) || 'Toepassing onbekend';
        const product = productsById.get(String(application.product_ref || ''));
        const productName = signalFieldText(product?.name);
        return `<li>Toepassing: ${escapeHtml(use)}${productName ? ` · product: ${escapeHtml(productName)}` : ''}${signalEvidenceMarkup(application.use, passages)}</li>`;
      }).join('');
      const magnitudes = (event.magnitudes || []).map(item => {
        const amount = signalFieldText(item.value);
        const unit = signalFieldText(item.unit);
        const currency = signalFieldText(item.currency);
        const period = signalFieldText(item.period);
        const kind = signalFieldText(item.kind);
        const nature = signalEnumLabel({target: 'doel', expected: 'verwacht', realized: 'gerealiseerd', unknown: 'onbekend'}, item.nature);
        const qualifier = [kind, nature, period, item.total_or_component, item.comparison_basis].map(signalFieldText).filter(Boolean).join(' · ');
        return `<li>${escapeHtml([currency, amount, unit].filter(Boolean).join(' ')) || 'Omvang onbekend'}${qualifier ? `<br><span class="small muted">${escapeHtml(qualifier)}</span>` : ''}${signalEvidenceMarkup(item, passages)}</li>`;
      }).join('');
      const magnitudeSummary = (event.magnitudes || []).map(item => {
        const amount = [signalFieldText(item.currency), signalFieldText(item.value), signalFieldText(item.unit)].filter(Boolean).join(' ');
        const nature = signalEnumLabel({target: 'doel', expected: 'verwacht', realized: 'gerealiseerd', unknown: 'onbekend'}, item.nature);
        return [amount, nature].filter(Boolean).join(' · ');
      }).filter(Boolean).join('; ');
      const mechanismSummary = (event.mechanism || []).map(item => {
        const cause = signalFieldText(item.cause);
        return cause ? `${signalEnumLabel(signalMechanismLabels, item.kind) || 'Mechanisme'}: ${cause}` : '';
      }).filter(Boolean).join('; ');
      const changeFacts = [
        signalEventField('Beginsituatie', event.baseline, passages),
        signalEventField('Gemelde verandering', event.reported_change, passages),
        signalEventField('Technische fase', event.technical_stage, passages),
        signalEventField('Productiestatus', event.production_status, passages),
        signalEventField('Marktstatus', event.market_status, passages),
        signalEventField('Toelating', event.authorization_status, passages),
        signalEventField('Afnemers', event.customers, passages),
        signalEventField('Ketenfase', event.chain_stage, passages),
        signalEventField('Gebeurtenislocatie', event.event_location, passages),
        signalEventField('Geldigheidsgebied', event.validity_area, passages),
      ].filter(Boolean).join('');
      const listGroup = (label, content) => content ? `<section class="signal-event-group"><h5>${escapeHtml(label)}</h5><ul>${content}</ul></section>` : '';
      const renderMissing = missing => {
        if (!missing.length) return '<p class="muted">Geen ontbrekende eventvelden geregistreerd.</p>';
        return `<ul class="unknown-list">${missing.map(item => `<li><strong>${escapeHtml(missingTargetLabel(item.target))}:</strong> ${escapeHtml(item.reason || 'Broninformatie ontbreekt.')} ${item.impact ? `<span class="small">${escapeHtml(item.impact)}</span>` : ''}${item.follow_up_question ? `<br>Vervolgvraag: ${escapeHtml(item.follow_up_question)}` : ''}</li>`).join('')}</ul>`;
      };
      const inspectButton = event.event_mention_id
        ? `<div class="actions signal-event-review"><button type="button" data-inline-review-type="event_mention" data-inline-review-id="${escapeHtml(event.event_mention_id)}">Beoordeel dit event</button></div><div class="inline-review-mount"></div>`
        : '';
      const hasMoreDetails = Boolean(organizations || technologies || products || applications || mechanisms || magnitudes || changeFacts || eventMissing.length);
      const summaryItems = [
        organizationSummary ? `<span><strong>Betrokken:</strong> ${escapeHtml(organizationSummary)}${signalEvidenceMarkup({evidence_refs: (event.organizations || []).flatMap(actor => [...(actor.evidence_refs || []), ...(actor.role_evidence_refs || [])])}, passages)}</span>` : '',
        technologySummary ? `<span><strong>Techniek:</strong> ${escapeHtml(technologySummary)}${signalEvidenceForFields((event.technologies || []).map(technology => technology.term || technology.name || technology.original_term), passages)}</span>` : '',
        magnitudeSummary ? `<span><strong>Omvang:</strong> ${escapeHtml(magnitudeSummary)}${signalEvidenceMarkup({evidence_refs: (event.magnitudes || []).flatMap(item => item.evidence_refs || [])}, passages)}</span>` : '',
        mechanismSummary ? `<span><strong>Genoemde oorzaak:</strong> ${escapeHtml(mechanismSummary)}${signalEvidenceMarkup({evidence_refs: (event.mechanism || []).flatMap(item => item.evidence_refs || [])}, passages)}</span>` : '',
      ].filter(Boolean).join('');
      const moreDetails = hasMoreDetails ? `<details class="signal-event-details"><summary>Meer eventgegevens${eventMissing.length ? ` · ${eventMissing.length} velden onbekend` : ''}</summary>${listGroup('Betrokken partijen', organizations)}${listGroup('Technologie uitgelegd', technologies)}${listGroup('Product en toepassing', products + applications)}${mechanisms ? listGroup('Door de bron genoemde oorzaak', mechanisms) : ''}${magnitudes ? listGroup('Omvang en cijfers', magnitudes) : ''}${changeFacts ? `<section class="signal-event-group"><h5>Fase, markt, locatie en vergelijking</h5><dl class="signal-event-facts">${changeFacts}</dl></section>` : ''}${eventMissing.length ? `<section class="signal-event-group"><h5>Wat ontbreekt nog</h5>${renderMissing(eventMissing)}</section>` : ''}</details>` : '';
      return `<article class="signal-event"><div class="signal-event-heading"><h4>${escapeHtml(eventType)}</h4><span class="badge blue">${escapeHtml(status)}</span></div><p class="signal-event-lead">${escapeHtml(signalFieldText(event.change) || 'Gebeurtenisbeschrijving onbekend')}${signalEvidenceMarkup(event.change, passages)}</p><dl class="signal-event-facts">${signalEventField('Richting', signalEnumField(event.direction, signalDirectionLabels), passages, {showUnknown:true})}${signalEventField('Datum van de gebeurtenis', event.event_time, passages, {showUnknown:true})}</dl>${summaryItems ? `<div class="signal-event-summary">${summaryItems}</div>` : ''}${moreDetails}${inspectButton}</article>`;
    };
    const missingFieldLabel = field => ({event_time: 'Datum van de gebeurtenis', publication_time: 'Publicatiedatum', event_location: 'Gebeurtenislocatie', validity_area: 'Geldigheidsgebied', chain_stage: 'Ketenfase', baseline: 'Beginsituatie', reported_change: 'Gemelde verandering', statement_status: 'Status', direction: 'Richting', mechanism: 'Oorzaak of mechanisme', actor_jurisdiction: 'Vestiging of rechtsgebied', dutch_involvement: 'Nederlandse betrokkenheid', explanation: 'Uitleg van de technologie', trl: 'TRL zoals genoemd in de bron', function: 'Productfunctie', unit: 'Eenheid', period: 'Periode', nature: 'Doel, verwachting of realisatie', production_status: 'Productiestatus', technical_stage: 'Technische fase', market_status: 'Marktstatus', authorization_status: 'Toelating', customers: 'Afnemers'}[field] || String(field || 'UNKNOWN').replaceAll('_', ' '));
    const missingTargetLabel = target => {
      const raw = String(target || 'UNKNOWN');
      const organization = /^event_mentions\[(\d+)\]\.organizations\[\d+\]\.([^.]+)$/.exec(raw);
      if (organization) return `Organisatie · ${missingFieldLabel(organization[2])}`;
      const technology = /^event_mentions\[(\d+)\]\.technologies\[\d+\]\.([^.]+)$/.exec(raw);
      if (technology) return `Technologie · ${missingFieldLabel(technology[2])}`;
      const product = /^event_mentions\[(\d+)\]\.products\[\d+\]\.([^.]+)$/.exec(raw);
      if (product) return `Product · ${missingFieldLabel(product[2])}`;
      const magnitude = /^event_mentions\[(\d+)\]\.magnitudes\[\d+\]\.([^.]+)$/.exec(raw);
      if (magnitude) return `Omvang · ${missingFieldLabel(magnitude[2])}`;
      const event = /^event_mentions\[(\d+)\]\.([^.]+)$/.exec(raw);
      if (event) return missingFieldLabel(event[2]);
      return raw;
    };
    const renderSignalCardMissing = (card, missing = card.missing_fields || []) => {
      if (!missing.length) return '<p class="muted">Geen ontbrekende velden geregistreerd.</p>';
      const renderItem = item => `<li><strong>${escapeHtml(missingTargetLabel(item.target))}:</strong> ${escapeHtml(item.reason || 'Onbekend waarom')} <span class="small">${escapeHtml(item.impact || '')}</span><details><summary>Technisch veldpad</summary><code>${escapeHtml(item.target || 'UNKNOWN')}</code></details></li>`;
      return `<ul class="unknown-list">${missing.slice(0, 7).map(renderItem).join('')}</ul>${missing.length > 7 ? `<details><summary>${missing.length - 7} overige open punten</summary><ul class="unknown-list">${missing.slice(7).map(renderItem).join('')}</ul></details>` : ''}`;
    };
    const signalGlanceEvidence = (refs, passages) => {
      const passageIndex = passages.findIndex(passage => refs.map(String).includes(String(passage.id)));
      return passageIndex >= 0 ? `<a class="signal-tile-link" href="#signal-source-passage-${passageIndex}" data-source-passage="${passageIndex}" title="Bekijk de passage in de bron" aria-label="Bekijk in bron">bron</a>` : '';
    };
    // Status van de gebeurtenis als kleine voortgangsbalk: aangekondigd → gepland → lopend → gerealiseerd.
    const SIGNAL_STAGE_STEPS = ['announced', 'planned', 'ongoing', 'realized'];
    const signalStageMarkup = statusKey => {
      const label = signalEnumLabel(signalStatusLabels, statusKey) || 'status onbekend';
      const step = SIGNAL_STAGE_STEPS.indexOf(statusKey === 'reported' ? 'realized' : statusKey);
      if (step < 0) return `<span class="sc-stage off" title="Status volgens de bron">${escapeHtml(label)}</span>`;
      return `<span class="sc-stage" title="Status volgens de bron: ${escapeHtml(label)}" aria-label="Status: ${escapeHtml(label)}"><span class="sc-stage-bar" aria-hidden="true">${SIGNAL_STAGE_STEPS.map((_, index) => `<i${index <= step ? ' class="on"' : ''}></i>`).join('')}</span>${escapeHtml(label)}</span>`;
    };
    /* Signaalkaart in één oogopslag: het feitenblad van de server (feitenblad.py), iedere vraag één regel.
       Een lege regel staat met de andere lege regels op één regel onderaan. */
    const renderSignalGlance = (card, passages) => {
      const firstEvent = (card.event_mentions || [])[0];
      const src = refs => signalGlanceEvidence(refs, passages);
      const itemMarkup = item => {
        if (item.stijl === 'chips') return `<li class="sc-li-chips">${item.chips.map(chip => `<span class="kind-chip ${escapeHtml(chip.id)}">${escapeHtml(chip.tekst)}</span>`).join('')}</li>`;
        const cls = item.stijl === 'tegen' ? 'sc-li-counter' : item.nadruk ? 'sc-li-main' : '';
        const tekst = item.nadruk ? `<strong class="sc-main">${escapeHtml(item.tekst)}</strong>` : escapeHtml(item.tekst);
        return `<li${cls ? ` class="${cls}"` : ''}>${item.tag ? `<span class="sc-tag">${escapeHtml(item.tag)}</span> ` : ''}${item.kop ? `<span class="sc-k">${escapeHtml(item.kop)}</span> ` : ''}${tekst}${item.sub ? ` <span class="sc-sub">${escapeHtml(item.sub)}</span>` : ''}${item.badge ? ` <span class="sc-nl">${escapeHtml(item.badge)}</span>` : ''}${(item.bewijs || []).length ? src(item.bewijs) : ''}</li>`;
      };
      const blad = card.feitenblad || {regels: [], niet_genoemd: {regels: []}};
      const facts = blad.regels.map(regel => {
        const zichtbaar = regel.max_zichtbaar || regel.items.length;
        const meer = regel.items.slice(zichtbaar);
        return `<div class="sc-fact sc-fact-${escapeHtml(regel.id)}"><dt>${escapeHtml(regel.label)}</dt><dd><ul>${regel.items.slice(0, zichtbaar).map(itemMarkup).join('')}${meer.length ? `<li class="sc-more"><details><summary>Nog ${meer.length}</summary><ul>${meer.map(itemMarkup).join('')}</ul></details></li>` : ''}</ul></dd></div>`;
      });
      const empties = blad.niet_genoemd.regels;
      const emptyLine = empties.length ? `<p class="signal-tiles-empty"><span>${escapeHtml(blad.niet_genoemd.tekst)}:</span> ${escapeHtml(empties.map(entry => entry.label.toLowerCase()).join(', '))}.</p>` : '';

      // Samenvatting: lopende tekst over het hele artikel.
      const sentences = (card.summary_sentences || []).map(sentence => signalFieldText(sentence.text)).filter(Boolean);
      const summaryText = (sentences.length ? sentences.map(text => /[.!?]$/.test(text) ? text : `${text}.`).join(' ') : signalFieldText(card.summary) || '').trim();
      const summary = summaryText ? `<section class="signal-tldr" aria-label="Samenvatting"><p>${escapeHtml(summaryText)}</p></section>` : '';

      return {
        kicker: firstEvent ? `<span class="signal-kicker">${escapeHtml(signalEnumLabel(signalEventTypeLabels, firstEvent.event_type) || 'gebeurtenis')}</span>${signalStageMarkup(signalFieldText(firstEvent.statement_status))}` : '<span class="signal-kicker muted-kicker">Geen concrete gebeurtenis</span>',
        tldr: summary,
        tiles: `<dl class="signal-tiles sc-facts">${facts.join('')}</dl>${emptyLine}`,
        events: '',
      };
    };
    const renderSignalCardDetail = run => {
      const originalCard = run.card;
      const card = run.current_input || originalCard;
      if (!card) return `<div class="detail-empty"><div><h2>Geen kaart beschikbaar</h2><p>${escapeHtml(run.error || 'Deze run heeft geen opgeslagen kaart.')}</p></div></div>`;
      const review = run.review_version;
      const reviewRecord = run.review;
      const events = card.event_mentions || [];
      const claims = card.claims || [];
      const subjects = card.subjects || [];
      // Bewijs kan naar een bronpassage (p1) of, als de kaart inhoud heeft, naar een alinea van het artikel (a1) wijzen.
      const alineas = (card.inhoud?.alineas || []).map(alinea => ({id: alinea.id, text: alinea.tekst, alinea: true}));
      const passages = [...(card.passages || []), ...alineas];
      const source = card.source || {};
      const unique = values => [...new Set(values.filter(text => text && text !== 'UNKNOWN'))];
      const evidence = unique(claims.map(claim => claim.text || valueOf(claim.value)).filter(text => passages.some(passage => (passage.text || '').includes(text)))).slice(0, 2);
      if (!evidence.length) {
        const refs = new Set(claims.flatMap(fieldEvidenceRefs));
        const linked = passages.filter(passage => refs.has(passage.id));
        evidence.push(...linked.slice(0, 2).map(passage => compactText(passage.text, 420)));
      }
      const readPassageIds = new Set((card.coverage?.read_passage_ids || []).map(String));
      const unreadPassageIds = (card.coverage?.unread_passage_ids || []).map(String);
      const unreadPassageIdSet = new Set(unreadPassageIds);
      const hasPassageLedger = Array.isArray(card.coverage?.read_passage_ids) && Array.isArray(card.coverage?.unread_passage_ids);
      const allPassages = passages.map((passage, index) => {
        if (passage.alinea) return '';
        const passageId = String(passage.id || index + 1);
        const readStatus = readPassageIds.has(passageId) ? 'gelezen' : unreadPassageIdSet.has(passageId) ? 'niet gelezen' : 'leesstatus onbekend';
        return `<li id="signal-source-passage-${index}" class="source-passage-item" tabindex="-1"><blockquote class="evidence-passage"><span class="passage-label">Passage ${escapeHtml(passageId)} · ${escapeHtml(readStatus)}</span>${escapeHtml(passage.text || 'UNKNOWN')}</blockquote></li>`;
      }).join('');
      const allAlineas = passages.map((passage, index) => passage.alinea
        ? `<li id="signal-source-passage-${index}" class="source-passage-item" tabindex="-1"><blockquote class="evidence-passage"><span class="passage-label">Alinea ${escapeHtml(passage.id)}</span>${escapeHtml(passage.text)}</blockquote></li>` : '').join('');
      const passageCount = passages.length - alineas.length;
      const sourcePassageDetails = (passageCount
        ? `<details class="source-passages"><summary>Bekijk alle opgeslagen bronpassages (${passageCount})</summary><ol>${allPassages}</ol></details>`
        : '<p class="muted">Geen opgeslagen bronpassages beschikbaar.</p>')
        + (alineas.length ? `<details class="source-passages"><summary>Het artikel in alinea's, zonder websiteruis (${alineas.length})</summary><ol>${allAlineas}</ol></details>` : '');
      const reviewCorrection = reviewRecord?.decision === 'correction_needed' ? reviewRecord.correction : null;
      const sourceAssessment = reviewCorrection?.field === 'source_assessment' && reviewCorrection.value && typeof reviewCorrection.value === 'object'
        ? reviewCorrection.value
        : (card.source_assessment || {});
      const sourceDocumentType = sourceAssessment.document_type?.value || 'unknown';
      const sourceContentTypes = (sourceAssessment.content_types || []).map(item => item.type);
      const sourceDocumentTypeLabels = {press_release: 'persbericht', news_article: 'nieuwsartikel', policy_document: 'beleidsdocument', official_decision: 'officieel besluit', research_report: 'onderzoeksrapport', interview: 'interview', sector_report: 'sectorrapport', analysis_opinion: 'analyse of opinie', instrument_notice: 'instrumentinformatie', other: 'overig', unknown: 'onbekend'};
      const sourceContentTypeLabels = {company_news: 'bedrijfsnieuws', policy_regulation: 'beleid of regelgeving', research_statistics: 'onderzoek of statistiek', experience_signal: 'ervaringssignaal', analysis_opinion: 'analyse of opinie', instrument_information: 'instrumentinformatie', other: 'overige inhoud'};
      const sourceReviewStatus = reviewRecord?.decision === 'correct' ? 'kaart als correct beoordeeld' : reviewRecord?.decision === 'correction_needed' ? 'kaartcorrectie vastgelegd' : 'AI-voorstel, nog te beoordelen';
      const sourceSystemAdjustments = [...(sourceAssessment.system_adjustments || []), ...(card.system_adjustments || [])].map(item => item.reason).filter(Boolean);
      const sourceSystemAdjustmentMarkup = sourceSystemAdjustments.length
        ? `<p class="small muted">Systeemcorrectie: ${escapeHtml(sourceSystemAdjustments.join(' '))}</p>`
        : '';
      const claimTypeLabels = {event: 'gebeurtenis', state: 'toestand', condition: 'voorwaarde', barrier: 'belemmering', expectation: 'verwachting', counterargument: 'tegenargument', counterevidence: 'tegenbewijs', named_instrument: 'genoemd instrument', source_fact: 'bronfeit', context: 'context', non_event: 'geen gebeurtenis'};
      const claimMarkup = claims.map(claim => {
        const claimText = signalFieldText(claim.text || claim.value) || 'Claimtekst ontbreekt';
        const kind = claimTypeLabels[claim.claim_type] || 'bronuitspraak';
        const speaker = signalFieldText(claim.speaker);
        return `<li><strong>${escapeHtml(kind)}${speaker ? ` · ${escapeHtml(speaker)}` : ''}:</strong> ${escapeHtml(claimText)}${signalEvidenceMarkup({evidence_refs: fieldEvidenceRefs(claim)}, passages)}</li>`;
      }).join('');
      const subjectMarkup = subjects.map(subject => {
        const value = signalFieldText(subject.value || subject.original_name || subject.original_term);
        return value ? `<li>${escapeHtml(signalSubjectKindLabels[subject.kind] || 'onderwerp')}: ${escapeHtml(value)}${signalEvidenceMarkup(subject.value, passages)}</li>` : '';
      }).filter(Boolean).join('');
      const summarySentenceMarkup = (card.summary_sentences || []).map((sentence, index) => `<li><strong>Zin ${index + 1}.</strong> ${escapeHtml(sentence.text || 'Zin ontbreekt')}${signalEvidenceMarkup(sentence, passages)}</li>`).join('');
      const eventMissingTargets = /^event_mentions\[\d+\]\./;
      const cardMissing = (card.missing_fields || []).filter(item => !eventMissingTargets.test(String(item.target || '')));
      const coverageStateLabels = {complete: 'volledig', partial: 'gedeeltelijk', limited: 'beperkt', rss_content: 'alleen RSS-inhoud', none: 'geen hoofdtekst'};
      const coverageMarkup = card.coverage && hasPassageLedger
        ? `<p class="signal-source-coverage">Passagedekking: ${readPassageIds.size} gelezen · ${unreadPassageIds.length} niet gelezen · ${passageCount} opgeslagen passages. Oorspronkelijke brondekking: ${escapeHtml(signalFieldText(card.coverage.original_publication) || 'onbekend')}.</p>${unreadPassageIds.length ? `<p class="small muted">Niet gelezen passage-ID's: ${escapeHtml(unreadPassageIds.join(', '))}</p>` : ''}`
        : card.coverage
          ? `<p class="signal-source-coverage">Passagedekking volgens extractie: ${escapeHtml(signalEnumLabel(coverageStateLabels, card.coverage.provided_passages || card.coverage.status) || 'onbekend')}. De afzonderlijke leesstatus van passages is niet opgeslagen.</p>`
          : '<p class="signal-source-coverage">Passagedekking onbekend. De kaart bevat geen leesregistratie.</p>';
      const sourceAssessmentMarkup = card.source_assessment || (reviewCorrection?.field === 'source_assessment' && reviewCorrection.value)
        ? `<section class="signal-fact"><h3>Bronsoort en inhoud</h3><p>Documentsoort: ${escapeHtml(sourceDocumentTypeLabels[sourceAssessment.document_type?.value] || 'onbekend')} · ${escapeHtml(sourceReviewStatus)}</p><p>Inhoud: ${escapeHtml((sourceAssessment.content_types || []).map(item => sourceContentTypeLabels[item.type] || 'onbekend').join(', ') || 'geen inhoudstype vastgesteld')}</p>${sourceSystemAdjustmentMarkup}${(sourceAssessment.original_sources || []).length ? `<p>Genoemde oorspronkelijke bronnen: ${escapeHtml(sourceAssessment.original_sources.map(item => `${item.name} (${sourceDocumentTypeLabels[item.type] || 'onbekend'})`).join('; '))}</p>` : '<p>Geen oorspronkelijke bron genoemd in de gelezen passages.</p>'}<p class="small muted">Bewijsverwijzingen: ${escapeHtml([...new Set([...(sourceAssessment.document_type?.evidence_refs || []), ...(sourceAssessment.content_types || []).flatMap(item => item.evidence_refs || []), ...(sourceAssessment.original_sources || []).flatMap(item => item.evidence_refs || [])])].join(', ') || 'geen')}</p></section>`
        : '<section class="signal-fact"><h3>Bronsoort en inhoud</h3><p>Onbekend. Deze oudere kaart bevat nog geen bronclassificatie.</p></section>';
      const glance = renderSignalGlance(card, passages);
      const documentTypeLabel = sourceDocumentTypeLabels[sourceAssessment.document_type?.value];
      const publishedAt = source.published_at ? new Date(source.published_at).toLocaleDateString('nl-NL', {day: 'numeric', month: 'long', year: 'numeric'}) : null;
      return `<article class="signal-card-detail">
        <header class="sc-head">
          <div class="signal-glance-meta">${glance.kicker}<span class="sc-meta-source">${source.url ? `<a href="${escapeHtml(source.url)}" target="_blank" rel="noopener">${escapeHtml(signalSource(card))}</a>` : escapeHtml(signalSource(card))}</span>${documentTypeLabel && documentTypeLabel !== 'onbekend' ? `<span>${escapeHtml(documentTypeLabel)}</span>` : ''}${publishedAt ? `<span>${escapeHtml(publishedAt)}</span>` : ''}</div>
          <h2 id="signal-drawer-title">${escapeHtml(signalCardTitle(card))}</h2>
          <div class="sc-tags" data-sc-tags></div>
        </header>
        ${glance.tldr}
        ${signalCardReviewNote(reviewRecord)}
        ${glance.tiles}
        <div class="sc-folds">
        <div data-relevance-slot></div>
        <details class="signal-fold signal-depth" aria-labelledby="signal-depth-title">
          <summary><span class="signal-fold-title" id="signal-depth-title">Uit de bron</span> <span class="sc-fold-hint">alle gebeurtenissen, uitspraken, passages en leesdekking</span></summary>
          <div class="signal-fold-body">
          ${source.url ? `<p class="small"><a href="${escapeHtml(source.url)}" target="_blank" rel="noopener">Originele bron ↗</a> · ${escapeHtml(signalCardDisplayStatus(card, reviewRecord))}</p>` : `<p class="small muted">${escapeHtml(signalCardDisplayStatus(card, reviewRecord))}</p>`}
          ${sourceAssessmentMarkup}
          ${summarySentenceMarkup ? `<details class="signal-fact"><summary>Bewijs bij de samenvatting</summary><ul>${summarySentenceMarkup}</ul></details>` : ''}
          ${subjectMarkup ? `<details class="signal-fact"><summary>Onderwerpen in de bron (${subjects.length})</summary><p class="small muted">AI haalt onderwerpen, technologie en toepassing uit de tekst van het artikel. Vaak in de taal van de bron.</p><ul class="signal-subject-list">${subjectMarkup}</ul></details>` : ''}
          <details id="signal-depth-events" class="signal-fact"><summary>Alle eventgegevens (${events.length})</summary>${events.length ? events.map((event, index) => renderSignalCardEvent(event, index, card)).join('') : '<p class="muted">Deze bron bevat volgens de extractie geen concrete gebeurtenis. Bronclaims en context blijven leesbaar.</p>'}</details>
          ${claimMarkup ? `<details id="signal-depth-claims" class="signal-fact"><summary>Bronuitspraken, voorwaarden en tegenargumenten (${claims.length})</summary><ul>${claimMarkup}</ul></details>` : ''}
          <details id="signal-depth-passages" class="signal-fact"><summary>Bronpassages en leesdekking</summary>${evidence.map(text => `<blockquote class="evidence-passage">${escapeHtml(text)}</blockquote>`).join('') || '<p>Geen kort, letterlijk citaat beschikbaar. Bekijk de oorspronkelijke bron.</p>'}${coverageMarkup}${sourcePassageDetails}</details>
          ${cardMissing.length ? `<details class="signal-fact"><summary>Onbekende of ontbrekende kaartinformatie (${cardMissing.length})</summary>${renderSignalCardMissing(card, cardMissing)}</details>` : ''}
          </div>
        </details>
        </div>
      </article>`;
    };
    const signalSource = card => {
      const publisher = valueOf(card.source?.publisher);
      if (publisher && publisher !== 'UNKNOWN') return publisher;
      try { return new URL(card.source?.url).hostname.replace(/^www\./, ''); } catch { return 'Bron onbekend'; }
    };
    const loadSignalCard = async runId => {
      const detail = document.getElementById('signal-card-detail');
      const requestVersion = ++signalCardCatalogState.requestVersion;
      // Herlaadt dezelfde kaart (bijvoorbeeld na een oordeel), houd dan open onderdelen open.
      const foldClasses = ['signal-relevance', 'signal-subfold', 'signal-depth'];
      // Twee snelle herlaadacties na elkaar: lees de stand alleen van een geladen kaart, anders de vorige stand.
      if (detail.dataset.runId !== String(runId)) signalCardCatalogState.keepOpen = [];
      else if (detail.querySelector('.signal-card-detail')) signalCardCatalogState.keepOpen = foldClasses.filter(name => detail.querySelector(`details.${name}`)?.open);
      const keepOpen = signalCardCatalogState.keepOpen || [];
      detail.dataset.runId = String(runId);
      detail.innerHTML = '<div class="detail-empty"><div><h2>Kaart laden</h2><p>De opgeslagen bron en kaartinhoud worden gelezen. Dit start geen modelcall.</p></div></div>';
      try {
        const run = await api(`/api/research/signal-card-runs/${encodeURIComponent(runId)}`);
        if (requestVersion !== signalCardCatalogState.requestVersion) return;
        signalCardCatalogState.selectedRunId = runId;
        detail.innerHTML = renderSignalCardDetail(run);
        renderSignalCardCatalog();
        detail.querySelectorAll('[data-source-passage]').forEach(link => link.addEventListener('click', event => {
          event.preventDefault();
          const passage = detail.querySelector(`#signal-source-passage-${link.dataset.sourcePassage}`);
          if (!passage) return;
          for (let parent = passage.parentElement?.closest('details'); parent; parent = parent.parentElement?.closest('details')) parent.open = true;
          passage.focus({preventScroll: true});
          passage.scrollIntoView({block: 'center', behavior: 'smooth'});
        }));
        detail.querySelectorAll('[data-signal-depth]').forEach(link => link.addEventListener('click', event => {
          event.preventDefault();
          const target = detail.querySelector(`#${link.dataset.signalDepth}`);
          if (!target) return;
          target.open = true;
          target.scrollIntoView({block: 'start', behavior: 'smooth'});
        }));
        detail.querySelectorAll('[data-inline-review-type="event_mention"]').forEach(button => button.addEventListener('click', () => {
          const mount = button.parentElement?.querySelector('.inline-review-mount');
          if (mount) openInlineReview('event_mention', button.dataset.inlineReviewId, mount);
        }));
        const feedItem = feedItemFor(runId);
        const relevanceSlot = detail.querySelector('[data-relevance-slot]');
        if (relevanceSlot && feedItem) relevanceSlot.innerHTML = feedRelevanceMarkup(feedItem);
        const tags = detail.querySelector('[data-sc-tags]');
        if (tags && feedItem) tags.innerHTML = feedHeaderTags(feedItem);
        keepOpen.forEach(name => { const fold = detail.querySelector(`details.${name}`); if (fold) fold.open = true; });
        // Geen gegenereerde titel en geen brontitel op de kaart: gebruik de titel uit de lijst.
        const heading = detail.querySelector('.signal-card-detail h2');
        if (heading && feedItem?.title && ['UNKNOWN', ''].includes(heading.textContent.trim())) heading.textContent = cleanSignalTitle(feedItem.title);
        if (typeof mountTriagePanel === 'function') mountTriagePanel(detail, runId);
      } catch (error) { detail.innerHTML = `<div class="detail-empty"><div><h2>Kaart niet geladen</h2><p class="error">${escapeHtml(error.message)}</p><p>Ververs de kaarten en probeer opnieuw.</p></div></div>`; }
    };
    /* Signalenlijst: verwerkte signalen per periode, standaard op binnenkomst.
       Filteren gebeurt op de server, zonder grens van 100 kaarten. Openen en
       filteren starten geen modelaanroep. */
    const feedOutcomeLabels = {haakt_aan: 'Relevant', onvoldoende_informatie: 'Twijfel', geen_aansluiting_aangetoond: 'Niet relevant', niet_getrieerd: 'Nog toetsen'};
    // Standaard toont de lijst wat nog aandacht vraagt: relevant, twijfel en nog toetsen. Niet relevant staat uit.
    const FEED_DEFAULT_OUTCOMES = ['haakt_aan', 'onvoldoende_informatie', 'niet_getrieerd'];
    const FEED_OUTCOME_KEYS = ['haakt_aan', 'onvoldoende_informatie', 'geen_aansluiting_aangetoond', 'niet_getrieerd'];
    const feedCategoryLabels = {vakmedia: 'vakmedia', wetenschap: 'wetenschap', ecosysteem_nl_eu: 'ecosysteem', markt: 'markt', beleid: 'beleid', onbekend: 'soort onbekend'};
    const feedState = {items: [], extras: [], total: 0, counts: null, offset: 0, pageSize: 50, outcomes: new Set(FEED_DEFAULT_OUTCOMES), outcomeTouched: false, openRunId: null, catalog: null, opgave: null, deelopgave: null, opgaveCounts: {}, opgaveAlle: 0};
    const feedLocalDate = value => `${value.getFullYear()}-${String(value.getMonth() + 1).padStart(2, '0')}-${String(value.getDate()).padStart(2, '0')}`;
    const feedShortDate = value => value ? new Date(value).toLocaleDateString('nl-NL', {day: 'numeric', month: 'short'}) : '–';
    const feedPeriod = () => {
      const choice = document.getElementById('feed-period').value;
      const today = new Date();
      const start = new Date(today);
      let end = new Date(today);
      if (choice === 'all') return {label: 'Alle perioden'};
      if (choice === 'custom') {
        const from = document.getElementById('feed-from').value || null;
        const to = document.getElementById('feed-to').value || null;
        return {date_from: from, date_to: to, label: `${from || 'begin'} tot en met ${to || 'vandaag'}`};
      }
      if (choice === 'week' || choice === 'last-week') {
        start.setDate(today.getDate() - ((today.getDay() + 6) % 7));
        if (choice === 'last-week') { start.setDate(start.getDate() - 7); end = new Date(start); end.setDate(start.getDate() + 6); }
      } else {
        start.setDate(today.getDate() - Number(choice) + 1);
      }
      return {date_from: feedLocalDate(start), date_to: feedLocalDate(end), label: `${start.toLocaleDateString('nl-NL', {day: 'numeric', month: 'long'})} tot en met ${end.toLocaleDateString('nl-NL', {day: 'numeric', month: 'long'})}`};
    };
    const feedCatalogName = id => [...(feedState.catalog?.catalog || []), ...(feedState.catalog?.opgaven || [])].find(item => item.id === id)?.name || id;
    const feedCatalogLabel = (lijst, id) => (feedState.catalog?.[lijst] || []).find(item => item.id === id)?.naam || id;
    const feedLoadCatalog = async () => {
      if (feedState.catalog) return feedState.catalog;
      try { feedState.catalog = await api('/api/research/signal-triage/catalog'); } catch { feedState.catalog = {catalog: []}; }
      const opties = items => items.map(item => `<option value="${escapeHtml(item.id)}">${escapeHtml(item.name)}</option>`).join('');
      const mechanisme = document.getElementById('signal-mechanisme');
      const mechanismen = feedState.catalog.catalog.filter(item => item.kind === 'mechanisme');
      mechanisme.innerHTML = mechanisme.options[0].outerHTML + opties(mechanismen);
      // De triage v2 stelt geen mechanismevragen; zonder opties heeft het filter geen zin.
      mechanisme.closest('label').style.display = mechanismen.length ? '' : 'none';
      return feedState.catalog;
    };
    const feedParams = (outcome, offset) => {
      const period = feedPeriod();
      const params = new URLSearchParams({basis: document.getElementById('feed-basis').value, sort: document.getElementById('signal-sort').value, limit: String(feedState.pageSize), offset: String(offset)});
      if (period.date_from) params.set('date_from', period.date_from);
      if (period.date_to) params.set('date_to', period.date_to);
      if (outcome) params.set('outcome', outcome);
      const opgave = feedState.deelopgave || feedState.opgave;
      if (opgave) params.set('opgave', opgave);
      for (const [key, id] of [['mechanisme', 'signal-mechanisme'], ['region', 'signal-region'], ['topic', 'signal-topic'], ['source', 'signal-source'], ['q', 'signal-search']]) {
        const value = document.getElementById(id).value.trim();
        if (value) params.set(key, value);
      }
      return {params, period};
    };
    const feedStateItem = item => ({
      run_id: item.run_id, source_version_id: item.source_version_id, triage: item.triage, relevance_status: item.triage?.outcome,
      card: {signal_card_id: item.signal_card_id},
      current_input: {signal_card_id: item.signal_card_id, title: {value: item.title}, summary: {value: item.summary}, source: {url: item.url, published_at: item.published_at, publisher: item.publisher}},
    });
    const feedFillSelect = (id, facets) => {
      const select = document.getElementById(id);
      const current = select.value;
      const values = facets.map(facet => facet.value);
      if (current && !values.includes(current)) values.unshift(current);
      select.innerHTML = select.options[0].outerHTML + values.map(value => `<option value="${escapeHtml(value)}">${escapeHtml(value)}${facets.find(f => f.value === value) ? ` (${facets.find(f => f.value === value).count})` : ''}</option>`).join('');
      select.value = current;
    };
    // De opgave van de poort eerst, dan de deelopgaven; met naam, de code (LV-01, VT-EIWIT) staat alleen in de tooltip.
    const feedOpgaveChips = (ids, human) => ids.slice(0, 3).map(id => `<span class="opgave-chip" title="${escapeHtml(id)}">${escapeHtml(feedCatalogName(id))}</span>`).join('') + (human ? '<span class="chain-who mens">Mens</span>' : '');
    // Innovatie: wat Jev aan de poort koos uit de lijst van het domein, met het type in de tooltip.
    const feedInnovatieChips = ids => ids.map(id => (feedState.catalog?.innovaties || []).find(i => i.id === id)).filter(Boolean)
      .map(i => `<span class="opgave-chip innovatie-chip" data-innovatie="${escapeHtml(i.id)}" title="${escapeHtml(feedCatalogLabel('innovatietypen', i.type))} (Jev)">${escapeHtml(i.naam)}</span>`).join('');
    // Regio: vaste regel op de kaart (vestiging, locatie, gebied, Nederlandse betrokkenheid). Geen AI.
    const feedRegionChip = (region, {long = false} = {}) => {
      if (!region || region.scope === 'onbekend') return long ? `<span class="region-chip onbekend" title="${escapeHtml(region?.basis || 'Regio onbekend')}">Regio onbekend</span>` : '<span class="small muted" title="De kaart noemt geen vestiging, locatie of gebied.">–</span>';
      const more = (region.countries || []).filter(name => name !== region.label);
      const scope = region.scope === 'nl' || long ? '' : `<small>${escapeHtml(region.scope_label)}</small>`;
      return `<span class="region-chip ${escapeHtml(region.scope)}" title="${escapeHtml([region.basis, more.length ? `Ook genoemd: ${more.join(', ')}` : ''].filter(Boolean).join(' '))}">${escapeHtml(region.label)}${long && more.length ? ` <em>+ ${escapeHtml(more.slice(0, 2).join(', '))}</em>` : ''}${scope}</span>`;
    };
    // Hetzelfde nieuws uit andere bronnen staat onder het hoofdsignaal en telt als één.
    const feedAlsoReported = item => {
      const others = item.related || [];
      if (!others.length) return '';
      const names = [...new Set(others.map(r => r.feed_name || r.publisher).filter(Boolean))];
      return `<span class="feed-also" title="${escapeHtml(others.map(r => `${r.title} (${r.relation_label})`).join('\n'))}">Ook gemeld door ${escapeHtml(names.join(', ') || `${others.length} andere bron${others.length === 1 ? '' : 'nen'}`)}</span>`;
    };
    const feedRow = item => {
      const triage = item.triage || {};
      const outcome = triage.outcome || 'niet_getrieerd';
      const open = feedState.openRunId === item.run_id;
      const basisDate = document.getElementById('feed-basis').value === 'published' ? item.published_at : item.arrived_at;
      const summary = item.summary && item.summary !== item.title ? item.summary : '';
      return `<li class="feed-row ${escapeHtml(outcome)} region-${escapeHtml(item.region?.scope || 'onbekend')}${open ? ' selected' : ''}" data-feed-run="${escapeHtml(item.run_id)}" data-feed-related="${(item.related || []).length}">
        <button type="button" class="feed-toggle" aria-haspopup="dialog" aria-expanded="${open}" data-signal-card-run="${escapeHtml(item.run_id)}">
          <span class="feed-date">${escapeHtml(feedShortDate(basisDate))}</span>
          <span class="feed-main"><span class="feed-title">${escapeHtml(item.title)}</span>${summary ? `<span class="feed-summary">${escapeHtml(summary)}</span>` : ''}${feedAlsoReported(item)}</span>
          <span class="feed-region">${feedRegionChip(item.region)}</span>
          <span class="feed-source">${escapeHtml(item.feed_name || item.publisher)}<small>${escapeHtml(feedCategoryLabels[item.category] || item.publisher || '')}</small></span>
          <span class="feed-outcome"><span class="triage-badge ${escapeHtml(outcome)}">${escapeHtml(feedOutcomeLabels[outcome] || outcome)}</span>${triage.source === 'mens' ? '<span class="chain-who mens">Mens</span>' : ''}</span>
        </button>
      </li>`;
    };
    const feedReason = triage => {
      const result = triage.model?.result || {};
      if (triage.source === 'mens') return `Menselijk oordeel${triage.review?.note ? `: ${triage.review.note}` : ''}.`;
      if (triage.outcome === 'haakt_aan') return `${result.reason || 'Relevant volgens Jev.'} Dit is geen bewezen effect.`;
      if (triage.outcome === 'onvoldoende_informatie') return (result.uncertain_ids || []).length ? `Twijfel bij ${(result.uncertain_ids || []).slice(0, 3).map(id => `${id} ${feedCatalogName(id)}`).join(', ')}.` : (result.reason || 'De informatie is onvoldoende.');
      if (triage.outcome === 'geen_aansluiting_aangetoond') return result.reason || 'Jev ziet geen aansluiting. Dit is geen bewijs van irrelevantie.';
      return 'Nog geen triage. Start "Prioriteer nieuwe signalen" of beoordeel zelf.';
    };
    // Kop van de kaart: regio, uitkomst van de triage en de opgaven met naam.
    const feedHeaderTags = item => {
      const triage = item.triage || {};
      const outcome = triage.outcome || 'niet_getrieerd';
      const who = triage.source === 'mens' ? '<span class="chain-who mens">Mens</span>' : outcome === 'niet_getrieerd' ? '' : '<span class="chain-who ai">AI (Jev)</span>';
      return `${feedRegionChip(item.region, {long: true})}<span class="sc-tag-sep" aria-hidden="true"></span><span class="triage-badge ${escapeHtml(outcome)}">${escapeHtml(feedOutcomeLabels[outcome] || outcome)}</span>${feedOpgaveChips([...(triage.opgaven || []), ...(triage.matched_ids || [])], false)}${feedInnovatieChips(triage.innovatie || [])}${who}`;
    };
    // Waarom dit oordeel: reden, opgaven en deelopgaven, en de keuzes van Jev (soort, innovatietype, fase). Ingeklapt; het oordeel zelf staat onderaan het paneel.
    const feedRelevanceMarkup = item => {
      const triage = item.triage || {};
      const outcome = triage.outcome || 'niet_getrieerd';
      const result = triage.model?.result || {};
      const keuze = result.innovatie || {};
      // Een naam uit de lijst, of de tekst van de kaart bij "nieuw" en "geen".
      const innovatie = [...(keuze.gekozen || []).map(id => feedCatalogLabel('innovaties', id)), feedState.catalog?.innovatie_keuzes?.[keuze.label]].filter(Boolean).join(' · ');
      const answers = [['Soort', feedCatalogLabel('soort', result.soort?.label)], ['Innovatietype', feedCatalogLabel('innovatietypen', keuze.type?.label)],
        ['Innovatie', innovatie], ['Fase', result.fase?.label]].filter(([, label]) => label);
      const weakTag = triage.source !== 'mens' && result.tag_basis === 'hoogste_kans';
      const ids = [...(triage.opgaven || []), ...(triage.matched_ids || [])];
      return `<details class="signal-fold signal-relevance"><summary><span class="signal-fold-title">Waarom ${escapeHtml((feedOutcomeLabels[outcome] || outcome).toLowerCase())}?</span> <span class="sc-fold-hint">${escapeHtml(compactText(feedReason(triage), 110))}</span></summary>
        <div class="signal-fold-body">
          <p class="small"><strong>Waarom:</strong> ${escapeHtml(feedReason(triage))}</p>
          ${ids.length ? `<ul class="feed-why">${ids.map(id => `<li><span class="opgave-chip" title="${escapeHtml(id)}">${escapeHtml(feedCatalogName(id))}</span></li>`).join('')}${weakTag ? '<li class="small muted">Geen opgave duidelijk geraakt; dit is de opgave met de hoogste kans.</li>' : ''}</ul>` : ''}
          ${answers.length ? `<ul class="feed-answers">${answers.map(([kop, label]) => `<li><span>${escapeHtml(kop)}</span><strong>${escapeHtml(label)}</strong></li>`).join('')}</ul>` : ''}
          <details class="signal-subfold"><summary>Details van Jev en codes aanpassen</summary><div data-triage-mount></div></details>
        </div></details>`;
    };
    const renderSignalFeed = () => {
      const list = document.getElementById('signal-card-catalog');
      const region = document.getElementById('signal-region');
      const regionName = region.value ? region.selectedOptions[0]?.textContent.replace(/\s*\(\d+\)$/, '') : '';
      list.innerHTML = feedState.items.map(feedRow).join('') || `<li class="feed-empty">${feedState.counts?.all
        ? `Geen signalen met uitkomst ${escapeHtml([...feedState.outcomes].map(key => `"${feedOutcomeLabels[key]}"`).join(', ') || '"Alle"')} in deze periode. Kies een andere uitkomst hierboven.`
        : feedState.opgave ? 'Geen signalen bij deze opgave in deze periode. Kies "Alle" bij Opgave of een langere periode.'
        : regionName ? `Geen signalen uit regio "${escapeHtml(regionName)}" in deze periode. Kies "Alle regio's" of een langere periode.` : 'Geen verwerkte signalen in deze periode. Kies een langere periode of "Alle perioden".'}</li>`;
      document.getElementById('signal-filter-count').textContent = `${feedState.items.length} van ${feedState.total} nieuwsfeiten getoond${feedState.signalen > feedState.total ? ` (${feedState.signalen} signalen; hetzelfde nieuws uit meer bronnen telt als één)` : ''}`;
      document.getElementById('feed-more').hidden = feedState.items.length >= feedState.total;
      if (typeof updateSignalDrawerNav === 'function') updateSignalDrawerNav();
    };
    const renderFeedChips = () => {
      const counts = feedState.counts || {};
      // Meerdere uitkomsten tegelijk: iedere knop zet een uitkomst aan of uit. "Alle" toont alles.
      const all = !feedState.outcomes.size || feedState.outcomes.size === FEED_OUTCOME_KEYS.length;
      document.getElementById('triage-chips').innerHTML = `<div class="feed-chips">${FEED_OUTCOME_KEYS.map(key => { const on = all || feedState.outcomes.has(key); return `<button type="button" class="triage-chip ${key}${on ? ' active' : ''}" data-feed-outcome="${key}" aria-pressed="${on}"><strong>${counts[key] ?? 0}</strong> ${escapeHtml(feedOutcomeLabels[key])}</button>`; }).join('')}<button type="button" class="triage-chip${all ? ' active' : ''}" data-feed-outcome="" aria-pressed="${all}"><strong>${counts.all ?? 0}</strong> Alle</button></div>`;
    };
    const renderOpgaveFilter = () => {
      const transities = feedState.catalog?.opgavefilter || [];
      document.getElementById('opgave-filter').hidden = !transities.length;
      if (!transities.length) return;
      const counts = feedState.opgaveCounts;
      const gekozen = transities.flatMap(transitie => transitie.opgaven.map(opgave => ({...opgave, transitie}))).find(opgave => opgave.id === feedState.opgave);
      const deel = gekozen?.deelopgaven.find(item => item.id === feedState.deelopgave);
      // Een gekozen knop blijft bruikbaar bij 0, zodat de keuze ongedaan te maken is na een andere periode.
      const knop = (soort, id, label, n, gedrukt, transitie) => `<button type="button" class="opgave-knop" data-${soort}="${escapeHtml(id)}" aria-pressed="${gedrukt}"${transitie ? ` title="${escapeHtml(transitie.naam)}"` : ''}${n || gedrukt ? '' : ' disabled'}>${transitie ? '<span class="opgave-stip" aria-hidden="true"></span>' : ''}${label} <span class="opgave-n">${n}</span></button>`;
      const opgaveKnop = (opgave, transitie) => knop('opgave', opgave.id, escapeHtml(opgave.naam), counts[opgave.id] || 0, opgave.id === feedState.opgave, transitie);
      const rij = (label, knoppen, klasse = '') => `<div class="opgave-rij${klasse}" role="group" aria-label="${label}"><span class="opgave-rij-label" aria-hidden="true">${label}</span>${knoppen.join('')}</div>`;
      const [eigen, ...elders] = transities;
      document.getElementById('opgave-rij').innerHTML = rij('Opgave', [knop('opgave', '', 'Alle', feedState.opgaveAlle, !feedState.opgave), ...eigen.opgaven.map(opgave => opgaveKnop(opgave)),
        ...elders.map(transitie => `<span class="opgave-elders">${transitie.opgaven.map(opgave => opgaveKnop(opgave, transitie)).join('')}</span>`)]);
      const stappen = gekozen ? [`<button type="button" data-opgave="" title="Toon alle opgaven">${escapeHtml(gekozen.transitie.naam)}</button>`, escapeHtml(gekozen.naam), ...(deel ? [escapeHtml(deel.naam)] : [])] : [];
      document.getElementById('opgave-pad').innerHTML = stappen.map((stap, index) => `<li${index === stappen.length - 1 ? ' aria-current="true"' : ''}>${stap}</li>`).join('');
      document.querySelector('#opgave-filter .opgave-pad').hidden = !gekozen;
      document.getElementById('opgave-deel').innerHTML = gekozen?.deelopgaven.length > 1
        ? rij('Deelopgave', [knop('deelopgave', '', 'Alle', counts[gekozen.id] || 0, !deel),
          ...gekozen.deelopgaven.map(item => knop('deelopgave', item.id, escapeHtml(item.naam), counts[item.id] || 0, item.id === feedState.deelopgave))], ' opgave-deel')
        : '';
    };
    const renderSignalCardCatalog = () => {
      document.querySelectorAll('#signal-card-catalog .feed-row').forEach(row => {
        const open = row.dataset.feedRun === String(feedState.openRunId);
        row.classList.toggle('selected', open);
        row.querySelector('.feed-toggle')?.setAttribute('aria-expanded', String(open));
      });
    };
    // Alleen de laatst gestarte lading tekent de lijst. Een oudere lading die later terugkomt, zou een geopend signaal weer sluiten.
    let feedLoadSeq = 0;
    // De kaart kan ook openen vanuit de briefing of een ontwikkeling. Zulke signalen staan niet altijd in de lijst; bewaar ze apart.
    const feedSyncCards = () => { signalCardCatalogState.cards = [...feedState.items, ...feedState.extras.filter(extra => !feedState.items.some(item => item.run_id === extra.run_id))].map(feedStateItem); };
    const feedItemFor = runId => feedState.items.find(entry => String(entry.run_id) === String(runId)) || feedState.extras.find(entry => String(entry.run_id) === String(runId));
    const feedFillRegions = regions => {
      const select = document.getElementById('signal-region');
      const current = select.value;
      // Nederland blijft de standaardkeuze, ook na "Wis filters".
      select.innerHTML = select.options[0].outerHTML + regions.map(region => `<option value="${escapeHtml(region.value)}"${region.value === 'nl' ? ' selected' : ''}>${escapeHtml(region.label)} (${region.count})</option>`).join('');
      select.value = current;
    };
    const loadSignalCardCatalog = async ({append = false} = {}) => {
      const seq = ++feedLoadSeq;
      const status = document.getElementById('signal-card-catalog-status');
      const button = document.getElementById('refresh-signal-cards');
      status.className = 'status-line';
      status.textContent = 'Signalen laden. Dit start geen modelaanroep.';
      button.disabled = true;
      try {
        // Catalogus en lijst zijn onafhankelijk: haal ze tegelijk op. Achter elkaar kost het een extra heen-en-weer naar de VPS.
        const offset = append ? feedState.items.length : 0;
        let {params} = feedParams([...feedState.outcomes].join(','), offset);
        let [, data] = await Promise.all([feedLoadCatalog(), api(`/api/research/signal-feed?${params}`)]);
        if (!append && !feedState.outcomeTouched && feedState.outcomes.size && ![...feedState.outcomes].some(key => data.counts[key]) && data.counts.all) {
          feedState.outcomes = new Set();
          ({params} = feedParams('', 0));
          data = await api(`/api/research/signal-feed?${params}`);
        }
        if (seq !== feedLoadSeq) return;
        feedState.items = append ? feedState.items.concat(data.items) : data.items;
        feedState.total = data.total;
        feedState.signalen = data.signalen;
        feedState.counts = data.counts;
        feedState.opgaveCounts = data.facets.opgaven;
        feedState.opgaveAlle = data.facets.opgaven_alle;
        feedSyncCards();
        feedFillSelect('signal-topic', data.facets.topics);
        feedFillSelect('signal-source', data.facets.sources);
        feedFillRegions(data.facets.regions || []);
        renderOpgaveFilter();
        renderFeedChips();
        renderSignalFeed();
        if (!append) loadDailyIntake();
        status.textContent = '';
      } catch (error) {
        if (seq !== feedLoadSeq) return;
        status.className = 'status-line error';
        status.textContent = error.message;
        document.getElementById('signal-card-catalog').innerHTML = '<li class="feed-empty">De signalen zijn nu niet beschikbaar. Probeer later opnieuw.</li>';
      } finally { if (seq === feedLoadSeq) button.disabled = false; }
    };
    let feedLiveTimer = null;
    const FEED_REFRESH_MS = 10 * 60 * 1000;
    const startFeedLive = enabled => {
      clearInterval(feedLiveTimer);
      // Ververs elke 10 minuten (besluit productontwerper), en nooit terwijl een lading nog loopt.
      feedLiveTimer = enabled ? setInterval(() => {
        if (document.body.dataset.view !== 'cards' || document.hidden) return;
        if (document.getElementById('refresh-signal-cards').disabled) return;
        loadSignalCardCatalog();
      }, FEED_REFRESH_MS) : null;
    };
    /* Signaalpaneel: de signaalkaart is een los object naast de pagina. Het opent vanuit de lijst, de briefing,
       Te beoordelen en Ontwikkelingen, zonder van pagina te wisselen. Vorige en volgende volgen de lijst
       waaruit het signaal is geopend. Openen start geen modelaanroep. */
    const drawer = document.getElementById('signal-drawer');
    const drawerState = {runId: null, cardId: null, sequence: null, index: -1, lastFocus: null};
    const drawerSequence = () => drawerState.sequence || feedState.items.map(item => ({runId: item.run_id, cardId: item.signal_card_id}));
    const drawerResolve = async entry => {
      if (entry.runId) return feedItemFor(entry.runId) || null;
      let item = feedState.items.find(candidate => candidate.signal_card_id === entry.cardId) || feedState.extras.find(candidate => candidate.signal_card_id === entry.cardId);
      if (!item) {
        const data = await api(`/api/research/signal-feed?signal_card_id=${encodeURIComponent(entry.cardId)}`);
        item = data.items[0];
        if (!item) return null;
        feedState.extras.push(item);
        feedSyncCards();
      }
      return item;
    };
    const updateSignalDrawerNav = () => {
      if (drawer.hidden) return;
      const list = drawerSequence();
      const index = list.findIndex(entry => (entry.runId && entry.runId === drawerState.runId) || (entry.cardId && entry.cardId === drawerState.cardId));
      drawerState.index = index;
      const total = drawerState.sequence ? list.length : feedState.total;
      drawer.querySelector('[data-drawer-pos]').textContent = index >= 0 ? `Signaal ${index + 1} van ${total}` : 'Signaal';
      drawer.querySelector('[data-drawer-prev]').disabled = index <= 0;
      drawer.querySelector('[data-drawer-next]').disabled = index < 0 || (index >= list.length - 1 && (drawerState.sequence || feedState.items.length >= feedState.total));
      renderSignalCardCatalog();
    };
    const drawerVerdict = item => {
      const triage = item?.triage || {};
      const outcome = triage.outcome || 'niet_getrieerd';
      const ids = triage.matched_ids || [];
      const human = triage.source === 'mens' ? outcome : null;
      const agreeTitle = outcome === 'niet_getrieerd' ? 'Er is nog geen AI-uitkomst om mee eens te zijn.' : `Eens met: ${feedOutcomeLabels[outcome] || outcome}`;
      drawer.querySelector('[data-drawer-verdict]').innerHTML = `<span class="drawer-verdict-label">Uw oordeel</span>
        <button type="button" class="verdict-button agree" data-feed-label="agree" title="${escapeHtml(agreeTitle)}" ${outcome === 'niet_getrieerd' || (outcome === 'haakt_aan' && !ids.length) || human ? 'disabled' : ''}>Klopt</button>
        <button type="button" class="verdict-button" data-feed-label="geen_aansluiting_aangetoond" aria-pressed="${human === 'geen_aansluiting_aangetoond'}">Niet relevant</button>
        <button type="button" class="verdict-button" data-feed-label="onvoldoende_informatie" aria-pressed="${human === 'onvoldoende_informatie'}">Twijfel</button>
        <span class="drawer-verdict-status small" data-feed-label-status role="status">${human ? 'Uw oordeel staat vast. Kies opnieuw om het te wijzigen.' : ''}</span>`;
    };
    const openSignalDrawer = async ({runId = null, cardId = null, sequence = undefined} = {}) => {
      if (sequence !== undefined) drawerState.sequence = sequence;
      const item = await drawerResolve({runId, cardId});
      if (!item) return;
      const wasHidden = drawer.hidden;
      if (wasHidden) drawerState.lastFocus = document.activeElement;
      Object.assign(drawerState, {runId: item.run_id, cardId: item.signal_card_id});
      feedState.openRunId = item.run_id;
      drawer.hidden = false;
      document.body.classList.add('drawer-open');
      drawer.querySelector('[data-drawer-source]').innerHTML = item.url ? `<a href="${escapeHtml(item.url)}" target="_blank" rel="noopener noreferrer">Artikel ↗</a>` : '';
      drawerVerdict(item);
      updateSignalDrawerNav();
      if (document.body.dataset.view === 'cards' && location.pathname !== signalPageHref(item.signal_card_id)) history.replaceState(null, '', signalPageHref(item.signal_card_id));
      drawer.querySelector('.drawer-scroll').scrollTop = 0;
      if (wasHidden) drawer.querySelector('[data-drawer-close]').focus({preventScroll: true});
      await loadSignalCard(item.run_id);
      document.querySelector(`#signal-card-catalog [data-feed-run="${CSS.escape(item.run_id)}"]`)?.scrollIntoView({block: 'nearest'});
    };
    const closeSignalDrawer = ({keepHash = false} = {}) => {
      if (drawer.hidden) return;
      drawer.hidden = true;
      document.body.classList.remove('drawer-open');
      Object.assign(drawerState, {runId: null, cardId: null, sequence: null, index: -1});
      feedState.openRunId = null;
      signalCardCatalogState.selectedRunId = null;
      renderSignalCardCatalog();
      if (!keepHash && location.pathname.startsWith('/signalen/')) history.replaceState(null, '', '/signalen');
      if (!keepHash) drawerState.lastFocus?.focus?.({preventScroll: true});
    };
    const stepSignalDrawer = async step => {
      let list = drawerSequence();
      const target = drawerState.index + step;
      // Aan het eind van de geladen lijst: laad de volgende rij signalen en ga door.
      if (!drawerState.sequence && target >= list.length && feedState.items.length < feedState.total) {
        await loadSignalCardCatalog({append: true});
        list = drawerSequence();
      }
      const entry = list[target];
      if (entry) await openSignalDrawer(entry);
    };
    window.openSignalDrawer = openSignalDrawer;
    window.closeSignalDrawer = closeSignalDrawer;
    drawer.addEventListener('click', event => {
      if (event.target.closest('[data-drawer-close]')) { closeSignalDrawer(); return; }
      if (event.target.closest('[data-drawer-prev]')) { stepSignalDrawer(-1); return; }
      if (event.target.closest('[data-drawer-next]')) { stepSignalDrawer(1); return; }
      const copy = event.target.closest('[data-drawer-copy]');
      if (copy && drawerState.cardId) {
        const link = `${location.origin}${signalPageHref(drawerState.cardId)}`;
        const done = () => { copy.textContent = 'Link gekopieerd'; setTimeout(() => { copy.textContent = 'Kopieer link'; }, 1800); };
        navigator.clipboard?.writeText(link).then(done, () => window.prompt('Kopieer de link naar dit signaal:', link));
        return;
      }
      const label = event.target.closest('[data-feed-label]');
      if (label) feedSaveLabel(label, label.dataset.feedLabel);
    });
    document.addEventListener('keydown', event => {
      if (drawer.hidden || event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey) return;
      if (event.target.closest?.('input, textarea, select, [contenteditable="true"]')) return;
      if (event.key === 'Escape') { closeSignalDrawer(); return; }
      if (event.key === 'ArrowRight' || event.key === 'j') { event.preventDefault(); stepSignalDrawer(1); }
      if (event.key === 'ArrowLeft' || event.key === 'k') { event.preventDefault(); stepSignalDrawer(-1); }
    });
    // Een signaallink elders in de radar opent het paneel op de huidige pagina. Ctrl-klik of middenklik opent nog steeds een nieuw tabblad.
    document.addEventListener('click', event => {
      const link = event.target.closest?.('a[href^="/signalen/"]');
      if (!link || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || link.closest('#signal-drawer .signal-depth')) return;
      const signalId = a => decodeURIComponent(a.getAttribute('href').slice('/signalen/'.length));
      const cardId = signalId(link);
      if (!cardId) return;
      event.preventDefault();
      const scope = link.closest('.doc-page, .report-page, [data-route], .dev-signals, .pl-group, #signal-drawer') || document.body;
      const ids = [...new Set([...scope.querySelectorAll('a[href^="/signalen/"]')].map(signalId).filter(Boolean))];
      openSignalDrawer({cardId, sequence: ids.map(id => ({cardId: id}))}).catch(error => { console.warn(error); });
    });
    // Een klik op een rij opent altijd die kaart. Sluiten gaat met × of Esc.
    const feedToggle = runId => openSignalDrawer({runId, sequence: null});
    const feedSaveLabel = async (button, choice) => {
      const item = feedItemFor(drawerState.runId);
      const status = drawer.querySelector('[data-feed-label-status]');
      if (!item) return;
      const triage = item.triage || {};
      const outcome = choice === 'agree' ? triage.outcome : choice;
      const ids = outcome === 'geen_aansluiting_aangetoond' ? [] : (triage.matched_ids || []);
      if (outcome === 'haakt_aan' && !ids.length) { status.textContent = 'Kies eerst opgaven via "Details van Jev en codes aanpassen".'; return; }
      drawer.querySelectorAll('[data-feed-label]').forEach(other => { other.disabled = true; });
      status.textContent = 'Opslaan...';
      try {
        await api('/api/research/signal-triage/labels', {signal_card_id: item.signal_card_id, label_kind: 'review', outcome, context_ids: ids, note: ''});
        await loadSignalCardCatalog();
        const fresh = await api(`/api/research/signal-feed?signal_card_id=${encodeURIComponent(item.signal_card_id)}`);
        if (fresh.items[0]) {
          feedState.extras = feedState.extras.filter(extra => extra.run_id !== fresh.items[0].run_id).concat(feedState.items.some(entry => entry.run_id === fresh.items[0].run_id) ? [] : [fresh.items[0]]);
          const index = feedState.items.findIndex(entry => entry.run_id === fresh.items[0].run_id);
          if (index >= 0) feedState.items[index] = fresh.items[0];
          feedSyncCards();
        }
        if (drawerState.runId !== item.run_id) return;
        await openSignalDrawer({runId: item.run_id});
        drawer.querySelector('[data-feed-label-status]').textContent = 'Opgeslagen als nieuwe versie. Het AI-voorstel blijft bewaard.';
      } catch (error) {
        status.textContent = error.message;
        drawer.querySelectorAll('[data-feed-label]').forEach(other => { other.disabled = false; });
      }
    };
    /* Dagelijkse verwerking: nieuwe bronnen binnen scope → signaalkaart → triage. */
    const dailyStatusLabels = {running: 'bezig', succeeded: 'klaar', partial: 'deels klaar', budget_stop: 'gestopt: budget op', limit_reached: 'daggrens bereikt', nothing_new: 'niets nieuws', failed: 'mislukt'};
    const loadDailyIntake = async () => {
      const box = document.getElementById('daily-intake-status');
      if (!box) return null;
      try {
        const data = await api('/api/research/daily-intake');
        const last = data.runs[0];
        const lastText = last ? ` · laatste run ${new Date(last.started_at).toLocaleString('nl-NL', {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'})} ${last.trigger === 'auto' ? 'automatisch' : 'handmatig'}: ${last.carded.length} kaarten, ${last.triaged.length} beoordeeld${last.failed.length ? `, ${last.failed.length} mislukt` : ''} (${dailyStatusLabels[last.status] || last.status})` : ' · nog geen run';
        const old = data.skipped?.too_old || 0;
        const noText = data.skipped?.no_full_text || 0;
        box.textContent = `Verwerking vandaag ${data.used_today}/${data.limit} · ${data.pending} wachten${old ? ` · ${old} ouder dan ${data.max_age_days} dagen niet automatisch` : ''}${noText ? ` · ${noText} zonder genoeg tekst overgeslagen` : ''}${lastText}${data.triage_configured ? '' : ' · triage uit: Jev niet ingesteld'}`;
        box.title = `${data.auto ? 'Start automatisch na iedere bronsynchronisatie. ' : ''}Daggrens ${data.limit} bronnen, nieuwste publicatie eerst. Alleen artikelen die in de laatste ${data.max_age_days} dagen zijn gepubliceerd; oudere kan de bronupdate op Beheer nog verwerken. Nieuwe bronnen binnen scope krijgen een signaalkaart en een triage; ontwikkelingen vormen blijft handmatig.`;
        // Ook na de daggrens blijft de knop bruikbaar: de run beoordeelt dan alleen kaarten opnieuw.
        document.getElementById('daily-intake-start').disabled = data.running;
        return data;
      } catch (error) { box.textContent = error.message; return null; }
    };
    document.getElementById('daily-intake-start').addEventListener('click', async event => {
      const button = event.target;
      const box = document.getElementById('daily-intake-status');
      button.disabled = true;
      box.textContent = 'Verwerking starten...';
      try {
        const started = await api('/api/research/daily-intake', {});
        if (started.status !== 'queued') { box.textContent = started.message || 'De verwerking is niet gestart.'; return; }
        await window.wachtOpTaak(api, started.job_id, ({progress: p}) => {
          box.textContent = `Bezig: ${p.done} van ${p.total}${p.failed ? ` · ${p.failed} mislukt` : ''}.`;
        });
        await loadSignalCardCatalog();
      } catch (error) {
        box.textContent = error.message;
        button.disabled = false;
      }
    });
    window.reloadSignalFeed = () => loadSignalCardCatalog();
    // Houd een open kaart zichtbaar na herladen, ook als hij buiten de gekozen uitkomst valt.
    window.keepSignalCardOpen = async cardId => {
      feedState.extras = feedState.extras.filter(extra => extra.signal_card_id !== cardId);
      const data = await api(`/api/research/signal-feed?signal_card_id=${encodeURIComponent(cardId)}`);
      const item = data.items[0];
      if (!item) return;
      const index = feedState.items.findIndex(entry => entry.run_id === item.run_id);
      if (index >= 0) feedState.items[index] = item; else feedState.extras.push(item);
      feedSyncCards();
      await openSignalDrawer({runId: item.run_id});
    };
    // Een gedeelde link (/signalen/<id>) opent Signalen over alle perioden, met het signaal in het paneel.
    window.openSignalCard = async cardId => {
      document.getElementById('feed-period').value = 'all';
      document.querySelectorAll('.feed-custom').forEach(el => { el.hidden = true; });
      document.getElementById('signal-filters').reset();
      document.getElementById('signal-region').value = '';
      feedState.outcomes = new Set();
      feedState.outcomeTouched = true;
      await loadSignalCardCatalog();
      await openSignalDrawer({cardId, sequence: null});
    };
    document.getElementById('signal-card-catalog').addEventListener('click', event => {
      const toggle = event.target.closest('.feed-toggle');
      if (toggle) feedToggle(toggle.dataset.signalCardRun);
    });
    document.getElementById('triage-chips').addEventListener('click', event => {
      const chip = event.target.closest('[data-feed-outcome]');
      if (!chip) return;
      const key = chip.dataset.feedOutcome;
      if (!key) feedState.outcomes = new Set();
      else {
        const next = new Set(feedState.outcomes.size ? feedState.outcomes : FEED_OUTCOME_KEYS);
        if (next.has(key)) next.delete(key); else next.add(key);
        feedState.outcomes = next;
      }
      feedState.outcomeTouched = true;
      // Toon de nieuwe keuze direct. Het laden van de lijst kan bij veel signalen enkele seconden duren.
      renderFeedChips();
      loadSignalCardCatalog();
    });
    let feedSearchTimer = null;
    document.getElementById('signal-filters').addEventListener('input', event => {
      clearTimeout(feedSearchTimer);
      feedSearchTimer = setTimeout(() => loadSignalCardCatalog(), event.target.id === 'signal-search' ? 350 : 0);
    });
    document.getElementById('opgave-filter').addEventListener('click', event => {
      const keuze = event.target.closest('[data-opgave], [data-deelopgave]');
      if (!keuze) return;
      if ('opgave' in keuze.dataset) {
        feedState.opgave = keuze.dataset.opgave || null;
        feedState.deelopgave = null;
      } else feedState.deelopgave = keuze.dataset.deelopgave || null;
      renderOpgaveFilter();
      loadSignalCardCatalog();
    });
    document.getElementById('signal-filters').addEventListener('reset', () => {
      feedState.opgave = null;
      feedState.deelopgave = null;
      setTimeout(() => loadSignalCardCatalog(), 0);
    });
    document.getElementById('feed-period').addEventListener('change', event => {
      document.querySelectorAll('.feed-custom').forEach(el => { el.hidden = event.target.value !== 'custom'; });
      loadSignalCardCatalog();
    });
    for (const id of ['feed-from', 'feed-to', 'feed-basis']) document.getElementById(id).addEventListener('change', () => loadSignalCardCatalog());
    document.getElementById('feed-more').addEventListener('click', () => loadSignalCardCatalog({append: true}));
    const routeCopy = {
      start: {title: 'Start', description: 'Wat vandaag binnenkwam, wat we volgen en wat op u wacht.'},
      beleid: {title: 'Beleid', description: 'Per knelpunt de keten van probleem, plan, regel en markt, met wat nieuw is.'},
      cards: {title: 'Signalen', description: 'De meest relevante signalen uit de bronnen, per periode.'},
      developments: {title: 'Ontwikkelingen', description: 'Alle ontwikkelingen over de transities heen, per opgave. Klik een rij: de korte kaart opent ernaast.'},
      radar: {title: 'Transitieradar', description: 'Waar de ontwikkelingen staan in de fasen van de transitie, per opgave. Klik een kaartje: de ontwikkelkaart opent op de pagina Ontwikkelingen.'},
      ai: {title: 'AI-stappen', description: 'Bekijk per AI-stap de actieve opdracht en het gekozen model.'},
      beoordelen: {title: 'Onder de radar', description: 'Hier maakt u ontwikkelingen. AI stelt nieuwe ontwikkelingen voor; u beoordeelt ze in vijf stappen. Daaronder de signalen die AI bij bekende ontwikkelingen heeft gezet, en wat nog zonder ontwikkeling is.'},
      summary: {title: 'Summary', description: 'Kies een periode en een opgave; de radar stelt de inhoud voor. AI schrijft één summary; iedere zin wijst naar een bron. Download als PDF.'},
      bronnen: {title: 'Database', description: 'Alle bronnen en artikelen die binnenkomen, de Nederlandse bedrijven die in de signalen staan, en de graaf van bedrijven en innovaties per opgave.'},
      transitie: {title: 'HDT demo', description: 'De signalen en ontwikkelingen van de radar, geordend op de verandertheorie: transitie, opgave, veranderpad, ontwikkeling. Wat de backend nog niet doet, is nagebootst.'},
      admin: {title: 'Beheer', description: 'Hoe de AI-stappen werken, met model, opdracht en grenzen. Daaronder de technische inspectie. Klik een onderdeel open.'},
    };
    /* Iedere pagina heeft een eigen adres dat het menu volgt: /data/bronnen, /ontwikkelingen/onder-de-radar.
       Het deel na het pagina-adres kiest wat er op de pagina open staat: een signaal, een tabblad of een summary.
       Terug, herladen en een gedeelde link openen hetzelfde. */
    const routePath = {start: '/', beleid: '/beleid', cards: '/signalen', developments: '/ontwikkelingen', radar: '/ontwikkelingen/transitieradar',
      beoordelen: '/ontwikkelingen/onder-de-radar', summary: '/summary', bronnen: '/data', transitie: '/data/hdt-demo',
      admin: '/beheer', ai: '/beheer/ai-stappen'};
    // Langste adres eerst: /data/hdt-demo gaat voor /data.
    const routesByPath = Object.entries(routePath).sort(([, a], [, b]) => b.length - a.length);
    const parsePath = path => {
      const clean = path.replace(/\/+$/, '') || '/';
      for (const [route, base] of routesByPath) {
        if (clean === base) return {route, sub: ''};
        if (base !== '/' && clean.startsWith(base + '/')) return {route, sub: decodeURIComponent(clean.slice(base.length + 1))};
      }
      return {route: null, sub: ''};
    };
    const currentRoute = () => parsePath(location.pathname);
    // Een pagina kiest zelf een deeladres (tabblad, summary) zonder de pagina opnieuw te openen. Alleen als die pagina open is:
    // een summary die klaar is terwijl u elders kijkt, verandert het adres niet.
    const setSubPath = (route, sub, {replace = false} = {}) => {
      if (document.body.dataset.view !== route) return;
      const path = sub ? `${routePath[route].replace(/\/$/, '')}/${encodeURIComponent(sub)}` : routePath[route];
      if (location.pathname !== path) history[replace ? 'replaceState' : 'pushState'](null, '', path);
    };
    // Oude adressen (#bronnen, #signalen=<id>, #briefing) gaan meteen naar het nieuwe adres, zonder extra stap in Terug.
    const legacyHash = {start: '/', bronnen: '/data/bronnen', signalen: '/signalen', 'onder-de-radar': '/ontwikkelingen/onder-de-radar',
      'te-beoordelen': '/ontwikkelingen/onder-de-radar', ontwikkelingen: '/ontwikkelingen', transitieradar: '/ontwikkelingen/transitieradar',
      briefing: '/summary', 'hdt-demo': '/data/hdt-demo', beheer: '/beheer', 'ai-stappen': '/beheer/ai-stappen'};
    const redirectLegacyHash = () => {
      const [page, ...rest] = decodeURIComponent(location.hash.replace(/^#/, '')).split('=');
      const id = rest.join('=');
      const base = legacyHash[page];
      if (!base) return;
      history.replaceState(null, '', page === 'signalen' && id ? signalPageHref(id) : base);
    };
    // De briefing is een eigen pagina (briefing.html) in een frame. Het frame laadt pas als de pagina in beeld komt (loading=lazy)
    // en vult het scherm onder de navigatie.
    const briefingRoute = () => {
      const frame = document.getElementById('briefing-frame');
      if (!frame) return;
      requestAnimationFrame(() => { frame.style.height = `${Math.max(576, window.innerHeight - Math.max(0, frame.getBoundingClientRect().top + window.scrollY) - 16)}px`; });
      frame.contentWindow?.toonVanAdres?.();
    };
    const setRoute = (route, {fromHistory = false} = {}) => {
      const selected = routeCopy[route] ? route : 'start';
      if (!fromHistory && currentRoute().route !== selected) history.pushState(null, '', routePath[selected]);
      if (typeof closeSignalDrawer === 'function') closeSignalDrawer({keepHash: true});
      document.body.dataset.view = selected;
      document.getElementById('runtime-title').textContent = routeCopy[selected].title;
      document.getElementById('runtime-description').textContent = routeCopy[selected].description;
      document.querySelectorAll('[data-' + 'view-nav]').forEach(item => {
        const active = item.dataset.viewNav === selected;
        item.classList.toggle('active', active);
        item.setAttribute('aria-current', active ? 'page' : 'false');
      });
      if (selected === 'developments' && typeof followedRoute === 'function') followedRoute();
      if (selected === 'radar' && typeof followedRoute === 'function') followedRoute();
      if (selected === 'admin') {
        loadDailyIntake();
        // De Jev-rondes voor ontwikkelingen (followed.js) lezen dezelfde gegevens als de pagina Ontwikkelingen.
        if (typeof followedRoute === 'function') followedRoute();
        loadAiOverview();
      }
      if (selected === 'ai') loadAiOverview();
      if (selected === 'summary') briefingRoute();
      if (selected === 'transitie' && typeof transitieDemoRoute === 'function') transitieDemoRoute();
      if (selected === 'start' && typeof startRoute === 'function') startRoute();
      if (selected === 'beleid' && typeof beleidRoute === 'function') beleidRoute();
      // De signalenlijst laadt pas als de pagina Signalen opent, niet bij iedere start van de radar.
      if (selected === 'cards' && !feedState.items.length && !feedLoadSeq) loadSignalCardCatalog();
      if (selected === 'beoordelen') { if (typeof onderRadarRoute === 'function') onderRadarRoute(); if (typeof placementRoute === 'function') placementRoute(); }
      if (typeof prototypeRoute === 'function') prototypeRoute(selected);
      window.scrollTo({top: 0, behavior: 'smooth'});
    };
    document.querySelectorAll('[data-view-nav]').forEach(button => button.addEventListener('click', () => setRoute(button.dataset.viewNav)));
    const navToggles = [...document.querySelectorAll('.nav-group-toggle')];
    const closeNavMenus = except => navToggles.forEach(toggle => {
      if (toggle === except) return;
      toggle.setAttribute('aria-expanded', 'false');
      document.getElementById(toggle.getAttribute('aria-controls')).hidden = true;
    });
    navToggles.forEach(toggle => toggle.addEventListener('click', () => {
      const menu = document.getElementById(toggle.getAttribute('aria-controls'));
      closeNavMenus(toggle);
      menu.hidden = !menu.hidden;
      toggle.setAttribute('aria-expanded', String(!menu.hidden));
    }));
    document.addEventListener('click', event => { if (!event.target.closest('.nav-group-toggle')) closeNavMenus(); });
    document.addEventListener('keydown', event => { if (event.key === 'Escape') closeNavMenus(); });
    document.getElementById('bronnen-refresh').addEventListener('click', () => (window.refreshSourceOverview ? window.refreshSourceOverview() : prototypeRoute('bronnen')));
    document.getElementById('refresh-signal-cards').addEventListener('click', () => loadSignalCardCatalog());
    startFeedLive(true);
    // /signalen/<id> opent de signaalpagina met dat signaal open.
    const openRouteFromPath = () => {
      const {route, sub} = currentRoute();
      if (!route) history.replaceState(null, '', routePath.start);
      setRoute(route || 'start', {fromHistory: true});
      if (route === 'cards' && sub) window.openSignalCard(sub).catch(() => {});
    };
    window.radarSub = () => currentRoute().sub;
    window.radarSetSub = setSubPath;
    window.addEventListener('popstate', openRouteFromPath);
    // De paginascripts (briefing, te beoordelen) laden na dit script. Open de eerste pagina pas als alles geladen is.
    const openFirstRoute = () => { redirectLegacyHash(); openRouteFromPath(); };
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', openFirstRoute, {once: true});
    else openFirstRoute();
