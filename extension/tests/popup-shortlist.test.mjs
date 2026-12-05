import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const POPUP_JS_PATH = path.resolve(__dirname, '../popup/popup.js');
const POPUP_SOURCE = fs.readFileSync(POPUP_JS_PATH, 'utf8');

function makeElement(id = '') {
  const classes = new Set();
  const listeners = {};
  return {
    id,
    textContent: '',
    innerHTML: '',
    disabled: false,
    dataset: {},
    style: { cssText: '' },
    appendChild: () => {},
    classList: {
      add: (...c) => c.forEach((x) => classes.add(x)),
      remove: (...c) => c.forEach((x) => classes.delete(x)),
      contains: (c) => classes.has(c),
    },
    addEventListener: (ev, fn) => {
      listeners[ev] = listeners[ev] || [];
      listeners[ev].push(fn);
    },
    click: async () => {
      for (const fn of listeners.click || []) {
        await fn();
      }
    },
  };
}

function createPopupHarness({
  tabId = 101,
  tabUrl = 'https://www.amazon.in/dp/B0HLDPQ73P',
  initialSession = {},
  initialLocal = {},
  fetchImpl = async () => ({ ok: false, status: 404, json: async () => ({}) }),
} = {}) {
  const elements = {};
  const ids = [
    'extractBtn', 'downloadBtn', 'openWebBtn', 'submitBtn', 'compareBtn',
    'clearStateBtn', 'statusIndicator', 'messageContainer', 'submitStatusContainer',
    'submitStatusText', 'jobIdText', 'identityMatchText', 'resolvedVariantRow',
    'resolvedVariantText', 'shortlistContainer', 'shortlistCount', 'shortlistItems',
    'clearShortlistBtn', 'openCompareWebBtn', 'resultsContainer', 'validationBadge',
    'productTitleSummary', 'categoryVal', 'brandVal', 'modelVal', 'configVal',
    'priceVal', 'ratingVal', 'availVal', 'specsCountVal', 'identityVal',
    'dynamicSpecsList', 'normalizedJson', 'rawJson', 'warningsList',
  ];
  for (const id of ids) elements[id] = makeElement(id);

  const sessionStore = { ...initialSession };
  const localStore = { ...initialLocal };
  const openedUrls = [];

  const sandbox = {
    console,
    setTimeout,
    clearTimeout,
    setInterval,
    clearInterval,
    URL,
    Blob,
    document: {
      getElementById: (id) => elements[id] || makeElement(id),
      querySelectorAll: () => [],
      createElement: () => makeElement('created'),
      body: { appendChild: () => {}, removeChild: () => {} },
    },
    chrome: {
      tabs: {
        query: async () => [{ id: tabId, url: tabUrl }],
        create: ({ url }) => { openedUrls.push(url); },
      },
      storage: {
        session: {
          get: async (key) => (typeof key === 'string' ? { [key]: sessionStore[key] } : { ...sessionStore }),
          set: async (obj) => { Object.assign(sessionStore, obj); },
          remove: async (key) => { delete sessionStore[key]; },
        },
        local: {
          get: async (key) => (typeof key === 'string' ? { [key]: localStore[key] } : { ...localStore }),
          set: async (obj) => { Object.assign(localStore, obj); },
          remove: async (key) => { delete localStore[key]; },
        },
      },
    },
    fetch: fetchImpl,
  };

  vm.createContext(sandbox);
  // Load without auto-calling initPopup so tests can await initPopup() explicitly
  const sourceNoAutoInit = POPUP_SOURCE.replace(
    /if \(typeof document !== 'undefined' && typeof chrome !== 'undefined' && chrome\.tabs\) \{\s*initPopup\(\);\s*\}/,
    '',
  );
  vm.runInContext(sourceNoAutoInit, sandbox);

  return { sandbox, elements, sessionStore, localStore, openedUrls };
}

const SAMPLE_SSD_RECORD = {
  contract: { contract_type: 'generalized_extraction', schema_version: '1.0' },
  source: {
    marketplace: 'amazon.in',
    asin: 'B0HLDPQ73P',
    product_url: 'https://www.amazon.in/dp/B0HLDPQ73P',
  },
  product_context: {
    title: 'SANDISK 1TB Portable SSD',
    category: 'pending',
    brand_hint: 'SanDisk',
    model_hint: 'SDSSDE30-1T00-G26',
    variant_hint: '1TB',
  },
  extracted_data: {
    price_amount: 8999,
    rating: 4.5,
    review_count: 1200,
    availability: 'in_stock',
    specifications: [{ label: 'Digital Storage Capacity', value: '1 TB', section: 'Technical Details' }],
  },
  validation: { valid: true, warnings: [] },
};

