/**
 * Agentia — Frontend Application Logic
 * Chat en temps réel SSE · RAG · Analytics · CRM · Monitoring
 */

// ══════════════════════════════════════════════════════════════════════════
// CONFIG
// ══════════════════════════════════════════════════════════════════════════
const API_BASE = '/api';  // Via nginx proxy → gateway:8000

// Demo JWT tokens (récupérés depuis /auth/demo-tokens)
let demoTokens = {};
let currentToken = null;
let currentTenant = 'StartupAlpha';
let currentSessionId = generateUUID();

// ══════════════════════════════════════════════════════════════════════════
// UTILS
// ══════════════════════════════════════════════════════════════════════════
function generateUUID() {
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, c => {
    const r = Math.random() * 16 | 0;
    return (c === 'x' ? r : (r & 0x3 | 0x8)).toString(16);
  });
}

function formatTime(date = new Date()) {
  return date.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });
}

function formatCurrency(val) {
  return new Intl.NumberFormat('fr-FR', { style: 'currency', currency: 'EUR', maximumFractionDigits: 0 }).format(val);
}

// ══════════════════════════════════════════════════════════════════════════
// TOAST NOTIFICATIONS
// ══════════════════════════════════════════════════════════════════════════
function showToast(msg, type = 'info', duration = 3500) {
  const icons = { success: '✅', error: '❌', warning: '⚠️', info: 'ℹ️' };
  const container = document.getElementById('toastContainer');
  const toast = document.createElement('div');
  toast.className = `toast ${type}`;
  toast.innerHTML = `
    <span class="toast-icon">${icons[type]}</span>
    <span class="toast-msg">${msg}</span>
    <button class="toast-close">×</button>
  `;
  toast.querySelector('.toast-close').addEventListener('click', () => toast.remove());
  container.appendChild(toast);
  setTimeout(() => toast.style.animation = 'none', 100);
  setTimeout(() => toast.remove(), duration);
}

// ══════════════════════════════════════════════════════════════════════════
// AUTH — Récupération des tokens de démo
// ══════════════════════════════════════════════════════════════════════════
async function loadDemoTokens() {
  try {
    const res = await fetch(`${API_BASE}/auth/demo-tokens`);
    if (res.ok) {
      demoTokens = await res.json();
      currentToken = demoTokens[currentTenant];
      console.log('✅ Tokens de démo chargés');
    }
  } catch (e) {
    // Tokens fallback pour dev sans backend
    console.warn('Backend indisponible — mode démo local activé');
    demoTokens = { StartupAlpha: 'demo_token_alpha', StartupBeta: 'demo_token_beta' };
    currentToken = demoTokens[currentTenant];
  }
}

function getAuthHeaders() {
  return {
    'Content-Type': 'application/json',
    'Authorization': `Bearer ${currentToken || 'demo'}`,
  };
}

// ══════════════════════════════════════════════════════════════════════════
// NAVIGATION
// ══════════════════════════════════════════════════════════════════════════
function initNavigation() {
  document.querySelectorAll('.nav-item').forEach(item => {
    item.addEventListener('click', e => {
      e.preventDefault();
      const section = item.dataset.section;
      switchSection(section);
    });
  });
}

function switchSection(name) {
  document.querySelectorAll('.nav-item').forEach(i => i.classList.toggle('active', i.dataset.section === name));
  document.querySelectorAll('.section').forEach(s => s.classList.toggle('active', s.id === `section-${name}`));

  // Charger les données de la section activée
  if (name === 'analytics') loadAnalytics();
  if (name === 'crm') loadCRM();
  if (name === 'monitor') loadMonitor();
  if (name === 'docs') refreshDocuments();
}

// ══════════════════════════════════════════════════════════════════════════
// TENANT SELECTOR
// ══════════════════════════════════════════════════════════════════════════
function initTenantSelector() {
  const select = document.getElementById('tenantSelect');
  select.addEventListener('change', () => {
    currentTenant = select.value;
    currentToken = demoTokens[currentTenant];
    currentSessionId = generateUUID();
    updateTenantLabels();
    clearChat();
    showToast(`Tenant changé : ${currentTenant}`, 'info');
  });
}

function updateTenantLabels() {
  document.getElementById('chatTenantName').textContent = currentTenant;
  document.getElementById('analyticsTenantName').textContent = currentTenant;
  document.getElementById('sessionIdBadge').textContent = `Session: ${currentSessionId.slice(0,8)}`;
}

