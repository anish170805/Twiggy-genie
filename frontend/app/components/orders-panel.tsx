"use client";

import { useEffect, useState } from "react";

type OrderLine = {
  dish_id: string;
  name: string;
  qty: number;
  unit_price: number;
  line_total: number;
};

type Order = {
  order_id: string;
  status: string;
  total: number;
  eta_minutes: number;
  restaurant_name: string;
  items: OrderLine[];
  placed_at: string;
  timeline: string[];
};

type ApiError = { error?: { message?: string } };

const STAGES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"] as const;
const TERMINAL_STATUSES = new Set(["DELIVERED", "CANCELLED"]);
const POLL_INTERVAL_MS = 20_000;

const STATUS_LABELS: Record<string, string> = {
  PLACED: "Placed",
  ACCEPTED: "Accepted",
  PREPARING: "Preparing",
  OUT_FOR_DELIVERY: "Out for delivery",
  DELIVERED: "Delivered",
  CANCELLED: "Cancelled",
};

function formatStatus(status: string) {
  return STATUS_LABELS[status] ?? status.replaceAll("_", " ").toLowerCase().replace(/^./, (c) => c.toUpperCase());
}

function formatPlacedAt(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function shortOrderId(id: string) {
  return id.length > 8 ? id.slice(0, 8) : id;
}

async function loadOrders(): Promise<{ ok: true; orders: Order[] } | { ok: false; unauthorized: true } | { ok: false; unauthorized: false; message: string }> {
  const response = await fetch("/api/backend/orders", {
    credentials: "same-origin",
    cache: "no-store",
  });
  if (response.status === 401) {
    return { ok: false, unauthorized: true };
  }
  if (!response.ok) {
    const data = (await response.json().catch(() => ({}))) as ApiError;
    return {
      ok: false,
      unauthorized: false,
      message: data.error?.message || "We couldn’t load your orders. Please try again.",
    };
  }
  const data = (await response.json()) as Order[];
  return { ok: true, orders: Array.isArray(data) ? data : [] };
}

export function OrdersPanel({
  refreshKey,
  onSessionExpired,
}: {
  refreshKey: number;
  onSessionExpired?: () => void;
}) {
  const [orders, setOrders] = useState<Order[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");
  const [manualTick, setManualTick] = useState(0);
  const [tilesOnly, setTilesOnly] = useState(false);

  useEffect(() => {
    let active = true;
    loadOrders()
      .then((result) => {
        if (!active) return;
        if (result.ok) {
          setOrders(result.orders);
          setError("");
        } else if (result.unauthorized) {
          onSessionExpired?.();
        } else {
          setError(result.message);
        }
      })
      .catch((cause) => {
        if (active) {
          setError(cause instanceof Error ? cause.message : "We couldn’t load your orders. Please try again.");
        }
      })
      .finally(() => {
        if (active) {
          setLoading(false);
          setRefreshing(false);
        }
      });
    return () => {
      active = false;
    };
  }, [refreshKey, manualTick, onSessionExpired]);

  const hasActiveOrder = Boolean(orders?.some((order) => !TERMINAL_STATUSES.has(order.status)));

  useEffect(() => {
    if (!hasActiveOrder) return;
    let active = true;
    const timer = window.setInterval(() => {
      loadOrders()
        .then((result) => {
          if (!active) return;
          if (result.ok) {
            setOrders(result.orders);
            setError("");
          } else if (result.unauthorized) {
            onSessionExpired?.();
          }
        })
        .catch(() => {
          // Keep current state during background status polls.
        });
    }, POLL_INTERVAL_MS);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [hasActiveOrder, onSessionExpired]);

  return (
    <aside className="orders-panel" aria-label="Orders">
      <div className="orders-head">
        <h2 className="orders-title">Your orders</h2>
        <div className="panel-head-actions">
          <button
            className="view-toggle-button"
            type="button"
            aria-pressed={tilesOnly}
            aria-label={tilesOnly ? "Show order details" : "Show orders as tiles"}
            onClick={() => setTilesOnly((value) => !value)}
          >
            {tilesOnly ? "Details" : "Tiles"}
          </button>
          <button
            className="orders-refresh"
            type="button"
            onClick={() => {
              setRefreshing(true);
              setManualTick((value) => value + 1);
            }}
            disabled={loading || refreshing}
            aria-label="Refresh orders"
          >
            {refreshing && orders ? "Updating…" : "Refresh"}
          </button>
        </div>
      </div>
      {error && <p className="sidebar-error" role="alert">{error}</p>}
      {!orders && loading && <p className="orders-empty" role="status">Loading orders...</p>}
      {orders && orders.length === 0 && (
        <p className="orders-empty">No orders yet. Confirm an order in chat to see it here.</p>
      )}
      {orders && orders.length > 0 && tilesOnly && (
        <ul className="tile-grid orders-tile-grid" aria-label="Order tiles">
          {orders.map((order) => {
            const cancelled = order.status === "CANCELLED";
            const statusClass = cancelled
              ? "cancelled"
              : order.status === "DELIVERED"
                ? "delivered"
                : "active";
            return (
              <li
                className="item-tile"
                key={order.order_id}
                title={`${order.restaurant_name} · ${formatStatus(order.status)} · ₹${order.total}`}
              >
                <span className="item-tile-title">{order.restaurant_name}</span>
                <span className="item-tile-row">
                  <span className={`order-status ${statusClass}`}>{formatStatus(order.status)}</span>
                  <span className="item-tile-meta">₹{order.total}</span>
                </span>
              </li>
            );
          })}
        </ul>
      )}
      {orders && orders.length > 0 && !tilesOnly && (
        <ul className="order-list">
          {orders.map((order) => {
            const stageIndex = STAGES.indexOf(order.status as (typeof STAGES)[number]);
            const cancelled = order.status === "CANCELLED";
            const statusClass = cancelled
              ? "cancelled"
              : order.status === "DELIVERED"
                ? "delivered"
                : "active";
            const progressPercent = cancelled
              ? 0
              : stageIndex >= 0
                ? Math.round(((stageIndex + 1) / STAGES.length) * 100)
                : 0;
            const placed = formatPlacedAt(order.placed_at);

            return (
              <li className="order-card" key={order.order_id}>
                <div className="order-card-head">
                  <span className="order-restaurant">{order.restaurant_name}</span>
                  <span className={`order-status ${statusClass}`}>{formatStatus(order.status)}</span>
                </div>
                <div className="order-meta">
                  <span title={order.order_id}>#{shortOrderId(order.order_id)}</span>
                  {placed && <span>{placed}</span>}
                </div>
                <ul className="order-lines">
                  {order.items.map((item) => (
                    <li className="order-line" key={`${order.order_id}-${item.dish_id}`}>
                      <span className="order-line-name">{item.qty} × {item.name}</span>
                      <span className="order-line-total">₹{item.line_total}</span>
                    </li>
                  ))}
                </ul>
                <div className="order-footer">
                  <span className="order-total">₹{order.total}</span>
                  {!TERMINAL_STATUSES.has(order.status) && (
                    <span className="order-eta">ETA {order.eta_minutes} min</span>
                  )}
                </div>
                {!cancelled && (
                  <div
                    className={`order-progress ${statusClass}`}
                    role="progressbar"
                    aria-label={`Order status: ${formatStatus(order.status)}`}
                    aria-valuemin={0}
                    aria-valuemax={100}
                    aria-valuenow={progressPercent}
                  >
                    <span className="order-progress-fill" style={{ width: `${progressPercent}%` }} />
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </aside>
  );
}
