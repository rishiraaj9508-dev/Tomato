import React from "react";
import StatusStamp from "./StatusStamp.jsx";

function fmtTime(iso) {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  } catch {
    return "";
  }
}

function ticketSummary(order) {
  if (!order.items?.length) return "—";
  const first = order.items[0];
  const rest  = order.items.length - 1;
  const name  = first.name ?? "Item";
  const qty   = first.qty ?? 1;
  return rest > 0 ? `${qty}× ${name} +${rest}` : `${qty}× ${name}`;
}

export default function KitchenRail({ orders, selectedId, onSelect }) {
  // orders: array of order objects, newest first
  const isEmpty = !orders || orders.length === 0;

  return (
    <aside className="rail">
      <div className="rail-header">Kitchen Rail</div>
      <div className="rail-scroll">
        {isEmpty ? (
          <div className="rail-empty">
            No orders yet.<br />
            Place one to see it here.
          </div>
        ) : (
          orders.map(ord => (
            <div
              key={ord.id}
              className={`ticket${selectedId === ord.id ? " selected" : ""}`}
              data-status={ord.status}
              onClick={() => onSelect(ord.id)}
              role="button"
              tabIndex={0}
              onKeyDown={e => e.key === "Enter" && onSelect(ord.id)}
            >
              <div className="ticket-top">
                <span className="ticket-id">#{ord.id}</span>
                <span className="ticket-time">{fmtTime(ord.created_at)}</span>
              </div>
              <div className="ticket-items">{ticketSummary(ord)}</div>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <StatusStamp status={ord.status} />
                <span className="ticket-total" style={{ fontFamily: "var(--font-mono)", fontSize: 11 }}>
                  {ord.total != null ? `₹${ord.total}` : ""}
                </span>
              </div>
            </div>
          ))
        )}
      </div>
    </aside>
  );
}
