import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const POPUP_HTML = fs.readFileSync(path.resolve(__dirname, '../popup/popup.html'), 'utf8');
const POPUP_JS = fs.readFileSync(path.resolve(__dirname, '../popup/popup.js'), 'utf8');

function extractHtmlIds(html) {
  const ids = new Set();
  for (const m of html.matchAll(/\bid="([^"]+)"/g)) {
    ids.add(m[1]);
  }
  return ids;
}

function makeElement(id = '') {
  const classes = new Set();
  const listeners = {};
  const children = [];
  return {
    id,
    textContent: '',
    innerHTML: '',
    disabled: false,
    dataset: {},
    style: { cssText: '' },
    children,
    appendChild: (child) => { children.push(child); },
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

describe('Simplified Popup Extract Regression', () => {
  it('initializes against actual popup.html IDs, shows Extracting immediately, and renders summary, specs, and Submit', async () => {
    const htmlIds = extractHtmlIds(POPUP_HTML);
    assert.ok(!htmlIds.has('downloadBtn'), 'downloadBtn must be removed from popup.html');
    assert.ok(htmlIds.has('extractBtn'));
    assert.ok(htmlIds.has('submitBtn'));
    assert.ok(htmlIds.has('dynamicSpecsList'));

    const elements = {};
    for (const id of htmlIds) elements[id] = makeElement(id);
    // Initial hidden classes from popup.html
    elements.resultsContainer.classList.add('hidden');
    elements.submitBtn.classList.add('hidden');
    elements.submitBtn.disabled = true;

    const statusTransitions = [];
    const origStatusSetter = Object.getOwnPropertyDescriptor(elements.statusIndicator, 'textContent');
    let statusText = 'Ready';
    Object.defineProperty(elements.statusIndicator, 'textContent', {
      get: () => statusText,
      set: (val) => {
        statusText = val;
        statusTransitions.push(val);
      },
    });

    const samplePayload = {
      contract: { contract_type: 'generalized_extraction', schema_version: '1.0', record_id: 'rec-1', captured_at: '2026-12-05T11:00:00Z' },
      source: { marketplace: 'amazon.in', page_type: 'product_detail', product_url: 'https://www.amazon.in/dp/B0KARBONN1', extraction_method: 'browser_extension_user_initiated', extension_version: '1.0.0', page_title: 'Karbonn Rebel PRO' },
      product_context: { category: 'pending', external_id: 'B0KARBONN1', brand_hint: 'Karbonn', model_hint: 'Rebel PRO', variant_hint: null },
      raw_evidence: {
        title: 'Karbonn Rebel PRO',
        raw_text: 'Karbonn Rebel PRO',
        specifications: [
          { section: 'technical_details', label: 'Battery', value: '1800 mAh' },
          { section: 'technical_details', label: 'Display', value: '2.4 inch' },
        ],
      },
      extracted_data: { price_amount: 1499, currency: 'INR', rating: 4.0, review_count: 50, availability: 'in_stock', attributes: [] },
      validation: { status: 'valid', identity_status: 'identified', warnings: [], errors: [], diagnostics: { specs_captured: 2 } },
    };

    const sessionStore = {};
    const localStore = {};

    const sandbox = {
      console,
      setTimeout,
      clearTimeout,
      setInterval,
      clearInterval,
      URL,
      Blob,
      document: {
        getElementById: (id) => (htmlIds.has(id) ? elements[id] : null),
        querySelectorAll: () => [],
        createElement: () => makeElement('created'),
        body: { appendChild: () => {}, removeChild: () => {} },
      },
      chrome: {
        tabs: {
          query: async () => [{ id: 101, url: 'https://www.amazon.in/dp/B0KARBONN1', status: 'complete' }],
          create: () => {},
        },
        scripting: {
          executeScript: async () => [{ result: samplePayload }],
        },
        storage: {
          session: {
            get: async (k) => (typeof k === 'string' ? { [k]: sessionStore[k] } : { ...sessionStore }),
            set: async (obj) => Object.assign(sessionStore, obj),
            remove: async (k) => delete sessionStore[k],
          },
          local: {
            get: async (k) => (typeof k === 'string' ? { [k]: localStore[k] } : { ...localStore }),
            set: async (obj) => Object.assign(localStore, obj),
            remove: async (k) => delete localStore[k],
          },
        },
      },
      fetch: async () => ({ ok: false, status: 404, json: async () => ({}) }),
    };

    vm.createContext(sandbox);
    vm.runInContext(POPUP_JS, sandbox);

    await elements.extractBtn.click();

    assert.ok(statusTransitions.includes('Extracting...'), 'Must show Extracting... immediately on click');
    assert.equal(elements.resultsContainer.classList.contains('hidden'), false, 'Product summary & specs must be visible');
    assert.equal(elements.productTitleSummary.textContent, 'Karbonn Rebel PRO');
    assert.equal(elements.dynamicSpecsList.children.length, 2, 'Specifications must render directly');
    assert.equal(elements.submitBtn.classList.contains('hidden'), false, 'Submit button must be visible');
    assert.equal(elements.submitBtn.disabled, false, 'Submit button must be enabled');
  });

  it('polls /api/v1/captures/{ingestion_id} to Ready to compare and Retry checks existing submission without re-ingesting', async () => {
    const htmlIds = extractHtmlIds(POPUP_HTML);
    const elements = {};
    for (const id of htmlIds) {
      elements[id] = makeElement(id);
    }

    const sessionStore = {};
    const localStore = {};
    const fetchCalls = [];
    let capturePollCount = 0;

    const samplePayload = {
      status: 'valid',
      marketplace: 'amazon_in',
      asin: 'B0KARBONN1',
      url: 'https://www.amazon.in/dp/B0KARBONN1',
      title: 'Karbonn Rebel PRO',
      brand: 'Karbonn',
      price: { amount: 7999, currency: 'INR' },
      rating: 4.1,
      review_count: 120,
      availability: 'In Stock',
      specifications: { ram: '4 GB' },
    };

    const sandbox = {
      console,
      setTimeout: (fn) => { fn(); return 1; },
      clearTimeout: () => {},
      setInterval: () => 1,
      clearInterval: () => {},
      URL,
      Blob,
      document: {
        getElementById: (id) => (htmlIds.has(id) ? elements[id] : null),
        querySelectorAll: () => [],
        createElement: () => makeElement('created'),
        body: { appendChild: () => {}, removeChild: () => {} },
      },
      chrome: {
        tabs: {
          query: async () => [{ id: 101, url: 'https://www.amazon.in/dp/B0KARBONN1', status: 'complete' }],
          create: () => {},
        },
        scripting: {
          executeScript: async () => [{ result: samplePayload }],
        },
        storage: {
          session: {
            get: async (k) => (typeof k === 'string' ? { [k]: sessionStore[k] } : { ...sessionStore }),
            set: async (obj) => Object.assign(sessionStore, obj),
            remove: async (k) => delete sessionStore[k],
          },
          local: {
            get: async (k) => (typeof k === 'string' ? { [k]: localStore[k] } : { ...localStore }),
            set: async (obj) => Object.assign(localStore, obj),
            remove: async (k) => delete localStore[k],
          },
        },
      },
      fetch: async (url, opts = {}) => {
        fetchCalls.push({
          url,
          method: opts.method || 'GET',
          credentials: opts.credentials || null,
          authorization: (opts.headers && opts.headers.Authorization) || null,
        });
        if (url.endsWith('/api/v1/auth/refresh')) {
          return {
            ok: true,
            status: 200,
            json: async () => ({ access_token: 'test-jwt-token' }),
          };
        }
        if (url.endsWith('/api/v1/captures/ingest')) {
          return {
            ok: true,
            status: 202,
            json: async () => ({
              ingestion_id: 'cap-123',
              job_id: 'job-456',
              status: 'queued',
              duplicate: false,
            }),
          };
        }
        if (url.endsWith('/api/v1/captures/cap-123')) {
          capturePollCount += 1;
          if (capturePollCount === 1) {
            return {
              ok: true,
              status: 200,
              json: async () => ({
                id: 'cap-123',
                ingestion_job_id: 'job-456',
                status: 'ready',
                classification_status: 'classified',
                category_key: 'smartphone',
                title: 'Karbonn Rebel PRO',
                variant_label: '4+128',
              }),
            };
          }
        }
        return { ok: false, status: 404, json: async () => ({ detail: 'Not found' }) };
      },
    };

    vm.createContext(sandbox);
    vm.runInContext(POPUP_JS, sandbox);

    await elements.extractBtn.click();
    await elements.submitBtn.click();
    await new Promise((resolve) => setImmediate(resolve));
    await new Promise((resolve) => setImmediate(resolve));

    const ingestCalls = fetchCalls.filter((c) => c.url.endsWith('/api/v1/captures/ingest'));
    const captureCalls = fetchCalls.filter((c) => c.url.endsWith('/api/v1/captures/cap-123'));
    const legacyCalls = fetchCalls.filter((c) => c.url.includes('/api/v1/ingestion-jobs/'));

    assert.equal(ingestCalls.length, 1);
    assert.equal(ingestCalls[0].authorization, 'Bearer test-jwt-token');
    assert.equal(captureCalls.length, 1);
    assert.equal(captureCalls[0].credentials, 'include');
    assert.equal(captureCalls[0].authorization, 'Bearer test-jwt-token');
    assert.equal(legacyCalls.length, 0, 'Must not poll legacy /api/v1/ingestion-jobs/ endpoint');
    assert.equal(elements.submitStatusText.textContent, 'Ready to compare');
  });

  it('handles HTTP 401 on capture poll with sign-in guidance and Retry recovers without re-ingesting', async () => {
    const htmlIds = extractHtmlIds(POPUP_HTML);
    const elements = {};
    for (const id of htmlIds) {
      elements[id] = makeElement(id);
    }

    const sessionStore = {};
    const localStore = {};
    const fetchCalls = [];
    let isSignedIn = false;

    const samplePayload = {
      status: 'valid',
      marketplace: 'amazon_in',
      asin: 'B0KARBONN1',
      url: 'https://www.amazon.in/dp/B0KARBONN1',
      title: 'Karbonn Rebel PRO',
      brand: 'Karbonn',
      price: { amount: 7999, currency: 'INR' },
      rating: 4.1,
      review_count: 120,
      availability: 'In Stock',
      specifications: { ram: '4 GB' },
    };

    const sandbox = {
      console,
      setTimeout: (fn) => { fn(); return 1; },
      clearTimeout: () => {},
      setInterval: () => 1,
      clearInterval: () => {},
      URL,
      Blob,
      document: {
        getElementById: (id) => (htmlIds.has(id) ? elements[id] : null),
        querySelectorAll: () => [],
        createElement: () => makeElement('created'),
        body: { appendChild: () => {}, removeChild: () => {} },
      },
      chrome: {
        tabs: {
          query: async () => [{ id: 101, url: 'https://www.amazon.in/dp/B0KARBONN1', status: 'complete' }],
          create: () => {},
        },
        scripting: {
          executeScript: async () => [{ result: samplePayload }],
        },
        storage: {
          session: {
            get: async (k) => (typeof k === 'string' ? { [k]: sessionStore[k] } : { ...sessionStore }),
            set: async (obj) => Object.assign(sessionStore, obj),
            remove: async (k) => delete sessionStore[k],
          },
          local: {
            get: async (k) => (typeof k === 'string' ? { [k]: localStore[k] } : { ...localStore }),
            set: async (obj) => Object.assign(localStore, obj),
            remove: async (k) => delete localStore[k],
          },
        },
      },
      fetch: async (url, opts = {}) => {
        fetchCalls.push({
          url,
          method: opts.method || 'GET',
          credentials: opts.credentials || null,
          authorization: (opts.headers && opts.headers.Authorization) || null,
        });
        if (url.endsWith('/api/v1/auth/refresh')) {
          return {
            ok: true,
            status: 200,
            json: async () => ({ access_token: 'test-jwt-token' }),
          };
        }
        if (url.endsWith('/api/v1/captures/ingest')) {
          return {
            ok: true,
            status: 202,
            json: async () => ({
              ingestion_id: 'cap-401',
              job_id: 'job-401',
              status: 'queued',
              duplicate: false,
            }),
          };
        }
        if (url.endsWith('/api/v1/captures/cap-401')) {
          if (!isSignedIn) {
            return {
              ok: false,
              status: 401,
              json: async () => ({ detail: 'Authentication required.' }),
            };
          }
          return {
            ok: true,
            status: 200,
            json: async () => ({
              id: 'cap-401',
              ingestion_job_id: 'job-401',
              status: 'ready',
              classification_status: 'classified',
              category_key: 'smartphone',
              title: 'Karbonn Rebel PRO',
              variant_label: '4+128',
            }),
          };
        }
        return { ok: false, status: 404, json: async () => ({ detail: 'Not found' }) };
      },
    };

    vm.createContext(sandbox);
    vm.runInContext(POPUP_JS, sandbox);

    await elements.extractBtn.click();
    await elements.submitBtn.click();
    await new Promise((resolve) => setImmediate(resolve));
    await new Promise((resolve) => setImmediate(resolve));

    assert.equal(elements.submitBtn.textContent, 'Retry');
    assert.equal(elements.submitStatusText.textContent, 'Sign in required (HTTP 401)');

    // User signs in and clicks Retry
    isSignedIn = true;
    await elements.submitBtn.click();
    await new Promise((resolve) => setImmediate(resolve));
    await new Promise((resolve) => setImmediate(resolve));

    const ingestCalls = fetchCalls.filter((c) => c.url.endsWith('/api/v1/captures/ingest'));
    const captureCalls = fetchCalls.filter((c) => c.url.endsWith('/api/v1/captures/cap-401'));

    assert.equal(ingestCalls.length, 1, 'Retry must not issue a new ingest POST');
    assert.equal(captureCalls.length, 3, 'Retry must poll the existing capture after 401 refresh attempt');
    assert.equal(elements.submitStatusText.textContent, 'Ready to compare');
  });
});

