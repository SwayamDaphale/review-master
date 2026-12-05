/**
 * Background service worker for Review Master Extension.
 * Cleans up tab-scoped extraction session state when a tab is closed.
 */

if (typeof chrome !== 'undefined' && chrome.tabs && chrome.tabs.onRemoved) {
  chrome.tabs.onRemoved.addListener((tabId) => {
    const key = `rm_tab_state_${tabId}`;
    if (chrome.storage && chrome.storage.session) {
      chrome.storage.session.remove(key).catch(() => {});
    }
    if (chrome.storage && chrome.storage.local) {
      chrome.storage.local.remove(key).catch(() => {});
    }
  });
}

