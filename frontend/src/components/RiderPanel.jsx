import React, { useState } from "react";
import OrderDetail from "./OrderDetail.jsx";

/**
 * Right-panel variant for rider role.
 * Top section: location ping + offer list.
 * Bottom section: selected order detail (pick-up / deliver actions).
 */
export default function RiderPanel({
  token, user,
  offers,
  selectedOrder,
  onLocationUpdate,
  onAcceptOffer,
  onStatusChange,
  onLiveUpdate,
}) {
  const [lat,       setLat]      = useState("28.6139");
  const [lng,       setLng]      = useState("77.2090");
  const [locErr,    setLocErr]   = useState("");
  const [locOk,     setLocOk]    = useState(false);
  const [locLoading,setLocLoading] = useState(false);
  const [acceptErr, setAcceptErr] = useState("");

  async function pingLocation(e) {
    e.preventDefault();
    setLocErr(""); setLocOk(false); setLocLoading(true);
    try {
      await onLocationUpdate(lat, lng);
      setLocOk(true);
    } catch (err) {
      setLocErr(err.message);
    } finally {
      setLocLoading(false);
    }
  }

  async function accept(offerId) {
    setAcceptErr("");
    try {
      await onAcceptOffer(offerId);
    } catch (err) {
      setAcceptErr(err.message);
    }
  }

  return (
    <aside className="detail rider-pane">
      {/* ── Location ping ──────────────────────── */}
      <div className="detail-section">
        <div className="detail-section-title">Location Ping</div>
        {locErr && (
          <div style={{ fontSize: 10, color: "var(--red)", fontFamily: "var(--font-mono)", marginBottom: 4 }}>
            {locErr}
          </div>
        )}
        <form onSubmit={pingLocation} style={{ display: "flex", gap: 6, alignItems: "flex-end", flexWrap: "wrap" }}>
          <div style={{ flex: 1 }}>
            <label>LAT</label>
            <input value={lat} onChange={e => setLat(e.target.value)} required style={{ fontFamily: "var(--font-mono)" }} />
          </div>
          <div style={{ flex: 1 }}>
            <label>LNG</label>
            <input value={lng} onChange={e => setLng(e.target.value)} required style={{ fontFamily: "var(--font-mono)" }} />
          </div>
          <button type="submit" disabled={locLoading} style={{ marginBottom: 1, flexShrink: 0 }}>
            {locLoading ? "..." : "PING"}
          </button>
        </form>
        {locOk && (
          <div style={{ fontSize: 10, color: "var(--green)", fontFamily: "var(--font-mono)", marginTop: 4 }}>
            Location updated — you are online.
          </div>
        )}
      </div>

      {/* ── Pending offers ─────────────────────── */}
      <div className="detail-section">
        <div className="detail-section-title">
          Dispatch Offers
          {offers.length > 0 && (
            <span style={{ marginLeft: 6, color: "var(--red)", fontFamily: "var(--font-mono)", fontSize: 11 }}>
              {offers.length}
            </span>
          )}
        </div>
        {acceptErr && (
          <div style={{ fontSize: 10, color: "var(--red)", fontFamily: "var(--font-mono)", marginBottom: 4 }}>
            {acceptErr}
          </div>
        )}
        {offers.length === 0 ? (
          <div style={{ fontSize: 11, color: "var(--ink-3)", fontFamily: "var(--font-head)", letterSpacing: "0.06em" }}>
            No pending offers.
          </div>
        ) : (
          offers.map(o => (
            <div key={o.offer_id} className="offer-card">
              <div>
                <div className="offer-info" style={{ fontFamily: "var(--font-mono)", fontWeight: 600 }}>
                  Order #{o.order_id}
                </div>
                <div className="offer-dist">
                  {o.distance_km != null ? `${o.distance_km.toFixed(2)} km` : ""}
                  {o.expires_at && (
                    <OfferCountdown expiresAt={o.expires_at} />
                  )}
                </div>
              </div>
              <button onClick={() => accept(o.offer_id)} style={{ background: "var(--red)", borderColor: "var(--red)", color: "var(--paper)" }}>
                ACCEPT
              </button>
            </div>
          ))
        )}
      </div>

      {/* ── Order detail (pick-up / deliver) ───── */}
      <div style={{ flex: 1, overflow: "hidden", display: "flex", flexDirection: "column" }}>
        <OrderDetail
          order={selectedOrder}
          token={token}
          user={user}
          onStatusChange={onStatusChange}
          onLiveUpdate={onLiveUpdate}
        />
      </div>
    </aside>
  );
}

/** Inline countdown text for offer cards */
function OfferCountdown({ expiresAt }) {
  const [rem, setRem] = React.useState(() => calcRem(expiresAt));
  React.useEffect(() => {
    const id = setInterval(() => setRem(calcRem(expiresAt)), 500);
    return () => clearInterval(id);
  }, [expiresAt]);
  if (rem <= 0) return <span style={{ color: "var(--red)" }}> · expired</span>;
  return (
    <span style={{ color: rem < 10 ? "var(--red)" : "var(--ink-3)" }}>
      {" "}· {Math.ceil(rem)}s
    </span>
  );
}
function calcRem(expiresAt) {
  return Math.max(0, (new Date(expiresAt).getTime() - Date.now()) / 1000);
}
