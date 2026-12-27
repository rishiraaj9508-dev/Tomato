/**
 * API client — all calls go through the Vite proxy (/api → 127.0.0.1:8000).
 * No hardcoded localhost URL. API_BASE is intentionally empty so the proxy
 * handles routing in dev and nginx handles it in production.
 */
const API_BASE = (
  import.meta.env.VITE_API_URL || ""
).replace(/\/$/, "");

async function request(path, { method = "GET", token = null, body = null, headers = {} } = {}) {
  const reqHeaders = { ...headers };
  if (token) reqHeaders.Authorization = `Bearer ${token}`;
  if (body !== null) reqHeaders["Content-Type"] = "application/json";

  const res = await fetch(`${API_BASE}${path}`, {
    method,
    headers: reqHeaders,
    body: body !== null ? JSON.stringify(body) : undefined,
  });

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const msg = data?.error?.message || data?.detail || `HTTP ${res.status}`;
    throw new Error(msg);
  }
  return data;
}

export const api = {
  health: () => request("/health"),
  register: (email, password, role) =>
    request("/api/auth/register", { method: "POST", body: { email, password, role } }),
  login: (email, password) =>
    request("/api/auth/login", { method: "POST", body: { email, password } }),
  me: (token) => request("/api/auth/me", { token }),

  listRestaurants: (token) => request("/api/restaurants", { token }),

  createOrder: (token, restaurantId, items, idempotencyKey) =>
    request("/api/orders", {
      method: "POST",
      token,
      headers: { "Idempotency-Key": idempotencyKey },
      body: { restaurant_id: Number(restaurantId), items },
    }),
  getOrder: (token, orderId) => request(`/api/orders/${orderId}`, { token }),
  updateOrderStatus: (token, orderId, status) =>
    request(`/api/orders/${orderId}/status`, { method: "POST", token, body: { status } }),

  updateRiderLocation: (token, riderId, lat, lng) =>
    request(`/api/riders/${riderId}/location`, {
      method: "POST",
      token,
      body: { lat: Number(lat), lng: Number(lng) },
    }),
  getRiderLocation: (token, riderId) => request(`/api/riders/${riderId}/location`, { token }),
  listRiderOffers: (token, riderId) => request(`/api/riders/${riderId}/offers`, { token }),
  acceptRiderOffer: (token, riderId, offerId) =>
    request(`/api/riders/${riderId}/offers/${offerId}/accept`, { method: "POST", token }),

  askSupport: (token, orderId, question) =>
    request("/api/support/ask", {
      method: "POST",
      token,
      body: { order_id: Number(orderId), question },
    }),
};

/**
 * Open an SSE stream for a single order's tracking events.
 * Returns a stop() function.
 */
export function streamOrderTracking(token, orderId, onEvent, onError, lastEventId = null) {
  const controller = new AbortController();

  (async () => {
    try {
      const headers = { Authorization: `Bearer ${token}` };
      if (lastEventId) headers["Last-Event-ID"] = lastEventId;

      const res = await fetch(`${API_BASE}/api/orders/${orderId}/track`, {
        headers,
        signal: controller.signal,
      });
      if (!res.ok || !res.body) {
        throw new Error(`Tracking stream failed (HTTP ${res.status})`);
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const frames = buffer.split("\n\n");
        buffer = frames.pop() || "";

        for (const frame of frames) {
          let eventName = "message";
          let dataLine = "";
          let eventId = null;
          for (const line of frame.split("\n")) {
            if (line.startsWith("event:")) eventName = line.slice(6).trim();
            if (line.startsWith("data:")) dataLine += line.slice(5).trim();
            if (line.startsWith("id:")) eventId = line.slice(3).trim();
          }
          if (dataLine) {
            try {
              onEvent(eventName, JSON.parse(dataLine), eventId);
            } catch {
              onEvent(eventName, dataLine, eventId);
            }
          }
        }
      }
    } catch (err) {
      if (err.name !== "AbortError" && onError) {
        onError(err);
      }
    }
  })();

  return () => controller.abort();
}