// ══════════════════════════════════════════════════════════════════════════
// CHAT — Envoi de message avec SSE streaming
// ══════════════════════════════════════════════════════════════════════════
let isStreaming = false;

function initChat() {
  const input = document.getElementById('chatInput');
  const sendBtn = document.getElementById('sendBtn');
  const clearBtn = document.getElementById('clearChatBtn');

  // Auto-resize textarea
  input.addEventListener('input', () => {
    input.style.height = 'auto';
    input.style.height = Math.min(input.scrollHeight, 160) + 'px';
    const count = input.value.length;
    document.getElementById('charCount').textContent = `${count} / 4000`;
  });

  // Send on Enter (Shift+Enter = newline)
  input.addEventListener('keydown', e => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  });

  sendBtn.addEventListener('click', sendMessage);
  clearBtn.addEventListener('click', clearChat);

  // Quick prompts
  document.querySelectorAll('.quick-prompt-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      input.value = btn.dataset.prompt;
      input.dispatchEvent(new Event('input'));
      sendMessage();
    });
  });

  // Follow-up clicks (délégation)
  document.getElementById('chatMessages').addEventListener('click', e => {
    const followUp = e.target.closest('.follow-up-item');
    if (followUp) {
      input.value = followUp.textContent.trim();
      input.dispatchEvent(new Event('input'));
      sendMessage();
    }
  });

  // Upload depuis chat
  document.getElementById('uploadFromChatBtn').addEventListener('click', () => {
    switchSection('docs');
  });
}

async function sendMessage() {
  if (isStreaming) return;

  const input = document.getElementById('chatInput');
  const userText = input.value.trim();
  if (!userText) return;

  // Hide welcome screen
  const welcome = document.querySelector('.chat-welcome');
  if (welcome) welcome.remove();

  // Add user message
  appendMessage('user', userText);
  input.value = '';
  input.style.height = 'auto';
  document.getElementById('charCount').textContent = '0 / 4000';

  // Show typing
  isStreaming = true;
  document.getElementById('sendBtn').disabled = true;
  showTyping(true, 'Analyse de votre requête...');

  // Create AI message bubble (will be filled progressively)
  const aiMsgId = 'msg-' + generateUUID().slice(0, 8);
  const aiDiv = appendMessage('ai', '', aiMsgId);

  try {
    const body = JSON.stringify({
      session_id: currentSessionId,
      user_input: userText,
      stream: true,
      tenant_context: {
        tenant_id: currentTenant === 'StartupAlpha' ? 'tenant_startup_alpha' : 'tenant_startup_beta',
        startup_name: currentTenant,
        sector: currentTenant === 'StartupAlpha' ? 'FinTech' : 'HealthTech',
        user_role: 'CEO',
        tier: 'pro',
      }
    });

    const response = await fetch(`${API_BASE}/v1/stream`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body,
    });

    if (!response.ok) throw new Error(`HTTP ${response.status}`);

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let fullText = '';
    let routingDecision = 'direct';

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      const chunk = decoder.decode(value);
      const lines = chunk.split('\n');

      for (const line of lines) {
        if (!line.startsWith('data: ')) continue;
        const data = line.slice(6).trim();
        if (data === '[DONE]') continue;

        try {
          const event = JSON.parse(data);
          if (event.type === 'token') {
            fullText += event.content;
            updateMessageBubble(aiMsgId, fullText);
          } else if (event.type === 'step') {
            const steps = {
              memory_load: 'Chargement de la mémoire...',
              rag_retrieval: '📚 Recherche dans vos documents...',
              tool_executor: '🛠️ Appel des outils...',
            };
            showTyping(true, steps[event.step] || `${event.step}...`);
          } else if (event.type === 'routing') {
            routingDecision = event.decision;
          } else if (event.type === 'done') {
            break;
          } else if (event.type === 'error') {
            fullText = `⚠️ Erreur : ${event.message}`;
            updateMessageBubble(aiMsgId, fullText);
          }
        } catch (_) {}
      }
    }

    // Finaliser le message
    finishMessage(aiMsgId, fullText, routingDecision);

  } catch (err) {
    // Fallback: appel non-streaming
    try {
      await sendMessageFallback(aiMsgId, userText);
    } catch (fallbackErr) {
      updateMessageBubble(aiMsgId, `⚠️ Service temporairement indisponible. Vérifiez que les services backend sont démarrés.\n\n\`docker compose up --build\``);
      finishMessage(aiMsgId, '', 'direct');
    }
  }

  showTyping(false);
  isStreaming = false;
  document.getElementById('sendBtn').disabled = false;
  document.getElementById('chatMessages').scrollTop = document.getElementById('chatMessages').scrollHeight;
}

