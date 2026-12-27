"use client";

import Image from "next/image";
import Link from "next/link";
import { useState, type ReactNode } from "react";

type AppShellProps = {
  userName: string;
  conversationId?: string | null;
  onOpenProfile: () => void;
  onLogout: () => void;
  children: ReactNode;
};

export function AppShell({
  userName,
  conversationId,
  onOpenProfile,
  onLogout,
  children,
}: AppShellProps) {
  const [copyMessage, setCopyMessage] = useState("");

  async function copyConversationId() {
    if (!conversationId) return;
    try {
      await navigator.clipboard.writeText(conversationId);
      setCopyMessage("Copied");
      window.setTimeout(() => setCopyMessage(""), 1600);
    } catch {
      setCopyMessage("Copy unavailable");
      window.setTimeout(() => setCopyMessage(""), 2400);
    }
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <Link className="topbar-logo-link" href="/" aria-label="Twiggy Genie home">
          <Image
            src="/twiggy-logo.png"
            alt="Twiggy Genie"
            width={44}
            height={44}
            className="topbar-logo-img"
            priority
          />
          <span className="topbar-logo-text">Twiggy Genie</span>
        </Link>
        <div className="topbar-meta">
          <button
            className="meta-item profile-pill"
            type="button"
            onClick={onOpenProfile}
            title="Edit profile & preferences"
          >
            <span className="avatar-dot" aria-hidden="true">
              {userName.trim().charAt(0).toUpperCase() || "U"}
            </span>
            <span className="meta-value user-name">{userName}</span>
          </button>
          <div className="meta-item conversation-meta">
            <span className="meta-label">Conversation</span>
            <span className="conversation-value">
              <span className="meta-value" title={conversationId ?? undefined}>
                {conversationId || "Not started"}
              </span>
              <button
                className="copy-button topbar-copy"
                type="button"
                aria-label={conversationId ? "Copy conversation ID" : "Conversation ID not available yet"}
                title={conversationId ? `Copy conversation ID (${conversationId})` : "Conversation ID not available yet"}
                onClick={copyConversationId}
                disabled={!conversationId}
              >
                <svg aria-hidden="true" viewBox="0 0 16 16" width="14" height="14" fill="none">
                  <rect x="5.25" y="2.25" width="8.5" height="10.5" rx="1.5" stroke="currentColor" />
                  <path d="M10.5 13.75v.5A1.5 1.5 0 0 1 9 15.75H3A1.5 1.5 0 0 1 1.5 14.25v-9A1.5 1.5 0 0 1 3 3.75h.5" stroke="currentColor" />
                </svg>
              </button>
              {copyMessage && <span className="copy-feedback" aria-live="polite">{copyMessage}</span>}
            </span>
          </div>
        </div>
        <button className="logout" type="button" onClick={onLogout}>Log out</button>
      </header>
      <main className="shell-content chat-shell-content">{children}</main>
    </div>
  );
}
