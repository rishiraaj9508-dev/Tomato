import React, { useEffect, useRef, useState } from "react";
import { api, streamOrderTracking } from "./api";

export default function App() {
  const [token, setToken] = useState(() => localStorage.getItem("tomato_token") || "");
  const [user, setUser] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  // Auth form
  const [authMode, setAuthMode] = useState("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState("customer");

  // Customer state
  const [restaurants, setRestaurants] = useState([]);
  const [restaurantId, setRestaurantId] = useState("");
  const [itemName, setItemName] = useState("Masala Dosa");
  const [itemQty, setItemQty] = useState(2);
  const [itemPrice, setItemPrice] = useState("120.00");
  const [activeOrderId, setActiveOrderId] = useState("");
  const [orderDetails, setOrderDetails] = useState(null);
  const [trackingEvents, setTrackingEvents] = useState([]);
  const [streaming, setStreaming] = useState(false);
  const stopStreamRef = useRef(null);

  // Support state
  const [supportQuestion, setSupportQuestion] = useState("Where is my order?");
  const [supportReply, setSupportReply] = useState(null);

  // Restaurant / Rider / Admin actions
  const [manageOrderId, setManageOrderId] = useState("");
  const [lat, setLat] = useState("28.6139");
  const [lng, setLng] = useState("77.2090");
  const [offers, setOffers] = useState([]);

  useEffect(() => {
    if (!token) {
      setUser(null);
      return;
    }
    api
      .me(token)
      .then((u) => {
        setUser(u);
        setError("");
      })
      .catch((err) => {
        setError(err.message);
        setToken("");
        localStorage.removeItem("tomato_token");
      });
  }, [token]);

  useEffect(() => {
    if (token && user?.role === "customer") {
      api
        .listRestaurants(token)
        .then((res) => {
          const list = Array.isArray(res) ? res : res.restaurants || [];
          setRestaurants(list);
          if (list.length > 0 && !restaurantId) {
            setRestaurantId(String(list[0].user_id ?? list[0].id));
          }
        })
        .catch(() => {});
    }
  }, [token, user]);

  useEffect(() => {
    return () => {
      if (stopStreamRef.current) stopStreamRef.current();
    };
  }, []);

  async function handleAuth(e) {
    e.preventDefault();
    setError("");
    setNotice("");
    try {
      if (authMode === "register") {
        await api.register(email, password, role);
        setNotice("Account registered. Logging in...");
      }
      const res = await api.login(email, password);
      localStorage.setItem("tomato_token", res.access_token);
      setToken(res.access_token);
      setNotice("Signed in successfully.");
    } catch (err) {
      setError(err.message);
    }
  }

  function logout() {
    if (stopStreamRef.current) stopStreamRef.current();
    localStorage.removeItem("tomato_token");
    setToken("");
    setUser(null);
    setOrderDetails(null);
    setTrackingEvents([]);
    setOffers([]);
  }

  async function handleCreateOrder(e) {
    e.preventDefault();
    setError("");
    setNotice("");
    try {
      const idemKey = crypto.randomUUID();
      const order = await api.createOrder(
        token,
        restaurantId,
        [{ name: itemName, qty: Number(itemQty), unit_price: String(itemPrice) }],
        idemKey
      );
      setActiveOrderId(String(order.id));
      setOrderDetails(order);
      setNotice(`Order #${order.id} created (status: ${order.status}, total: ₹${order.total}).`);
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleFetchOrder(idToFetch) {
    if (!idToFetch) return;
    setError("");
    try {
      const data = await api.getOrder(token, idToFetch);
      setOrderDetails(data);
    } catch (err) {
      setError(err.message);
    }
  }

  function startTracking() {
    if (!activeOrderId) return;
    if (stopStreamRef.current) stopStreamRef.current();
    setTrackingEvents([]);
    setStreaming(true);
    stopStreamRef.current = streamOrderTracking(
      token,
      activeOrderId,
      (eventName, payload) => {
        setTrackingEvents((prev) => [
          { ts: new Date().toLocaleTimeString(), event: eventName, payload },
          ...prev.slice(0, 49),
        ]);
      },
      (err) => {
        setError(err.message);
        setStreaming(false);
      }
    );
  }

  function stopTracking() {
    if (stopStreamRef.current) stopStreamRef.current();
    setStreaming(false);
  }

  async function handleAskSupport(e) {
    e.preventDefault();
    setError("");
    try {
      const res = await api.askSupport(token, activeOrderId, supportQuestion);
      setSupportReply(res);
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleStatusChange(orderId, nextStatus) {
    setError("");
    setNotice("");
    try {
      const updated = await api.updateOrderStatus(token, orderId, nextStatus);
      setOrderDetails(updated);
      setNotice(`Order #${updated.id} moved to ${updated.status}.`);
    } catch (err) {
      setError(err.message);
    }
  }

  async function handlePingLocation(e) {
    e.preventDefault();
    setError("");
    try {
      const res = await api.updateRiderLocation(token, user.id, lat, lng);
      setNotice(`Location updated (${res.lat}, ${res.lng}) — online.`);
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleLoadOffers() {
    setError("");
    try {
      const res = await api.listRiderOffers(token, user.id);
      setOffers(res.offers || []);
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleAcceptOffer(offerId) {
    setError("");
    try {
      const res = await api.acceptRiderOffer(token, user.id, offerId);
      setNotice(`Accepted offer for Order #${res.order_id}.`);
      setManageOrderId(String(res.order_id));
      await handleLoadOffers();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <div className="container">
      <header className="header">
        <div className="brand">
          <span style={{ fontSize: "1.6rem" }}>🍅</span>
          <div>
            <h1>Tomato Live</h1>
            <div className="muted">Real-time Food Delivery &amp; Dispatch Console</div>
          </div>
        </div>
        {user ? (
          <div className="row">
            <span className="badge ok">
              #{user.id} · {user.email}
            </span>
            <span className="badge accent">{user.role.toUpperCase()}</span>
            <button className="secondary" onClick={logout}>
              Logout
            </button>
          </div>
        ) : (
          <span className="badge warn">Not signed in</span>
        )}
      </header>

      {error && <div className="alert">{error}</div>}
      {notice && <div className="alert ok">{notice}</div>}

      {!user ? (
        <div className="card" style={{ maxWidth: 460, margin: "2rem auto" }}>
          <div className="row" style={{ marginBottom: "1rem" }}>
            <button
              type="button"
              className={authMode === "login" ? "" : "secondary"}
              onClick={() => setAuthMode("login")}
            >
              Login
            </button>
            <button
              type="button"
              className={authMode === "register" ? "" : "secondary"}
              onClick={() => setAuthMode("register")}
            >
              Register
            </button>
          </div>
          <form onSubmit={handleAuth}>
            <div className="field">
              <label>Email</label>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="user@example.com"
              />
            </div>
            <div className="field">
              <label>Password</label>
              <input
                type="password"
                required
                minLength={8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Minimum 8 characters"
              />
            </div>
            {authMode === "register" && (
              <div className="field">
                <label>Role</label>
                <select value={role} onChange={(e) => setRole(e.target.value)}>
                  <option value="customer">Customer</option>
                  <option value="restaurant">Restaurant</option>
                  <option value="rider">Rider</option>
                </select>
              </div>
            )}
            <button type="submit">{authMode === "login" ? "Sign In" : "Create Account"}</button>
          </form>
        </div>
      ) : (
        <div className="grid">
          {user.role === "customer" && (
            <>
              <section className="card">
                <h2>Place Order (Idempotent)</h2>
                <form onSubmit={handleCreateOrder}>
                  <div className="field">
                    <label>Restaurant ID</label>
                    {restaurants.length > 0 ? (
                      <select value={restaurantId} onChange={(e) => setRestaurantId(e.target.value)}>
                        {restaurants.map((r) => {
                          const rid = r.user_id ?? r.id;
                          return (
                            <option key={rid} value={rid}>
                              #{rid} — {r.name || r.email}
                            </option>
                          );
                        })}
                      </select>
                    ) : (
                      <input
                        type="number"
                        required
                        value={restaurantId}
                        onChange={(e) => setRestaurantId(e.target.value)}
                        placeholder="Enter restaurant user ID"
                      />
                    )}
                  </div>
                  <div className="field">
                    <label>Item Name</label>
                    <input value={itemName} onChange={(e) => setItemName(e.target.value)} required />
                  </div>
                  <div className="row">
                    <div className="field" style={{ flex: 1 }}>
                      <label>Qty</label>
                      <input
                        type="number"
                        min={1}
                        max={50}
                        value={itemQty}
                        onChange={(e) => setItemQty(e.target.value)}
                        required
                      />
                    </div>
                    <div className="field" style={{ flex: 1 }}>
                      <label>Unit Price (₹)</label>
                      <input value={itemPrice} onChange={(e) => setItemPrice(e.target.value)} required />
                    </div>
                  </div>
                  <button type="submit">Place Order</button>
                </form>
              </section>

              <section className="card">
                <h2>Live Order Tracking (SSE)</h2>
                <div className="row" style={{ marginBottom: "0.75rem" }}>
                  <input
                    style={{ flex: 1 }}
                    type="number"
                    placeholder="Order ID"
                    value={activeOrderId}
                    onChange={(e) => setActiveOrderId(e.target.value)}
                  />
                  <button className="secondary" type="button" onClick={() => handleFetchOrder(activeOrderId)}>
                    Fetch
                  </button>
                  {!streaming ? (
                    <button type="button" onClick={startTracking} disabled={!activeOrderId}>
                      Stream
                    </button>
                  ) : (
                    <button className="secondary" type="button" onClick={stopTracking}>
                      Stop
                    </button>
                  )}
                </div>

                {orderDetails && (
                  <div className="list-item">
                    <div className="row" style={{ justifyContent: "space-between" }}>
                      <strong>Order #{orderDetails.id}</strong>
                      <span className="badge accent">{orderDetails.status}</span>
                    </div>
                    <div className="muted">
                      Payment: {orderDetails.payment_status} · Total: ₹{orderDetails.total} · Rider:{" "}
                      {orderDetails.rider_id ?? "Unassigned"}
                    </div>
                    {["PLACED", "ACCEPTED"].includes(orderDetails.status) && (
                      <div style={{ marginTop: "0.5rem" }}>
                        <button
                          className="secondary"
                          type="button"
                          onClick={() => handleStatusChange(orderDetails.id, "CANCELLED")}
                        >
                          Cancel Order
                        </button>
                      </div>
                    )}
                  </div>
                )}

                <div className="log-box">
                  {trackingEvents.length === 0 ? (
                    <span className="muted">No SSE events yet. Click Stream to subscribe.</span>
                  ) : (
                    trackingEvents.map((ev, idx) => (
                      <div key={idx} style={{ marginBottom: "0.4rem" }}>
                        <span style={{ color: "#93c5fd" }}>[{ev.ts}]</span>{" "}
                        <strong>{ev.event}</strong>: {JSON.stringify(ev.payload)}
                      </div>
                    ))
                  )}
                </div>
              </section>

              <section className="card">
                <h2>AI Customer Support (Grounded)</h2>
                <form onSubmit={handleAskSupport}>
                  <div className="field">
                    <label>Order ID</label>
                    <input
                      type="number"
                      required
                      value={activeOrderId}
                      onChange={(e) => setActiveOrderId(e.target.value)}
                      placeholder="Order ID"
                    />
                  </div>
                  <div className="field">
                    <label>Question</label>
                    <input
                      required
                      value={supportQuestion}
                      onChange={(e) => setSupportQuestion(e.target.value)}
                      placeholder="Where is my order? / Why is my order late?"
                    />
                  </div>
                  <button type="submit">Ask AI Support</button>
                </form>

                {supportReply && (
                  <div className="list-item" style={{ marginTop: "0.85rem" }}>
                    <div>
                      <strong>Answer:</strong> {supportReply.answer}
                    </div>
                    <div className="muted" style={{ marginTop: "0.35rem" }}>
                      Status: {supportReply.status} · ETA:{" "}
                      {supportReply.eta_seconds != null ? `${supportReply.eta_seconds}s` : "Unavailable"} ·
                      Grounded: {String(supportReply.grounded)}
                    </div>
                    {supportReply.delay_reason && (
                      <div className="muted">
                        Delay: {supportReply.delay_reason} (confidence {supportReply.confidence})
                      </div>
                    )}
                  </div>
                )}
              </section>
            </>
          )}

          {(user.role === "restaurant" || user.role === "admin") && (
            <section className="card">
              <h2>{user.role === "admin" ? "Admin Order Control" : "Restaurant Order Console"}</h2>
              <div className="field">
                <label>Order ID</label>
                <div className="row">
                  <input
                    style={{ flex: 1 }}
                    type="number"
                    value={manageOrderId}
                    onChange={(e) => setManageOrderId(e.target.value)}
                    placeholder="Enter Order ID"
                  />
                  <button className="secondary" type="button" onClick={() => handleFetchOrder(manageOrderId)}>
                    Load
                  </button>
                </div>
              </div>
              {orderDetails && (
                <div className="list-item">
                  <div>
                    <strong>Order #{orderDetails.id}</strong> — {orderDetails.status} (Payment:{" "}
                    {orderDetails.payment_status})
                  </div>
                </div>
              )}
              <div className="row">
                {user.role === "restaurant" && (
                  <>
                    <button type="button" onClick={() => handleStatusChange(manageOrderId, "ACCEPTED")}>
                      Accept
                    </button>
                    <button type="button" onClick={() => handleStatusChange(manageOrderId, "READY")}>
                      Mark Ready (Dispatch)
                    </button>
                  </>
                )}
                <button className="secondary" type="button" onClick={() => handleStatusChange(manageOrderId, "CANCELLED")}>
                  Cancel Order
                </button>
              </div>
            </section>
          )}

          {user.role === "rider" && (
            <>
              <section className="card">
                <h2>Rider GPS Ping</h2>
                <form onSubmit={handlePingLocation}>
                  <div className="row">
                    <div className="field" style={{ flex: 1 }}>
                      <label>Latitude</label>
                      <input value={lat} onChange={(e) => setLat(e.target.value)} required />
                    </div>
                    <div className="field" style={{ flex: 1 }}>
                      <label>Longitude</label>
                      <input value={lng} onChange={(e) => setLng(e.target.value)} required />
                    </div>
                  </div>
                  <button type="submit">Send Location Ping</button>
                </form>
              </section>

              <section className="card">
                <h2>Dispatch Offers &amp; Delivery</h2>
                <div className="row" style={{ marginBottom: "0.75rem" }}>
                  <button type="button" onClick={handleLoadOffers}>
                    Refresh Pending Offers
                  </button>
                </div>
                {offers.length === 0 ? (
                  <p className="muted">No active offers right now.</p>
                ) : (
                  offers.map((o) => (
                    <div className="list-item" key={o.offer_id}>
                      <div className="row" style={{ justifyContent: "space-between" }}>
                        <span>
                          Order #{o.order_id} ({o.distance_km?.toFixed(2) ?? "?"} km)
                        </span>
                        <button type="button" onClick={() => handleAcceptOffer(o.offer_id)}>
                          Accept
                        </button>
                      </div>
                    </div>
                  ))
                )}

                <div className="field" style={{ marginTop: "1rem" }}>
                  <label>Assigned Order ID</label>
                  <input
                    type="number"
                    value={manageOrderId}
                    onChange={(e) => setManageOrderId(e.target.value)}
                    placeholder="Order ID"
                  />
                </div>
                <div className="row">
                  <button type="button" onClick={() => handleStatusChange(manageOrderId, "PICKED_UP")}>
                    Mark Picked Up
                  </button>
                  <button type="button" onClick={() => handleStatusChange(manageOrderId, "DELIVERED")}>
                    Mark Delivered
                  </button>
                </div>
              </section>
            </>
          )}
        </div>
      )}
    </div>
  );
}
