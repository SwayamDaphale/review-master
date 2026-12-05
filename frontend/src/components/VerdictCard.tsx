import { useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { api } from '../api';
import type { ComparisonVerdict } from '../types/api';
import { Loading, Notice } from './states';

const PRIORITY_OPTIONS = [
  { value: '', label: 'Balanced (default)' },
  { value: 'lowest_upfront_cost', label: 'Lowest upfront cost' },
  { value: 'more_storage', label: 'More storage capacity' },
  { value: 'best_value_per_tb', label: 'Best value per TB' },
] as const;

export function VerdictCard({ sessionId }: { sessionId?: string }) {
  const [useCase, setUseCase] = useState('');
  const [priority, setPriority] = useState('');
  const [verdict, setVerdict] = useState<ComparisonVerdict | null>(null);

  const mutation = useMutation({
    mutationFn: async () => {
      if (!sessionId || !api.getComparisonVerdict) {
        throw new Error('Comparison session is not ready for verdict generation.');
      }
      return api.getComparisonVerdict(sessionId, {
        use_case: useCase.trim() || undefined,
        priorities: priority ? [priority] : [],
      });
    },
    onSuccess: (data) => {
      setVerdict(data);
    },
  });

  if (!sessionId || !api.getComparisonVerdict) return null;

  return (
    <section className="card stack" aria-label="Comparison verdict">
      <div className="row" style={{ justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '12px' }}>
        <div className="stack" style={{ gap: '2px' }}>
          <h2 style={{ margin: 0, fontSize: '1.1rem' }}>Comparison verdict</h2>
          <p className="small muted" style={{ margin: 0 }}>
            Qualitative recommendation grounded in the verified facts below.
          </p>
        </div>
        <button
          type="button"
          className="btn btn-primary btn-sm"
          onClick={() => mutation.mutate()}
          disabled={mutation.isPending}
        >
          {mutation.isPending ? 'Generating…' : verdict ? 'Regenerate verdict' : 'Get verdict'}
        </button>
      </div>

      <div className="row" style={{ gap: '10px', flexWrap: 'wrap' }}>
        <label className="sr-only" htmlFor="verdict-use-case">Optional use case</label>
        <input
          id="verdict-use-case"
          type="text"
          className="input"
          placeholder="Optional use case (e.g. backing up RAW photos)"
          value={useCase}
          onChange={(e) => setUseCase(e.target.value)}
          style={{ flex: '1 1 220px' }}
        />
        <label className="sr-only" htmlFor="verdict-priority">Priority</label>
        <select
          id="verdict-priority"
          className="select"
          value={priority}
          onChange={(e) => setPriority(e.target.value)}
        >
          {PRIORITY_OPTIONS.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>
      </div>

      {mutation.isPending ? <Loading label="Analyzing comparison facts" /> : null}

      {mutation.isError ? (
        <Notice tone="warn">
          <div className="row" style={{ justifyContent: 'space-between', alignItems: 'center', gap: '12px' }}>
            <span>Could not generate verdict right now. The comparison table below remains usable.</span>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => mutation.mutate()}>
              Retry
            </button>
          </div>
        </Notice>
      ) : null}

      {verdict && !mutation.isPending ? (
        <div className="stack" style={{ gap: '10px' }}>
          {verdict.status === 'unavailable' ? (
            <Notice tone="warn">
              <div className="row" style={{ justifyContent: 'space-between', alignItems: 'center', gap: '12px' }}>
                <span>{verdict.error_detail || verdict.headline}</span>
                <button type="button" className="btn btn-secondary btn-sm" onClick={() => mutation.mutate()}>
                  Retry
                </button>
              </div>
            </Notice>
          ) : (
            <>
              <div className="row" style={{ alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                <span className={`badge ${verdict.status === 'ready' ? 'badge-accent' : 'badge-limited'}`}>
                  {verdict.status === 'ready' ? 'Recommended' : 'No clear winner'}
                </span>
                {verdict.recommended_sku_label ? <strong>{verdict.recommended_sku_label}</strong> : null}
              </div>

              <p style={{ margin: 0 }}>{verdict.headline}</p>

              {verdict.assumptions.length > 0 ? (
                <p className="small muted" style={{ margin: 0 }}>
                  Assumptions: {verdict.assumptions.join(' ')}
                </p>
              ) : null}

              {verdict.reasons.length > 0 ? (
                <ul className="stack" style={{ gap: '6px', margin: 0, paddingLeft: '18px' }}>
                  {verdict.reasons.map((r, idx) => (
                    <li key={`${r.variant_id}-${r.fact_key}-${idx}`}>
                      <span>{r.claim}</span>{' '}
                      <span className="small muted">
                        ({r.fact_label}: <strong>{r.exact_value}</strong>
                        {r.source_reference ? (
                          <>
                            {' · '}
                            {r.source_reference.startsWith('http') ? (
                              <a href={r.source_reference} target="_blank" rel="noreferrer">
                                source
                              </a>
                            ) : (
                              <span>{r.source_reference}</span>
                            )}
                          </>
                        ) : null}
                        )
                      </span>
                    </li>
                  ))}
                </ul>
              ) : null}

              {verdict.main_tradeoff ? (
                <p className="small" style={{ margin: 0 }}>
                  <strong>Main trade-off:</strong> {verdict.main_tradeoff}
                </p>
              ) : null}

              {verdict.derived_metrics.some((d) => d.inr_per_tb !== null && d.inr_per_tb !== undefined) ? (
                <p className="small muted" style={{ margin: 0 }}>
                  Value check:{' '}
                  {verdict.derived_metrics
                    .filter((d) => d.inr_per_tb !== null && d.inr_per_tb !== undefined)
                    .map((d) => `${d.sku_label}: ₹${Number(d.inr_per_tb).toLocaleString('en-IN')}/TB`)
                    .join(' · ')}
                </p>
              ) : null}

              {verdict.missing_or_conflicting_evidence.length > 0 ? (
                <p className="small muted" style={{ margin: 0 }}>
                  <strong>Missing / uncertain evidence:</strong> {verdict.missing_or_conflicting_evidence.join(' ')}
                </p>
              ) : null}
            </>
          )}
        </div>
      ) : null}
    </section>
  );
}

