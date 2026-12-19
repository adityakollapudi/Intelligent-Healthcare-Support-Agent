// In-memory conversation state so the chat survives navigation (never persisted to browser storage;
// the server keeps the conversation and it can be reopened from "Recent conversations").
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";

import { features } from "../../lib/features";
import { chatService } from "../../services";
import type { AnswerType, ChatRecord, Citation, EvidenceStatus, HistoryMessage, Language, ProposedAction, ToolExecution, Workflow } from "../../types/api";
import { useSession } from "../auth/session";

export const MAX_MESSAGE_LENGTH = 4000;

export interface ChatMessage {
  id: string;
  sender: "USER" | "ASSISTANT";
  text: string;
  answerType?: AnswerType | null;
  evidenceStatus?: EvidenceStatus | null;
  citations?: Citation[];
  proposedActions?: ProposedAction[];
  disclaimers?: string[];
  records?: ChatRecord[];
  toolExecutions?: ToolExecution[];
  workflow?: Workflow | null;
  /** A new answer, revealed word by word. Reopened history appears at once. */
  reveal?: boolean;
  createdAt?: string;
}

interface ChatValue {
  messages: ChatMessage[];
  sessionId: string | null;
  draft: string;
  setDraft: (value: string) => void;
  pending: boolean;
  error: unknown;
  unavailableNotice: boolean;
  send: (choice?: { label: string; message: string }) => Promise<void>;
  language: Language;
  setLanguage: (language: Language) => void;
  reset: () => void;
  openSession: (sessionId: string) => Promise<void>;
  /** The answer has been shown once: show it whole from now on (for example after visiting another page). */
  markShown: (messageId: string) => void;
  sessionsVersion: number;
  available: boolean;
}

const ChatContext = createContext<ChatValue | null>(null);

export function validateMessage(text: string): string | null {
  const trimmed = text.trim();
  if (!trimmed) return "Type a question first.";
  if (trimmed.length > MAX_MESSAGE_LENGTH) return `Questions can be up to ${MAX_MESSAGE_LENGTH} characters.`;
  return null;
}

function fromHistory(m: HistoryMessage): ChatMessage {
  return {
    id: m.message_id,
    sender: m.sender,
    text: m.content,
    answerType: m.answer_type,
    evidenceStatus: m.evidence_status,
    citations: m.citations,
    proposedActions: m.proposed_actions,
    disclaimers: m.disclaimers,
    records: m.records ?? [],
    toolExecutions: m.tool_executions ?? [],
    workflow: m.workflow ?? null,
    createdAt: m.created_at,
  };
}

export function ChatProvider({ children, available = features.chat.available }: { children: ReactNode; available?: boolean }) {
  const { user } = useSession();
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [language, setLanguage] = useState<Language>("en");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [unavailableNotice, setUnavailableNotice] = useState(false);
  const [sessionsVersion, setSessionsVersion] = useState(0);
  const inFlight = useRef<AbortController | null>(null);
  // Reused when the user retries a failed send, so the server treats it as the same message.
  const retryId = useRef<{ text: string; id: string } | null>(null);

  const reset = useCallback(() => {
    inFlight.current?.abort();
    retryId.current = null;
    setSessionId(null);
    setMessages([]);
    setDraft("");
    setError(null);
    setPending(false);
    setUnavailableNotice(false);
  }, []);

  // A different (or no) user must never see the previous user's conversation.
  useEffect(() => reset(), [user?.id, reset]);

  const send = useCallback(async (choice?: { label: string; message: string }) => {
    if (inFlight.current || (!choice && validateMessage(draft))) return;
    if (!available) {
      setUnavailableNotice(true); // the draft is kept; nothing is sent or invented
      return;
    }
    const text = choice?.message ?? draft.trim();
    const clientMessageId = retryId.current?.text === text ? retryId.current.id : crypto.randomUUID();
    retryId.current = { text, id: clientMessageId };
    const controller = new AbortController();
    inFlight.current = controller;
    setPending(true);
    setError(null);
    const now = new Date().toISOString();
    setMessages((m) => [...m, { id: clientMessageId, sender: "USER", text: choice?.label ?? text, createdAt: now }]);
    if (!choice) setDraft("");
    try {
      const response = await chatService.send(
        { session_id: sessionId, client_message_id: clientMessageId, message: text, language },
        controller.signal,
      );
      retryId.current = null;
      if (response.session_id !== sessionId) setSessionsVersion((v) => v + 1);
      setSessionId(response.session_id);
      if (response.language) setLanguage(response.language); // typing in Telugu or Hindi switches the conversation
      setMessages((m) => [
        ...m,
        {
          id: response.message_id,
          sender: "ASSISTANT",
          text: response.answer_text,
          answerType: response.answer_type,
          evidenceStatus: response.evidence_status,
          citations: response.citations,
          proposedActions: response.proposed_actions,
          disclaimers: response.disclaimers,
          records: response.records ?? [],
          toolExecutions: response.tool_executions ?? [],
          workflow: response.workflow ?? null,
          reveal: true,
          createdAt: response.created_at ?? new Date().toISOString(),
        },
      ]);
    } catch (err) {
      if (controller.signal.aborted) return;
      // Put the question back so the user can retry without retyping (same id → no duplicate on the server).
      setMessages((m) => m.filter((msg) => msg.id !== clientMessageId));
      setDraft(text);
      setError(err);
    } finally {
      if (inFlight.current === controller) {
        inFlight.current = null;
        setPending(false);
      }
    }
  }, [available, draft, language, sessionId]);

  const openSession = useCallback(
    async (id: string) => {
      reset();
      const controller = new AbortController();
      inFlight.current = controller;
      setPending(true);
      try {
        const detail = await chatService.session(id, controller.signal);
        if (controller.signal.aborted) return;
        setSessionId(detail.session_id);
        setMessages(detail.messages.map(fromHistory));
      } catch (err) {
        if (controller.signal.aborted) return;
        setError(err);
      } finally {
        if (inFlight.current === controller) {
          inFlight.current = null;
          setPending(false);
        }
      }
    },
    [reset],
  );

  const markShown = useCallback((messageId: string) => {
    setMessages((m) => (m.some((x) => x.id === messageId && x.reveal) ? m.map((x) => (x.id === messageId ? { ...x, reveal: false } : x)) : m));
  }, []);

  const value = useMemo(
    () => ({
      messages, sessionId, draft, setDraft, pending, error, unavailableNotice, send, reset, openSession, markShown,
      sessionsVersion, available, language, setLanguage,
    }),
    [messages, sessionId, draft, pending, error, unavailableNotice, send, reset, openSession, markShown, sessionsVersion, available, language],
  );
  return <ChatContext.Provider value={value}>{children}</ChatContext.Provider>;
}

export function useChat(): ChatValue {
  const value = useContext(ChatContext);
  if (!value) throw new Error("useChat must be used inside ChatProvider");
  return value;
}
