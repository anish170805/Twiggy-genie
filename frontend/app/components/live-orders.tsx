"use client";

import { useEffect, useState } from "react";

type Order = { order_id: string; status: string; eta_minutes: number; restaurant_name: string };

const LABELS: Record<string, string> = {
  PLACED: "Placed",
  ACCEPTED: "Accepted",
  PREPARING: "Preparing",
  OUT_FOR_DELIVERY: "Out for delivery",
  DELIVERED: "Delivered",
  CANCELLED: "Cancelled",
};
const DONE = new Set(["DELIVERED", "CANCELLED"]);

function LiveOrder({ order }: { order: Order }) {
  const [history, setHistory] = useState<string[]>([order.status]);

  useEffect(() => {
    const source = new EventSource(`/api/backend/orders/${encodeURIComponent(order.order_id)}/events`);
    source.addEventListener("order", (event) => {
      const { status } = JSON.parse((event as MessageEvent<string>).data) as { status: string };
      setHistory((previous) => (previous.includes(status) ? previous : [...previous, status]));
      // Close on a final status, otherwise the browser reconnects.
      if (DONE.has(status)) source.close();
    });
    return () => source.close();
  }, [order.order_id]);

  const [hidden, setHidden] = useState(false);
  const current = history[history.length - 1];

  if (hidden) return null;
  return (
    <div className="live-order-toast" role="status">
      <div className="live-order-info">
        <strong>{order.restaurant_name}</strong>
        <span>
          {LABELS[current] ?? current}
          {DONE.has(current) ? "" : ` · ETA ${order.eta_minutes} min`}
        </span>
      </div>
      <button
        type="button"
        className="live-order-close"
        aria-label="Hide order status"
        onClick={() => setHidden(true)}
      >
        ×
      </button>
    </div>
  );
}

export function LiveOrders({ refreshKey }: { refreshKey: number }) {
  const [orders, setOrders] = useState<Order[]>([]);

  useEffect(() => {
    let active = true;
    fetch("/api/backend/orders", { credentials: "same-origin", cache: "no-store" })
      .then((response) => (response.ok ? response.json() : []))
      .then((data: Order[]) => {
        if (!active) return;
        // Keep orders already shown, so a delivered one stays visible.
        setOrders((previous) => {
          const known = new Set(previous.map((order) => order.order_id));
          const added = data.filter((order) => !DONE.has(order.status) && !known.has(order.order_id));
          return [...previous, ...added.reverse()];
        });
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [refreshKey]);

  return (
    <div className="live-orders-dock">
      {orders.map((order) => <LiveOrder key={order.order_id} order={order} />)}
    </div>
  );
}
