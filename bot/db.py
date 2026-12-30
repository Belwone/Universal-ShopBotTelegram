"""SQLite storage. All user input is passed as SQL parameters."""
import sqlite3
from contextlib import contextmanager
from .config import DATABASE_PATH

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS categories (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 name TEXT NOT NULL UNIQUE,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS products (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
 name TEXT NOT NULL,
 description TEXT NOT NULL DEFAULT '',
 price INTEGER NOT NULL DEFAULT 0 CHECK(price >= 0),
 image_file TEXT,
 is_active INTEGER NOT NULL DEFAULT 1,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_products_active ON products(is_active, category_id, name);
CREATE TABLE IF NOT EXISTS customers (
 telegram_id INTEGER PRIMARY KEY,
 full_name TEXT,
 phone TEXT,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS cart_items (
 telegram_id INTEGER NOT NULL,
 product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
 quantity INTEGER NOT NULL CHECK(quantity > 0),
 PRIMARY KEY(telegram_id, product_id)
);
CREATE TABLE IF NOT EXISTS orders (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 telegram_id INTEGER NOT NULL,
 customer_name TEXT NOT NULL,
 phone TEXT NOT NULL,
 delivery_method TEXT NOT NULL,
 address TEXT,
 postcard TEXT,
 items_json TEXT NOT NULL,
 total INTEGER NOT NULL,
 payment_status TEXT NOT NULL DEFAULT 'Ожидает оплаты',
 order_status TEXT NOT NULL DEFAULT 'Новый',
 payment_id TEXT,
 payment_url TEXT,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_orders_customer ON orders(telegram_id, created_at);
CREATE TABLE IF NOT EXISTS order_items (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
 product_id INTEGER,
 product_name TEXT NOT NULL,
 unit_price INTEGER NOT NULL,
 quantity INTEGER NOT NULL CHECK(quantity > 0),
 line_total INTEGER NOT NULL
);
"""

@contextmanager
def connection():
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DATABASE_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()

def init_db():
    with connection() as con:
        con.executescript(SCHEMA)

def list_categories():
    with connection() as con:
        return con.execute("SELECT * FROM categories ORDER BY name COLLATE NOCASE").fetchall()

def list_products(category_id=None, active_only=True, limit=None, offset=0):
    sql = "SELECT p.*, c.name AS category_name FROM products p LEFT JOIN categories c ON c.id=p.category_id WHERE 1=1"
    args=[]
    if active_only:
        sql += " AND p.is_active=1"
    if category_id is not None:
        sql += " AND p.category_id=?"; args.append(category_id)
    sql += " ORDER BY p.name COLLATE NOCASE, p.id"
    if limit is not None:
        sql += " LIMIT ? OFFSET ?"; args.extend([limit, offset])
    with connection() as con:
        return con.execute(sql, args).fetchall()

def count_products(category_id=None, active_only=True):
    sql = "SELECT COUNT(*) FROM products WHERE 1=1"
    args=[]
    if active_only:
        sql += " AND is_active=1"
    if category_id is not None:
        sql += " AND category_id=?"; args.append(category_id)
    with connection() as con:
        return con.execute(sql,args).fetchone()[0]

def get_product(product_id):
    with connection() as con:
        return con.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()

def save_product(product_id=None, name="", price=0, description="", category_id=None, image_file=None):
    with connection() as con:
        if product_id:
            if image_file is None:
                con.execute("""UPDATE products SET name=?, price=?, description=?, category_id=?,
                    updated_at=CURRENT_TIMESTAMP WHERE id=?""",
                    (name, price, description, category_id, product_id))
            else:
                con.execute("""UPDATE products SET name=?, price=?, description=?, category_id=?,
                    image_file=?, updated_at=CURRENT_TIMESTAMP WHERE id=?""",
                    (name, price, description, category_id, image_file, product_id))
            return product_id
        cur=con.execute("""INSERT INTO products(name,price,description,category_id,image_file)
            VALUES(?,?,?,?,?)""",(name,price,description,category_id,image_file))
        return cur.lastrowid

def delete_product(product_id):
    with connection() as con:
        con.execute("DELETE FROM products WHERE id=?", (product_id,))

def save_category(name):
    with connection() as con:
        con.execute("INSERT OR IGNORE INTO categories(name) VALUES(?)", (name.strip(),))

def delete_category(category_id):
    with connection() as con:
        con.execute("DELETE FROM categories WHERE id=?", (category_id,))

def ensure_customer(user_id):
    with connection() as con:
        con.execute("INSERT OR IGNORE INTO customers(telegram_id) VALUES(?)", (user_id,))

def create_order(user_id, name, phone, method, address, postcard, items, total):
    import json
    with connection() as con:
        cur=con.execute("""INSERT INTO orders(telegram_id,customer_name,phone,delivery_method,address,
            postcard,items_json,total) VALUES(?,?,?,?,?,?,?,?)""",
            (user_id,name,phone,method,address,postcard,json.dumps(items,ensure_ascii=False),total))
        order_id=cur.lastrowid
        for item in items:
            con.execute("""INSERT INTO order_items(order_id,product_id,product_name,unit_price,quantity,line_total)
                VALUES(?,?,?,?,?,?)""",(order_id,item["id"],item["name"],item["price"],item["quantity"],item["price"]*item["quantity"]))
        return order_id

def set_payment(order_id, status, payment_id=None, payment_url=None):
    with connection() as con:
        con.execute("UPDATE orders SET payment_status=?, payment_id=COALESCE(?,payment_id), payment_url=COALESCE(?,payment_url) WHERE id=?",
                    (status,payment_id,payment_url,order_id))

def get_order(order_id):
    with connection() as con:
        return con.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()

def recent_orders(limit=20):
    with connection() as con:
        return con.execute("SELECT * FROM orders ORDER BY id DESC LIMIT ?",(limit,)).fetchall()

def clear_catalog():
    """Clear the product catalog while preserving customer and order records."""
    with connection() as con:
        con.execute("DELETE FROM products")
        con.execute("DELETE FROM categories")
        con.execute("DELETE FROM sqlite_sequence WHERE name IN ('products','categories')")


def add_to_cart(user_id, product_id, delta=1):
    with connection() as con:
        row=con.execute("SELECT quantity FROM cart_items WHERE telegram_id=? AND product_id=?",(user_id,product_id)).fetchone()
        qty=(row["quantity"] if row else 0)+delta
        if qty <= 0:
            con.execute("DELETE FROM cart_items WHERE telegram_id=? AND product_id=?",(user_id,product_id))
        elif row:
            con.execute("UPDATE cart_items SET quantity=? WHERE telegram_id=? AND product_id=?",(qty,user_id,product_id))
        else:
            con.execute("INSERT INTO cart_items(telegram_id,product_id,quantity) VALUES(?,?,?)",(user_id,product_id,qty))

def cart(user_id):
    with connection() as con:
        return con.execute("""SELECT p.id,p.name,p.price,ci.quantity,p.image_file
            FROM cart_items ci JOIN products p ON p.id=ci.product_id
            WHERE ci.telegram_id=? AND p.is_active=1 ORDER BY p.name COLLATE NOCASE""",(user_id,)).fetchall()

def clear_cart(user_id):
    with connection() as con:
        con.execute("DELETE FROM cart_items WHERE telegram_id=?",(user_id,))

def get_customer(user_id):
    with connection() as con:
        return con.execute("SELECT * FROM customers WHERE telegram_id=?",(user_id,)).fetchone()

def save_customer(user_id, name, phone):
    with connection() as con:
        con.execute("INSERT INTO customers(telegram_id,full_name,phone) VALUES(?,?,?) ON CONFLICT(telegram_id) DO UPDATE SET full_name=excluded.full_name,phone=excluded.phone",
                    (user_id,name,phone))
