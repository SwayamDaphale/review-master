/**
 * Popup user interface logic for Review Master Extension.
 * Supports generalized product extraction, dynamic specification rendering,
 * tab-scoped session persistence across popup close/tab switches,
 * automatic job polling resume, and a multi-tab comparison shortlist handoff.
 */

const API_BASE_URL = 'http://localhost:8000';
const WEB_BASE_URL = 'http://localhost:5173';
const SHORTLIST_STORAGE_KEY = 'rm_compare_shortlist';
const MAX_SHORTLIST_ITEMS = 3;
const MAX_POLLS = 25;
const POLL_INTERVAL_MS = 1500;

let activeTabId = null;
let activeTabUrl = null;
let currentRecord = null;
let lastJobId = null;
let resolvedVariantId = null;
let resolvedProductName = null;
let resolvedVariantLabel = null;
let resolvedCategoryKey = null;
let activePollTimer = null;

const extractBtn = document.getElementById('extractBtn');
const downloadBtn = document.getElementById('downloadBtn');
const openWebBtn = document.getElementById('openWebBtn');
const submitBtn = document.getElementById('submitBtn');
const compareBtn = document.getElementById('compareBtn');
const clearStateBtn = document.getElementById('clearStateBtn');
const statusIndicator = document.getElementById('statusIndicator');
const messageContainer = document.getElementById('messageContainer');
const submitStatusContainer = document.getElementById('submitStatusContainer');
const submitStatusText = document.getElementById('submitStatusText');
const jobIdText = document.getElementById('jobIdText');
const identityMatchText = document.getElementById('identityMatchText');
const resolvedVariantRow = document.getElementById('resolvedVariantRow');
const resolvedVariantText = document.getElementById('resolvedVariantText');
const shortlistContainer = document.getElementById('shortlistContainer');
const shortlistCount = document.getElementById('shortlistCount');
const shortlistItems = document.getElementById('shortlistItems');
const clearShortlistBtn = document.getElementById('clearShortlistBtn');
const openCompareWebBtn = document.getElementById('openCompareWebBtn');
const resultsContainer = document.getElementById('resultsContainer');
const validationBadge = document.getElementById('validationBadge');

// Summary elements
const productTitleSummary = document.getElementById('productTitleSummary');
const categoryVal = document.getElementById('categoryVal');
const brandVal = document.getElementById('brandVal');
const modelVal = document.getElementById('modelVal');
const configVal = document.getElementById('configVal');
const priceVal = document.getElementById('priceVal');
const ratingVal = document.getElementById('ratingVal');
const availVal = document.getElementById('availVal');
const specsCountVal = document.getElementById('specsCountVal');
const identityVal = document.getElementById('identityVal');

// Tab elements
const tabButtons = document.querySelectorAll('.tab-btn');
const tabContents = document.querySelectorAll('.tab-content');
const dynamicSpecsList = document.getElementById('dynamicSpecsList');
const normalizedJson = document.getElementById('normalizedJson');
const rawJson = document.getElementById('rawJson');
const warningsList = document.getElementById('warningsList');
const warningCount = document.getElementById('warningCount');

// Tab switching inside popup
tabButtons.forEach((btn) => {
  btn.addEventListener('click', () => {
    tabButtons.forEach((b) => b.classList.remove('active'));
    tabContents.forEach((c) => c.classList.remove('active'));
    btn.classList.add('active');
    const tabId = btn.getAttribute('data-tab');
    const target = document.getElementById(tabId);
    if (target) target.classList.add('active');
  });
});

function showMessage(text, type = 'error') {
  if (!messageContainer) return;
  messageContainer.textContent = text;
  messageContainer.className = `message-container message-${type}`;
  messageContainer.classList.remove('hidden');
}

function clearMessage() {
  if (!messageContainer) return;
  messageContainer.textContent = '';
  messageContainer.className = 'message-container hidden';
}

function updateStatus(status, label) {
  if (!statusIndicator) return;
  statusIndicator.className = `status-indicator status-${status}`;
  statusIndicator.textContent = label;
}

function getSessionStorageArea() {
  if (typeof chrome !== 'undefined' && chrome.storage) {
    return chrome.storage.session || chrome.storage.local || null;
  }
  return null;
}

function getLocalStorageArea() {
  if (typeof chrome !== 'undefined' && chrome.storage && chrome.storage.local) {
    return chrome.storage.local;
  }
  return null;
}

function tabStateKey(tabId) {
  return `rm_tab_state_${tabId}`;
}