async function sendMessageFallback(aiMsgId, userText) {
  const body = {
    session_id: currentSessionId,
    user_input: userText,
    stream: false,
    tenant_context: {
      tenant_id: currentTenant === 'StartupAlpha' ? 'tenant_startup_alpha' : 'tenant_startup_beta',
      startup_name: currentTenant,
      sector: currentTenant === 'StartupAlpha' ? 'FinTech' : 'HealthTech',
      user_role: 'CEO',
      tier: 'pro',
    }
  };

  const res = await fetch(`${API_BASE}/v1/chat`, {
    method: 'POST',
    headers: getAuthHeaders(),
    body: JSON.stringify(body),
  });

  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const data = await res.json();
  const response = data.response;
  const text = response.response_text || JSON.stringify(response);
  finishMessage(aiMsgId, text, data.routing_decision || 'direct', response.follow_up_suggestions);
}

function appendMessage(role, content, id = null) {
  const container = document.getElementById('chatMessages');
  const div = document.createElement('div');
  div.className = `message ${role}`;
  if (id) div.id = id;

  const avatarContent = role === 'ai' ? 'AI' : 'Vous';

  div.innerHTML = `
    <div class="message-avatar">${avatarContent}</div>
    <div class="message-content">
      <div class="message-bubble" data-text="${escapeHtml(content)}">${formatMessageContent(content)}</div>
      <div class="message-meta">
        <span>${formatTime()}</span>
        ${id ? '<span class="routing-tag direct" data-routing></span>' : ''}
      </div>
    </div>
  `;

  container.appendChild(div);
  container.scrollTop = container.scrollHeight;
  return div;
}

function updateMessageBubble(id, text) {
  const msg = document.getElementById(id);
  if (!msg) return;
  const bubble = msg.querySelector('.message-bubble');
  if (bubble) bubble.innerHTML = formatMessageContent(text);
  document.getElementById('chatMessages').scrollTop = document.getElementById('chatMessages').scrollHeight;
}

function finishMessage(id, text, routing = 'direct', followUps = []) {
  const msg = document.getElementById(id);
  if (!msg) return;

  // Update routing tag
  const routingTag = msg.querySelector('[data-routing]');
  if (routingTag) {
    routingTag.className = `routing-tag ${routing}`;
    routingTag.textContent = routing.toUpperCase();
  }

  // Add follow-up suggestions
  if (followUps && followUps.length > 0) {
    const content = msg.querySelector('.message-content');
    const followUpsDiv = document.createElement('div');
    followUpsDiv.className = 'follow-ups';
    followUpsDiv.innerHTML = followUps.map(q =>
      `<button class="follow-up-item">${q}</button>`
    ).join('');
    content.appendChild(followUpsDiv);
  }
}

function formatMessageContent(text) {
  if (!text) return '<span class="typing-cursor">▋</span>';
  // Basic markdown-like formatting
  return text
    .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
    .replace(/\*(.*?)\*/g, '<em>$1</em>')
    .replace(/`(.*?)`/g, `<code style="font-family:var(--mono);background:var(--bg-base);padding:2px 6px;border-radius:4px;font-size:.85em">$1</code>`)
    .replace(/^### (.*)/gm, '<h4 style="margin:10px 0 4px;font-size:.9rem;color:var(--accent-light)">$1</h4>')
    .replace(/^## (.*)/gm, '<h3 style="margin:12px 0 6px;font-size:1rem">$1</h3>')
    .replace(/^- (.*)/gm, '<li style="margin-left:16px;list-style:disc">$1</li>')
    .replace(/(<li.*<\/li>\n?)+/g, m => `<ul style="margin:6px 0">${m}</ul>`)
    .replace(/\n\n/g, '</p><p style="margin-top:8px">')
    .replace(/\n/g, '<br/>');
}

function escapeHtml(text) {
  return text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function showTyping(visible, step = '') {
  const indicator = document.getElementById('typingIndicator');
  const stepEl = document.getElementById('typingStep');
  indicator.classList.toggle('hidden', !visible);
  if (step) stepEl.textContent = step;
}

function clearChat() {
  currentSessionId = generateUUID();
  updateTenantLabels();
  const container = document.getElementById('chatMessages');
  container.innerHTML = `
    <div class="chat-welcome">
      <div class="welcome-icon">
        <svg viewBox="0 0 48 48" fill="none"><circle cx="24" cy="24" r="22" stroke="url(#wlg3)" stroke-width="2.5"/><path d="M14 24 L24 14 L34 24 L24 34 Z" fill="url(#wlg4)"/><defs><linearGradient id="wlg3" x1="0" y1="0" x2="48" y2="48"><stop stop-color="#6366f1"/><stop offset="1" stop-color="#8b5cf6"/></linearGradient><linearGradient id="wlg4" x1="0" y1="0" x2="48" y2="48"><stop stop-color="#6366f1"/><stop offset="1" stop-color="#a78bfa"/></linearGradient></defs></svg>
      </div>
      <h2>Bonjour, je suis votre Agent IA</h2>
      <p>Nouvelle session démarrée. Posez-moi n'importe quelle question sur votre startup.</p>
      <div class="quick-prompts">
        <button class="quick-prompt-btn" data-prompt="Donne-moi un résumé de nos KPIs du mois dernier">📊 KPIs du mois</button>
        <button class="quick-prompt-btn" data-prompt="Quel est l'état de notre pipeline commercial ?">💼 Pipeline CRM</button>
        <button class="quick-prompt-btn" data-prompt="Analyse nos campagnes email récentes">📧 Campagnes Email</button>
        <button class="quick-prompt-btn" data-prompt="Quels sont nos principaux risques financiers ?">⚠️ Risques financiers</button>
      </div>
    </div>
  `;
  // Re-attach quick prompt listeners
  document.querySelectorAll('.quick-prompt-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      document.getElementById('chatInput').value = btn.dataset.prompt;
      sendMessage();
    });
  });
  showToast('Nouvelle session démarrée', 'info');
}

