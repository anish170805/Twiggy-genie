"use client";

import Image from "next/image";
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { csrfHeader } from "./api";
import { LiveOrders } from "./live-orders";
import { speak, useVoice } from "./use-voice";

type StatusStage = "understanding";
type ToolEvent = {
  id: number;
  tool: string;
  status: "started" | "completed" | "failed";
  input?: string;
  result?: string;
};
type ChatResponse = {
  conversation_id: string;
  answer: string;
};
type TranscriptMessage = {
  id: number;
  role: "user" | "assistant";
  content: string;
  tools?: ToolEvent[];
};
type TranscriptResponse = {
  conversation_id: string;
  title: string;
  messages: TranscriptMessage[];
};
type ApiError = { error?: { code?: string; message?: string } };
type Message = {
  id: string;
  role: "user" | "assistant";
  content: string;
  tools?: ToolEvent[];
};

const CRAVING_PROMPTS = [
  "Something spicy under ₹300",
  "Mausam ke hisab se kuch acha",
  "Healthy vegetarian dinner",
  "My usual order",
];

const stageStatus: Record<StatusStage, string> = {
  understanding: "Understanding your request...",
};

const toolLabels: Record<string, string> = {
  search_restaurants: "Search restaurants",
  get_menu: "Read menu",
  add_to_cart: "Update cart",
  view_cart: "Check cart",
  preview_order: "Preview order",
  place_order: "Place order",
  track_order: "Track order",
  cancel_order: "Cancel order",
  get_vibe_context: "Check time & weather",
};

function errorMessage(data: ApiError, status: number) {
  if (status === 429 || data.error?.code === "RATE_LIMITED") return "You’re sending messages too quickly. Please wait a moment and try again.";
  return data.error?.message || "We couldn’t send your message. Please try again.";
}

class ChatStreamError extends Error {
  code: string;

  constructor(data: ApiError) {
    super(data.error?.message || "We couldn’t send your message. Please try again.");
    this.code = data.error?.code || "INTERNAL";
  }
}

function processSseBlock(
  block: string,
  onStatus: (stage: StatusStage) => void,
  onToolEvent: (event: ToolEvent) => void,
  onCart: () => void,
  onToken: (text: string | null) => void,
): ChatResponse | null {
  let eventName = "message";
  const dataLines: string[] = [];
  for (const line of block.split(/\r?\n/)) {
    if (line.startsWith("event:")) eventName = line.slice(6).trim();
    else if (line.startsWith("data:")) dataLines.push(line.slice(5).trimStart());
  }
  if (!dataLines.length) return null;
  const data = JSON.parse(dataLines.join("\n")) as ChatResponse & ApiError & { stage?: string; tool?: string; status?: string; id?: number; input?: string; result?: string; text?: string };
  if (eventName === "token") {
    if (typeof data.text === "string") onToken(data.text);
    return null;
  }
  if (eventName === "token_reset") {
    onToken(null);
    return null;
  }
  if (eventName === "status") {
    if (typeof data.stage === "string" && data.stage in stageStatus) {
      onStatus(data.stage as StatusStage);
    }
    return null;
  }
  if (eventName === "tool") {
    if (
      typeof data.tool === "string" &&
      typeof data.id === "number" &&
      (data.status === "started" || data.status === "completed" || data.status === "failed")
    ) {
      onToolEvent({ id: data.id, tool: data.tool, status: data.status, input: data.input, result: data.result });
    }
    return null;
  }
  if (eventName === "cart") {
    onCart();
    return null;
  }
  if (eventName === "error") throw new ChatStreamError(data);
  if (eventName === "final") return data;
  return null;
}

async function readChatStream(
  response: Response,
  onStatus: (stage: StatusStage) => void,
  onToolEvent: (event: ToolEvent) => void,
  onCart: () => void,
  onToken: (text: string | null) => void,
): Promise<ChatResponse> {
  if (!response.body) throw new Error("The chat connection ended unexpectedly. Please try again.");
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let result: ChatResponse | null = null;

  while (true) {
    const { done, value } = await reader.read();
    buffer += decoder.decode(value, { stream: !done });
    const blocks = buffer.split(/\r?\n\r?\n/);
    buffer = blocks.pop() ?? "";
    for (const block of blocks) {
      result = processSseBlock(block, onStatus, onToolEvent, onCart, onToken) ?? result;
    }
    if (done) break;
  }
  if (buffer.trim()) result = processSseBlock(buffer, onStatus, onToolEvent, onCart, onToken) ?? result;
  if (!result) throw new Error("The chat connection ended before an answer arrived.");
  return result;
}

export function Activity({ label, events, text }: { label: string; events: ToolEvent[]; text?: string }) {
  return (
    <div className="message-row assistant">
      <div className="activity" role="status" aria-live="polite">
        <div className="activity-head">
          <span className="dots" aria-hidden="true"><i /><i /><i /></span>
          <span>{label}</span>
        </div>
        <ToolActivity events={events} />
        {text ? <div className="message-content">{text}</div> : null}
      </div>
    </div>
  );
}

