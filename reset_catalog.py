"""Очистка каталога (товары и категории), без удаления заказов и клиентов."""
from bot.db import init_db, connection

if __name__ == "__main__":
    init_db()
    with connection() as con:
        con.execute("DELETE FROM products")
        con.execute("DELETE FROM categories")
        con.execute("DELETE FROM sqlite_sequence WHERE name IN ('products','categories')")
    print("Каталог очищен. Клиенты и история заказов сохранены.")