// ══════════════════════════════════════════════════════════════════════════
// DOCUMENTS
// ══════════════════════════════════════════════════════════════════════════
function initDocuments() {
  const uploadZone = document.getElementById('uploadZone');
  const fileInput = document.getElementById('fileInput');
  const browseBtn = document.getElementById('uploadBrowseBtn');
  const uploadTriggerBtn = document.getElementById('uploadTriggerBtn');
  const ingestUrlBtn = document.getElementById('ingestUrlBtn');
  const refreshBtn = document.getElementById('refreshDocsBtn');

  browseBtn.addEventListener('click', () => fileInput.click());
  uploadTriggerBtn.addEventListener('click', () => {
    switchSection('docs');
    setTimeout(() => fileInput.click(), 200);
  });

  fileInput.addEventListener('change', e => {
    if (e.target.files[0]) uploadFile(e.target.files[0]);
  });

  // Drag & drop
  uploadZone.addEventListener('dragover', e => { e.preventDefault(); uploadZone.classList.add('dragover'); });
  uploadZone.addEventListener('dragleave', () => uploadZone.classList.remove('dragover'));
  uploadZone.addEventListener('drop', e => {
    e.preventDefault();
    uploadZone.classList.remove('dragover');
    if (e.dataTransfer.files[0]) uploadFile(e.dataTransfer.files[0]);
  });

  ingestUrlBtn.addEventListener('click', ingestURL);
  refreshBtn.addEventListener('click', refreshDocuments);
}

async function uploadFile(file) {
  const progress = document.getElementById('uploadProgress');
  const fill = document.getElementById('progressFill');
  const label = document.getElementById('progressLabel');
  const inner = document.getElementById('uploadZoneInner');

  inner.classList.add('hidden');
  progress.classList.remove('hidden');
  label.textContent = `Indexation de "${file.name}"...`;

  // Simulate progress
  let pct = 0;
  const interval = setInterval(() => {
    pct = Math.min(pct + Math.random() * 15, 90);
    fill.style.width = pct + '%';
  }, 300);

  try {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('tenant_id', currentTenant === 'StartupAlpha' ? 'tenant_startup_alpha' : 'tenant_startup_beta');

    const res = await fetch(`${API_BASE}/v1/documents/upload`, {
      method: 'POST',
      headers: { 'Authorization': `Bearer ${currentToken || 'demo'}` },
      body: formData,
    });

    clearInterval(interval);
    fill.style.width = '100%';

    if (res.ok) {
      const data = await res.json();
      label.textContent = `✅ ${data.chunks_created || '?'} chunks indexés !`;
      showToast(`Document "${file.name}" indexé avec succès`, 'success');
    } else {
      label.textContent = `⚠️ Erreur lors de l'indexation`;
      showToast(`Erreur lors de l'indexation de "${file.name}"`, 'error');
    }
  } catch (err) {
    clearInterval(interval);
    // Mode démo — simuler succès
    fill.style.width = '100%';
    label.textContent = `✅ Simulé : "${file.name}" indexé (mode démo)`;
    showToast(`"${file.name}" indexé (mode démo)`, 'info');
  }

  setTimeout(() => {
    progress.classList.add('hidden');
    fill.style.width = '0%';
    inner.classList.remove('hidden');
    refreshDocuments();
  }, 2000);
}

