"use client";

import { useEffect, useState } from "react";

type CartLine = {
  dish_id: string;
  name: string;
  qty: number;
  unit_price: number;
  line_total: number;
};

type Cart = {
  restaurant_id: string | null;
  restaurant_name: string | null;
  items: CartLine[];
  total: number;
  eta_minutes: number | null;
  budget: number | null;
  over_budget: boolean;
  warnings: string[];
};

type ApiError = { error?: { message?: string } };

export function CartPanel({
  refreshKey,
  onSessionExpired,
}: {
  refreshKey: number;
  onSessionExpired?: () => void;
}) {
  const [cart, setCart] = useState<Cart | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [tilesOnly, setTilesOnly] = useState(false);

  useEffect(() => {
    let active = true;
    fetch("/api/backend/cart", { credentials: "same-origin", cache: "no-store" })
      .then(async (response) => {
        if (!active) return;
        if (response.status === 401) {
          onSessionExpired?.();
          return;
        }
        if (!response.ok) {
          const data = (await response.json().catch(() => ({}))) as ApiError;
          throw new Error(data.error?.message || "We couldn’t load your cart. Please try again.");
        }
        const data = (await response.json()) as Cart;
        if (active) {
          setCart(data);
          setError("");
        }
      })
      .catch((cause) => {
        if (active) setError(cause instanceof Error ? cause.message : "We couldn’t load your cart. Please try again.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [refreshKey, onSessionExpired]);

  const overBudget = cart ? cart.over_budget || (cart.budget != null && cart.total > cart.budget) : false;
  const budgetPercent =
    cart && cart.budget != null && cart.budget > 0
      ? Math.min(100, Math.round((cart.total / cart.budget) * 100))
      : 0;

  return (
    <aside className="cart-panel" aria-label="Cart">
      <div className="cart-head">
        <h2 className="cart-title">Your cart</h2>
        <div className="panel-head-actions">
          {loading && cart && <span className="cart-updating">Updating…</span>}
          <button
            className="view-toggle-button"
            type="button"
            aria-pressed={tilesOnly}
            aria-label={tilesOnly ? "Show cart details" : "Show cart as tiles"}
            onClick={() => setTilesOnly((value) => !value)}
          >
            {tilesOnly ? "Details" : "Tiles"}
          </button>
        </div>
      </div>
      {error && <p className="sidebar-error" role="alert">{error}</p>}
      {!cart && loading && <p className="cart-empty" role="status">Loading cart...</p>}
      {cart && cart.items.length === 0 && (
        <p className="cart-empty">Your cart is empty. Ask Genie to add something.</p>
      )}
      {cart && cart.items.length > 0 && tilesOnly && (
        <ul className="tile-grid" aria-label="Cart item tiles">
          {cart.items.map((item) => (
            <li className="item-tile" key={item.dish_id} title={`${item.qty} × ${item.name} — ₹${item.line_total}`}>
              <span className="item-tile-title">{item.qty} × {item.name}</span>
              <span className="item-tile-meta">₹{item.line_total}</span>
            </li>
          ))}
        </ul>
      )}
      {cart && cart.items.length > 0 && !tilesOnly && (
        <>
          <p className="cart-restaurant">{cart.restaurant_name ?? "Your order"}</p>
          <ul className="cart-lines">
            {cart.items.map((item) => (
              <li className="cart-line" key={item.dish_id}>
                <span className="cart-line-name">{item.qty} × {item.name}</span>
                <span className="cart-line-total">₹{item.line_total}</span>
              </li>
            ))}
          </ul>
          <div className="cart-summary">
            <div className="cart-summary-row">
              <span>Total</span>
              <span className="cart-total">₹{cart.total}</span>
            </div>
            <div className="cart-summary-row">
              <span>ETA</span>
              <span>{cart.eta_minutes != null ? `${cart.eta_minutes} min` : "—"}</span>
            </div>
          </div>
          {cart.budget != null && (
            <div className="cart-budget">
              <div className="cart-budget-row">
                <span>Budget</span>
                <span>₹{cart.total} of ₹{cart.budget}</span>
              </div>
              <div
                className={`budget-bar${overBudget ? " over" : ""}`}
                role="progressbar"
                aria-label="Budget used"
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={budgetPercent}
              >
                <span className="budget-fill" style={{ width: `${budgetPercent}%` }} />
              </div>
              {overBudget && <p className="cart-over-budget">Over budget</p>}
            </div>
          )}
        </>
      )}
    </aside>
  );
}
