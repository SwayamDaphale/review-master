import { Link, useLocation, useParams } from 'react-router-dom';
import { useMutation, useQuery } from '@tanstack/react-query';
import { api, isRealApiMode } from '../../api';
import { ApiError } from '../../types/api';
import { usePageTitle } from '../../lib/hooks';
import { formatINR } from '../../lib/format';
import { ErrorState, Loading, Notice } from '../../components/states';
import { useAuth } from '../../state/auth';

export default function CapturePage() {
  usePageTitle('Captured product');
  const { captureId } = useParams<{ captureId: string }>();
  const { session, isInitializing } = useAuth();
  const location = useLocation();

  const needsAuth = isRealApiMode && !isInitializing && !session;
  const q = useQuery({
    queryKey: ['capture', session?.sub ?? 'anon', captureId],
    queryFn: () => api.getCaptureDetail!(captureId!),
    enabled: Boolean(captureId) && (!isRealApiMode || (!isInitializing && Boolean(session))),
    retry: false,
  });

  const retryMut = useMutation({
    mutationFn: () => api.retryCapture!(captureId!),
    onSuccess: () => {
      void q.refetch();
    },
  });

  if (needsAuth) {
    return (
      <div className="page stack">
        <Notice tone="info">
          <div className="stack">
            <strong>Sign in to view your captured product</strong>
            <span>Temporary captures are private to your account.</span>
            <div className="row">
              <Link className="btn btn-primary btn-sm" to="/login" state={{ from: location.pathname }}>
                Sign in
              </Link>
              <Link className="btn btn-secondary btn-sm" to="/signup" state={{ from: location.pathname }}>
                Create account
              </Link>
            </div>
          </div>
        </Notice>
      </div>
    );
  }

  if (q.isLoading) return <Loading label="Loading captured product" />;

  if (q.error) {
    const msg = q.error instanceof ApiError ? q.error.message : 'Could not load this capture.';
    return (
      <div className="page stack">
        <ErrorState
          title={msg.toLowerCase().includes('expired') ? 'This capture has expired' : 'Capture unavailable'}
          message={msg}
          action={
            <Link to="/app/compare" className="btn btn-secondary btn-sm">
              Go to Compare
            </Link>
          }
        />
      </div>
    );
  }

  const cap = q.data;
  if (!cap) return null;

  if (cap.status === 'expired') {
    return (
      <div className="page stack">
        <Notice tone="warn">
          <div className="stack">
            <strong>This capture has expired</strong>
            <span>Re-extract this product on Amazon India using the Review Master extension to refresh its facts.</span>
            <div className="row">
              {cap.source_url ? (
                <a href={cap.source_url} target="_blank" rel="noreferrer" className="btn btn-primary btn-sm">
                  Open on Amazon India
                </a>
              ) : null}
              <Link to="/app/compare" className="btn btn-secondary btn-sm">
                Back to Compare
              </Link>
            </div>
          </div>
        </Notice>
      </div>
    );
  }

  return (
    <div className="page stack stack--lg">
      <div className="row" style={{ justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: '12px' }}>
        <div className="stack" style={{ gap: '4px' }}>
          <h1>{cap.title}</h1>
          <p className="small muted" style={{ margin: 0 }}>
            {cap.variant_label ? `${cap.variant_label} · ` : ''}
            Category: {cap.category_key}
            {cap.price_amount !== null && cap.price_amount !== undefined ? ` · ${formatINR(cap.price_amount)}` : ''}
          </p>
        </div>
        <div className="row" style={{ gap: '8px' }}>
          <Link to={`/app/compare?captures=${encodeURIComponent(cap.id)}`} className="btn btn-primary btn-sm">
            Compare with another capture
          </Link>
          {cap.source_url ? (
            <a href={cap.source_url} target="_blank" rel="noreferrer" className="btn btn-secondary btn-sm">
              View on Amazon India
            </a>
          ) : null}
        </div>
      </div>

      {cap.status === 'classification_failed' ? (
        <Notice tone="warn">
          <div className="row" style={{ justifyContent: 'space-between', alignItems: 'center', gap: '12px' }}>
            <span>{cap.error_message || 'Classification failed. Your raw capture is preserved.'}</span>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => retryMut.mutate()}
              disabled={retryMut.isPending}
            >
              {retryMut.isPending ? 'Retrying…' : 'Retry'}
            </button>
          </div>
        </Notice>
      ) : null}

      {cap.uncertainties.length > 0 ? (
        <Notice tone="info">
          <strong>Notes & uncertainty:</strong> {cap.uncertainties.join(' ')}
        </Notice>
      ) : null}

      <section className="card stack">
        <h2 style={{ margin: 0, fontSize: '1.05rem' }}>Captured specifications</h2>
        {cap.specs.length === 0 ? (
          <p className="small muted">No specifications were extracted from this listing.</p>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <tbody>
                {cap.specs.map((s) => (
                  <tr key={s.key}>
                    <th scope="row">{s.label}</th>
                    <td>
                      {s.is_missing || s.value === null || s.value === undefined ? (
                        <span className="muted">Not captured</span>
                      ) : (
                        `${String(s.value)}${s.unit && !String(s.value).includes(s.unit) ? ` ${s.unit}` : ''}`
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

