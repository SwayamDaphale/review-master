import { useEffect, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { isRealApiMode } from '../api';
import { useAuth } from '../state/auth';
import { useChat } from '../state/chat';
import { Notice } from './states';

export function ChatDrawer() {
  const { session } = useAuth();
  const {
    isOpen,
    mode,
    comparisonLabel,
    activeConversation,
    conversations,
    draft,
    isSending,
    error,
    setDraft,
    close,
    startNewChat,
    selectConversation,
    deleteConversation,
    sendMessage,
  } = useChat();

  useEffect(() => {
    if (!isOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') close();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [isOpen, close]);

  if (!isOpen) return null;

  const needsAuth = isRealApiMode && !session;
  const contextText =
    activeConversation?.context_label ||
    (mode === 'comparison' && comparisonLabel
      ? `Comparing: ${comparisonLabel}`
      : 'General shopping discovery (Amazon India)');

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    void sendMessage();
  };

  return (
    <aside className="chat-drawer" role="dialog" aria-label="Ask AI assistant">
      <header className="chat-drawer__head">
        <div className="stack" style={{ gap: '2px' }}>
          <strong>Ask AI</strong>
          <span className="small muted">{contextText}</span>
        </div>
        <div className="row" style={{ gap: '6px' }}>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => startNewChat('discovery')}
          >
            New chat
          </button>
          <button
            type="button"
            className="icon-btn"
            aria-label="Close Ask AI"
            onClick={close}
          >
            ×
          </button>
        </div>
      </header>

      {needsAuth ? (
        <div className="chat-drawer__body stack">
          <Notice tone="info">
            <div className="stack">
              <strong>Sign in to use Ask AI</strong>
              <span>Your 3 most recent conversations are saved to your account.</span>
              <Link className="btn btn-primary btn-sm" to="/login" onClick={close}>
                Sign in
              </Link>
            </div>
          </Notice>
        </div>
      ) : (
        <>
          <div className="chat-history">
            <div className="row" style={{ justifyContent: 'space-between', alignItems: 'center' }}>
              <span className="small muted">Recent conversations (max 3; 4th replaces oldest)</span>
            </div>
            {conversations.length > 0 ? (
              <ul className="chat-history__list">
                {conversations.map((c) => (
                  <li key={c.id} className={activeConversation?.id === c.id ? 'is-active' : undefined}>
                    <button
                      type="button"
                      className="chat-history__item"
                      onClick={() => void selectConversation(c.id)}
                    >
                      <span className="chat-history__title">{c.title}</span>
                      <span className="small muted">{c.mode === 'comparison' ? 'Comparison' : 'Discovery'}</span>
                    </button>
                    <button
                      type="button"
                      className="chat-history__del"
                      aria-label={`Delete conversation ${c.title}`}
                      onClick={() => void deleteConversation(c.id)}
                    >
                      ×
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="small muted" style={{ margin: '4px 0 0' }}>
                No saved conversations yet.
              </p>
            )}
          </div>

          <div className="chat-messages">
            {!activeConversation || activeConversation.messages.length === 0 ? (
              <p className="small muted">
                {mode === 'comparison'
                  ? 'Ask a follow-up about the compared products (e.g. "What about the second one?").'
                  : 'Ask for product recommendations (e.g. "Find me an external SSD under ₹8,000 for backing up photos").'}
              </p>
            ) : (
              activeConversation.messages.map((m) => (
                <div key={m.id} className={`chat-msg chat-msg--${m.role}`}>
                  <div className="chat-msg__text">{m.content}</div>
                  {m.shortlist && m.shortlist.length > 0 ? (
                    <ul className="chat-shortlist">
                      {m.shortlist.map((item) => (
                        <li key={item.candidate_id} className="chat-shortlist__item">
                          <div className="row" style={{ justifyContent: 'space-between', gap: '8px' }}>
                            <strong>
                              {item.rank}. {item.product_name}
                            </strong>
                            <span className="num">
                              {item.observed_price !== null && item.observed_price !== undefined
                                ? `₹${Number(item.observed_price).toLocaleString('en-IN')}`
                                : 'Price unavailable'}
                            </span>
                          </div>
                          <div className="small muted">
                            {item.variant_label ? `Variant: ${item.variant_label}` : 'Variant unresolved'}
                            {' · '}
                            <a href={item.source_url} target="_blank" rel="noreferrer">
                              View listing
                            </a>
                          </div>
                          <div className="small">{item.why_it_fits}</div>
                          {item.tradeoff_or_missing ? (
                            <div className="small muted">Note: {item.tradeoff_or_missing}</div>
                          ) : null}
                        </li>
                      ))}
                    </ul>
                  ) : null}
                </div>
              ))
            )}
          </div>

          {error ? (
            <div style={{ padding: '0 14px' }}>
              <Notice tone="warn">{error}</Notice>
            </div>
          ) : null}

          <form className="chat-drawer__form" onSubmit={onSubmit}>
            <label className="sr-only" htmlFor="ask-ai-input">Ask AI message</label>
            <input
              id="ask-ai-input"
              type="text"
              className="input"
              placeholder={
                mode === 'comparison'
                  ? 'Ask about these compared products…'
                  : 'Ask for product recommendations…'
              }
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              disabled={isSending}
            />
            <button type="submit" className="btn btn-primary btn-sm" disabled={isSending || !draft.trim()}>
              {isSending ? 'Sending…' : 'Send'}
            </button>
          </form>
        </>
      )}
    </aside>
  );
}

