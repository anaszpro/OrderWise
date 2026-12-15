import json
from contextlib import closing
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from menu import read_menu
from orders import connect


router = APIRouter()


class MenuItemInput(BaseModel):
    name: str
    category: str
    unit_price_pkr: int | None = Field(default=None, ge=0, le=2**53 - 1)
    is_available: bool
    aliases: list[str] = Field(default_factory=list)


@router.get("/menu", include_in_schema=False)
def menu_page() -> FileResponse:
    return FileResponse(Path(__file__).with_name("menu.html"))


def save_item(item: MenuItemInput, item_id: int | None = None) -> dict:
    name = " ".join(item.name.split())
    category = " ".join(item.category.split())
    if not name or not category:
        raise HTTPException(422, "Enter a dish name and category.")
    if item.is_available and item.unit_price_pkr is None:
        raise HTTPException(422, "Set a price before making this dish available.")

    terms = {name.casefold()}
    aliases = []
    for value in item.aliases:
        alias = " ".join(value.split())
        if alias and alias.casefold() not in terms:
            aliases.append(alias)
            terms.add(alias.casefold())

    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        for other in read_menu(db):
            if other["id"] == item_id:
                continue
            other_terms = {term.casefold() for term in [other["name"], *other["aliases"]]}
            if terms & other_terms:
                raise HTTPException(409, f"A name or alias already belongs to {other['name']}.")

        values = (
            name, category, item.unit_price_pkr, int(item.is_available),
            json.dumps(aliases, ensure_ascii=False),
        )

        if item_id is None:
            result = db.execute("""
                INSERT INTO menu_items (name, category, unit_price_pkr, is_available, aliases)
                VALUES (?, ?, ?, ?, ?)
            """, values)
            return {"id": result.lastrowid}

        result = db.execute("""
            UPDATE menu_items
            SET name = ?, category = ?, unit_price_pkr = ?, is_available = ?, aliases = ?
            WHERE id = ?
        """, (*values, item_id))
        if result.rowcount == 0:
            raise HTTPException(404, "Menu item not found.")

    return {"id": item_id}


@router.post("/api/menu", status_code=201)
def add_menu_item(item: MenuItemInput) -> dict:
    return save_item(item)


@router.put("/api/menu/{item_id}")
def update_menu_item(item_id: int, item: MenuItemInput) -> dict:
    return save_item(item, item_id)