import React, { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api.js";
import LoginGate    from "./components/LoginGate.jsx";
import TopBar       from "./components/TopBar.jsx";
import KitchenRail  from "./components/KitchenRail.jsx";
import DispatchMap  from "./components/DispatchMap.jsx";
import OrderDetail  from "./components/OrderDetail.jsx";

// ─── Rider-role panel ────────────────────────────────────────────────────────
import RiderPanel from "./components/RiderPanel.jsx";

const ACTIVE_STATUSES = new Set(["PLACED", "ACCEPTED", "READY", "PICKED_UP"]);

export default function App() {
  // ── Auth ──────────────────────────────────────────────────────────────────
  const [token, setToken] = useState(() => localStorage.getItem("tl_token") || "");
  const [user,  setUser]  = useState(null);
  const [authChecked, setAuthChecked] = useState(false);

  // ── Orders (keyed by id) ──────────────────────────────────────────────────
  const [orders, setOrders]           = useState(new Map()); // id → order object
  const [selectedId, setSelectedId]   = useState(null);

  // ── Restaurants cache ─────────────────────────────────────────────────────
  const [restaurants, setRestaurants] = useState([]);

  // ── Riders on the map (session-local) ────────────────────────────────────
  // Map<riderId, { lat, lng, label, assigned, assignedOrderId, offer }>
  const [riders, setRiders] = useState(new Map());

  // ── Rider panel: pending offers ───────────────────────────────────────────
  const [riderOffers, setRiderOffers] = useState([]);
  const offerPollRef = useRef(null);

  // ── Customer: order creation form ────────────────────────────────────────
  const [restaurantId, setRestaurantId] = useState("");
  const [itemName,     setItemName]     = useState("Masala Dosa");
  const [itemQty,      setItemQty]      = useState(1);
  const [itemPrice,    setItemPrice]    = useState("120.00");
  const [createErr,    setCreateErr]    = useState("");

  // ─────────────────────────────────────────────────────────────────────────
  // On mount — validate stored token
  // ─────────────────────────────────────────────────────────────────────────
  useEffect(() => {
    if (!token) { setAuthChecked(true); return; }
    api.me(token)
      .then(u => { setUser(u); setAuthChecked(true); })
      .catch(() => {
        localStorage.removeItem("tl_token");
        setToken("");
        setAuthChecked(true);
      });
  }, []);  // eslint-disable-line react-hooks/exhaustive-deps

  // ─────────────────────────────────────────────────────────────────────────
  // Load restaurants once logged in (all roles need them for order context)
  // ─────────────────────────────────────────────────────────────────────────
  useEffect(() => {
    if (!token || !user) return;
    api.listRestaurants(token)
      .then(res => {
        const list = Array.isArray(res) ? res : (res.restaurants ?? []);
        setRestaurants(list);
        if (list.length > 0 && !restaurantId) {
          setRestaurantId(String(list[0].user_id ?? list[0].id));
        }
      })
      .catch(() => {});
  }, [token, user]); // eslint-disable-line react-hooks/exhaustive-deps

  // ─────────────────────────────────────────────────────────────────────────
  // Rider: poll for offers every 2 s
  // ─────────────────────────────────────────────────────────────────────────
  useEffect(() => {
    if (!token || !user || user.role !== "rider") return;
    function poll() {
      api.listRiderOffers(token, user.id)
        .then(res => {
          const offers = res.offers ?? [];
          setRiderOffers(offers);
          // Mirror offers into the map rider entry so OfferRing can render
          setRiders(prev => {
            const next = new Map(prev);
            const entry = next.get(user.id) ?? {};
            next.set(user.id, {
              ...entry,
              offer: offers.length > 0 ? offers[0] : null,
            });
            return next;
          });
        })
        .catch(() => {});
    }
    poll();
    offerPollRef.current = setInterval(poll, 2000);
    return () => clearInterval(offerPollRef.current);
  }, [token, user]); // eslint-disable-line react-hooks/exhaustive-deps

  // ─────────────────────────────────────────────────────────────────────────
  // Helpers
  // ─────────────────────────────────────────────────────────────────────────
  function handleLogin(tok, u) {
    localStorage.setItem("tl_token", tok);
    setToken(tok);
    setUser(u);
  }

  function handleLogout() {
    localStorage.removeItem("tl_token");
    setToken("");
    setUser(null);
    setOrders(new Map());
    setSelectedId(null);
    setRiders(new Map());
    setRiderOffers([]);
  }

  const upsertOrder = useCallback((ord) => {
    setOrders(prev => {
      const next = new Map(prev);
      next.set(ord.id, ord);
      return next;
    });
  }, []);

  async function refreshOrder(id) {
    try {
      const ord = await api.getOrder(token, id);
      upsertOrder(ord);
      return ord;
    } catch { return null; }
  }

  async function handleStatusChange(orderId, next) {
    const updated = await api.updateOrderStatus(token, orderId, next);
    upsertOrder(updated);
  }

  // ── SSE live update callback (called by OrderDetail) ──────────────────────
  const handleLiveUpdate = useCallback((payload) => {
    setOrders(prev => {
      const ord = prev.get(payload.order_id ?? payload.orderId);
      if (!ord) return prev;
      const next = new Map(prev);
      next.set(ord.id, {
        ...ord,
        status:         payload.status    ?? ord.status,
        rider_id:       payload.rider_id  ?? ord.rider_id,
        payment_status: payload.payment_status ?? ord.payment_status,
      });
      return next;
    });
  }, []);

  // ── Rider location update ─────────────────────────────────────────────────
  async function handleRiderLocation(lat, lng) {
    if (!user) return;
    await api.updateRiderLocation(token, user.id, lat, lng);
    setRiders(prev => {
      const next = new Map(prev);
      const entry = next.get(user.id) ?? {};
      next.set(user.id, {
        ...entry,
        lat: Number(lat),
        lng: Number(lng),
        label: String(user.id).slice(-2),
        assigned: !!entry.assignedOrderId,
      });
      return next;
    });
  }

  async function handleAcceptOffer(offerId) {
    const res = await api.acceptRiderOffer(token, user.id, offerId);
    // Mark rider as assigned on the map
    setRiders(prev => {
      const next = new Map(prev);
      const entry = next.get(user.id) ?? {};
      next.set(user.id, { ...entry, assigned: true, assignedOrderId: res.order_id, offer: null });
      return next;
    });
    setRiderOffers([]);
    // Pull the full order so the detail panel can render it
    const ord = await refreshOrder(res.order_id);
    if (ord) setSelectedId(ord.id);
  }

  // ── Customer: create order ────────────────────────────────────────────────
  async function handleCreateOrder(e) {
    e.preventDefault();
    setCreateErr("");
    try {
      const ord = await api.createOrder(
        token,
        restaurantId,
        [{ name: itemName, qty: Number(itemQty), unit_price: String(itemPrice) }],
        crypto.randomUUID(),
      );
      upsertOrder(ord);
      setSelectedId(ord.id);
    } catch (err) {
      setCreateErr(err.message);
    }
  }

  // ─────────────────────────────────────────────────────────────────────────
  // Render
  // ─────────────────────────────────────────────────────────────────────────
  if (!authChecked) return null; // brief flash prevention

  if (!token || !user) {
    return <LoginGate onLogin={handleLogin} />;
  }

  const ordersArray = Array.from(orders.values()).sort(
    (a, b) => new Date(b.created_at) - new Date(a.created_at)
  );
  const activeOrders = ordersArray.filter(o => ACTIVE_STATUSES.has(o.status)).length;

  // Build orders map for the map (restaurant lat/lng from cache)
  const restById = new Map(restaurants.map(r => [String(r.user_id ?? r.id), r]));
  const mapOrders = new Map(
    ordersArray.map(o => {
      const rest = restById.get(String(o.restaurant_id));
      return [o.id, {
        ...o,
        restaurantLat: rest?.lat ?? null,
        restaurantLng: rest?.lng ?? null,
      }];
    })
  );

  return (
    <div className="floor">
      <TopBar
        user={user}
        stats={{ totalOrders: ordersArray.length, activeOrders, pendingOffers: riderOffers.length }}
        onLogout={handleLogout}
      />

      <KitchenRail
        orders={ordersArray}
        selectedId={selectedId}
        onSelect={id => {
          setSelectedId(id);
          refreshOrder(id);
        }}
      />

      <DispatchMap
        riders={riders}
        orders={mapOrders}
        selectedOrderId={selectedId}
        onOfferExpire={(riderId) => {
          setRiders(prev => {
            const next = new Map(prev);
            const entry = next.get(riderId);
            if (entry) next.set(riderId, { ...entry, offer: null });
            return next;
          });
        }}
      />

      {/* Right panel — varies by role */}
      {user.role === "rider" ? (
        <RiderPanel
          token={token}
          user={user}
          offers={riderOffers}
          selectedOrder={selectedId ? orders.get(selectedId) : null}
          onLocationUpdate={handleRiderLocation}
          onAcceptOffer={handleAcceptOffer}
          onStatusChange={handleStatusChange}
          onLiveUpdate={handleLiveUpdate}
        />
      ) : (
        <OrderDetail
          order={selectedId ? orders.get(selectedId) : null}
          token={token}
          user={user}
          onStatusChange={handleStatusChange}
          onLiveUpdate={handleLiveUpdate}
        />
      )}

      {/* Customer order-creation bar — rendered as a floating strip at bottom of map */}
      {user.role === "customer" && (
        <CustomerCreateBar
          restaurants={restaurants}
          restaurantId={restaurantId}
          setRestaurantId={setRestaurantId}
          itemName={itemName}
          setItemName={setItemName}
          itemQty={itemQty}
          setItemQty={setItemQty}
          itemPrice={itemPrice}
          setItemPrice={setItemPrice}
          onSubmit={handleCreateOrder}
          error={createErr}
        />
      )}
    </div>
  );
}

// ─── Customer floating order bar (overlays the bottom of the map) ──────────
function CustomerCreateBar({
  restaurants, restaurantId, setRestaurantId,
  itemName, setItemName, itemQty, setItemQty, itemPrice, setItemPrice,
  onSubmit, error,
}) {
  return (
    <form
      onSubmit={onSubmit}
      style={{
        position: "fixed",
        bottom: 0,
        left: 260,                       // aligns with map column
        right: 280,                      // aligns with detail column
        background: "var(--paper)",
        borderTop: "2px solid var(--ink)",
        padding: "8px 12px",
        display: "flex",
        gap: 8,
        alignItems: "center",
        flexWrap: "wrap",
        zIndex: 10,
        fontFamily: "var(--font-mono)",
        fontSize: 12,
      }}
    >
      {error && (
        <span style={{ color: "var(--red)", fontSize: 11, width: "100%", fontFamily: "var(--font-mono)" }}>
          {error}
        </span>
      )}
      <label style={{ marginBottom: 0, whiteSpace: "nowrap" }}>RESTAURANT</label>
      {restaurants.length > 0 ? (
        <select
          value={restaurantId}
          onChange={e => setRestaurantId(e.target.value)}
          style={{ width: 160 }}
        >
          {restaurants.map(r => {
            const rid = String(r.user_id ?? r.id);
            return <option key={rid} value={rid}>#{rid} {r.name ?? r.email}</option>;
          })}
        </select>
      ) : (
        <input
          type="number"
          value={restaurantId}
          onChange={e => setRestaurantId(e.target.value)}
          placeholder="Restaurant ID"
          style={{ width: 120 }}
          required
        />
      )}
      <input
        value={itemName}
        onChange={e => setItemName(e.target.value)}
        placeholder="Item name"
        style={{ width: 130 }}
        required
      />
      <input
        type="number" min={1} max={99}
        value={itemQty}
        onChange={e => setItemQty(e.target.value)}
        style={{ width: 48 }}
        title="Qty"
        required
      />
      <input
        value={itemPrice}
        onChange={e => setItemPrice(e.target.value)}
        placeholder="₹"
        style={{ width: 72 }}
        required
      />
      <button type="submit" style={{ whiteSpace: "nowrap" }}>PLACE ORDER</button>
    </form>
  );
}
