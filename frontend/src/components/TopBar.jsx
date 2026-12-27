import React, { useEffect, useState } from "react";

// Tomato icon — inline SVG, no emoji
function TomatoIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 18 18" fill="none" aria-hidden="true">
      <circle cx="9" cy="11" r="6" fill="#B91C1C" />
      <path d="M9 5 Q11 2 13 3 Q11 4 11 6" stroke="#166534" strokeWidth="1.2" fill="none" />
      <path d="M9 5 Q7 2 5 3 Q7 4 7 6" stroke="#166534" strokeWidth="1.2" fill="none" />
    </svg>
  );
}

export default function TopBar({ user, stats, onLogout }) {
  const [clock, setClock] = useState(() => fmtTime(new Date()));

  useEffect(() => {
    const id = setInterval(() => setClock(fmtTime(new Date())), 1000);
    return () => clearInterval(id);
  }, []);

  return (
    <header className="topbar">
      <div className="brand">
        <TomatoIcon />
        <span>DISPATCH FLOOR</span>
      </div>

      <div className="stat">
        <span className="muted" style={{ color: "#aaa" }}>ORDERS</span>
        <span className="val">{stats.totalOrders}</span>
      </div>
      <div className="stat">
        <span className="muted" style={{ color: "#aaa" }}>ACTIVE</span>
        <span className={`val ${stats.activeOrders > 0 ? "red-val" : ""}`}>
          {stats.activeOrders}
        </span>
      </div>
      {user?.role === "rider" && (
        <div className="stat">
          <span className="muted" style={{ color: "#aaa" }}>OFFERS</span>
          <span className={`val ${stats.pendingOffers > 0 ? "red-val" : ""}`}>
            {stats.pendingOffers}
          </span>
        </div>
      )}

      <div className="spacer" />

      <span className="clock">{clock}</span>

      {user && (
        <span className="user-pill">
          #{user.id}&nbsp;{user.role.toUpperCase()}
        </span>
      )}
      {onLogout && (
        <button onClick={onLogout} style={{ marginLeft: 8 }}>
          SIGN OUT
        </button>
      )}
    </header>
  );
}

function fmtTime(d) {
  return d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}
