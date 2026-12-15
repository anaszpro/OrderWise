import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from menu import read_menu


DB_PATH = Path(__file__).resolve().with_name("orderwise.db")
CANCELLED_FULFILMENT = ("cancelled", "rejected")
router = APIRouter()


class ReviewedItem(BaseModel):
    menu_item_id: int
    quantity: int = Field(gt=0)
    unit_price_pkr: int | None = Field(default=None, ge=0)


class ReviewedOrder(BaseModel):
    request_id: UUID
    delivery_address: str
    payment_method: Literal["cod", "bank_transfer"]
    transcript: str
    items: list[ReviewedItem] = Field(min_length=1)


class StatusUpdate(BaseModel):
    order_status: Literal["delivered", "cancelled"] | None = None
    payment_status: Literal["pending", "paid", "cancelled"] | None = None


def connect() -> sqlite3.Connection:
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def initialize_orders_db() -> None:
    with closing(connect()) as db, db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY,
                request_id TEXT NOT NULL UNIQUE,
                delivery_address TEXT NOT NULL,
                payment_method TEXT NOT NULL,
                transcript TEXT NOT NULL,
                total_pkr INTEGER NOT NULL,
                order_status TEXT NOT NULL DEFAULT 'pending',
                payment_status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS order_items (
                id INTEGER PRIMARY KEY,
                order_id INTEGER NOT NULL REFERENCES orders(id),
                menu_item_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                quantity INTEGER NOT NULL CHECK (quantity > 0),
                unit_price_pkr INTEGER NOT NULL
            );
        """)
        db.execute("""
            UPDATE orders
            SET payment_status = 'cancelled'
            WHERE order_status IN ('cancelled', 'rejected')
              AND payment_status <> 'cancelled'
        """)


@router.post("/api/orders", status_code=201)
def save_order(order: ReviewedOrder) -> dict:
    address = order.delivery_address.strip()
    if not address:
        raise HTTPException(422, "Enter the delivery address.")

    request_id = str(order.request_id)
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        saved = db.execute(
            "SELECT id, total_pkr FROM orders WHERE request_id = ?", (request_id,)
        ).fetchone()
        if saved is not None:
            return dict(saved)

        menu_by_id = {
            item["id"]: item for item in read_menu(db, orderable_only=True)
        }
        lines = []
        for item in order.items:
            dish = menu_by_id.get(item.menu_item_id)
            if dish is None:
                raise HTTPException(409, "A dish is unavailable. Generate a fresh draft.")
            price = dish["unit_price_pkr"]
            if item.unit_price_pkr is not None and item.unit_price_pkr != price:
                raise HTTPException(409, f"The price of {dish['name']} changed. Generate a fresh draft.")
            lines.append((dish["id"], dish["name"], item.quantity, price))

        total = sum(quantity * price for _, _, quantity, price in lines)
        if total > 2**63 - 1:
            raise HTTPException(422, "The order total is too large.")

        result = db.execute("""
            INSERT INTO orders (request_id, delivery_address, payment_method, transcript, total_pkr)
            VALUES (?, ?, ?, ?, ?)
        """, (request_id, address, order.payment_method, order.transcript, total))

        order_id = result.lastrowid
        db.executemany("""
            INSERT INTO order_items (order_id, menu_item_id, name, quantity, unit_price_pkr)
            VALUES (?, ?, ?, ?, ?)
        """, [(order_id, *line) for line in lines])

    return {"id": order_id, "total_pkr": total}


@router.get("/api/orders")
def order_history() -> list[dict]:
    with closing(connect()) as db:
        records = db.execute("""
            SELECT o.id, o.delivery_address, o.total_pkr,
                   CASE
                       WHEN o.order_status = 'delivered' THEN 'delivered'
                       WHEN o.order_status IN ('cancelled', 'rejected') THEN 'cancelled'
                       ELSE 'pending'
                   END AS order_status,
                   o.payment_method, o.payment_status,
                   GROUP_CONCAT(i.quantity || ' × ' || i.name, ', ' ORDER BY i.id) AS item_summary
            FROM orders o
            JOIN order_items i ON i.order_id = o.id
            GROUP BY o.id
            ORDER BY o.id DESC
        """).fetchall()

    return [dict(record) for record in records]


@router.get("/operations", include_in_schema=False)
def operations_page() -> FileResponse:
    return FileResponse(Path(__file__).with_name("operations.html"))


@router.patch("/api/orders/{order_id}")
def update_order(order_id: int, change: StatusUpdate) -> dict:
    if change.order_status is None and change.payment_status is None:
        raise HTTPException(422, "Choose a status to update.")

    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        current = db.execute("""
            SELECT order_status, payment_status FROM orders WHERE id = ?
        """, (order_id,)).fetchone()
        if current is None:
            raise HTTPException(404, "Order not found.")

        order_status = change.order_status or current["order_status"]
        payment_status = change.payment_status or current["payment_status"]
        if order_status in CANCELLED_FULFILMENT:
            if change.order_status is None and change.payment_status != "cancelled":
                raise HTTPException(409, "Payment is cancelled because the order was cancelled.")
            payment_status = "cancelled"
        elif current["order_status"] in CANCELLED_FULFILMENT and change.payment_status is None:
            payment_status = "pending"

        db.execute("""
            UPDATE orders
            SET order_status = ?, payment_status = ?
            WHERE id = ?
        """, (order_status, payment_status, order_id))

    if order_status in CANCELLED_FULFILMENT:
        order_status = "cancelled"
    elif order_status != "delivered":
        order_status = "pending"
    return {"id": order_id, "order_status": order_status, "payment_status": payment_status}


@router.get("/api/analytics")
def order_analytics() -> dict:
    with closing(connect()) as db:
        db.execute("BEGIN")
        totals = db.execute("""
            SELECT
                COUNT(*) AS order_count,
                COUNT(*) FILTER (
                    WHERE order_status = 'delivered' AND payment_status = 'paid'
                ) AS completed_count,
                COALESCE(SUM(total_pkr) FILTER (
                    WHERE payment_status = 'paid'
                      AND order_status NOT IN ('rejected', 'cancelled')
                ), 0) AS collected_pkr,
                COALESCE(SUM(total_pkr) FILTER (
                    WHERE payment_status = 'pending'
                      AND order_status NOT IN ('rejected', 'cancelled')
                ), 0) AS outstanding_pkr
            FROM orders
        """).fetchone()

        top_dishes = db.execute("""
            SELECT COALESCE(m.name, MAX(i.name)) AS name, SUM(i.quantity) AS quantity
            FROM order_items i
            JOIN orders o ON o.id = i.order_id
            LEFT JOIN menu_items m ON m.id = i.menu_item_id
            WHERE o.order_status = 'delivered'
            GROUP BY i.menu_item_id, m.name
            ORDER BY quantity DESC, name
            LIMIT 5
        """).fetchall()

    return {**dict(totals), "top_dishes": [dict(dish) for dish in top_dishes]}
