import { useState, type FormEvent } from 'react';
import { useMutation } from '@tanstack/react-query';
import { usePageTitle } from '../../lib/hooks';
import { formatINR } from '../../lib/format';
import { EmptyState, ErrorState, Loading, Notice } from '../../components/states';
import { api } from '../../api';

function isAllowedAmazonIndiaUrl(url?: string | null): boolean {
  if (!url) return false;
  try {
    const parsed = new URL(url);
    return (
      (parsed.protocol === 'https:' || parsed.protocol === 'http:') &&
      (parsed.hostname === 'www.amazon.in' || parsed.hostname === 'amazon.in')
    );
  } catch {
    return false;
  }
}

export default function RecommendationsPage() {
  usePageTitle('Recommendations');
  const [query, setQuery] = useState('');

  const mutation = useMutation({
    retry: false,
    mutationFn: (text: string) => {
      if (!api.searchDiscovery) {
        return Promise.reject(new Error('Discovery service is unavailable.'));
      }
      return api.searchDiscovery(text);
    },
  });

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!query.trim()) return;
    mutation.mutate(query.trim());
  };

  const candidates = mutation.data?.shortlist ?? [];
  const confirmed = candidates.filter((c) => c.price_status === 'confirmed' && !c.tradeoff_or_missing?.toLowerCase().includes('unverified'));
  const unverified = candidates.filter((c) => c.price_status !== 'confirmed' || Boolean(c.tradeoff_or_missing?.toLowerCase().includes('unverified')));
  const summary = mutation.data?.message ?? null;

  return (
    <div className="page stack stack--lg">
      <div className="stack">
        <h1>Product Recommendations</h1>
        <p className="lead">
          Describe what you are looking for on Amazon India — furniture, clothing, skincare, electronics, or anything else.
        </p>
      </div>

      <form onSubmit={handleSubmit} className="stack" style={{ maxWidth: '720px' }}>
        <div className="row" style={{ gap: '1rem', alignItems: 'flex-end' }}>
          <div style={{ flex: 1 }}>
            <label htmlFor="req-query" className="label" style={{ fontWeight: 600, marginBottom: '0.25rem', display: 'block' }}>
              Your Requirements
            </label>
            <input
              id="req-query"
              className="input"
              type="text"
              placeholder="e.g. I want a sofa under ₹10,000 that seats four people"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              style={{ width: '100%', padding: '0.75rem' }}
            />
          </div>
          <button type="submit" className="btn btn-primary" disabled={mutation.isPending || !query.trim()} style={{ height: '42px' }}>
            {mutation.isPending ? 'Searching...' : 'Find products'}
          </button>
        </div>
      </form>

      {mutation.isPending && <Loading label="Searching Amazon India listings and verifying requirements..." />}

      {mutation.isError && (
        <ErrorState
          title="Search unavailable"
          message={
            mutation.error.message?.includes('SEARCH_API_KEY')
              ? 'Live product search is currently unavailable because the search provider key is not configured.'
              : mutation.error.message || 'Could not complete product discovery right now.'
          }
        />
      )}

      {mutation.data && (
        <div className="stack stack--lg">
          {summary && (
            <Notice tone="info">
              <span>{summary}</span>
            </Notice>
          )}

          {confirmed.length > 0 ? (
            <div className="stack">
              <h2>Confirmed Matches</h2>
              <div className="stack">
                {confirmed.map((item, idx) => (
                  <article key={`${item.source_url ?? item.product_name}-${idx}`} className="card stack">
                    <div className="row" style={{ justifyContent: 'space-between', alignItems: 'flex-start', gap: '1rem' }}>
                      <div className="stack" style={{ gap: '0.25rem' }}>
                        <strong>{item.product_name}</strong>
                        {item.variant_label && <span className="small muted">Variant: {item.variant_label}</span>}
                      </div>
                      {item.observed_price != null && (
                        <strong>{formatINR(item.observed_price)}</strong>
                      )}
                    </div>
                    {item.why_it_fits && <p className="small">{item.why_it_fits}</p>}
                    {isAllowedAmazonIndiaUrl(item.source_url) && (
                      <div>
                        <a
                          href={item.source_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="btn btn-primary btn-sm"
                        >
                          View on Amazon
                        </a>
                      </div>
                    )}
                  </article>
                ))}
              </div>
            </div>
          ) : (
            <EmptyState
              title="No confirmed match found"
              message="No listing verified all of your requirements. Check any unverified possibilities below or refine your query."
            />
          )}

          {unverified.length > 0 && (
            <div className="stack">
              <h3>Unverified Possibilities</h3>
              <div className="stack">
                {unverified.map((item, idx) => (
                  <article key={`unverified-${item.source_url ?? item.product_name}-${idx}`} className="card stack">
                    <div className="row" style={{ justifyContent: 'space-between', alignItems: 'flex-start', gap: '1rem' }}>
                      <div className="stack" style={{ gap: '0.25rem' }}>
                        <strong>{item.product_name}</strong>
                        {item.variant_label && <span className="small muted">Variant: {item.variant_label}</span>}
                      </div>
                      {item.observed_price != null && (
                        <strong>{formatINR(item.observed_price)}</strong>
                      )}
                    </div>
                    {isAllowedAmazonIndiaUrl(item.source_url) && (
                      <div>
                        <a
                          href={item.source_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="btn btn-secondary btn-sm"
                        >
                          View on Amazon
                        </a>
                      </div>
                    )}
                  </article>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
