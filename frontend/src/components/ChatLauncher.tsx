import { useChat } from '../state/chat';

export function ChatLauncher() {
  const { isOpen, openGeneralChat } = useChat();
  if (isOpen) return null;

  return (
    <button
      type="button"
      className="chat-launcher"
      aria-label="Ask AI"
      title="Ask AI"
      onClick={openGeneralChat}
    >
      <svg width="24" height="24" viewBox="0 0 32 32" aria-hidden="true">
        <rect width="32" height="32" rx="8" fill="var(--accent)" />
        <path
          d="M8 17.5l5 5L24 10"
          fill="none"
          stroke="var(--accent-ink)"
          strokeWidth="3.2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
      <span className="chat-launcher__label">Ask AI</span>
    </button>
  );
}

