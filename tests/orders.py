import hashlib, json
from fastapi import APIRouter, Depends, Header, Response
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field
from ..app.auth import require_role
from ..app.db import pool
from ..app.errors import AppError

router = APIRouter(prefix="/orders")

# new status -> (allowed current statuses, roles)
RULES = {
    "ACCEPTED":  (["PLACED"], ["restaurant"]),
    "READY":     (["ACCEPTED"], ["restaurant"]),
    "PICKED_UP": (["READY"], ["rider"]),
    "DELIVERED": (["PICKED_UP"], ["rider"]),
    "CANCELLED": (["PLACED", "ACCEPTED", "READY"], ["customer", "restaurant", "admin"]),
}
OWNER = {"customer": "customer_id", "restaurant": "restaurant_id", "rider": "rider_id"}

class Item(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    qty: int = Field(ge=1, le=50)

class NewOrder(BaseModel):
    restaurant_id: int
    items: list[Item] = Field(min_length=1, max_length=30)

def add_event(conn, order_id, status, actor_id):
    conn.execute("INSERT INTO order_events (order_id, status, actor_id) VALUES (%s,%s,%s)",
                 (order_id, status, actor_id))

@router.post("", status_code=201)
def create(body: NewOrder, response: Response,
           key: str = Header(alias="Idempotency-Key", min_length=8, max_length=100),
           user=Depends(require_role("customer"))):
    data = body.model_dump()
    digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    with pool.connection() as conn:
        if not conn.execute("SELECT 1 FROM users WHERE id=%s AND role='restaurant'",
                            (body.restaurant_id,)).fetchone():
            raise AppError(404, "NOT_FOUND", "Restaurant not found")
        order = conn.execute(
            """INSERT INTO orders (customer_id, restaurant_id, items, idempotency_key, request_hash)
               VALUES (%s,%s,%s,%s,%s)
               ON CONFLICT (customer_id, idempotency_key) DO NOTHING RETURNING *""",
            (user["id"], body.restaurant_id, Jsonb(data["items"]), key, digest)).fetchone()
        if order:
            add_event(conn, order["id"], "PLACED", user["id"])
        else:
            order = conn.execute("SELECT * FROM orders WHERE customer_id=%s AND idempotency_key=%s",
                                 (user["id"], key)).fetchone()
            if order["request_hash"] != digest:
                raise AppError(409, "KEY_REUSED", "Idempotency key used for a different order")
            response.status_code = 200
    return order

@router.post("/{order_id}/status/{new}")
def change_status(order_id: int, new: str,
                  user=Depends(require_role("customer", "restaurant", "rider", "admin"))):
    if new not in RULES:
        raise AppError(422, "VALIDATION_ERROR", "Unknown status")
    current, roles = RULES[new]
    if user["role"] not in roles:
        raise AppError(403, "FORBIDDEN", "Not allowed for your role")
    # Only admin can cancel once the food is READY
    if new == "CANCELLED" and user["role"] != "admin":
        current = ["PLACED", "ACCEPTED"]

    sql = "UPDATE orders SET status=%s, updated_at=now() WHERE id=%s AND status = ANY(%s)"
    args = [new, order_id, current]
    if user["role"] in OWNER:
        sql += f" AND {OWNER[user['role']]} = %s"  # column name is from our dict, not user input
        args.append(user["id"])
    if new == "ACCEPTED":
        sql += " AND payment_status='PAID'"
    with pool.connection() as conn:
        order = conn.execute(sql + " RETURNING *", args).fetchone()
        if not order:
            raise AppError(409, "ILLEGAL_TRANSITION", "Order cannot move to that status")
        add_event(conn, order_id, new, user["id"])
    return order

# TEMPORARY: replace with the payment webhook and the dispatcher
@router.post("/{order_id}/dev/{rider_id}")
def dev_pay_and_assign(order_id: int, rider_id: int, user=Depends(require_role("admin"))):
    with pool.connection() as conn:
        row = conn.execute(
            """UPDATE orders SET payment_status='PAID', rider_id=%s
               WHERE id=%s AND status='PLACED'
                 AND EXISTS (SELECT 1 FROM users WHERE id=%s AND role='rider') RETURNING *""",
            (rider_id, order_id, rider_id)).fetchone()
    if not row:
        raise AppError(409, "CONFLICT", "Order or rider not valid")
    return row
