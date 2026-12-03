"""
database.py - Database Setup and Seeding for the Resolution Agent.

This module initializes a temporary SQLite database with mock data for:
1. Orders (customer info, purchased item, order status, exchange eligibility)
2. Inventory (item stock counts in the warehouse)
3. Refunds (recorded financial refunds)
"""

import sqlite3
import os

DB_FILE = os.getenv("DB_PATH", "resolution_agent.db")

def get_connection(db_path=DB_FILE):
    """Returns a SQLite database connection with row factory enabled."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn

def init_database(db_path=DB_FILE, force_reset=True):
    """
    Creates tables and seeds initial mock data into the database.
    If force_reset is True, drops existing tables to ensure a clean state.
    """
    conn = get_connection(db_path)
    cursor = conn.cursor()

    if force_reset:
        cursor.execute("DROP TABLE IF EXISTS refunds")
        cursor.execute("DROP TABLE IF EXISTS inventory")
        cursor.execute("DROP TABLE IF EXISTS orders")

    # Table 1: Orders table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS orders (
        order_id TEXT PRIMARY KEY,
        customer_name TEXT NOT NULL,
        customer_email TEXT NOT NULL,
        item_id TEXT NOT NULL,
        item_name TEXT NOT NULL,
        amount REAL NOT NULL,
        order_status TEXT NOT NULL,
        eligibility_status TEXT NOT NULL
    )
    """)

    # Table 2: Warehouse Inventory table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS inventory (
        item_id TEXT PRIMARY KEY,
        item_name TEXT NOT NULL,
        stock_count INTEGER NOT NULL
    )
    """)

    # Table 3: Processed Refunds table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS refunds (
        refund_id TEXT PRIMARY KEY,
        order_id TEXT NOT NULL,
        amount REAL NOT NULL,
        reason TEXT NOT NULL,
        created_at TEXT NOT NULL
    )
    """)

    # Seed mock inventory records
    # - ITEM-101 has 5 units in stock (Eligible for exchange)
    # - ITEM-202 has 0 units in stock (Out of stock -> triggers automatic refund)
    # - ITEM-303 has 12 units in stock
    inventory_data = [
        ("ITEM-101", "Noise-Cancelling Wireless Headphones", 5),
        ("ITEM-202", "Ergonomic Mechanical Keyboard", 0),
        ("ITEM-303", "Braided USB-C Fast Charging Cable", 12),
    ]

    cursor.executemany("""
    INSERT OR REPLACE INTO inventory (item_id, item_name, stock_count)
    VALUES (?, ?, ?)
    """, inventory_data)

    # Seed mock orders
    # - ORD-1001: Wireless Headphones (In Stock: 5) -> Can be exchanged
    # - ORD-1002: Mechanical Keyboard (In Stock: 0) -> Out of stock -> Auto refund
    # - ORD-1003: USB-C Cable (Final Sale / Ineligible) -> Cannot be exchanged
    orders_data = [
        ("ORD-1001", "Alice Smith", "alice@example.com", "ITEM-101",
         "Noise-Cancelling Wireless Headphones", 129.99, "DELIVERED", "ELIGIBLE"),
        ("ORD-1002", "Bob Jones", "bob@example.com", "ITEM-202",
         "Ergonomic Mechanical Keyboard", 89.50, "DELIVERED", "ELIGIBLE"),
        ("ORD-1003", "Charlie Brown", "charlie@example.com", "ITEM-303",
         "Braided USB-C Fast Charging Cable", 19.99, "DELIVERED", "FINAL_SALE"),
    ]

    cursor.executemany("""
    INSERT OR REPLACE INTO orders (
        order_id, customer_name, customer_email, item_id, item_name,
        amount, order_status, eligibility_status
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, orders_data)

    conn.commit()
    conn.close()
    print(f"[*] Database initialized successfully at '{db_path}'.")

if __name__ == "__main__":
    init_database()