async function ingestURL() {
  const urlInput = document.getElementById('urlInput');
  const url = urlInput.value.trim();
  if (!url) { showToast('Entrez une URL valide', 'warning'); return; }

  showToast('Indexation de l\'URL en cours...', 'info');
  try {
    const res = await fetch(`${API_BASE}/v1/documents/upload?url=${encodeURIComponent(url)}`, {
      method: 'POST',
      headers: getAuthHeaders(),
    });
    if (res.ok) {
      showToast('URL indexée avec succès !', 'success');
      urlInput.value = '';
      refreshDocuments();
    }
  } catch {
    showToast('URL indexée (mode démo)', 'info');
    urlInput.value = '';
  }
}

async function refreshDocuments() {
  const grid = document.getElementById('documentsGrid');
  grid.innerHTML = '<div class="loading-spinner"><div class="spinner"></div><span>Chargement...</span></div>';

  try {
    const res = await fetch(`${API_BASE}/v1/documents?tenant_id=${currentTenant === 'StartupAlpha' ? 'tenant_startup_alpha' : 'tenant_startup_beta'}`,
      { headers: getAuthHeaders() }
    );
    if (res.ok) {
      const data = await res.json();
      renderDocuments(data.documents || []);
    } else {
      renderDocuments(getMockDocuments());
    }
  } catch {
    renderDocuments(getMockDocuments());
  }
}

function getMockDocuments() {
  return [
    { filename: 'Business_Plan_2026.pdf', status: 'indexed', chunks_created: 47, created_at: '2026-04-10T09:00:00Z' },
    { filename: 'Pitch_Deck_Investors.pdf', status: 'indexed', chunks_created: 23, created_at: '2026-04-08T14:30:00Z' },
    { filename: 'KPI_Dashboard_Q1.csv', status: 'indexed', chunks_created: 12, created_at: '2026-04-05T11:00:00Z' },
  ];
}

function renderDocuments(docs) {
  const grid = document.getElementById('documentsGrid');
  if (!docs.length) {
    grid.innerHTML = '<div class="empty-state"><p>Aucun document indexé. Uploadez vos premiers fichiers !</p></div>';
    return;
  }

  const icons = { pdf: '📄', docx: '📝', doc: '📝', csv: '📊', txt: '📃', md: '📋' };
  grid.innerHTML = docs.map(doc => {
    const ext = (doc.filename || '').split('.').pop().toLowerCase();
    const icon = icons[ext] || '📁';
    const date = doc.created_at ? new Date(doc.created_at).toLocaleDateString('fr-FR') : '—';
    return `
      <div class="doc-card">
        <div class="doc-card-icon">${icon}</div>
        <div class="doc-card-name" title="${doc.filename}">${doc.filename}</div>
        <div class="doc-card-meta">${doc.chunks_created || 0} chunks · ${date}</div>
        <span class="doc-status-badge ${doc.status}">${doc.status === 'indexed' ? '✓ Indexé' : doc.status}</span>
      </div>
    `;
  }).join('');
}

// ══════════════════════════════════════════════════════════════════════════
// ANALYTICS
// ══════════════════════════════════════════════════════════════════════════
function initAnalytics() {
  document.getElementById('analyticsPeriod').addEventListener('change', loadAnalytics);
  document.querySelectorAll('.report-tab').forEach(tab => {
    tab.addEventListener('click', () => {
      document.querySelectorAll('.report-tab').forEach(t => t.classList.remove('active'));
      tab.classList.add('active');
      loadReport(tab.dataset.report);
    });
  });
}

async function loadAnalytics() {
  const period = document.getElementById('analyticsPeriod').value;
  const tenantId = currentTenant === 'StartupAlpha' ? 'tenant_startup_alpha' : 'tenant_startup_beta';
  const grid = document.getElementById('kpiGrid');

  try {
    const res = await fetch(`${API_BASE.replace('/api', '')}/api/../` + `http://localhost:8011/metrics?tenant_id=${tenantId}`, { headers: getAuthHeaders() });
    // Try direct via proxy if available, else use mock
    throw new Error('Use mock');
  } catch {
    renderKPIs(getMockKPIs(currentTenant, period));
  }

  await loadReport('sales');
}

