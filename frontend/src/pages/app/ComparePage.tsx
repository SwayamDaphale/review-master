import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { Link, useLocation, useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { api, isRealApiMode } from '../../api';
import { ApiError, CATEGORY_SINGULAR, type ComparisonResult } from '../../types/api';
import { usePageTitle } from '../../lib/hooks';
import { formatINR } from '../../lib/format';
import { productPath } from '../../lib/routes';
import { ConfidenceBadge, NotScored, ScoreInline } from '../../components/trust';
import { VerdictCard } from '../../components/VerdictCard';
import { EmptyState, ErrorState, Loading, Notice } from '../../components/states';
import { useSiteSettings } from '../../state/siteSettings';
import { useAuth } from '../../state/auth';
import { useChat } from '../../state/chat';

/** Format specification value with its unit without duplicating an already-present unit. */
function formatSpecCell(value: string | null | undefined, unit?: string): string | null {
  if (!value) return null;
  const trimmedVal = value.trim();
  if (!trimmedVal) return null;
  const trimmedUnit = unit?.trim();
  if (!trimmedUnit) return trimmedVal;
  const escaped = trimmedUnit.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const unitRegex = new RegExp(`(^|\\s|\\d)${escaped}(\\b|$)`, 'i');
  if (unitRegex.test(trimmedVal)) return trimmedVal;
  return `${trimmedVal} ${trimmedUnit}`;
}

/** Marks the cells with the highest displayed value in a row. Never marks "not scored". */
function bestIndexes(values: (number | null)[]): Set<number> {
  const scored = values.filter((v): v is number => v !== null);
  if (scored.length < 2) return new Set();
  const max = Math.max(...scored);
  if (scored.every((v) => v === max)) return new Set();
  const out = new Set<number>();
  values.forEach((v, i) => {
    if (v === max) out.add(i);
  });
  return out;
}

function Matrix({ data }: { data: ComparisonResult }) {
  const first = data.items[0];
  const paramRows = first ? first.evaluation.parameters.map((p) => ({ key: p.key, name: p.name })) : [];
  const specKeys = useMemo(() => {
    const seen = new Map<string, string>();
    data.views.forEach((v) => v.specs.forEach((s) => (seen.has(s.key) ? null : seen.set(s.key, s.label))));
    return [...seen.entries()];
  }, [data.views]);
  const overall = bestIndexes(data.items.map((i) => i.evaluation.overall_score));

  return (
    <div className="table-wrap">
      <table className="table compare-table">
        <caption className="sr-only">Side-by-side comparison of {CATEGORY_SINGULAR[data.category]} products</caption>
        <thead>
          <tr>
            <th scope="col"><span className="sr-only">Measure</span></th>
            {data.items.map((i) => (
              <th scope="col" key={i.variant.id}>
                <Link to={productPath(i)}>{i.product.name}</Link>
                <div className="small muted">{i.variant.label}</div>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Review Master score</th>
            {data.items.map((i, idx) => (
              <td key={i.variant.id} className={overall.has(idx) ? 'is-best' : undefined}>
                <ScoreInline score={i.evaluation.overall_score} />
              </td>
            ))}
          </tr>
          <tr>
            <th scope="row">Confidence</th>
            {data.items.map((i) => (
              <td key={i.variant.id}>
                <ConfidenceBadge state={i.evaluation.confidence.state} score={i.evaluation.confidence.score} />
              </td>
            ))}
          </tr>
          <tr>
            <th scope="row">Price</th>
            {data.items.map((i) => (
              <td key={i.variant.id} className="num">{formatINR(i.price)}</td>
            ))}
          </tr>
          <tr className="group-row">
            <th scope="colgroup" colSpan={data.items.length + 1}>Parameter scores</th>
          </tr>
          {paramRows.map((row) => {
            const scores = data.items.map((i) => i.evaluation.parameters.find((p) => p.key === row.key)?.score ?? null);
            const best = bestIndexes(scores);
            return (
              <tr key={row.key}>
                <th scope="row">{row.name}</th>
                {scores.map((s, idx) => (
                  <td key={data.items[idx]?.variant.id} className={best.has(idx) ? 'is-best' : undefined}>
                    <ScoreInline score={s} />
                  </td>
                ))}
              </tr>
            );
          })}
          <tr className="group-row">
            <th scope="colgroup" colSpan={data.items.length + 1}>Specifications</th>
          </tr>
          {specKeys.map(([key, label]) => (
            <tr key={key}>
              <th scope="row">{label}</th>
              {data.views.map((v) => {
                const s = v.specs.find((x) => x.key === key);
                const formatted = formatSpecCell(s?.value, s?.unit);
                return (
                  <td key={v.variant.id}>
                    {formatted ? formatted : <span className="muted">Not captured</span>}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function ComparePage() {
  usePageTitle('Compare');
  const [settings] = useSiteSettings();
  const { session, isInitializing } = useAuth();
  const { openComparisonChat, syncComparisonContext } = useChat();
  const [askQuestion, setAskQuestion] = useState('');
  const location = useLocation();
  const [params, setParams] = useSearchParams();
  const captureIds = useMemo(() => {
    const raw = (params.get('captures') ?? '').split(',').map((s) => s.trim()).filter(Boolean);
    return Array.from(new Set(raw)).slice(0, 3);
  }, [params]);
  const legacyIds = useMemo(() => {
    const raw = (params.get('ids') ?? '').split(',').map((s) => s.trim()).filter(Boolean);
    return Array.from(new Set(raw)).slice(0, 3);
  }, [params]);
  const isCaptureMode = captureIds.length > 0 || legacyIds.length === 0;
  const activeIds = isCaptureMode ? captureIds : legacyIds;
  const sessionId = params.get('session') || undefined;

  const needsAuth = isRealApiMode && !isInitializing && !session;
  const readyForCompare = activeIds.length >= 2 && (!isRealApiMode || (!isInitializing && !!session));

  const capturesQ = useQuery({
    queryKey: ['my-captures', session?.sub ?? 'anon'],
    queryFn: () => (api.listMyCaptures ? api.listMyCaptures() : Promise.resolve([])),
    enabled: !isRealApiMode || (!isInitializing && !!session),
  });
  const cmpQ = useQuery({
    queryKey: ['compare', session?.sub ?? 'anon', isCaptureMode ? 'cap' : 'leg', activeIds.join(',')],
    queryFn: () =>
      isCaptureMode && api.compareCaptures
        ? api.compareCaptures(activeIds, sessionId)
        : api.compare(activeIds, sessionId),
    enabled: readyForCompare,
    retry: false,
  });

  useEffect(() => {
    const resolvedSessionId = cmpQ.data?.session_id;
    if (resolvedSessionId && activeIds.length >= 2 && params.get('session') !== resolvedSessionId) {
      const nextParams: Record<string, string> = isCaptureMode
        ? { captures: activeIds.join(','), session: resolvedSessionId }
        : { ids: activeIds.join(','), session: resolvedSessionId };
      setParams(nextParams, { replace: true });
    }
    if (resolvedSessionId && cmpQ.data?.items.length) {
      const label = cmpQ.data.items.map((i) => i.variant.label || i.product.name).join(' vs ');
      syncComparisonContext(resolvedSessionId, label);
    }
  }, [cmpQ.data?.session_id, cmpQ.data?.items, activeIds, isCaptureMode, params, setParams, syncComparisonContext]);

  if (!settings.features.compare) {
    return <Notice tone="info">Comparison is switched off at the moment.</Notice>;
  }

  const setIds = (next: string[]) => {
    if (!next.length) {
      setParams({}, { replace: true });
      return;
    }
    setParams(isCaptureMode ? { captures: next.join(',') } : { ids: next.join(',') }, { replace: true });
  };
  const myCaptures = (capturesQ.data ?? []).filter((c) => c.status === 'ready').slice(0, 10);
  const chosen = activeIds.map((id) => myCaptures.find((c) => c.id === id));
  const genericCats = new Set(['', 'pending', 'unknown', 'general', 'uncategorized']);
  const selectedCategory = chosen.find((c) => c && !genericCats.has(c.category_key.toLowerCase()))?.category_key.toLowerCase() ?? null;
  const isCompatibleCapture = (catKey: string) => {
    if (!selectedCategory) return true;
    const norm = (catKey || '').toLowerCase();
    return genericCats.has(norm) || norm === selectedCategory;
  };
  const options = myCaptures.filter((c) => !activeIds.includes(c.id) && isCompatibleCapture(c.category_key));

  return (
    <div className="page stack stack--lg">
      <div className="stack">
        <h1>Compare products</h1>
        <p className="lead">Choose two or three products from the same category. Scores are shown with their confidence, side by side.</p>
      </div>

      <div className="stack">
        <ul className="chips">
          {activeIds.map((id, idx) => {
            const item = chosen[idx];
            return (
              <li key={id} className="chip chip--removable">
                <span>{item ? `${item.title}${item.variant_label ? `, ${item.variant_label}` : ''}` : id}</span>
                <button type="button" aria-label={`Remove ${item ? item.title : id}`} onClick={() => setIds(activeIds.filter((x) => x !== id))}>
                  ×
                </button>
              </li>
            );
          })}
        </ul>
        {activeIds.length < 3 ? (
          myCaptures.length > 0 ? (
            <div className="row">
              <label className="sr-only" htmlFor="add-product">Add a captured product to compare</label>
              <select
                id="add-product"
                className="select"
                value=""
                onChange={(e) => e.target.value && setIds([...activeIds, e.target.value])}
              >
                <option value="">Add one of your captures…</option>
                {options.map((o) => (
                  <option key={o.id} value={o.id}>
                    {o.title}{o.variant_label ? `, ${o.variant_label}` : ''}
                  </option>
                ))}
              </select>
            </div>
          ) : isCaptureMode && !capturesQ.isLoading && !needsAuth ? (
            <Notice tone="info">
              No active product captures found on your account yet. Open an Amazon India product page, click the Review Master browser extension → <strong>Extract Product Data</strong> → <strong>Submit to Review Master</strong> → <strong>Add to Compare</strong>.
            </Notice>
          ) : null
        ) : null}
      </div>

      {myCaptures.length > 0 && !needsAuth ? (
        <section className="card stack" aria-label="Recent captures">
          <div className="row" style={{ justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px' }}>
            <h2 style={{ margin: 0, fontSize: '1.05rem' }}>Recent captures</h2>
            <span className="small muted">Showing up to 10 most recent active captures</span>
          </div>
          <ul className="stack" style={{ listStyle: 'none', margin: 0, padding: 0, gap: '8px' }}>
            {myCaptures.map((cap) => {
              const alreadyAdded = activeIds.includes(cap.id);
              const compatible = isCompatibleCapture(cap.category_key);
              const atLimit = activeIds.length >= 3;
              return (
                <li
                  key={cap.id}
                  className="row"
                  style={{
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    gap: '12px',
                    padding: '8px 0',
                    borderBottom: '1px solid var(--line)',
                    flexWrap: 'wrap',
                  }}
                >
                  <div className="stack" style={{ gap: '2px', minWidth: 0, flex: '1 1 240px' }}>
                    <strong>{cap.title}</strong>
                    <span className="small muted">
                      {cap.variant_label || 'Standard'} · Category: <strong>{cap.category_key}</strong>
                    </span>
                  </div>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    disabled={alreadyAdded || !compatible || atLimit}
                    onClick={() => {
                      if (!isCaptureMode) {
                        setParams({ captures: cap.id }, { replace: true });
                      } else {
                        setIds([...activeIds, cap.id]);
                      }
                    }}
                  >
                    {alreadyAdded
                      ? 'Added'
                      : !compatible
                        ? 'Different category'
                        : atLimit
                          ? 'Max 3 selected'
                          : 'Add to compare'}
                  </button>
                </li>
              );
            })}
          </ul>
        </section>
      ) : null}

      {activeIds.length < 2 ? (
        <EmptyState title="Pick at least two products" message="Add a second captured product to see the comparison." />
      ) : isRealApiMode && isInitializing ? (
        <Loading label="Restoring your session" />
      ) : needsAuth ? (
        <Notice tone="info">
          <div className="stack">
            <strong>Sign in to view this comparison</strong>
            <span>Your selected products are preserved. Sign in to create and save this comparison under your account.</span>
            <div className="row">
              <Link
                className="btn btn-primary btn-sm"
                to="/login"
                state={{ from: location.pathname + location.search }}
              >
                Sign in to compare
              </Link>
              <Link
                className="btn btn-secondary btn-sm"
                to="/signup"
                state={{ from: location.pathname + location.search }}
              >
                Create account
              </Link>
            </div>
          </div>
        </Notice>
      ) : cmpQ.isLoading ? (
        <Loading label="Building the comparison" />
      ) : cmpQ.error ? (
        <ErrorState
          title="These cannot be compared"
          message={cmpQ.error instanceof ApiError ? cmpQ.error.message : 'The comparison could not be built.'}
          action={
            <div className="row">
              <button type="button" className="btn btn-primary btn-sm" onClick={() => cmpQ.refetch()}>
                Retry
              </button>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setIds(activeIds.slice(0, 1))}>
                Start again with the first product
              </button>
            </div>
          }
        />
      ) : cmpQ.data ? (
        <>
          <VerdictCard sessionId={cmpQ.data.session_id} />
          <Matrix data={cmpQ.data} />
          {cmpQ.data.session_id ? (
            <section className="card stack" aria-label="Ask AI about this comparison">
              <h2 style={{ margin: 0, fontSize: '1.05rem' }}>Have a question about these products?</h2>
              <form
                className="row"
                style={{ gap: '10px', alignItems: 'center', flexWrap: 'wrap' }}
                onSubmit={(e: FormEvent) => {
                  e.preventDefault();
                  const q = askQuestion.trim();
                  if (!q || !cmpQ.data?.session_id) return;
                  const label = cmpQ.data.items.map((i) => i.variant.label || i.product.name).join(' vs ');
                  setAskQuestion('');
                  void openComparisonChat(cmpQ.data.session_id, label, q);
                }}
              >
                <label htmlFor="compare-ask-ai" className="sr-only">
                  Have a question about these products?
                </label>
                <input
                  id="compare-ask-ai"
                  type="text"
                  className="input"
                  placeholder="Ask about this comparison…"
                  value={askQuestion}
                  onChange={(e) => setAskQuestion(e.target.value)}
                  style={{ flex: '1 1 240px' }}
                />
                <button type="submit" className="btn btn-primary btn-sm" disabled={!askQuestion.trim()}>
                  Ask AI
                </button>
              </form>
            </section>
          ) : null}
          <p className="small muted">
            Shaded cells have the higher score in that row. Read each score together with its confidence: a higher score with limited
            confidence is less certain.
          </p>
          <p className="small muted"><NotScored /> means there was not enough evidence to score it.</p>
        </>
      ) : null}
    </div>
  );
}
