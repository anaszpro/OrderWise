import json
import sqlite3


MENU_SEED = """
[Small Rolls]
Olive Spicy Mayo Roll|270
Chicken Garlic Mayo Roll|250|small chicken garlic mayo roll
Chicken Cheese Roll|280|small chicken cheese roll
Chicken Spicy Roll|260|small chicken spicy roll
Chicken Malai Garlic Mayo Roll|270
Chicken Malai Cheese Roll|300
Chicken Malai Spicy Roll|280
Beef Garlic Mayo Roll|450
Beef Cheese Roll|310
Beef Spicy Roll|290

[Medium Rolls]
Olive Spicy Jumbo Roll|360|medium olive spicy roll
Chicken Jumbo Garlic Mayo Roll|350|medium chicken garlic mayo roll
Chicken Jumbo Cheese Roll|380|medium chicken cheese roll
Chicken Jumbo Spicy Roll|360|medium chicken spicy roll
Chicken Jumbo Malai Garlic Mayo Roll|370|medium chicken malai garlic mayo roll
Chicken Jumbo Malai Cheese Roll|400|medium chicken malai cheese roll
Chicken Jumbo Malai Spicy Roll|370|medium chicken malai spicy roll
Zinger Medium Roll|450|medium zinger roll|میڈیم zinger roll
Beef Jumbo Cheese Roll|400|medium beef cheese roll
Beef Jumbo Spicy Roll|380|medium beef spicy roll

[Boom Boom Large Rolls]
Olive Spicy Boom Boom Roll|420|large olive spicy roll
Chicken Boom Boom Garlic Mayo Roll|410|large chicken garlic mayo roll
Chicken Boom Boom Cheese Roll|450|large chicken cheese roll
Chicken Boom Boom Spicy Roll|420|large chicken spicy roll
Chicken Boom Boom Malai Garlic Mayo Roll|430|large chicken malai garlic mayo roll
Chicken Boom Boom Malai Cheese Roll|470|large chicken malai cheese roll
Chicken Boom Boom Malai Spicy Roll|440|large chicken malai spicy roll
Boom Boom Zinger Roll|550|large zinger roll
Beef Boom Boom Cheese Roll|470|large beef cheese roll
Beef Boom Boom Spicy Roll|430|large beef spicy roll

[Extra Large Rolls]
Olive Spicy Extra Large Roll|600|extra large olive spicy roll
Chicken Extra Large Roll|590|extra large chicken roll
Chicken Extra Large Cheese Roll|640|extra large chicken cheese roll
Chicken Extra Large Malai Roll|610|extra large chicken malai roll
Chicken Malai Extra Large Cheese Roll|640|extra large chicken malai cheese roll
Beef Extra Large Roll|620|extra large beef roll

[BBQ]
Chicken Tikka Piece|
Chicken Malai Tikka Piece|380
Chicken Boneless Boti Plate|360
Chicken Malai Boti|380|چکن ملائی بوٹی
Chicken Kabab (4 Pieces)|440|four piece chicken kabab|4 piece chicken kabab|chicken kabab 4 pieces
Chicken Gola Kabab|440
Beef Boti Plate|450|بیف بوٹی پلیٹ
Beef Kabab (4 Pieces)|450|four piece beef kabab|4 piece beef kabab|beef kabab 4 pieces
Beef Kabab (1 Dozen)|1350|dozen beef kabab|beef kabab one dozen
Chicken Boneless Boti (1 Dozen)|2160|dozen chicken boneless boti
Chicken Malai Boneless Boti (1 Dozen)|2280|dozen chicken malai boneless boti
Beef Boti (1 Dozen)|2700|dozen beef boti

[Karahi and Fry]
Chicken Karahi Full|1900|full chicken karahi|full chicken kadai
Chicken Karahi Half|950|half chicken karahi|آدھی چکن کڑاہی|آدھا چکن کڑاہی|aadhi chicken karahi
White Boneless Karahi Full|2200|full white boneless karahi
White Boneless Karahi Half|1200|half white boneless karahi
Makhni Karahi Full|2000|full makhni karahi
Makhni Karahi Half|1000|half makhni karahi
Boneless Karahi Full|2200|full boneless karahi
Boneless Karahi Half|1100|half boneless karahi
Chicken White Karahi Full|2000|full chicken white karahi
Chicken White Karahi Half|1000|half chicken white karahi
Chicken Boti Fry (1 Dozen)|3050|dozen chicken boti fry
Chicken Boti Fry (Half Dozen)|1520|half dozen chicken boti fry
Beef Boti Fry (1 Dozen)|3500|dozen beef boti fry
Beef Kabab Fry (4 Pieces)|850|four piece beef kabab fry|4 piece beef kabab fry
Beef Kabab Fry (1 Dozen)|2000|dozen beef kabab fry
Beef Kabab Fry (Half Dozen)|1050|half dozen beef kabab fry
Mutton Karahi Full|3400|full mutton karahi
Chicken Kabab Fry (1 Dozen)|1980|dozen chicken kabab fry
Chicken Kabab Fry (Half Dozen)|1050|half dozen chicken kabab fry
Chicken Kabab Fry (4 Pieces)|850|four piece chicken kabab fry|4 piece chicken kabab fry

[Cold Drinks]
Pepsi|
Dew||mountain dew
Coke||coca cola
Water|

[Bread]
Naan|25|نان
Chapati|25|roti|چپاتی|روٹی
Paratha|60|پراٹھا|پراٹھے

[Salad]
Salad|100|سلاد
"""


def initialize_menu(db: sqlite3.Connection) -> None:
    with db:
        db.execute("BEGIN IMMEDIATE")
        existing = db.execute("""
            SELECT 1 FROM sqlite_master
            WHERE type = 'table' AND name = 'menu_items'
        """).fetchone()
        if existing:
            return

        db.execute("""
            CREATE TABLE menu_items (
                id INTEGER PRIMARY KEY,
                category TEXT NOT NULL,
                name TEXT NOT NULL UNIQUE,
                unit_price_pkr INTEGER CHECK (unit_price_pkr >= 0),
                is_available INTEGER NOT NULL CHECK (is_available IN (0, 1)),
                aliases TEXT NOT NULL
            )
        """)

        category = ""
        rows = []
        for line in MENU_SEED.strip().splitlines():
            line = line.strip()
            if not line:
                continue
            if line.startswith("["):
                category = line[1:-1]
                continue

            name, price_text, *aliases = line.split("|")
            price = int(price_text) if price_text else None
            # IDs 1 and 2 were used by the original demo menu.
            rows.append((
                len(rows) + 3, category, name, price,
                int(price is not None), json.dumps(aliases, ensure_ascii=False),
            ))

        db.executemany("""
            INSERT INTO menu_items (id, category, name, unit_price_pkr, is_available, aliases)
            VALUES (?, ?, ?, ?, ?, ?)
        """, rows)


def read_menu(db: sqlite3.Connection, *, orderable_only: bool = False) -> list[dict]:
    query = """
        SELECT id, category, name, unit_price_pkr, is_available, aliases
        FROM menu_items
    """
    if orderable_only:
        query += " WHERE is_available = 1 AND unit_price_pkr IS NOT NULL"
    query += " ORDER BY id"

    items = []
    for row in db.execute(query):
        item = dict(row)
        item["aliases"] = json.loads(item["aliases"])
        item["is_available"] = bool(item["is_available"])
        items.append(item)
    return items