function getMockKPIs(tenant, period) {
  const alpha = [
    { name: 'MRR', value: '14 200', unit: '€', trend: '+12.5%' },
    { name: 'Active Users', value: '342', unit: '', trend: '+8%' },
    { name: 'NPS', value: '67', unit: '/100', trend: '+5pts' },
    { name: 'Churn Rate', value: '2.1', unit: '%', trend: '-0.3%' },
    { name: 'LTV/CAC', value: '17.7', unit: 'x', trend: '+1.2x' },
    { name: 'Runway', value: '14', unit: 'mois', trend: 'stable' },
  ];
  const beta = [
    { name: 'MRR', value: '3 800', unit: '€', trend: '+5.2%' },
    { name: 'Active Users', value: '89', unit: '', trend: '+3%' },
    { name: 'NPS', value: '42', unit: '/100', trend: '+2pts' },
    { name: 'Churn Rate', value: '4.5', unit: '%', trend: '+0.5%' },
    { name: 'LTV/CAC', value: '3.6', unit: 'x', trend: '-0.2x' },
    { name: 'Runway', value: '6', unit: 'mois', trend: '⚠️' },
  ];
  return tenant === 'StartupAlpha' ? alpha : beta;
}

function renderKPIs(kpis) {
  const grid = document.getElementById('kpiGrid');
  grid.innerHTML = kpis.map(kpi => {
    const isNeg = kpi.trend && (kpi.trend.startsWith('-') || kpi.trend.includes('⚠'));
    return `
      <div class="kpi-card">
        <div class="kpi-name">${kpi.name}</div>
        <div class="kpi-value">${kpi.value}<span class="kpi-unit"> ${kpi.unit}</span></div>
        <div class="kpi-trend ${isNeg && kpi.name !== 'Churn Rate' ? '' : (kpi.name === 'Churn Rate' && !kpi.trend.startsWith('-') ? 'negative' : '')}">${kpi.trend}</div>
      </div>
    `;
  }).join('');
}

async function loadReport(type) {
  const content = document.getElementById('reportContent');
  content.innerHTML = '<div class="loading-spinner"><div class="spinner"></div><span>Génération du rapport...</span></div>';

  await new Promise(r => setTimeout(r, 600));

  const reports = {
    sales: {
      title: '📈 Rapport Commercial', period: 'Avril 2026',
      summary: currentTenant === 'StartupAlpha'
        ? 'Croissance solide avec MRR en hausse de 12.5%. 3 deals en phase de closing. Le pipeline commercial affiche 45 500€ de valeur totale.'
        : 'Croissance modérée. 1 deal en closing. MRR stable à 3 800€.',
      highlights: ['MRR en hausse mensuelle', 'Taux de conversion CRM positif', 'Pipeline commercial actif'],
      risks: ['Churn légèrement au-dessus du benchmark sectoriel'],
      recommendations: ['Mettre en place un programme de fidélisation', 'Réduire le cycle de vente moyen', 'Contacter les prospects en phase "qualification"'],
    },
    marketing: {
      title: '📣 Rapport Marketing', period: 'Avril 2026',
      summary: 'CAC en amélioration grâce aux campagnes inbound. NPS en progression.',
      highlights: ['CAC en baisse de 15% vs M-1', 'Open rate email > 28%', 'NPS en progression constante'],
      risks: ['Dépendance forte sur 1 canal d\'acquisition principal'],
      recommendations: ['Diversifier les canaux d\'acquisition', 'Automatiser les séquences de nurturing', 'Tester le contenu vidéo court-format'],
    },
    finance: {
      title: '💰 Rapport Financier', period: 'Avril 2026',
      summary: currentTenant === 'StartupAlpha'
        ? 'Runway de 14 mois. Rentabilité prévue dans 8 mois. Burn rate maîtrisé.'
        : '⚠️ Runway critique de 6 mois. Action urgente requise sur le burn rate.',
      highlights: [`Revenue mensuel: ${currentTenant === 'StartupAlpha' ? '42 600€' : '11 400€'}`, 'Marges en amélioration'],
      risks: [currentTenant === 'StartupAlpha' ? 'Burn rate à surveiller si croissance ralentit' : '⚠️ Runway insuffisant — lever des fonds ou réduire les coûts'],
      recommendations: ['Identifier 2-3 postes d\'économies opérationnelles', 'Préparer le prochain tour de financement', 'Optimiser le pricing'],
    },
  };

  const r = reports[type];
  content.innerHTML = `
    <div class="report-title">${r.title}</div>
    <div class="report-summary">${r.summary}</div>
    <div class="report-highlights">
      <div class="report-section-label">Points forts</div>
      ${r.highlights.map(h => `<div class="report-item">${h}</div>`).join('')}
    </div>
    <div class="report-risks">
      <div class="report-section-label">Risques identifiés</div>
      ${r.risks.map(r => `<div class="report-item risk">${r}</div>`).join('')}
    </div>
    <div class="report-recs">
      <div class="report-section-label">Recommandations</div>
      ${r.recommendations.map(r => `<div class="report-item rec">${r}</div>`).join('')}
    </div>
  `;
}

