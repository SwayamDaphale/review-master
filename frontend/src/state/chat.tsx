import { createContext, useCallback, useContext, useRef, useState, type ReactNode } from 'react';
import { api, isRealApiMode } from '../api';
import type { ChatConversationDetail, ChatConversationSummary } from '../types/api';
import { useAuth } from './auth';

interface ChatContextValue {
  isOpen: boolean;
  mode: 'discovery' | 'comparison';
  comparisonSessionId: string | null;
  comparisonLabel: string | null;
  activeConversation: ChatConversationDetail | null;
  conversations: ChatConversationSummary[];
  draft: string;
  isSending: boolean;
  error: string | null;
  setDraft: (value: string) => void;
  close: () => void;
  openGeneralChat: () => void;
  openComparisonChat: (sessionId: string, label: string, initialQuestion?: string) => Promise<void>;
  startNewChat: (mode?: 'discovery' | 'comparison') => void;
  selectConversation: (conversationId: string) => Promise<void>;
  deleteConversation: (conversationId: string) => Promise<void>;
  sendMessage: (overrideMessage?: string, overrideMode?: 'discovery' | 'comparison', overrideSessionId?: string | null) => Promise<void>;
  refreshConversations: () => Promise<void>;
  syncComparisonContext: (sessionId: string | undefined, label: string | null) => void;
}

const ChatContext = createContext<ChatContextValue | null>(null);

export function ChatProvider({ children }: { children: ReactNode }) {
  const { session } = useAuth();
  const [isOpen, setIsOpen] = useState(false);
  const [mode, setMode] = useState<'discovery' | 'comparison'>('discovery');
  const [comparisonSessionId, setComparisonSessionId] = useState<string | null>(null);
  const [comparisonLabel, setComparisonLabel] = useState<string | null>(null);
  const [activeConversation, setActiveConversation] = useState<ChatConversationDetail | null>(null);
  const [conversations, setConversations] = useState<ChatConversationSummary[]>([]);
  const [draft, setDraft] = useState('');
  const [isSending, setIsSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const requestEpochRef = useRef(0);

  const canUseChatApi = !isRealApiMode || Boolean(session);

  const refreshConversations = useCallback(async () => {
    if (!canUseChatApi || !api.listChatConversations) return;
    try {
      const list = await api.listChatConversations();
      setConversations(list);
    } catch {
      // Keep UI recoverable on background list failure
    }
  }, [canUseChatApi]);

  const close = useCallback(() => setIsOpen(false), []);

  const startNewChat = useCallback((nextMode: 'discovery' | 'comparison' = 'discovery') => {
    requestEpochRef.current += 1;
    setActiveConversation(null);
    setMode(nextMode);
    if (nextMode === 'discovery') {
      setComparisonSessionId(null);
      setComparisonLabel(null);
    }
    setDraft('');
    setIsSending(false);
    setError(null);
  }, []);

  const openGeneralChat = useCallback(() => {
    setIsOpen(true);
    setError(null);
    if (!activeConversation) {
      setMode('discovery');
      setComparisonSessionId(null);
      setComparisonLabel(null);
    }
    void refreshConversations();
  }, [activeConversation, refreshConversations]);

  const syncComparisonContext = useCallback(
    (sessionId: string | undefined, label: string | null) => {
      if (!sessionId) return;
      if (activeConversation?.mode === 'comparison' && activeConversation.comparison_session_id !== sessionId) {
        setActiveConversation(null);
      }
      setComparisonSessionId(sessionId);
      setComparisonLabel(label);
    },
    [activeConversation],
  );

  const selectConversation = useCallback(async (conversationId: string) => {
    if (!api.getChatConversation) return;
    const epoch = ++requestEpochRef.current;
    setError(null);
    try {
      const detail = await api.getChatConversation(conversationId);
      if (epoch !== requestEpochRef.current) return;
      setActiveConversation(detail);
      setMode(detail.mode);
      setComparisonSessionId(detail.comparison_session_id ?? null);
      setComparisonLabel(detail.context_label ?? null);
    } catch (err) {
      if (epoch !== requestEpochRef.current) return;
      setActiveConversation(null);
      setMode('discovery');
      setComparisonSessionId(null);
      setComparisonLabel(null);
      setConversations((prev) => prev.filter((c) => c.id !== conversationId));
      setError(err instanceof Error ? err.message : 'Could not load conversation.');
    }
  }, []);

  const deleteConversation = useCallback(
    async (conversationId: string) => {
      if (!api.deleteChatConversation) return;
      setError(null);
      try {
        await api.deleteChatConversation(conversationId);
        setConversations((prev) => prev.filter((c) => c.id !== conversationId));
        if (activeConversation?.id === conversationId) {
          setActiveConversation(null);
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Could not delete conversation.');
      }
    },
    [activeConversation?.id],
  );

  const sendMessage = useCallback(
    async (
      overrideMessage?: string,
      overrideMode?: 'discovery' | 'comparison',
      overrideSessionId?: string | null,
    ) => {
      const text = (overrideMessage ?? draft).trim();
      if (!text || !api.sendChatMessage) return;

      const targetMode = overrideMode ?? mode;
      const targetSessionId =
        targetMode === 'comparison'
          ? (overrideSessionId !== undefined ? overrideSessionId : comparisonSessionId)
          : undefined;

      const attachConvId =
        activeConversation &&
        (activeConversation.mode !== 'comparison' ||
          activeConversation.comparison_session_id === targetSessionId)
          ? activeConversation.id
          : undefined;

      const epoch = requestEpochRef.current;
      setIsSending(true);
      setError(null);
      try {
        const res = await api.sendChatMessage({
          conversation_id: attachConvId,
          message: text,
          mode: targetMode,
          comparison_session_id: targetSessionId || undefined,
        });
        if (epoch !== requestEpochRef.current) return;
        setActiveConversation(res.conversation);
        setMode(res.conversation.mode);
        if (overrideMessage === undefined) setDraft('');
        await refreshConversations();
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to send message. Your text was kept so you can retry.');
      } finally {
        setIsSending(false);
      }
    },
    [activeConversation, comparisonSessionId, draft, mode, refreshConversations],
  );

  const openComparisonChat = useCallback(
    async (sessionId: string, label: string, initialQuestion?: string) => {
      setIsOpen(true);
      setMode('comparison');
      setComparisonSessionId(sessionId);
      setComparisonLabel(label);
      setError(null);

      // Avoid silently attaching a thread from a different comparison
      if (activeConversation?.comparison_session_id !== sessionId) {
        setActiveConversation(null);
      }
      await refreshConversations();

      if (initialQuestion?.trim()) {
        await sendMessage(initialQuestion.trim(), 'comparison', sessionId);
      }
    },
    [activeConversation?.comparison_session_id, refreshConversations, sendMessage],
  );

  return (
    <ChatContext.Provider
      value={{
        isOpen,
        mode,
        comparisonSessionId,
        comparisonLabel,
        activeConversation,
        conversations,
        draft,
        isSending,
        error,
        setDraft,
        close,
        openGeneralChat,
        openComparisonChat,
        startNewChat,
        selectConversation,
        deleteConversation,
        sendMessage,
        refreshConversations,
        syncComparisonContext,
      }}
    >
      {children}
    </ChatContext.Provider>
  );
}

export function useChat() {
  const ctx = useContext(ChatContext);
  if (!ctx) throw new Error('useChat must be used within ChatProvider');
  return ctx;
}

