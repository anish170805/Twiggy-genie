"use client";

import Image from "next/image";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { AppShell } from "./components/app-shell";
import { csrfHeader } from "./components/api";
import { CartPanel } from "./components/cart-panel";
import { ConversationSidebar, type ConversationSummary } from "./components/conversation-sidebar";
import { OrdersPanel } from "./components/orders-panel";
import { ALLERGENS, CITIES, DIETS, ProfilePanel, type Diet } from "./components/profile-panel";
import { TextChat } from "./components/text-chat";

type Identity = { id: string; email: string; name: string };
type ApiError = { error?: { code?: string; message?: string } };
type AccountResponse = { id?: unknown; email?: unknown; name?: unknown };
const CONVERSATION_ID_PATTERN = /^[A-Za-z0-9_-]{1,128}$/;

function toIdentity(data: AccountResponse): Identity | null {
  if (typeof data.id !== "string" || typeof data.name !== "string") return null;
  return {
    id: data.id,
    email: typeof data.email === "string" ? data.email : "",
    name: data.name,
  };
}

async function fetchCurrentUser(): Promise<Identity | null> {
  const response = await fetch("/api/backend/auth/me", { credentials: "same-origin", cache: "no-store" });
  if (response.status === 401) return null;
  if (!response.ok) throw new Error("We couldn’t check your session. Please try again.");
  const user = toIdentity((await response.json()) as AccountResponse);
  if (!user) throw new Error("We couldn’t check your session. Please try again.");
  return user;
}

function authError(data: ApiError, status: number, action: "login" | "signup") {
  if (status === 429 || data.error?.code === "RATE_LIMITED") return "Too many attempts. Please wait a moment and try again.";
  if (action === "login" && status === 401) return "Invalid email or password.";
  return data.error?.message || (action === "login" ? "We couldn’t sign you in. Please try again." : "We couldn’t create your account. Please try again.");
}