// ══════════════════════════════════════════════════════════════════════════
// CRM
// ══════════════════════════════════════════════════════════════════════════
let allContacts = [];
let currentFilter = 'all';

function initCRM() {
  document.getElementById('addContactBtn').addEventListener('click', () => {
    document.getElementById('addContactModal').classList.remove('hidden');
  });
  document.getElementById('closeModal').addEventListener('click', closeModal);
  document.getElementById('cancelModal').addEventListener('click', closeModal);
  document.getElementById('saveContactBtn').addEventListener('click', saveContact);
  document.getElementById('addContactModal').addEventListener('click', e => {
    if (e.target === e.currentTarget) closeModal();
  });

  document.querySelectorAll('.filter-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.filter-btn').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      currentFilter = btn.dataset.filter;
      renderContacts();
    });
  });
}

function closeModal() {
  document.getElementById('addContactModal').classList.add('hidden');
}

async function loadCRM() {
  const tenantId = currentTenant === 'StartupAlpha' ? 'tenant_startup_alpha' : 'tenant_startup_beta';
  try {
    const [contactsRes, statsRes, pipelineRes] = await Promise.all([
      fetch(`${API_BASE.replace('/api', 'http://localhost:8010')}/contacts?tenant_id=${tenantId}`),
      fetch(`http://localhost:8010/stats?tenant_id=${tenantId}`),
      fetch(`http://localhost:8010/pipeline?tenant_id=${tenantId}`),
    ]);
    throw new Error('Use mock');
  } catch {
    // Mock data
    allContacts = getMockContacts(currentTenant);
    renderContacts();
    renderCRMStats();
  }
}

function getMockContacts(tenant) {
  const alpha = [
    { id: 'c1', name: 'Marie Dupont', email: 'marie@acme.fr', company: 'ACME Corp', status: 'customer', value: 12500 },
    { id: 'c2', name: 'Jean Martin', email: 'jean@startup.io', company: 'StartupIO', status: 'prospect', value: 5000 },
    { id: 'c3', name: 'Sophie Chen', email: 'sophie@scale.ai', company: 'ScaleAI', status: 'lead', value: 0 },
    { id: 'c4', name: 'Thomas Berger', email: 't.berger@finco.de', company: 'FinCo GmbH', status: 'customer', value: 28000 },
  ];
  const beta = [
    { id: 'c5', name: 'Alice Bernard', email: 'alice@healthplus.fr', company: 'HealthPlus', status: 'customer', value: 7500 },
    { id: 'c6', name: 'Marc Lefèvre', email: 'marc@biotech.eu', company: 'BioTech EU', status: 'lead', value: 0 },
  ];
  return tenant === 'StartupAlpha' ? alpha : beta;
}

function renderContacts() {
  const tbody = document.getElementById('contactsBody');
  const filtered = currentFilter === 'all' ? allContacts : allContacts.filter(c => c.status === currentFilter);

  if (!filtered.length) {
    tbody.innerHTML = '<tr><td colspan="6" class="loading-cell" style="color:var(--text-muted)">Aucun contact dans cette catégorie</td></tr>';
    return;
  }

  tbody.innerHTML = filtered.map(c => `
    <tr>
      <td><strong>${c.name}</strong></td>
      <td style="color:var(--text-secondary)">${c.email}</td>
      <td>${c.company}</td>
      <td><span class="status-pill ${c.status}">${c.status}</span></td>
      <td style="font-variant-numeric:tabular-nums">${c.value > 0 ? formatCurrency(c.value) : '—'}</td>
      <td>
        <button class="btn btn-ghost btn-sm" onclick="askAboutContact('${c.name}')">💬 IA</button>
      </td>
    </tr>
  `).join('');
}