describe('Popup Compare Shortlist & State Restoration', () => {
  it('enables Add to Compare Shortlist from completed job result_summary and adds confirmed SSD', async () => {
    const jobResponse = {
      job_id: '2d9be759-7c38-4eda-8ec9-e4124019cc0f',
      status: 'completed',
      result_summary: {
        status: 'completed',
        listing_id: 'c0030ba7-5a94-4629-a3c5-76950da316aa',
        product_id: '727e0ef6-1780-46e2-9909-10435e3150b9',
        variant_id: 'e7624f00-ec5e-4b98-9ccb-4b28da26147e',
        match_state: 'confirmed',
        category_key: 'external_ssd',
        product_name: 'SANDISK PORTABLE SSD',
        variant_label: 'SANDISK PORTABLE SSD (1GB)',
        classification_status: 'classified',
        proposed_category_key: 'external_ssd',
        review_queue_id: null,
      },
    };

    const h = createPopupHarness({
      initialSession: {
        rm_tab_state_101: {
          listingIdentity: { asin: 'B0HLDPQ73P', path: '/dp/B0HLDPQ73P' },
          record: SAMPLE_SSD_RECORD,
          ingestion: {
            jobId: '2d9be759-7c38-4eda-8ec9-e4124019cc0f',
            status: 'completed',
            result: null,
          },
          identity: { match_state: 'unmatched', variant_id: null },
        },
      },
      fetchImpl: async (url) => {
        assert.match(url, /\/api\/v1\/ingestion-jobs\/2d9be759-7c38-4eda-8ec9-e4124019cc0f$/);
        return { ok: true, status: 200, json: async () => jobResponse };
      },
    });

    await h.sandbox.initPopup();

    assert.equal(h.elements.categoryVal.textContent, 'external_ssd');
    assert.equal(h.elements.identityMatchText.textContent, 'CONFIRMED MATCH');
    assert.equal(h.elements.compareBtn.disabled, false);
    assert.equal(h.elements.compareBtn.classList.contains('hidden'), false);

    await h.elements.compareBtn.click();
    const shortlist = h.localStore.rm_compare_shortlist;
    assert.equal(shortlist.length, 1);
    assert.equal(shortlist[0].variant_id, 'e7624f00-ec5e-4b98-9ccb-4b28da26147e');
    assert.equal(shortlist[0].category, 'external_ssd');
  });

  it('restores Add to Compare Shortlist button and category on popup reopen', async () => {
    const h = createPopupHarness({
      initialSession: {
        rm_tab_state_101: {
          listingIdentity: { asin: 'B0HLDPQ73P', path: '/dp/B0HLDPQ73P' },
          record: SAMPLE_SSD_RECORD,
          ingestion: {
            jobId: '2d9be759-7c38-4eda-8ec9-e4124019cc0f',
            status: 'completed',
            result: {
              variant_id: 'e7624f00-ec5e-4b98-9ccb-4b28da26147e',
              match_state: 'confirmed',
              category_key: 'external_ssd',
              product_name: 'SANDISK PORTABLE SSD',
              variant_label: 'SANDISK PORTABLE SSD (1GB)',
              classification_status: 'classified',
            },
          },
          identity: {
            variant_id: 'e7624f00-ec5e-4b98-9ccb-4b28da26147e',
            match_state: 'confirmed',
            category_key: 'external_ssd',
            product_name: 'SANDISK PORTABLE SSD',
            variant_label: 'SANDISK PORTABLE SSD (1GB)',
            classification_status: 'classified',
          },
        },
      },
    });

    await h.sandbox.initPopup();

    assert.equal(h.elements.categoryVal.textContent, 'external_ssd');
    assert.equal(h.elements.compareBtn.disabled, false);
    assert.equal(h.elements.compareBtn.classList.contains('hidden'), false);
  });

  it('hides Add to Compare Shortlist and explains why for queued review and unresolved listings', async () => {
    const hQueued = createPopupHarness();
    hQueued.sandbox.applyIdentityState({
      match_state: 'unmatched',
      variant_id: null,
      classification_status: 'needs_review',
      proposed_category_key: 'smartwatch',
      review_queue_id: 'rq-123',
    });
    assert.equal(hQueued.elements.compareBtn.disabled, true);
    assert.equal(hQueued.elements.compareBtn.classList.contains('hidden'), true);
    assert.equal(hQueued.elements.identityMatchText.textContent, 'PENDING REVIEW (New Category / Attributes)');
    assert.match(hQueued.elements.messageContainer.textContent, /Proposed category: smartwatch — awaiting approval/);

    const hUnresolved = createPopupHarness();
    hUnresolved.sandbox.applyIdentityState({
      match_state: 'unmatched',
      variant_id: null,
      classification_status: 'failed',
      classification_error: 'Provider timeout',
    });
    assert.equal(hUnresolved.elements.compareBtn.disabled, true);
    assert.equal(hUnresolved.elements.compareBtn.classList.contains('hidden'), true);
    assert.equal(hUnresolved.elements.identityMatchText.textContent, 'CLASSIFICATION FAILED');
    assert.match(hUnresolved.elements.messageContainer.textContent, /Provider timeout/);
  });

  it('enables Compare on Website for two confirmed SSD variants and opens /app/compare?ids=...', async () => {
    const h = createPopupHarness({
      initialLocal: {
        rm_compare_shortlist: [
          {
            variant_id: 'e7624f00-ec5e-4b98-9ccb-4b28da26147e',
            product_name: 'SANDISK PORTABLE SSD',
            variant_label: 'SANDISK PORTABLE SSD (1TB)',
            category: 'external_ssd',
          },
          {
            variant_id: '99999999-1111-2222-3333-444444444444',
            product_name: 'SANDISK EXTREME SSD',
            variant_label: 'SANDISK EXTREME SSD (1TB)',
            category: 'external_ssd',
          },
        ],
      },
    });

    await h.sandbox.initPopup();
    assert.equal(h.elements.openCompareWebBtn.disabled, false);

    await h.elements.openCompareWebBtn.click();
    assert.equal(h.openedUrls.length, 1);
    assert.equal(
      h.openedUrls[0],
      'http://localhost:5173/app/compare?ids=e7624f00-ec5e-4b98-9ccb-4b28da26147e%2C99999999-1111-2222-3333-444444444444',
    );
  });
});