export function ToolActivity({ events }: { events: ToolEvent[] }) {
  if (!events.length) return null;
  return (
    <ul className="tool-activity" aria-label="Tool calls">
      {events.map((event) => (
        <li className={`tool-activity-item ${event.status}`} key={event.id}>
          <span>
            {toolLabels[event.tool] ?? event.tool}
            {event.status === "started" ? "..." : event.status === "failed" ? " failed" : ""}
          </span>
          <small>{[event.input, event.result].filter(Boolean).join(" → ")}</small>
        </li>
      ))}
    </ul>
  );
}

export function TextChat({
  conversationId,
  onConversationId,
  onConversationUpdated,
  onBusyChange,
  onCartChanged,
  onOrderPlaced,
  onSessionExpired,
}: {
  conversationId: string | null;
  onConversationId: (id: string) => void;
  onConversationUpdated?: () => void;
  onBusyChange?: (busy: boolean) => void;
  onCartChanged?: () => void;
  onOrderPlaced?: () => void;
  onSessionExpired: () => void;
}) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [processing, setProcessing] = useState(false);
  const [loadingConversation, setLoadingConversation] = useState(Boolean(conversationId));
  const [activeStatus, setActiveStatus] = useState("");
  const [activeToolEvents, setActiveToolEvents] = useState<ToolEvent[]>([]);
  const [streamText, setStreamText] = useState("");
  const [placedCount, setPlacedCount] = useState(0);
  const [error, setError] = useState("");
  const formRef = useRef<HTMLFormElement>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const textAreaRef = useRef<HTMLTextAreaElement>(null);
  const loadTokenRef = useRef(0);
  const skipLoadRef = useRef<string | null>(null);
  const sendingRef = useRef(false);
  const voice = useVoice(setError);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, processing, activeStatus, activeToolEvents, streamText]);

  useEffect(() => {
    onBusyChange?.(processing);
  }, [processing, onBusyChange]);

  useEffect(() => {
    const loadToken = ++loadTokenRef.current;
    if (!conversationId) return;
    if (skipLoadRef.current === conversationId) {
      skipLoadRef.current = null;
      return;
    }
    fetch(`/api/backend/conversations/${encodeURIComponent(conversationId)}/messages`, {
      credentials: "same-origin",
      cache: "no-store",
    })
      .then(async (response) => {
        if (loadToken !== loadTokenRef.current) return;
        if (response.status === 401) {
          onSessionExpired();
          return;
        }
        if (response.status === 404) {
          setMessages([]);
          setError("Conversation not found.");
          return;
        }
        if (!response.ok) throw new Error("We couldn’t load this conversation. Please try again.");
        const data = (await response.json()) as TranscriptResponse;
        if (loadToken !== loadTokenRef.current) return;
        setMessages(
          (data.messages ?? []).map((message) => ({
            id: String(message.id),
            role: message.role,
            content: message.content,
            tools: message.tools,
          })),
        );
      })
      .catch((cause) => {
        if (loadToken !== loadTokenRef.current) return;
        setMessages([]);
        setError(cause instanceof Error ? cause.message : "We couldn’t load this conversation. Please try again.");
      })
      .finally(() => {
        if (loadToken === loadTokenRef.current) setLoadingConversation(false);
      });
  }, [conversationId, onSessionExpired]);

  async function sendMessage(text: string, spoken = false) {
    const message = text.trim();
    if (!message || processing || loadingConversation || sendingRef.current) return;
    sendingRef.current = true;
    const messageId = crypto.randomUUID();
    const toolEvents: ToolEvent[] = [];
    const observeToolEvent = (toolEvent: ToolEvent) => {
      const index = toolEvents.findIndex((item) => item.id === toolEvent.id);
      if (index === -1) toolEvents.push(toolEvent);
      else toolEvents[index] = toolEvent;
      setActiveToolEvents([...toolEvents]);
      if (toolEvent.tool === "place_order" && toolEvent.status === "completed") {
        onOrderPlaced?.();
        setPlacedCount((count) => count + 1);
      }
    };
    setMessages((previous) => [...previous, { id: messageId, role: "user", content: message }]);
    setDraft("");
    if (textAreaRef.current) textAreaRef.current.style.height = "38px";
    setError("");
    setActiveStatus("");
    setProcessing(true);

    try {
      const headers = { "Content-Type": "application/json", ...(await csrfHeader()) };
      const response = await fetch("/api/backend/chat/stream", {
        method: "POST",
        credentials: "same-origin",
        headers,
        body: JSON.stringify({
          message,
          ...(conversationId ? { conversation_id: conversationId } : {}),
        }),
      });
      if (response.status === 401) {
        onSessionExpired();
        return;
      }
      if (!response.ok) {
        const data = (await response.json().catch(() => ({}))) as ApiError;
        throw new Error(errorMessage(data, response.status));
      }

      const result = await readChatStream(
        response,
        (stage) => setActiveStatus(stageStatus[stage]),
        observeToolEvent,
        () => onCartChanged?.(),
        (text) => setStreamText((previous) => (text === null ? "" : previous + text)),
      );
      if (result.conversation_id !== conversationId) {
        skipLoadRef.current = result.conversation_id;
      }
      onConversationId(result.conversation_id);
      onConversationUpdated?.();
      if (spoken) speak(result.answer, voice.lang);
      setMessages((previous) => [
        ...previous,
        {
          id: crypto.randomUUID(),
          role: "assistant",
          content: result.answer,
          tools: [...toolEvents],
        },
      ]);
    } catch (cause) {
      if (cause instanceof ChatStreamError && cause.code === "UNAUTHENTICATED") {
        onSessionExpired();
      } else if (cause instanceof ChatStreamError && cause.code === "RATE_LIMITED") {
        setError("You’re sending messages too quickly. Please wait a moment and try again.");
      } else {
        setError(cause instanceof Error ? cause.message : "We couldn’t send your message. Please try again.");
      }
    } finally {
      sendingRef.current = false;
      setProcessing(false);
      setActiveStatus("");
      setActiveToolEvents([]);
      setStreamText("");
      textAreaRef.current?.focus();
    }
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      formRef.current?.requestSubmit();
    }
  }

  return (
    <section className="chat-screen" aria-label="Chat with Twiggy Genie" aria-busy={processing || loadingConversation}>
      <div className="chat-history" aria-live="polite" aria-relevant="additions">
        {loadingConversation && (
          <p className="chat-loading" role="status">Loading conversation...</p>
        )}
        {!loadingConversation && messages.length === 0 && !processing && (
          <div className="chat-welcome">
            <Image
              src="/twiggy-logo.png"
              alt="Twiggy Genie"
              width={116}
              height={116}
              className="welcome-logo-img"
              priority
            />
            <h2 className="chat-welcome-title">Hi, I&apos;m Twiggy Genie</h2>
            <p className="chat-welcome-sub">
              Tell me what you&apos;re craving, and I&apos;ll find the perfect meal for you.
            </p>
            <div className="craving-chips" role="group" aria-label="Quick craving suggestions">
              {CRAVING_PROMPTS.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  className="craving-chip"
                  onClick={() => void sendMessage(prompt)}
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>
        )}
        {messages.map((message) => (
          <article className={`message-row ${message.role}`} key={message.id}>
            <div className={`message-bubble ${message.role}`}>
              {message.role === "assistant" && <span className="assistant-tag">Genie</span>}
              <div className="message-content">{message.content}</div>
              {message.tools?.length ? <ToolActivity events={message.tools} /> : null}
            </div>
          </article>
        ))}
        <LiveOrders refreshKey={placedCount} />
        {processing && <Activity label={activeStatus || "Typing..."} events={activeToolEvents} text={streamText} />}
        <div ref={endRef} />
      </div>

      <div className="composer-area">
        {error && <p className="chat-error" role="alert">{error}</p>}
        <form
          ref={formRef}
          className="chat-composer"
          onSubmit={(event: FormEvent<HTMLFormElement>) => {
            event.preventDefault();
            void sendMessage(draft);
          }}
        >
          <span className="ai-orb ai-orb-sm composer-orb" aria-hidden="true" />
          <label className="sr-only" htmlFor="chat-message">Message Twiggy Genie</label>
          <textarea
            ref={textAreaRef}
            id="chat-message"
            className="chat-textarea"
            value={draft}
            onChange={(event) => {
              setDraft(event.target.value);
              event.target.style.height = "auto";
              event.target.style.height = `${Math.min(event.target.scrollHeight, 160)}px`;
            }}
            onKeyDown={handleKeyDown}
            placeholder="Ask me anything about food..."
            rows={1}
            disabled={processing || loadingConversation}
          />
          {voice.supported && (
            <>
              <button
                className="voice-lang-button"
                type="button"
                aria-label={voice.lang === "en-IN" ? "Switch voice language to Hindi and Hinglish" : "Switch voice language to Indian English"}
                title={voice.lang === "en-IN" ? "Voice: Indian English (click for Hindi/Hinglish)" : "Voice: Hindi/Hinglish (click for Indian English)"}
                onClick={voice.toggleLang}
                disabled={processing || loadingConversation || voice.listening}
              >
                {voice.lang === "en-IN" ? "EN" : "HI"}
              </button>
              <button
                className="send-button"
                type="button"
                aria-label={voice.listening ? "Stop listening" : "Speak your message"}
                aria-pressed={voice.listening}
                onClick={() => {
                  setError("");
                  voice.toggle((heard) => void sendMessage(heard, true));
                }}
                disabled={processing || loadingConversation}
              >
                {voice.listening ? "■" : "🎤"}
              </button>
            </>
          )}
          <button className="send-button" type="submit" aria-label="Send message" disabled={!draft.trim() || processing || loadingConversation}>
            <svg aria-hidden="true" viewBox="0 0 20 20" width="18" height="18" fill="none">
              <path d="M10 15.5V4.5m0 0L5.5 9m4.5-4.5L14.5 9" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </button>
        </form>
        <p className="composer-hint">Enter to send · Shift+Enter for a new line</p>
      </div>
    </section>
  );
}