export default function Home() {
  const [identity, setIdentity] = useState<Identity | null>(null);
  const [signup, setSignup] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [city, setCity] = useState("Bengaluru");
  const [address, setAddress] = useState("");
  const [diet, setDiet] = useState<Diet>("veg");
  const [allergens, setAllergens] = useState<string[]>([]);
  const [budget, setBudget] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [conversationsLoading, setConversationsLoading] = useState(false);
  const [conversationsError, setConversationsError] = useState("");
  const [chatBusy, setChatBusy] = useState(false);
  const [chatViewKey, setChatViewKey] = useState(0);
  const [cartRefreshKey, setCartRefreshKey] = useState(0);
  const [ordersRefreshKey, setOrdersRefreshKey] = useState(0);
  const [railTab, setRailTab] = useState<"cart" | "orders">("cart");
  const [profileOpen, setProfileOpen] = useState(false);

  const resetSignupFields = useCallback(() => {
    setName("");
    setCity("Bengaluru");
    setAddress("");
    setDiet("veg");
    setAllergens([]);
    setBudget("");
  }, []);

  const handleSessionExpired = useCallback(() => {
    if (typeof window !== "undefined") {
      window.history.replaceState({}, "", window.location.pathname);
    }
    setIdentity(null);
    setProfileOpen(false);
    setConversationId(null);
    setConversations([]);
    setConversationsError("");
    setChatBusy(false);
    setCartRefreshKey(0);
    setOrdersRefreshKey(0);
    setSignup(false);
    setPassword("");
    setError("Your session expired. Please log in again.");
  }, []);

  useEffect(() => {
    let active = true;
    fetchCurrentUser().then((user) => { if (active) setIdentity(user); })
      .catch((cause: unknown) => { if (active) setError(cause instanceof Error ? cause.message : "Unable to check your session."); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    const requested = new URLSearchParams(window.location.search).get("c");
    if (requested && CONVERSATION_ID_PATTERN.test(requested)) {
      queueMicrotask(() => setConversationId(requested));
    }
  }, []);

  useEffect(() => {
    if (!identity) return;
    const url = new URL(window.location.href);
    if (conversationId) url.searchParams.set("c", conversationId);
    else url.searchParams.delete("c");
    const next = `${url.pathname}${url.search}${url.hash}`;
    if (next !== `${window.location.pathname}${window.location.search}${window.location.hash}`) {
      window.history.replaceState({}, "", next);
    }
  }, [identity, conversationId]);

  const loadConversations = useCallback(async () => {
    setConversationsLoading(true);
    setConversationsError("");
    try {
      const response = await fetch("/api/backend/conversations", {
        credentials: "same-origin",
        cache: "no-store",
      });
      if (response.status === 401) {
        handleSessionExpired();
        return;
      }
      if (!response.ok) throw new Error("We couldn’t load your chats. Please try again.");
      const data = (await response.json()) as { conversations?: ConversationSummary[] };
      setConversations(Array.isArray(data.conversations) ? data.conversations : []);
    } catch (cause) {
      setConversationsError(cause instanceof Error ? cause.message : "We couldn’t load your chats. Please try again.");
    } finally {
      setConversationsLoading(false);
    }
  }, [handleSessionExpired]);

  useEffect(() => {
    if (!identity) return;
    let active = true;
    queueMicrotask(() => {
      if (active) void loadConversations();
    });
    return () => {
      active = false;
    };
  }, [identity, loadConversations]);

  async function handleLogin(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting || !email.trim() || !password) return;
    setSubmitting(true);
    setError("");
    try {
      const headers = { "Content-Type": "application/json", ...(await csrfHeader()) };
      const response = await fetch("/api/backend/auth/login", {
        method: "POST",
        credentials: "same-origin",
        headers,
        body: JSON.stringify({ email: email.trim(), password }),
      });
      if (!response.ok) {
        const data = (await response.json().catch(() => ({}))) as ApiError;
        throw new Error(authError(data, response.status, "login"));
      }
      const user = toIdentity((await response.json()) as AccountResponse);
      if (!user) throw new Error("Your session could not be confirmed. Please sign in again.");
      setIdentity(user);
      setError("");
      setPassword("");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "We couldn’t sign you in. Please try again.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleSignup(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) return;
    const trimmedName = name.trim();
    const trimmedEmail = email.trim();
    if (!trimmedName || !trimmedEmail || password.length < 8) {
      setError("Please enter your name, email, and a password of at least 8 characters.");
      return;
    }
    const parsedBudget = budget.trim() === "" ? null : Number(budget);
    if (parsedBudget !== null && (!Number.isInteger(parsedBudget) || parsedBudget < 1 || parsedBudget > 100000)) {
      setError("Budget must be a whole number between 1 and 100000.");
      return;
    }
    setSubmitting(true);
    setError("");
    try {
      const headers = { "Content-Type": "application/json", ...(await csrfHeader()) };
      const response = await fetch("/api/backend/auth/signup", {
        method: "POST",
        credentials: "same-origin",
        headers,
        body: JSON.stringify({
          name: trimmedName,
          email: trimmedEmail,
          password,
          city,
          address: address.trim(),
          diet,
          allergens,
          default_budget: parsedBudget,
        }),
      });
      if (!response.ok) {
        const data = (await response.json().catch(() => ({}))) as ApiError;
        throw new Error(authError(data, response.status, "signup"));
      }
      const user = toIdentity((await response.json()) as AccountResponse);
      if (!user) throw new Error("Your account could not be confirmed. Please log in again.");
      setIdentity(user);
      setSignup(false);
      setError("");
      setPassword("");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "We couldn’t create your account. Please try again.");
    } finally {
      setSubmitting(false);
    }
  }

  function toggleSignup() {
    if (submitting) return;
    setSignup((value) => !value);
    setError("");
    setPassword("");
  }

  async function handleLogout() {
    setError("");
    try {
      const headers = await csrfHeader();
      const response = await fetch("/api/backend/auth/logout", {
        method: "POST",
        credentials: "same-origin",
        headers,
      });
      if (!response.ok) throw new Error("We couldn’t end your session. Please try again.");
      window.history.replaceState({}, "", window.location.pathname);
      setIdentity(null);
      setProfileOpen(false);
      setConversationId(null);
      setConversations([]);
      setConversationsError("");
      setChatBusy(false);
      setCartRefreshKey(0);
      setOrdersRefreshKey(0);
      setEmail("");
      setPassword("");
      resetSignupFields();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "We couldn’t end your session. Please try again.");
    }
  }

  const handleOpenProfile = useCallback(() => setProfileOpen(true), []);
  const handleCloseProfile = useCallback(() => setProfileOpen(false), []);

  const handleProfileUpdated = useCallback((updated: { id: string; email: string | null; name: string }) => {
    setIdentity((previous) => previous ? {
      id: updated.id,
      email: updated.email ?? previous.email,
      name: updated.name,
    } : previous);
    setCartRefreshKey((value) => value + 1);
  }, []);

  const handleCartChanged = useCallback(() => {
    setCartRefreshKey((value) => value + 1);
  }, []);

  const handleOrderPlaced = useCallback(() => {
    setOrdersRefreshKey((value) => value + 1);
    setRailTab("orders");
  }, []);

  const handleConversationId = useCallback((nextId: string) => {
    setConversationId(nextId);
  }, []);

  const handleConversationUpdated = useCallback(() => {
    void loadConversations();
  }, [loadConversations]);

  const handleSelectConversation = useCallback((nextId: string) => {
    if (chatBusy) return;
    setConversationId(nextId);
    setChatViewKey((value) => value + 1);
  }, [chatBusy]);

  const handleNewChat = useCallback(() => {
    if (chatBusy) return;
    setConversationId(null);
    setChatViewKey((value) => value + 1);
  }, [chatBusy]);

  const handleDeleteConversation = useCallback(async (idToDelete: string) => {
    if (chatBusy) return;
    setConversationsError("");
    try {
      const headers = await csrfHeader();
      const response = await fetch(`/api/backend/conversations/${encodeURIComponent(idToDelete)}`, {
        method: "DELETE",
        credentials: "same-origin",
        headers,
      });
      if (response.status === 401) {
        handleSessionExpired();
        return;
      }
      if (!response.ok && response.status !== 204) {
        const data = (await response.json().catch(() => ({}))) as ApiError;
        throw new Error(data.error?.message || "We couldn’t delete this chat. Please try again.");
      }
      setConversations((previous) => previous.filter((item) => item.conversation_id !== idToDelete));
      if (conversationId === idToDelete) {
        setConversationId(null);
        setChatViewKey((value) => value + 1);
      }
    } catch (cause) {
      setConversationsError(cause instanceof Error ? cause.message : "We couldn’t delete this chat. Please try again.");
    }
  }, [chatBusy, conversationId, handleSessionExpired]);

  if (loading) return <main className="screen" aria-busy="true"><span className="wordmark">Twiggy Genie</span></main>;

  if (identity) return (
    <AppShell
      userName={identity.name}
      conversationId={conversationId}
      onOpenProfile={handleOpenProfile}
      onLogout={handleLogout}
    >
      <div className="chat-workspace">
        <ConversationSidebar
          conversations={conversations}
          activeConversationId={conversationId}
          loading={conversationsLoading}
          error={conversationsError}
          disabled={chatBusy}
          onSelect={handleSelectConversation}
          onNew={handleNewChat}
          onDelete={handleDeleteConversation}
        />
        <div className="chat-main">
          <TextChat
            key={chatViewKey}
            conversationId={conversationId}
            onConversationId={handleConversationId}
            onConversationUpdated={handleConversationUpdated}
            onBusyChange={setChatBusy}
            onCartChanged={handleCartChanged}
            onOrderPlaced={handleOrderPlaced}
            onSessionExpired={handleSessionExpired}
          />
        </div>
        <div className="side-rail">
          <div className="rail-tabs" role="tablist" aria-label="Cart and orders">
            <button
              type="button"
              role="tab"
              aria-selected={railTab === "cart"}
              className={`rail-tab${railTab === "cart" ? " active" : ""}`}
              onClick={() => setRailTab("cart")}
            >
              Cart
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={railTab === "orders"}
              className={`rail-tab${railTab === "orders" ? " active" : ""}`}
              onClick={() => setRailTab("orders")}
            >
              Orders
            </button>
          </div>
          <div className="rail-panel-slot" hidden={railTab !== "cart"}>
            <CartPanel refreshKey={cartRefreshKey} onSessionExpired={handleSessionExpired} />
          </div>
          <div className="rail-panel-slot" hidden={railTab !== "orders"}>
            <OrdersPanel refreshKey={ordersRefreshKey} onSessionExpired={handleSessionExpired} />
          </div>
        </div>
      </div>
      {profileOpen && (
        <ProfilePanel
          onClose={handleCloseProfile}
          onUpdated={handleProfileUpdated}
          onSessionExpired={handleSessionExpired}
        />
      )}
    </AppShell>
  );

  return (
    <main className="screen login-screen">
      <section className={`login-panel${signup ? " signup-panel" : ""}`} aria-labelledby="auth-heading">
        <div className="login-logo-wrap">
          <Image
            src="/twiggy-logo.png"
            alt="Twiggy Genie"
            width={132}
            height={132}
            className="login-logo-img"
            priority
          />
        </div>
        <p className="login-tagline">Your AI food concierge — safe, fast &amp; tailored to your cravings.</p>
        <h1 id="auth-heading" className="sr-only">
          {signup ? "Create your Twiggy Genie account" : "Sign in to Twiggy Genie"}
        </h1>
        <form className="login-form" onSubmit={signup ? handleSignup : handleLogin}>
          {signup && (
            <>
              <label htmlFor="signup-name">Name</label>
              <input
                id="signup-name"
                name="name"
                autoComplete="name"
                value={name}
                onChange={(event) => setName(event.target.value)}
                required
                maxLength={80}
                disabled={submitting}
              />
            </>
          )}
          <label htmlFor="email">Email</label>
          <input
            id="email"
            name="email"
            type="email"
            autoComplete="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            required
            maxLength={254}
            disabled={submitting}
          />
          <label htmlFor="password">Password</label>
          <input
            id="password"
            name="password"
            type="password"
            autoComplete={signup ? "new-password" : "current-password"}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
            minLength={signup ? 8 : undefined}
            maxLength={200}
            disabled={submitting}
          />
          {signup && <p className="field-hint">At least 8 characters.</p>}
          {signup && (
            <>
              <label htmlFor="signup-city">City</label>
              <select
                id="signup-city"
                name="city"
                value={city}
                onChange={(event) => setCity(event.target.value)}
                required
                disabled={submitting}
              >
                {CITIES.map((item) => <option key={item} value={item}>{item}</option>)}
              </select>
              <label htmlFor="signup-address">Address</label>
              <input
                id="signup-address"
                name="address"
                autoComplete="street-address"
                value={address}
                onChange={(event) => setAddress(event.target.value)}
                maxLength={300}
                disabled={submitting}
              />
              <label htmlFor="signup-diet">Diet</label>
              <select
                id="signup-diet"
                name="diet"
                value={diet}
                onChange={(event) => setDiet(event.target.value as Diet)}
                required
                disabled={submitting}
              >
                {DIETS.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
              </select>
              <fieldset className="allergen-fieldset">
                <legend>Allergens</legend>
                <div className="checkbox-grid">
                  {ALLERGENS.map((item) => (
                    <label className="checkbox-item" key={item.value}>
                      <input
                        type="checkbox"
                        checked={allergens.includes(item.value)}
                        onChange={(event) => {
                          const checked = event.target.checked;
                          setAllergens((previous) =>
                            checked ? [...previous, item.value] : previous.filter((value) => value !== item.value),
                          );
                        }}
                        disabled={submitting}
                      />
                      <span>{item.label}</span>
                    </label>
                  ))}
                </div>
              </fieldset>
              <label htmlFor="signup-budget">Default budget (₹)</label>
              <input
                id="signup-budget"
                name="default_budget"
                type="number"
                min={1}
                max={100000}
                step={1}
                placeholder="Optional"
                value={budget}
                onChange={(event) => setBudget(event.target.value)}
                disabled={submitting}
              />
            </>
          )}
          {error && <p className="error-message" role="alert">{error}</p>}
          <button className="login-button" type="submit" disabled={submitting || !email.trim() || !password || (signup && !name.trim())}>
            {submitting ? (signup ? "Creating account…" : "Signing in…") : signup ? "Create account" : "Log in"}
          </button>
        </form>
        <button className="auth-toggle" type="button" onClick={toggleSignup} disabled={submitting}>
          {signup ? "Already have an account? Log in" : "Create account"}
        </button>
      </section>
    </main>
  );
}
