import React from "react";

const LABELS = {
  PLACED:    "Placed",
  ACCEPTED:  "Accepted",
  READY:     "Ready",
  PICKED_UP: "Picked Up",
  DELIVERED: "Delivered",
  CANCELLED: "Cancelled",
};

export default function StatusStamp({ status }) {
  const label = LABELS[status] ?? status;
  return <span className={`stamp stamp-${status}`}>{label}</span>;
}
