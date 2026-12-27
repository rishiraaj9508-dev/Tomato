import React, { useEffect, useRef, useState } from "react";

const RADIUS = 14;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;
const TTL = 30; // seconds

/**
 * SVG countdown ring centred at (cx, cy).
 * Pass expiresAt (ISO string or null) to control the ring.
 * When the offer expires the ring disappears automatically.
 */
export default function OfferRing({ cx, cy, expiresAt, onExpire }) {
  const [remaining, setRemaining] = useState(() => calcRemaining(expiresAt));
  const rafRef = useRef(null);

  useEffect(() => {
    if (!expiresAt) return;

    function tick() {
      const rem = calcRemaining(expiresAt);
      setRemaining(rem);
      if (rem <= 0) {
        onExpire?.();
        return;
      }
      rafRef.current = requestAnimationFrame(tick);
    }
    rafRef.current = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(rafRef.current);
  }, [expiresAt, onExpire]);

  if (!expiresAt || remaining <= 0) return null;

  const fraction = Math.max(0, remaining / TTL);
  const dashOffset = CIRCUMFERENCE * (1 - fraction);

  return (
    <g>
      {/* Background track */}
      <circle
        cx={cx} cy={cy} r={RADIUS}
        className="offer-ring-bg"
      />
      {/* Animated fill — rotated so it starts at top */}
      <circle
        cx={cx} cy={cy} r={RADIUS}
        className="offer-ring-fill"
        strokeDasharray={CIRCUMFERENCE}
        strokeDashoffset={dashOffset}
        transform={`rotate(-90 ${cx} ${cy})`}
      />
      {/* Countdown number */}
      <text className="ring-label" x={cx} y={cy}>
        {Math.ceil(remaining)}
      </text>
    </g>
  );
}

function calcRemaining(expiresAt) {
  if (!expiresAt) return 0;
  return Math.max(0, (new Date(expiresAt).getTime() - Date.now()) / 1000);
}
