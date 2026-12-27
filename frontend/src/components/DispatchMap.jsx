import React, { useCallback, useEffect, useRef, useState } from "react";
import OfferRing from "./OfferRing.jsx";

/**
 * City bounding box — New Delhi default.
 * All lat/lng values are projected linearly into SVG space.
 */
const BOUNDS = {
  minLat: 28.50, maxLat: 28.72,
  minLng: 76.98, maxLng: 77.42,
};

const W = 800;
const H = 560;
const PAD = 24;

function project(lat, lng) {
  const x = PAD + ((lng - BOUNDS.minLng) / (BOUNDS.maxLng - BOUNDS.minLng)) * (W - PAD * 2);
  const y = PAD + ((BOUNDS.maxLat - lat) / (BOUNDS.maxLat - BOUNDS.minLat)) * (H - PAD * 2);
  return { x, y };
}

/** Grid lines every ~0.05 deg */
function GridLines() {
  const hLines = [];
  const vLines = [];
  for (let lat = 28.50; lat <= 28.72; lat += 0.05) {
    const { y } = project(lat, BOUNDS.minLng);
    hLines.push(
      <g key={`h${lat}`}>
        <line x1={PAD} y1={y} x2={W - PAD} y2={y} />
        <text x={PAD + 2} y={y - 2}>{lat.toFixed(2)}</text>
      </g>
    );
  }
  for (let lng = 76.98; lng <= 77.42; lng += 0.1) {
    const { x } = project(BOUNDS.minLat, lng);
    vLines.push(
      <g key={`v${lng}`}>
        <line x1={x} y1={PAD} x2={x} y2={H - PAD} />
        <text x={x + 2} y={H - PAD - 2}>{lng.toFixed(2)}</text>
      </g>
    );
  }
  return <g className="map-grid">{hLines}{vLines}</g>;
}

/**
 * riders: Map<riderId, { lat, lng, label, assigned, offer? }>
 * orders: Map<orderId, { lat, lng, status, restaurantLat, restaurantLng }>
 * selectedOrderId: string|null
 */
export default function DispatchMap({ riders, orders, selectedOrderId, onOfferExpire }) {
  const svgRef = useRef(null);

  // Track previous positions for smooth transitions via CSS on <g transform>
  const posRef = useRef({}); // riderId -> { x, y }

  const riderEntries = Array.from(riders.entries());
  const orderEntries = Array.from(orders.entries());

  const hasData = riderEntries.length > 0 || orderEntries.length > 0;

  return (
    <div className="map-area">
      <svg
        ref={svgRef}
        className="map-svg"
        viewBox={`0 0 ${W} ${H}`}
        preserveAspectRatio="xMidYMid meet"
      >
        <GridLines />

        {/* Route lines — drawn from rider to restaurant for assigned orders */}
        {orderEntries.map(([oid, ord]) => {
          if (!ord.restaurantLat || !ord.restaurantLng) return null;
          if (!["READY", "PICKED_UP"].includes(ord.status)) return null;
          // Find rider assigned to this order
          const riderEntry = riderEntries.find(([, r]) => r.assignedOrderId === Number(oid));
          if (!riderEntry) return null;
          const [, rider] = riderEntry;
          if (rider.lat == null || rider.lng == null) return null;

          const rPos = project(rider.lat, rider.lng);
          const oPos = project(ord.restaurantLat, ord.restaurantLng);
          return (
            <line
              key={`route-${oid}`}
              x1={rPos.x} y1={rPos.y}
              x2={oPos.x} y2={oPos.y}
              className="route-line"
            />
          );
        })}

        {/* Order pins */}
        {orderEntries.map(([oid, ord]) => {
          if (!ord.restaurantLat || !ord.restaurantLng) return null;
          if (["DELIVERED", "CANCELLED"].includes(ord.status)) return null;
          const { x, y } = project(ord.restaurantLat, ord.restaurantLng);
          const isSelected = String(oid) === String(selectedOrderId);
          return (
            <g key={`order-${oid}`} className="order-pin">
              <circle
                cx={x} cy={y} r={isSelected ? 8 : 6}
                style={{ fill: "var(--paper)", stroke: isSelected ? "var(--ink)" : "var(--red)", strokeWidth: isSelected ? 2 : 1.5 }}
              />
              <text x={x} y={y + 0.5} textAnchor="middle" dominantBaseline="central"
                style={{ fontSize: 7, fontFamily: "var(--font-mono)", fill: isSelected ? "var(--ink)" : "var(--red)", fontWeight: 600 }}>
                {oid}
              </text>
            </g>
          );
        })}

        {/* Rider tokens */}
        {riderEntries.map(([rid, rider]) => {
          if (rider.lat == null || rider.lng == null) return null;
          const { x, y } = project(rider.lat, rider.lng);

          // Store pos for transition reference
          posRef.current[rid] = { x, y };

          const hasOffer = rider.offer && rider.offer.expires_at;

          return (
            <g key={`rider-${rid}`} className="rider-token" style={{ transform: `translate(${x}px, ${y}px)` }}>
              {/* Offer countdown ring — rendered at origin because token is translated */}
              {hasOffer && (
                <OfferRing
                  cx={0} cy={0}
                  expiresAt={rider.offer.expires_at}
                  onExpire={() => onOfferExpire?.(rid)}
                />
              )}
              <circle
                cx={0} cy={0} r={9}
                className={`rider-circle${rider.assigned ? " assigned" : ""}`}
              />
              <text x={0} y={0} className="rider-label">
                {rider.label ?? String(rid).slice(-2)}
              </text>
            </g>
          );
        })}
      </svg>

      {!hasData && (
        <div className="map-overlay">
          <div className="ol-label">No live data</div>
          <div style={{ fontSize: 10, color: "var(--ink-3)", fontFamily: "var(--font-mono)", textAlign: "center", maxWidth: 200 }}>
            Riders appear when they post a location ping.<br />
            Orders appear when a restaurant is known.
          </div>
        </div>
      )}
    </div>
  );
}
