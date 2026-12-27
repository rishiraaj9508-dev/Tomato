import React, { useEffect, useRef, useState } from "react";
import StatusStamp from "./StatusStamp.jsx";
import { api, streamOrderTracking } from "../api.js";

const STATUS_SEQUENCE = ["PLACED", "ACCEPTED", "READY", "PICKED_UP", "DELIVERED"];

function fmtEta(seconds) {
  if (seconds == null) return null;
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  if (m === 0) return { val: `${s}`, unit: "SEC" };
  return { val: `${m}:${String(s).padStart(2, "0")}`, unit: "MIN" };
}

function fmtTime(iso) {
  if (!iso) return null;
  try { return new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", second: "2-digit" }); }
  catch { return null; }
}

export default function OrderDetail({
  order,          // base order object from REST
  token,
  user,
  onStatusChange, // fn(orderId, newStatus) → triggers parent refresh
  onLiveUpdate,   // fn(payload) → parent stores latest SSE payload
}) {
  const [liveData, setLiveData]     = useState(null);  // latest SSE status event
  const [streaming, setStreaming]   = useState(false);
  const [streamErr, setStreamErr]   = useState(null);
  const [lastEventId, setLastEventId] = useState(null);
  const stopRef = useRef(null);

  // Support state
  const [supportLoading, setSupportLoading] = useState(false);
  const [supportReply,   setSupportReply]   = useState(null);
  const [supportErr,     setSupportErr]     = useState(null);

  // Status-change loading
  const [actionLoading, setActionLoading] = useState(false);
  const [actionErr,     setActionErr]     = useState(null);

  // Restart stream whenever the selected order changes
  useEffect(() => {
    if (!order || !token) return;
    setLiveData(null);
    setSupportReply(null);
    setStreamErr(null);
    setActionErr(null);

    if (stopRef.current) stopRef.current();
    setStreaming(true);

    stopRef.current = streamOrderTracking(
      token,
      order.id,
      (evName, payload, evId) => {
        if (evName === "status" || evName === "message") {
          setLiveData(payload);
          onLiveUpdate?.(payload);
        }
        if (evId) setLastEventId(evId);
      },
      (err) => {
        setStreamErr(err.message);
        setStreaming(false);
      },
      lastEventId,
    );

    return () => {
      if (stopRef.current) stopRef.current();
      setStreaming(false);
    };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [order?.id, token]);

  if (!order) {
    return (
      <aside className="detail">
        <div className="detail-empty">
          <svg width="32" height="32" viewBox="0 0 32 32" fill="none" aria-hidden="true">
            <rect x="4" y="8" width="24" height="20" stroke="var(--rule)" strokeWidth="1.5" fill="none"/>
            <line x1="8" y1="13" x2="24" y2="13" stroke="var(--rule)" strokeWidth="1"/>
            <line x1="8" y1="17" x2="20" y2="17" stroke="var(--rule)" strokeWidth="1"/>
            <line x1="8" y1="21" x2="16" y2="21" stroke="var(--rule)" strokeWidth="1"/>
          </svg>
          <span>Select a ticket</span>
          <span style={{ fontSize: 10, fontWeight: 400, textTransform: "none", letterSpacing: 0 }}>
            Click any order on the rail
          </span>
        </div>
      </aside>
    );
  }

  // Merge REST data with latest SSE snapshot
  const status    = liveData?.status   ?? order.status;
  const riderId   = liveData?.rider_id ?? order.rider_id;
  const etaRaw    = liveData?.eta_seconds ?? null;
  const eta       = fmtEta(etaRaw);
  const payStatus = liveData?.payment_status ?? order.payment_status;

  const currentIdx = STATUS_SEQUENCE.indexOf(status);
  const isCancelled = status === "CANCELLED";
  const isTerminal  = status === "DELIVERED" || isCancelled;

  async function changeStatus(next) {
    setActionErr(null);
    setActionLoading(true);
    try {
      await onStatusChange(order.id, next);
    } catch (e) {
      setActionErr(e.message);
    } finally {
      setActionLoading(false);
    }
  }

  async function askSupport(question) {
    setSupportErr(null);
    setSupportLoading(true);
    setSupportReply(null);
    try {
      const res = await api.askSupport(token, order.id, question);
      setSupportReply(res);
    } catch (e) {
      setSupportErr(e.message);
    } finally {
      setSupportLoading(false);
    }
  }

  const timestamps = {
    PLACED:    order.created_at,
    ACCEPTED:  order.accepted_at,
    READY:     order.ready_at,
    PICKED_UP: order.picked_up_at,
    DELIVERED: order.delivered_at,
  };

  return (
    <aside className="detail">
      <div className="detail-scroll">

        {/* ── ETA block ───────────────────────────── */}
        <div className="detail-section eta-block">
          {eta ? (
            <>
              <div className={`eta-digits${etaRaw != null && etaRaw > 900 ? " eta-late" : ""}`}>
                {eta.val}
              </div>
              <div className="eta-unit">{eta.unit} estimated</div>
            </>
          ) : (
            <>
              <div className="eta-digits eta-none">— : —</div>
              <div className="eta-unit">ETA unavailable</div>
            </>
          )}
          <div style={{ marginTop: 6 }}>
            <StatusStamp status={status} />
            {streaming && !streamErr && (
              <span style={{ marginLeft: 8, fontSize: 10, color: "var(--ink-3)", fontFamily: "var(--font-mono)" }}>
                ● live
              </span>
            )}
            {streamErr && (
              <span style={{ marginLeft: 8, fontSize: 10, color: "var(--red)", fontFamily: "var(--font-mono)" }}>
                stream error
              </span>
            )}
          </div>
        </div>

        {/* ── Order meta ──────────────────────────── */}
        <div className="detail-section">
          <div className="detail-section-title">Order</div>
          <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 11 }}>
            <tbody>
              <MetaRow label="ID"      val={`#${order.id}`} mono />
              <MetaRow label="Total"   val={order.total != null ? `₹${order.total}` : "—"} mono />
              <MetaRow label="Payment" val={payStatus ?? "—"} />
              <MetaRow label="Rider"   val={riderId ? `#${riderId}` : "Unassigned"} mono />
              <MetaRow label="Items"   val={(order.items ?? []).map(i => `${i.qty}× ${i.name}`).join(", ")} />
            </tbody>
          </table>
        </div>

        {/* ── Timeline ────────────────────────────── */}
        <div className="detail-section">
          <div className="detail-section-title">Timeline</div>
          {isCancelled ? (
            <ul className="timeline">
              <li className="timeline-row">
                <div className="timeline-dot done" />
                <div>
                  <div className="timeline-label">Cancelled</div>
                  <div className="timeline-ts">{fmtTime(order.updated_at) ?? "—"}</div>
                </div>
              </li>
            </ul>
          ) : (
            <ul className="timeline">
              {STATUS_SEQUENCE.map((step, i) => {
                const done   = i < currentIdx;
                const active = i === currentIdx;
                const ts     = fmtTime(timestamps[step]);
                return (
                  <li key={step} className="timeline-row">
                    <div className={`timeline-dot${done ? " done" : active ? " active" : ""}`} />
                    <div>
                      <div className="timeline-label" style={{ color: active ? "var(--red)" : done ? "var(--ink)" : "var(--ink-3)" }}>
                        {step.replace("_", " ")}
                      </div>
                      {ts && <div className="timeline-ts">{ts}</div>}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        {/* ── AI Support ──────────────────────────── */}
        {user?.role === "customer" && (
          <div className="detail-section">
            <div className="detail-section-title">Support</div>
            {supportLoading && <div className="support-loading">Asking AI...</div>}
            {supportErr && (
              <div style={{ fontSize: 11, color: "var(--red)", fontFamily: "var(--font-mono)", marginBottom: 6 }}>
                {supportErr}
              </div>
            )}
            {supportReply && (
              <div>
                <div className="support-answer">{supportReply.answer}</div>
                <div className="support-meta">
                  Status: {supportReply.status}
                  {supportReply.delay_reason ? ` · Delay: ${supportReply.delay_reason}` : ""}
                  {" · "}Grounded: {String(supportReply.grounded)}
                </div>
              </div>
            )}
            <div style={{ display: "flex", flexDirection: "column", gap: 4, marginTop: 8 }}>
              <button
                className="ghost"
                onClick={() => askSupport("Where is my order?")}
                disabled={supportLoading}
              >
                WHERE IS MY ORDER?
              </button>
              <button
                className="ghost"
                onClick={() => askSupport("Why is my order late?")}
                disabled={supportLoading}
              >
                WHY IS IT LATE?
              </button>
            </div>
          </div>
        )}
      </div>

      {/* ── Action bar ──────────────────────────── */}
      {!isTerminal && (
        <div className="action-bar">
          {actionErr && (
            <div style={{ fontSize: 10, color: "var(--red)", fontFamily: "var(--font-mono)" }}>
              {actionErr}
            </div>
          )}

          {/* Restaurant actions */}
          {user?.role === "restaurant" && status === "ACCEPTED" && (
            <button onClick={() => changeStatus("READY")} disabled={actionLoading}>
              MARK READY — DISPATCH
            </button>
          )}
          {user?.role === "restaurant" && status === "PLACED" && payStatus === "PAID" && (
            <button onClick={() => changeStatus("ACCEPTED")} disabled={actionLoading}>
              ACCEPT ORDER
            </button>
          )}

          {/* Rider actions */}
          {user?.role === "rider" && status === "READY" && riderId === user.id && (
            <button onClick={() => changeStatus("PICKED_UP")} disabled={actionLoading}>
              PICKED UP
            </button>
          )}
          {user?.role === "rider" && status === "PICKED_UP" && riderId === user.id && (
            <button onClick={() => changeStatus("DELIVERED")} disabled={actionLoading}>
              DELIVERED
            </button>
          )}

          {/* Cancel — customer on PLACED, admin on anything */}
          {(user?.role === "customer" && ["PLACED"].includes(status)) ||
           (user?.role === "admin") ? (
            <button className="danger" onClick={() => changeStatus("CANCELLED")} disabled={actionLoading}>
              CANCEL ORDER
            </button>
          ) : null}

          {actionLoading && (
            <div className="notice">updating...</div>
          )}
        </div>
      )}
    </aside>
  );
}

function MetaRow({ label, val, mono }) {
  return (
    <tr style={{ borderBottom: "1px solid var(--rule)" }}>
      <td style={{ padding: "3px 0", color: "var(--ink-3)", fontFamily: "var(--font-head)", fontSize: 10, letterSpacing: "0.07em", textTransform: "uppercase", width: "38%", paddingRight: 6 }}>
        {label}
      </td>
      <td style={{ padding: "3px 0", fontFamily: mono ? "var(--font-mono)" : "inherit", fontSize: 11, wordBreak: "break-all" }}>
        {val}
      </td>
    </tr>
  );
}