function extractAsinFromTabUrl(url) {
  if (!url) return null;
  const m = url.match(/\/(?:dp|gp\/product|gp\/aw\/d)\/([A-Z0-9]{10})(?:[/?#]|$)/i);
  return m ? m[1].toUpperCase() : null;
}

function isGeneralizedRecord(record) {
  return Boolean(record && record.contract && record.contract.contract_type === 'generalized_extraction');
}

function getRecordTitle(record) {
  if (!record) return null;
  return isGeneralizedRecord(record)
    ? record.raw_evidence?.title
    : record.raw_extraction?.title;
}

function getRecordAsin(record) {
  if (!record) return null;
  return isGeneralizedRecord(record)
    ? record.product_context?.external_id
    : record.source?.asin;
}

function getRecordSpecs(record) {
  if (!record) return [];
  return isGeneralizedRecord(record)
    ? (record.raw_evidence?.specifications || [])
    : (record.raw_extraction?.specifications_text || []);
}

function getRecordCategory(record) {
  if (resolvedCategoryKey) return resolvedCategoryKey;
  if (!record) return 'pending';
  return isGeneralizedRecord(record)
    ? (record.product_context?.category || 'pending')
    : (record.normalized?.category || 'pending');
}

function buildListingIdentity(url, record) {
  const asin = getRecordAsin(record) || extractAsinFromTabUrl(url) || null;
  let path = '';
  try {
    path = url ? new URL(url).pathname : '';
  } catch {
    path = url || '';
  }
  return { asin, path };
}

function isSameListing(savedIdentity, currentUrl) {
  if (!savedIdentity) return false;
  const currentAsin = extractAsinFromTabUrl(currentUrl);
  if (savedIdentity.asin && currentAsin) {
    return savedIdentity.asin === currentAsin;
  }
  let currentPath = '';
  try {
    currentPath = currentUrl ? new URL(currentUrl).pathname : '';
  } catch {
    currentPath = currentUrl || '';
  }
  return Boolean(savedIdentity.path && currentPath && savedIdentity.path === currentPath);
}

async function readTabState(tabId) {
  const area = getSessionStorageArea();
  if (!area || tabId == null) return null;
  const key = tabStateKey(tabId);
  try {
    const res = await area.get(key);
    return res && res[key] ? res[key] : null;
  } catch {
    return null;
  }
}

async function writeTabState(tabId, patch) {
  const area = getSessionStorageArea();
  if (!area || tabId == null) return;
  const key = tabStateKey(tabId);
  try {
    const existing = (await readTabState(tabId)) || {};
    const next = {
      ...existing,
      ...patch,
      tabId,
      updatedAt: new Date().toISOString(),
    };
    await area.set({ [key]: next });
  } catch {
    // Ignore storage write failure
  }
}

async function clearTabState(tabId) {
  const area = getSessionStorageArea();
  if (!area || tabId == null) return;
  try {
    await area.remove(tabStateKey(tabId));
  } catch {
    // Ignore storage remove failure
  }
}

async function getActiveTab() {
  if (typeof chrome === 'undefined' || !chrome.tabs) return null;
  let tabs = await chrome.tabs.query({ active: true, currentWindow: true });
  let tab = tabs && tabs.length > 0 ? tabs[0] : null;
  if (!tab || !tab.id) {
    tabs = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
    tab = tabs && tabs.length > 0 ? tabs[0] : null;
  }
  return tab;
}

function stopPolling() {
  if (activePollTimer !== null) {
    clearInterval(activePollTimer);
    activePollTimer = null;
  }
}

// --- Multi-Tab Comparison Shortlist (stored in chrome.storage.local) ---

async function readShortlist() {
  const area = getLocalStorageArea();
  if (!area) return [];
  try {
    const res = await area.get(SHORTLIST_STORAGE_KEY);
    return Array.isArray(res?.[SHORTLIST_STORAGE_KEY]) ? res[SHORTLIST_STORAGE_KEY] : [];
  } catch {
    return [];
  }
}

async function writeShortlist(items) {
  const area = getLocalStorageArea();
  if (!area) return;
  try {
    await area.set({ [SHORTLIST_STORAGE_KEY]: items });
  } catch {
    // Ignore storage error
  }
}

async function renderShortlist() {
  if (!shortlistContainer || !shortlistItems || !shortlistCount || !openCompareWebBtn) return;
  const items = await readShortlist();
  shortlistCount.textContent = String(items.length);

  if (items.length === 0) {
    shortlistContainer.classList.add('hidden');
    shortlistItems.innerHTML = '';
    openCompareWebBtn.disabled = true;
    openCompareWebBtn.textContent = 'Compare on Website (Pick 2+)';
    return;
  }

  shortlistContainer.classList.remove('hidden');
  shortlistItems.innerHTML = '';

  items.forEach((item) => {
    const row = document.createElement('div');
    row.style.cssText = 'display:flex;align-items:center;justify-content:space-between;gap:6px;padding:4px 6px;background:#0f172a;border-radius:4px;font-size:11px;';

    const label = document.createElement('span');
    label.style.cssText = 'overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1;';
    label.textContent = item.variant_label || item.product_name || item.variant_id;
    label.title = `${item.product_name || ''} (${item.asin || item.variant_id})`;

    const removeBtn = document.createElement('button');
    removeBtn.type = 'button';
    removeBtn.textContent = '×';
    removeBtn.title = 'Remove from shortlist';
    removeBtn.style.cssText = 'background:transparent;border:none;color:#94a3b8;cursor:pointer;font-size:13px;padding:0 4px;';
    removeBtn.addEventListener('click', async () => {
      const current = await readShortlist();
      const updated = current.filter((x) => x.variant_id !== item.variant_id);
      await writeShortlist(updated);
      await renderShortlist();
    });

    row.appendChild(label);
    row.appendChild(removeBtn);
    shortlistItems.appendChild(row);
  });

  if (items.length >= 2) {
    openCompareWebBtn.disabled = false;
    openCompareWebBtn.textContent = `Compare ${items.length} Products on Website`;
  } else {
    openCompareWebBtn.disabled = true;
    openCompareWebBtn.textContent = 'Add 1 more product to compare';
  }
}

function resetTabUi() {
  stopPolling();
  currentRecord = null;
  lastJobId = null;
  resolvedVariantId = null;
  resolvedProductName = null;
  resolvedVariantLabel = null;
  resolvedCategoryKey = null;

  clearMessage();
  updateStatus('idle', 'Ready');
  if (resultsContainer) resultsContainer.classList.add('hidden');
  if (submitStatusContainer) submitStatusContainer.classList.add('hidden');
  if (resolvedVariantRow) resolvedVariantRow.classList.add('hidden');
  const inlineWarnings = document.getElementById('inlineWarnings');
  if (inlineWarnings) {
    inlineWarnings.innerHTML = '';
    inlineWarnings.classList.add('hidden');
  }
  if (extractBtn) {
    extractBtn.classList.remove('secondary-btn');
    extractBtn.classList.add('primary-btn');
    extractBtn.textContent = 'Extract Product Data';
  }
  if (downloadBtn) downloadBtn.disabled = true;
  if (openWebBtn) {
    openWebBtn.disabled = true;
    openWebBtn.classList.add('hidden');
  }
  if (submitBtn) {
    submitBtn.disabled = true;
    submitBtn.classList.add('hidden');
  }
  if (compareBtn) {
    compareBtn.disabled = true;
    compareBtn.classList.add('hidden');
  }
  if (clearStateBtn) {
    clearStateBtn.classList.add('hidden');
  }
}

function renderDynamicSpecs(specs) {
  if (!dynamicSpecsList) return;
  dynamicSpecsList.innerHTML = '';
  if (!Array.isArray(specs) || specs.length === 0) {
    dynamicSpecsList.innerHTML = '<div style="color: #94a3b8; font-size: 11px;">No specifications captured on this page.</div>';
    return;
  }

  specs.forEach((s) => {
    const row = document.createElement('div');
    row.style.cssText = 'display:flex;justify-content:space-between;gap:8px;padding:4px 0;border-bottom:1px solid #1e293b;font-size:11px;';

    const left = document.createElement('span');
    left.style.cssText = 'color:#94a3b8;flex:0 0 42%;word-break:break-word;';
    left.textContent = s.section ? `[${s.section}] ${s.label}` : s.label;

    const right = document.createElement('span');
    right.style.cssText = 'color:#e2e8f0;flex:1;text-align:right;word-break:break-word;';
    right.textContent = s.value;

    row.appendChild(left);
    row.appendChild(right);
    dynamicSpecsList.appendChild(row);
  });
}

function renderResults(record) {
  const gen = isGeneralizedRecord(record);
  const val = record.validation || {};
  const specs = getRecordSpecs(record);

  productTitleSummary.textContent = getRecordTitle(record) || 'Untitled Product';

  const catText = getRecordCategory(record);
  if (categoryVal) {
    categoryVal.textContent = catText === 'pending' || catText === 'unknown'
      ? 'Pending Classification'
      : catText;
  }

  if (gen) {
    const ctx = record.product_context || {};
    const ext = record.extracted_data || {};
    brandVal.textContent = ctx.brand_hint || '(Not found)';
    modelVal.textContent = ctx.model_hint || '(Not found)';
    configVal.textContent = ctx.variant_hint || '(Standard / Single)';
    priceVal.textContent = ext.price_amount !== null && ext.price_amount !== undefined
      ? `₹ ${Number(ext.price_amount).toLocaleString('en-IN')}`
      : 'Price unavailable';
    if (ratingVal) {
      ratingVal.textContent = ext.rating !== null && ext.rating !== undefined
        ? `${ext.rating} / 5 (${ext.review_count ?? 0})`
        : 'N/A';
    }
    if (availVal) {
      availVal.textContent = ext.availability || 'unknown';
    }
  } else {
    const norm = record.normalized || {};
    brandVal.textContent = norm.brand || '(Not found)';
    modelVal.textContent = norm.model_name || norm.model_number || '(Not found)';
    const ramStr = norm.ram_gb ? `${norm.ram_gb} GB RAM` : null;
    const storStr = norm.storage_gb ? `${norm.storage_gb} GB` : null;
    configVal.textContent = [ramStr, storStr].filter(Boolean).join(' / ') || 'null';
    priceVal.textContent = norm.price_amount !== null && norm.price_amount !== undefined
      ? `₹ ${Number(norm.price_amount).toLocaleString('en-IN')}`
      : 'Price unavailable';
    if (ratingVal) {
      ratingVal.textContent = norm.rating !== null && norm.rating !== undefined
        ? `${norm.rating} / 5 (${norm.review_count ?? 0})`
        : 'N/A';
    }
    if (availVal) {
      availVal.textContent = norm.availability || 'unknown';
    }
  }

  if (specsCountVal) {
    specsCountVal.textContent = `${specs.length} fields`;
  }
  identityVal.textContent = (val && val.identity_status) ? val.identity_status.toUpperCase() : 'UNKNOWN';

  validationBadge.textContent = (val && val.status) ? val.status : 'unknown';
  validationBadge.className = `badge badge-${(val && val.status) ? val.status : 'invalid'}`;
  updateStatus(
    (val && val.status === 'valid') ? 'valid' : ((val && val.status === 'needs_review') ? 'needs-review' : 'invalid'),
    (val && val.status) ? val.status.toUpperCase() : 'UNKNOWN'
  );

  renderDynamicSpecs(specs);
  if (normalizedJson) normalizedJson.textContent = JSON.stringify(gen ? record.extracted_data : (record.normalized || {}), null, 2);
  if (rawJson) rawJson.textContent = JSON.stringify(gen ? record.raw_evidence : (record.raw_extraction || {}), null, 2);

  const inlineWarnings = document.getElementById('inlineWarnings');
  const allIssues = [...(val.errors || []).map((e) => `[ERROR] ${e}`), ...(val.warnings || [])];
  if (warningCount) warningCount.textContent = String(allIssues.length);
  if (warningsList) warningsList.innerHTML = '';

  if (inlineWarnings) {
    inlineWarnings.innerHTML = '';
    if (allIssues.length > 0) {
      inlineWarnings.classList.remove('hidden');
      allIssues.forEach((w) => {
        const div = document.createElement('div');
        div.className = 'warning-item';
        div.textContent = w;
        inlineWarnings.appendChild(div);
      });
    } else {
      inlineWarnings.classList.add('hidden');
    }
  }

  resultsContainer.classList.remove('hidden');
  if (downloadBtn) downloadBtn.disabled = false;
  if (clearStateBtn) clearStateBtn.classList.remove('hidden');
  if (extractBtn) {
    extractBtn.classList.remove('primary-btn');
    extractBtn.classList.add('secondary-btn');
    extractBtn.textContent = 'Re-extract';
  }
  if (openWebBtn) {
    openWebBtn.disabled = !resolvedVariantId;
    openWebBtn.classList.remove('hidden');
  }
  if (submitBtn && getRecordTitle(record)) {
    submitBtn.disabled = val.status === 'invalid';
    submitBtn.classList.remove('hidden');
    submitBtn.textContent = 'Submit to Review Master';
  }
}

function applyIdentityState(idData) {
  if (!idData) return;
  const matchState = idData.match_state || 'unmatched';
  if (idData.category_key) {
    resolvedCategoryKey = idData.category_key;
    if (categoryVal) categoryVal.textContent = resolvedCategoryKey;
  }
  resolvedProductName = idData.product_name || (isGeneralizedRecord(currentRecord) ? currentRecord?.product_context?.model_hint : currentRecord?.normalized?.model_name) || null;
  resolvedVariantLabel = idData.variant_label || null;

  if (idData.variant_id) {
    resolvedVariantId = idData.variant_id;
    if (identityMatchText) {
      identityMatchText.textContent = matchState === 'confirmed' ? 'CONFIRMED MATCH' : 'PROBABLE MATCH';
    }
    if (resolvedVariantRow && resolvedVariantText) {
      resolvedVariantRow.classList.remove('hidden');
      resolvedVariantText.textContent = String(idData.variant_id);
    }
    if (compareBtn) {
      compareBtn.disabled = false;
      compareBtn.classList.remove('hidden');
    }
  } else if (idData.classification_status === 'needs_review' || idData.review_queue_id) {
    resolvedVariantId = null;
    if (identityMatchText) {
      identityMatchText.textContent = 'PENDING REVIEW (New Category / Attributes)';
    }
    const proposedLabel = idData.proposed_category_name || idData.proposed_category_key;
    if (categoryVal && proposedLabel) {
      categoryVal.textContent = `${proposedLabel} (Pending Review)`;
    }
    if (compareBtn) {
      compareBtn.disabled = true;
      compareBtn.classList.add('hidden');
    }
    showMessage(
      proposedLabel
        ? `Proposed category: ${proposedLabel} — awaiting approval`
        : 'This listing is queued for category/attribute review and cannot be added to comparison until approved.',
      'info'
    );
  } else if (idData.product_id && !idData.variant_id) {
    resolvedVariantId = null;
    if (identityMatchText) {
      identityMatchText.textContent = 'PRODUCT MATCHED (Variant Pending)';
    }
    if (compareBtn) {
      compareBtn.disabled = true;
      compareBtn.classList.add('hidden');
    }
    showMessage('Product matched, but exact variant is still pending resolution — cannot be added to comparison yet.', 'info');
  } else {
    resolvedVariantId = null;
    if (identityMatchText) {
      identityMatchText.textContent = idData.classification_status === 'failed'
        ? 'CLASSIFICATION FAILED'
        : matchState.toUpperCase();
    }
    if (compareBtn) {
      compareBtn.disabled = true;
      compareBtn.classList.add('hidden');
    }
    showMessage(
      idData.classification_error
        ? `Classification failed: ${idData.classification_error}`
        : 'Listing is not yet matched to a catalog variant — cannot be added to comparison yet.',
      'warning'
    );
  }
}

async function runIdentityResolution(record, jobResult = null) {
  if (jobResult && jobResult.category_key) {
    resolvedCategoryKey = jobResult.category_key;
    if (categoryVal) categoryVal.textContent = resolvedCategoryKey;
  }

  if (jobResult && (jobResult.capture_id || jobResult.variant_id)) {
    const capOrVarId = jobResult.capture_id || jobResult.variant_id;
    const isFailed = jobResult.status === 'classification_failed' || jobResult.classification_status === 'failed' || jobResult.classification_status === 'timeout';
    if (isFailed) {
      resolvedVariantId = null;
      if (identityMatchText) identityMatchText.textContent = 'Classification failed';
      if (submitStatusText) submitStatusText.textContent = 'Retry needed';
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.textContent = 'Retry';
      }
      showMessage(jobResult.error || 'Classification failed. Your capture is preserved — click Retry.', 'warning');
      return;
    }
    const readyState = {
      match_state: 'confirmed',
      capture_id: jobResult.capture_id || null,
      variant_id: capOrVarId,
      product_name: jobResult.product_name || null,
      variant_label: jobResult.variant_label || null,
      category_key: jobResult.category_key || null,
      classification_status: jobResult.classification_status || 'classified',
    };
    applyIdentityState(readyState);
    if (jobResult.capture_id) {
      if (submitStatusText) submitStatusText.textContent = 'Ready to compare';
      if (identityMatchText) identityMatchText.textContent = 'Ready';
    }
    if (openWebBtn) {
      openWebBtn.disabled = false;
      openWebBtn.classList.remove('hidden');
    }
    await writeTabState(activeTabId, { identity: readyState });
    return;
  }

  // Fallback for legacy ingestion results without capture_id
  if (jobResult && jobResult.classification_status === 'needs_review') {
    const syntheticIdentity = {
      match_state: jobResult.match_state || 'unmatched',
      product_id: jobResult.product_id || null,
      variant_id: jobResult.variant_id || null,
      product_name: jobResult.product_name || null,
      variant_label: jobResult.variant_label || null,
      category_key: jobResult.category_key || null,
      classification_status: jobResult.classification_status || null,
      classification_error: jobResult.classification_error || null,
      proposed_category_key: jobResult.proposed_category_key || null,
      proposed_category_name: jobResult.proposed_category_name || null,
      review_queue_id: jobResult.review_queue_id || null,
    };
    applyIdentityState(syntheticIdentity);
    await writeTabState(activeTabId, { identity: syntheticIdentity });
    return;
  }

  const gen = isGeneralizedRecord(record);
  const resolvePayload = {
    marketplace_code: 'amazon.in',
    asin: getRecordAsin(record) || extractAsinFromTabUrl(activeTabUrl) || 'UNKNOWN',
    category: getRecordCategory(record) || 'smartphone',
    title: getRecordTitle(record) || '',
    brand: gen ? (record.product_context?.brand_hint || null) : (record.normalized?.brand || null),
    model_name: gen ? (record.product_context?.model_hint || null) : (record.normalized?.model_name || null),
    model_number: gen ? null : (record.normalized?.model_number || null),
    ram_gb: gen ? null : (record.normalized?.ram_gb ?? null),
    storage_gb: gen ? null : (record.normalized?.storage_gb ?? null),
  };

  const idRes = await fetch(`${API_BASE_URL}/api/v1/identity/resolve`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(resolvePayload),
  });

  if (!idRes.ok) {
    const errData = await idRes.json().catch(() => null);
    const msg = errData?.detail || `Identity resolution failed (HTTP ${idRes.status})`;
    if (identityMatchText) identityMatchText.textContent = 'RESOLUTION ERROR';
    showMessage(typeof msg === 'string' ? msg : JSON.stringify(msg), 'warning');
    await writeTabState(activeTabId, {
      identity: { error: typeof msg === 'string' ? msg : JSON.stringify(msg) },
    });
    return;
  }

  const idData = await idRes.json();
  if (jobResult) {
    if (!idData.category_key && jobResult.category_key) idData.category_key = jobResult.category_key;
    if (!idData.classification_status && jobResult.classification_status) idData.classification_status = jobResult.classification_status;
    if (!idData.classification_error && jobResult.classification_error) idData.classification_error = jobResult.classification_error;
  }
  applyIdentityState(idData);
  await writeTabState(activeTabId, { identity: idData });
}

let lastCaptureId = null;
let retryExistingStatus = false;
let cachedAccessToken = null;

async function ensureAccessToken(forceRefresh = false) {
  if (cachedAccessToken && !forceRefresh) {
    return cachedAccessToken;
  }
  try {
    const refreshRes = await fetch(`${API_BASE_URL}/api/v1/auth/refresh`, {
      method: 'POST',
      credentials: 'include',
    });
    if (!refreshRes.ok) {
      cachedAccessToken = null;
      return null;
    }
    const refreshData = await refreshRes.json().catch(() => null);
    cachedAccessToken = (refreshData && refreshData.access_token) || null;
    return cachedAccessToken;
  } catch {
    cachedAccessToken = null;
    return null;
  }
}

function startPollingJob(jobId, initialPollCount = 0, captureId = null) {
  stopPolling();
  let pollCount = initialPollCount;
  const targetCaptureId = captureId || lastCaptureId;

  const pollOnce = async () => {
    pollCount++;
    try {
      const statusUrl = targetCaptureId
        ? `${API_BASE_URL}/api/v1/captures/${targetCaptureId}`
        : `${API_BASE_URL}/api/v1/ingestion-jobs/${jobId}`;
      let token = await ensureAccessToken(false);
      const buildHeaders = (tok) => (tok ? { Authorization: `Bearer ${tok}` } : {});
      let statusRes = await fetch(statusUrl, {
        credentials: 'include',
        headers: buildHeaders(token),
      });
      if (statusRes.status === 401) {
        token = await ensureAccessToken(true);
        if (token) {
          statusRes = await fetch(statusUrl, {
            credentials: 'include',
            headers: buildHeaders(token),
          });
        }
      }
      if (!statusRes.ok) {
        if (statusRes.status === 401) {
          stopPolling();
          retryExistingStatus = Boolean(targetCaptureId || jobId);
          if (submitBtn) {
            submitBtn.disabled = false;
            if (retryExistingStatus) submitBtn.textContent = 'Retry';
          }
          if (submitStatusText) {
            submitStatusText.textContent = 'Sign in required (HTTP 401)';
          }
          showMessage(`Sign in to Review Master (${WEB_BASE_URL}), then click Retry to check this capture.`, 'warning');
          return;
        }
        if (pollCount >= MAX_POLLS) {
          stopPolling();
          retryExistingStatus = Boolean(targetCaptureId || jobId);
          if (submitBtn) {
            submitBtn.disabled = false;
            if (retryExistingStatus) submitBtn.textContent = 'Retry';
          }
          showMessage(`Could not verify job status (HTTP ${statusRes.status}). You can retry.`, 'warning');
        }
        return;
      }

      const statusData = await statusRes.json();
      const rawStatus = (statusData.status || 'pending').toLowerCase();
      const jobStatus = targetCaptureId
        ? (rawStatus === 'ready'
            ? 'completed'
            : (rawStatus === 'classification_failed' || rawStatus === 'expired' ? 'failed' : 'processing'))
        : rawStatus;
      const jobResult = targetCaptureId
        ? {
            capture_id: statusData.id || targetCaptureId,
            category_key: statusData.category_key || null,
            product_name: statusData.title || null,
            variant_label: statusData.variant_label || null,
            classification_status: statusData.classification_status || null,
            status: statusData.status || null,
            error: statusData.error_message || null,
          }
        : (statusData.result_summary || statusData.result || null);

      if (submitStatusText) {
        submitStatusText.textContent = `Job ${jobStatus.toUpperCase()}`;
      }

      await writeTabState(activeTabId, {
        ingestion: {
          jobId,
          captureId: targetCaptureId,
          status: jobStatus,
          result: jobResult,
          error: statusData.error_message || null,
        },
      });

      if (jobStatus === 'completed') {
        stopPolling();
        retryExistingStatus = false;
        if (submitBtn) {
          submitBtn.disabled = false;
          submitBtn.textContent = 'Submit to Review Master';
        }
        try {
          await runIdentityResolution(currentRecord, jobResult);
        } catch (err) {
          if (identityMatchText) identityMatchText.textContent = 'RESOLUTION ERROR';
          showMessage(`Identity resolution error: ${err.message || 'Network error'}`, 'warning');
        }
      } else if (jobStatus === 'failed') {
        stopPolling();
        retryExistingStatus = false;
        if (submitBtn) submitBtn.disabled = false;
        const errMsg = statusData.error_message || 'Background ingestion job failed.';
        if (identityMatchText) identityMatchText.textContent = 'INGESTION FAILED';
        showMessage(`Ingestion failed: ${errMsg}`, 'error');
        await writeTabState(activeTabId, { lastError: `Ingestion failed: ${errMsg}` });
      } else if (pollCount >= MAX_POLLS) {
        stopPolling();
        retryExistingStatus = Boolean(targetCaptureId || jobId);
        if (submitBtn) {
          submitBtn.disabled = false;
          if (retryExistingStatus) submitBtn.textContent = 'Retry';
        }
        showMessage('Ingestion is still processing in background. Reopen or click Retry to check again.', 'warning');
      }
    } catch {
      if (pollCount >= MAX_POLLS) {
        stopPolling();
        retryExistingStatus = Boolean(targetCaptureId || jobId);
        if (submitBtn) {
          submitBtn.disabled = false;
          if (retryExistingStatus) submitBtn.textContent = 'Retry';
        }
        showMessage('Lost connection while polling ingestion job.', 'warning');
      }
    }
  };

  pollOnce();
  activePollTimer = setInterval(pollOnce, POLL_INTERVAL_MS);
}

// --- Restore Tab-Scoped State on Popup Open ---
async function initPopup() {
  await renderShortlist();

  const tab = await getActiveTab();
  if (!tab || !tab.id) return;

  activeTabId = tab.id;
  activeTabUrl = tab.url || '';

  const saved = await readTabState(activeTabId);
  if (!saved || !saved.record) return;

  if (!isSameListing(saved.listingIdentity, activeTabUrl)) {
    await clearTabState(activeTabId);
    return;
  }

  currentRecord = saved.record;
  if (saved.identity?.category_key) {
    resolvedCategoryKey = saved.identity.category_key;
  } else if (saved.ingestion?.result_summary?.category_key || saved.ingestion?.result?.category_key) {
    resolvedCategoryKey = saved.ingestion?.result_summary?.category_key || saved.ingestion?.result?.category_key;
  }
  renderResults(currentRecord);

  if (saved.lastError) {
    showMessage(saved.lastError, 'warning');
  }

  if (saved.ingestion && saved.ingestion.jobId) {
    lastJobId = saved.ingestion.jobId;
    if (submitStatusContainer) submitStatusContainer.classList.remove('hidden');
    if (jobIdText) jobIdText.textContent = lastJobId;
    const st = (saved.ingestion.status || 'pending').toLowerCase();
    if (submitStatusText) submitStatusText.textContent = `Job ${st.toUpperCase()}`;

    const storedJobResult = saved.ingestion.result_summary || saved.ingestion.result || null;
    if (saved.identity && saved.identity.variant_id) {
      applyIdentityState(saved.identity);
    } else if (st === 'completed' && storedJobResult && (storedJobResult.variant_id || storedJobResult.classification_status === 'needs_review')) {
      await runIdentityResolution(currentRecord, storedJobResult).catch(() => {});
    } else if (st === 'completed') {
      try {
        const refreshRes = await fetch(`${API_BASE_URL}/api/v1/ingestion-jobs/${lastJobId}`);
        if (refreshRes.ok) {
          const refreshData = await refreshRes.json();
          const refreshedResult = refreshData.result_summary || refreshData.result || null;
          await writeTabState(activeTabId, {
            ingestion: {
              jobId: lastJobId,
              status: (refreshData.status || st).toLowerCase(),
              result: refreshedResult,
              error: refreshData.error_message || null,
            },
          });
          await runIdentityResolution(currentRecord, refreshedResult);
        } else if (saved.identity && (saved.identity.match_state || saved.identity.classification_status)) {
          applyIdentityState(saved.identity);
        } else {
          await runIdentityResolution(currentRecord, storedJobResult);
        }
      } catch {
        if (saved.identity && (saved.identity.match_state || saved.identity.classification_status)) {
          applyIdentityState(saved.identity);
        }
      }
    } else if (st === 'pending' || st === 'running' || st === 'accepted') {
      if (submitBtn) submitBtn.disabled = true;
      if (identityMatchText) identityMatchText.textContent = 'Pending Ingestion';
      startPollingJob(lastJobId);
    } else if (st === 'failed') {
      if (identityMatchText) identityMatchText.textContent = 'INGESTION FAILED';
    }
  }
}

// --- Event Listeners ---

if (extractBtn) {
  extractBtn.addEventListener('click', async () => {
    stopPolling();
    clearMessage();
    updateStatus('extracting', 'Extracting...');
    if (resultsContainer) resultsContainer.classList.add('hidden');
    const inlineWarnings = document.getElementById('inlineWarnings');
    if (inlineWarnings) {
      inlineWarnings.innerHTML = '';
      inlineWarnings.classList.add('hidden');
    }
    if (downloadBtn) downloadBtn.disabled = true;
  if (openWebBtn) {
    openWebBtn.disabled = true;
    openWebBtn.classList.add('hidden');
  }
  if (submitBtn) {
    submitBtn.disabled = true;
    submitBtn.classList.add('hidden');
  }
  if (compareBtn) {
    compareBtn.disabled = true;
    compareBtn.classList.add('hidden');
  }
  if (submitStatusContainer) {
    submitStatusContainer.classList.add('hidden');
  }
  lastJobId = null;
  resolvedVariantId = null;
  resolvedCategoryKey = null;
  updateStatus('extracting', 'Extracting...');

  try {
    const tab = await getActiveTab();
    if (!tab || !tab.id || !tab.url) {
      showMessage('Could not identify the active browser tab. Please ensure a tab is active.', 'error');
      updateStatus('invalid', 'Tab Error');
      return;
    }

    activeTabId = tab.id;
    activeTabUrl = tab.url;

    const isAmazonIn = activeTabUrl.startsWith('https://www.amazon.in/') || activeTabUrl.startsWith('https://amazon.in/');
    if (!isAmazonIn) {
      showMessage('Unsupported page: Review Master only operates on Amazon India (https://www.amazon.in/) product pages.', 'error');
      updateStatus('invalid', 'Unsupported URL');
      return;
    }

    if (tab.status === 'loading') {
      showMessage('Page is still loading. Please wait 2 seconds for the Amazon page to finish loading and try again.', 'warning');
      updateStatus('needs-review', 'Page Loading');
      return;
    }

    let injectionResults;
    try {
      const fn = (typeof extractAmazonProductData === 'function')
        ? extractAmazonProductData
        : (typeof window !== 'undefined' && typeof window.extractAmazonProductData === 'function')
          ? window.extractAmazonProductData
          : null;

      if (fn) {
        injectionResults = await chrome.scripting.executeScript({
          target: { tabId: tab.id },
          func: fn,
        });
      } else {
        injectionResults = await chrome.scripting.executeScript({
          target: { tabId: tab.id },
          files: ['src/content-script.js'],
        });
      }
    } catch (injectErr) {
      const msg = injectErr.message || String(injectErr);
      if (msg.includes('Cannot access') || msg.includes('permission')) {
        showMessage('Permission error: Unable to access this tab. Ensure the active tab is https://www.amazon.in/', 'error');
        updateStatus('invalid', 'Permission Denied');
      } else {
        showMessage(`Script injection failed: ${msg}`, 'error');
        updateStatus('invalid', 'Injection Error');
      }
      return;
    }

    if (!Array.isArray(injectionResults) || injectionResults.length === 0) {
      showMessage('No result received from content script execution. Try refreshing the Amazon tab.', 'error');
      updateStatus('invalid', 'Empty Result');
      return;
    }

    const firstResult = injectionResults[0];
    const payload = firstResult ? firstResult.result : null;

    if (!payload) {
      showMessage('Failed to inspect the page DOM. Ensure the product page is fully rendered.', 'error');
      updateStatus('invalid', 'No Data Returned');
      return;
    }

    if (payload.error) {
      const errType = payload.error;
      const errMsg = payload.message || 'Page is unsupported or extraction could not complete.';
      showMessage(`[${errType}] ${errMsg}`, 'error');
      updateStatus('invalid', errType);
      return;
    }

    currentRecord = payload;
    const listingIdentity = buildListingIdentity(activeTabUrl, currentRecord);

    if (!getRecordTitle(payload)) {
      const warnMsg = 'Product title not found: Verify this is a single product listing.';
      showMessage(warnMsg, 'warning');
      updateStatus('needs-review', 'Product Not Found');
      renderResults(currentRecord);
      await writeTabState(activeTabId, {
        listingIdentity,
        record: currentRecord,
        ingestion: null,
        identity: null,
        lastError: warnMsg,
      });
      return;
    }

    renderResults(currentRecord);
    await writeTabState(activeTabId, {
      listingIdentity,
      record: currentRecord,
      ingestion: null,
      identity: null,
      lastError: null,
    });
  } catch (err) {
    showMessage(`Unexpected extraction error: ${err.message || 'Unable to execute content script.'}`, 'error');
    updateStatus('invalid', 'Execution Error');
  }
  });
}

if (submitBtn) {
  submitBtn.addEventListener('click', async () => {
    if (!currentRecord) return;
    clearMessage();
    if (retryExistingStatus && (lastCaptureId || lastJobId)) {
      submitBtn.disabled = true;
      if (submitStatusText) {
        submitStatusText.textContent = 'Checking existing submission...';
      }
      startPollingJob(lastJobId, 0, lastCaptureId);
      return;
    }

    submitBtn.disabled = true;
    if (submitStatusContainer) {
      submitStatusContainer.classList.remove('hidden');
      submitStatusText.textContent = 'Submitting to Review Master backend...';
      jobIdText.textContent = 'Allocating...';
      if (identityMatchText) identityMatchText.textContent = 'Pending Ingestion';
      if (resolvedVariantRow) resolvedVariantRow.classList.add('hidden');
    }

    try {
      let token = await ensureAccessToken(false);
      if (!token) {
        if (submitStatusText) submitStatusText.textContent = 'Sign in required (HTTP 401)';
        showMessage(`Sign in to Review Master (${WEB_BASE_URL}), then click Submit to continue.`, 'warning');
        submitBtn.disabled = false;
        return;
      }

      const postIngest = (tok) => fetch(`${API_BASE_URL}/api/v1/captures/ingest`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${tok}`,
        },
        credentials: 'include',
        body: JSON.stringify(currentRecord),
      });

      let response = await postIngest(token);
      if (response.status === 401) {
        token = await ensureAccessToken(true);
        if (token) {
          response = await postIngest(token);
        }
      }

      const data = await response.json().catch(() => null);

      if (!response.ok) {
        const errorMsg = data && data.detail
          ? (typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail))
          : `HTTP ${response.status} ${response.statusText}`;
        const fullErr = `Backend submission rejected: ${errorMsg}`;
        showMessage(fullErr, 'error');
        if (submitStatusText) submitStatusText.textContent = `Rejected (${response.status})`;
        await writeTabState(activeTabId, {
          ingestion: { jobId: null, status: 'rejected', error: fullErr },
          lastError: fullErr,
        });
        submitBtn.disabled = false;
        return;
      }

      lastJobId = data.job_id || null;
      lastCaptureId = data.ingestion_id || null;
      retryExistingStatus = false;
      const isDup = Boolean(data.duplicate || data.is_duplicate);
      if (submitStatusText) {
        submitStatusText.textContent = isDup
          ? 'Accepted (Duplicate / Idempotent Cached)'
          : 'Accepted (Processing Scheduled)';
      }
      if (jobIdText) {
        jobIdText.textContent = lastJobId || 'N/A';
      }

      await writeTabState(activeTabId, {
        ingestion: {
          jobId: lastJobId,
          captureId: lastCaptureId,
          status: (data.status || 'accepted').toLowerCase(),
          isDuplicate: isDup,
          error: null,
        },
        lastError: null,
      });

      if (lastCaptureId || lastJobId) {
        startPollingJob(lastJobId, 0, lastCaptureId);
      } else {
        submitBtn.disabled = false;
      }
    } catch (netErr) {
      const errMsg = `Network error connecting to backend: ${netErr.message || 'Connection refused at localhost:8000'}`;
      showMessage(errMsg, 'error');
      if (submitStatusText) submitStatusText.textContent = 'Network Connection Failed';
      await writeTabState(activeTabId, { lastError: errMsg });
      submitBtn.disabled = false;
    }
  });
}

if (compareBtn) {
  compareBtn.addEventListener('click', async () => {
    if (!resolvedVariantId) {
      showMessage('No resolved variant available to add to comparison shortlist.', 'warning');
      return;
    }
    clearMessage();

    const shortlist = await readShortlist();
    if (shortlist.some((x) => x.variant_id === resolvedVariantId)) {
      showMessage('This variant is already in your comparison shortlist.', 'info');
      return;
    }

    const category = resolvedCategoryKey || getRecordCategory(currentRecord) || 'smartphone';
    if (shortlist.length > 0 && shortlist[0].category && shortlist[0].category !== category) {
      showMessage(`Cannot mix categories in comparison (${shortlist[0].category} vs ${category}). Clear shortlist first.`, 'error');
      return;
    }

    if (shortlist.length >= MAX_SHORTLIST_ITEMS) {
      showMessage(`Comparison shortlist is full (max ${MAX_SHORTLIST_ITEMS} items). Remove one item first.`, 'warning');
      return;
    }

    const entry = {
      variant_id: resolvedVariantId,
      product_name: resolvedProductName || getRecordTitle(currentRecord) || 'Product',
      variant_label: resolvedVariantLabel || resolvedProductName || resolvedVariantId,
      category,
      asin: getRecordAsin(currentRecord) || extractAsinFromTabUrl(activeTabUrl) || null,
    };

    const updated = [...shortlist, entry];
    await writeShortlist(updated);
    await renderShortlist();
    showMessage(
      updated.length >= 2
        ? 'Added to shortlist! Click "Compare Products on Website" below to view the comparison.'
        : 'Added to shortlist! Extract 1 more product in another tab to compare.',
      'info'
    );
  });
}

if (clearShortlistBtn) {
  clearShortlistBtn.addEventListener('click', async () => {
    await writeShortlist([]);
    await renderShortlist();
    clearMessage();
  });
}

if (openCompareWebBtn) {
  openCompareWebBtn.addEventListener('click', async () => {
    const items = await readShortlist();
    if (items.length < 2) {
      showMessage('Select at least two products in the shortlist to compare.', 'warning');
      return;
    }
    const ids = items.map((x) => x.capture_id || x.variant_id).join(',');
    const useCaptureParam = items.some((x) => Boolean(x.capture_id));
    const targetUrl = useCaptureParam
      ? `${WEB_BASE_URL}/app/compare?captures=${encodeURIComponent(ids)}`
      : `${WEB_BASE_URL}/app/compare?ids=${encodeURIComponent(ids)}`;
    if (typeof chrome !== 'undefined' && chrome.tabs && typeof chrome.tabs.create === 'function') {
      chrome.tabs.create({ url: targetUrl });
    } else if (typeof window !== 'undefined') {
      window.open(targetUrl, '_blank');
    }
  });
}

if (clearStateBtn) {
  clearStateBtn.addEventListener('click', async () => {
    await clearTabState(activeTabId);
    resetTabUi();
  });
}

if (openWebBtn) {
  openWebBtn.addEventListener('click', async () => {
    if (resolvedVariantId) {
      const targetUrl = `${WEB_BASE_URL}/app/captures/${encodeURIComponent(resolvedVariantId)}`;
      if (typeof chrome !== 'undefined' && chrome.tabs && typeof chrome.tabs.create === 'function') {
        chrome.tabs.create({ url: targetUrl });
      } else if (typeof window !== 'undefined') {
        window.open(targetUrl, '_blank');
      }
      return;
    }
    if (!currentRecord) return;
    clearMessage();
    openWebBtn.disabled = true;

    try {
      const tokenRes = await fetch(`${API_BASE_URL}/api/v1/import-tokens`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          job_id: lastJobId || undefined,
          context_data: {
            asin: getRecordAsin(currentRecord) || 'UNKNOWN',
            title: getRecordTitle(currentRecord) || '',
          },
        }),
      });

      if (!tokenRes.ok) {
        throw new Error('Failed to create single-use handoff token.');
      }

      const tokenData = await tokenRes.json();
      const code = tokenData.import_code;
      const targetUrl = `${WEB_BASE_URL}/app/import?code=${encodeURIComponent(code)}`;

      if (typeof chrome !== 'undefined' && chrome.tabs && typeof chrome.tabs.create === 'function') {
        chrome.tabs.create({ url: targetUrl });
      } else if (typeof window !== 'undefined') {
        window.open(targetUrl, '_blank');
      }
      showMessage('Secure single-use handoff initiated. Opening web application...', 'info');
    } catch (err) {
      showMessage(`Handoff error: ${err.message}. Ensure Review Master backend is running.`, 'error');
    } finally {
      if (openWebBtn) openWebBtn.disabled = false;
    }
  });
}

if (downloadBtn) {
  downloadBtn.addEventListener('click', () => {
    if (!currentRecord) return;
    const asin = getRecordAsin(currentRecord) || 'record';
    const timestamp = new Date().toISOString().replace(/[:.]/g, '-');
    const filename = `product-extraction-${asin}-${timestamp}.json`;

    const blob = new Blob([JSON.stringify(currentRecord, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  });
}

// Initialize popup on open (only in browser/extension DOM environment)
if (typeof document !== 'undefined' && typeof chrome !== 'undefined' && chrome.tabs) {
  initPopup();
}