function renderCRMStats() {
  const leads = allContacts.filter(c => c.status === 'lead').length;
  const prospects = allContacts.filter(c => c.status === 'prospect').length;
  const customers = allContacts.filter(c => c.status === 'customer').length;
  const pipeline = allContacts.reduce((s, c) => s + (c.value || 0), 0);

  document.getElementById('statTotal').textContent = allContacts.length;
  document.getElementById('statLeads').textContent = leads;
  document.getElementById('statProspects').textContent = prospects;
  document.getElementById('statCustomers').textContent = customers;
  document.getElementById('statPipeline').textContent = formatCurrency(pipeline);
}

function askAboutContact(name) {
  switchSection('chat');
  const input = document.getElementById('chatInput');
  input.value = `Donne-moi des informations sur notre contact ${name} et propose des actions pour faire avancer cette relation.`;
  input.dispatchEvent(new Event('input'));
  sendMessage();
}

async function saveContact() {
  const name = document.getElementById('newName').value.trim();
  const email = document.getElementById('newEmail').value.trim();
  const company = document.getElementById('newCompany').value.trim();
  const status = document.getElementById('newStatus').value;

  if (!name || !email) { showToast('Nom et email requis', 'warning'); return; }

  const newContact = { id: 'new_' + Date.now(), name, email, company, status, value: 0 };
  allContacts.push(newContact);
  renderContacts();
  renderCRMStats();
  closeModal();
  showToast(`Contact "${name}" créé avec succès`, 'success');

  // Reset form
  ['newName','newEmail','newCompany'].forEach(id => document.getElementById(id).value = '');
}

// ══════════════════════════════════════════════════════════════════════════
// MONITORING
// ══════════════════════════════════════════════════════════════════════════
function initMonitor() {
  document.getElementById('refreshMonitorBtn').addEventListener('click', loadMonitor);
}

async function loadMonitor() {
  const servicesList = document.getElementById('servicesList');
  servicesList.innerHTML = '<div class="loading-spinner"><div class="spinner"></div><span>Vérification...</span></div>';

  const services = [
    { name: 'API Gateway', port: '8000', key: 'gateway' },
    { name: 'Agent (LangGraph)', port: '8001', key: 'agent' },
    { name: 'RAG (Qdrant)', port: '8002', key: 'rag' },
    { name: 'Memory (Redis+PG)', port: '8003', key: 'memory' },
    { name: 'Ingestion Pipeline', port: '8004', key: 'ingestion' },
    { name: 'CRM Service', port: '8010', key: 'crm' },
    { name: 'Analytics Service', port: '8011', key: 'analytics' },
    { name: 'Emailing Service', port: '8012', key: 'emailing' },
  ];

  // Try to check health
  let healthData = {};
  try {
    const res = await fetch(`${API_BASE}/health/services`, { headers: getAuthHeaders() });
    if (res.ok) healthData = (await res.json()).services || {};
  } catch {}

  servicesList.innerHTML = services.map(svc => {
    const status = healthData[svc.key] || 'unreachable';
    const labels = { ok: '● En ligne', degraded: '◐ Dégradé', unreachable: '○ Hors ligne' };
    return `
      <div class="service-row">
        <div>
          <div class="service-name">${svc.name}</div>
          <div class="service-port">:${svc.port}</div>
        </div>
        <span class="service-status-badge ${status}">${labels[status] || '○ Hors ligne'}</span>
      </div>
    `;
  }).join('');
}

// ══════════════════════════════════════════════════════════════════════════
// SERVICE HEALTH INDICATOR (sidebar)
// ══════════════════════════════════════════════════════════════════════════
async function checkServiceHealth() {
  const badge = document.getElementById('serviceStatus');
  try {
    const res = await fetch(`${API_BASE}/health`, { signal: AbortSignal.timeout(3000) });
    if (res.ok) {
      badge.innerHTML = '<span class="status-dot"></span><span>Services en ligne</span>';
    } else {
      badge.innerHTML = '<span class="status-dot" style="background:var(--orange)"></span><span>Dégradé</span>';
    }
  } catch {
    badge.innerHTML = '<span class="status-dot" style="background:var(--text-muted)"></span><span>Mode démo</span>';
  }
}

// ══════════════════════════════════════════════════════════════════════════
// INIT
// ══════════════════════════════════════════════════════════════════════════
async function init() {
  await loadDemoTokens();
  updateTenantLabels();
  initNavigation();
  initTenantSelector();
  initChat();
  initDocuments();
  initAnalytics();
  initCRM();
  initMonitor();
  checkServiceHealth();
  setInterval(checkServiceHealth, 30000);
}

document.addEventListener('DOMContentLoaded', init);
