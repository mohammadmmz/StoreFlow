
from __future__ import annotations

import sqlite3
from datetime import date, datetime
from io import BytesIO
from pathlib import Path

import pandas as pd
import streamlit as st
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle

APP_DIR = Path(__file__).resolve().parent
DB_PATH = APP_DIR / "data" / "store.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

st.set_page_config(
    page_title="StoreFlow | Sales & Inventory",
    page_icon="📦",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ----------------------------- Database layer -----------------------------

def connect():
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    with connect() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sku TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'General',
            unit_price REAL NOT NULL CHECK(unit_price >= 0),
            stock INTEGER NOT NULL DEFAULT 0 CHECK(stock >= 0),
            min_stock INTEGER NOT NULL DEFAULT 5 CHECK(min_stock >= 0),
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_name TEXT NOT NULL,
            customer_contact TEXT DEFAULT '',
            order_date TEXT NOT NULL,
            total REAL NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'Completed',
            notes TEXT DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS order_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
            product_id INTEGER NOT NULL REFERENCES products(id),
            product_name TEXT NOT NULL,
            quantity INTEGER NOT NULL CHECK(quantity > 0),
            unit_price REAL NOT NULL CHECK(unit_price >= 0),
            line_total REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS stock_movements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER NOT NULL REFERENCES products(id),
            movement_type TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            note TEXT DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS activity_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            action TEXT NOT NULL,
            details TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """)
        count = con.execute("SELECT COUNT(*) FROM products").fetchone()[0]
        if count == 0:
            samples = [
                ("SKU-1001", "Wireless Mouse", "Accessories", 18.50, 42, 8),
                ("SKU-1002", "Mechanical Keyboard", "Accessories", 64.90, 16, 5),
                ("SKU-1003", "USB-C Hub", "Electronics", 29.00, 7, 6),
                ("SKU-1004", "Laptop Stand", "Office", 35.00, 3, 5),
                ("SKU-1005", "Notebook Set", "Stationery", 8.75, 60, 10),
            ]
            con.executemany(
                """INSERT INTO products
                (sku,name,category,unit_price,stock,min_stock,created_at)
                VALUES (?,?,?,?,?,?,?)""",
                [(*p, datetime.now().isoformat(timespec="seconds")) for p in samples],
            )
            con.execute(
                "INSERT INTO activity_log(action,details,created_at) VALUES(?,?,?)",
                ("System initialized", "Demo inventory records created.", datetime.now().isoformat(timespec="seconds")),
            )


def log_action(action: str, details: str):
    with connect() as con:
        con.execute(
            "INSERT INTO activity_log(action,details,created_at) VALUES(?,?,?)",
            (action, details, datetime.now().isoformat(timespec="seconds")),
        )


def get_products():
    with connect() as con:
        return pd.read_sql_query("SELECT * FROM products ORDER BY name", con)


def get_orders():
    with connect() as con:
        return pd.read_sql_query("SELECT * FROM orders ORDER BY order_date DESC, id DESC", con)


def add_product(sku, name, category, price, stock, min_stock):
    with connect() as con:
        con.execute(
            """INSERT INTO products(sku,name,category,unit_price,stock,min_stock,created_at)
               VALUES(?,?,?,?,?,?,?)""",
            (sku.strip(), name.strip(), category.strip() or "General",
             float(price), int(stock), int(min_stock), datetime.now().isoformat(timespec="seconds")),
        )
    log_action("Product created", f"{sku.strip()} — {name.strip()}")


def update_product(product_id, sku, name, category, price, min_stock):
    with connect() as con:
        con.execute(
            """UPDATE products SET sku=?, name=?, category=?, unit_price=?, min_stock=?
               WHERE id=?""",
            (sku.strip(), name.strip(), category.strip() or "General",
             float(price), int(min_stock), int(product_id)),
        )
    log_action("Product updated", f"Product ID {product_id}: {name.strip()}")


def delete_product(product_id):
    with connect() as con:
        used = con.execute("SELECT COUNT(*) FROM order_items WHERE product_id=?", (product_id,)).fetchone()[0]
        if used:
            raise ValueError("This product is linked to existing orders and cannot be deleted.")
        con.execute("DELETE FROM products WHERE id=?", (product_id,))
    log_action("Product deleted", f"Product ID {product_id}")


def adjust_stock(product_id, movement_type, quantity, note):
    quantity = int(quantity)
    if quantity <= 0:
        raise ValueError("Quantity must be greater than zero.")
    with connect() as con:
        product = con.execute("SELECT name,stock FROM products WHERE id=?", (product_id,)).fetchone()
        if not product:
            raise ValueError("Product not found.")
        new_stock = product["stock"] + quantity if movement_type == "Stock in" else product["stock"] - quantity
        if new_stock < 0:
            raise ValueError("Insufficient stock. The operation was cancelled.")
        con.execute("UPDATE products SET stock=? WHERE id=?", (new_stock, product_id))
        con.execute(
            """INSERT INTO stock_movements(product_id,movement_type,quantity,note,created_at)
               VALUES(?,?,?,?,?)""",
            (product_id, movement_type, quantity, note.strip(), datetime.now().isoformat(timespec="seconds")),
        )
    log_action("Stock adjusted", f"{product['name']}: {movement_type} {quantity}")


def create_order(customer, contact, items, notes):
    if not customer.strip():
        raise ValueError("Customer name is required.")
    if not items:
        raise ValueError("Add at least one item.")
    with connect() as con:
        total = 0.0
        prepared = []
        aggregated = {}
        for product_id, qty in items:
            qty = int(qty)
            if qty <= 0:
                raise ValueError("Item quantities must be positive.")
            aggregated[int(product_id)] = aggregated.get(int(product_id), 0) + qty

        for product_id, qty in aggregated.items():
            product = con.execute(
                "SELECT id,name,unit_price,stock FROM products WHERE id=?", (product_id,)
            ).fetchone()
            if not product:
                raise ValueError("A selected product no longer exists.")
            if product["stock"] < qty:
                raise ValueError(f"Not enough stock for {product['name']}. Available: {product['stock']}.")
            line_total = round(float(product["unit_price"]) * qty, 2)
            total += line_total
            prepared.append((product, qty, line_total))

        cursor = con.execute(
            """INSERT INTO orders(customer_name,customer_contact,order_date,total,status,notes)
               VALUES(?,?,?,?,?,?)""",
            (customer.strip(), contact.strip(), datetime.now().isoformat(timespec="seconds"),
             round(total, 2), "Completed", notes.strip()),
        )
        order_id = cursor.lastrowid
        for product, qty, line_total in prepared:
            con.execute(
                """INSERT INTO order_items(order_id,product_id,product_name,quantity,unit_price,line_total)
                   VALUES(?,?,?,?,?,?)""",
                (order_id, product["id"], product["name"], qty, product["unit_price"], line_total),
            )
            con.execute("UPDATE products SET stock=stock-? WHERE id=?", (qty, product["id"]))
            con.execute(
                """INSERT INTO stock_movements(product_id,movement_type,quantity,note,created_at)
                   VALUES(?,?,?,?,?)""",
                (product["id"], "Sale", qty, f"Order #{order_id}", datetime.now().isoformat(timespec="seconds")),
            )
        con.execute(
            "INSERT INTO activity_log(action,details,created_at) VALUES(?,?,?)",
            ("Order created", f"Order #{order_id} for {customer.strip()} — {total:.2f}"),
        )
    return order_id


def get_order_items(order_id):
    with connect() as con:
        return pd.read_sql_query(
            "SELECT product_name,quantity,unit_price,line_total FROM order_items WHERE order_id=?",
            con, params=(int(order_id),)
        )


def get_logs(limit=100):
    with connect() as con:
        return pd.read_sql_query(
            "SELECT action,details,created_at FROM activity_log ORDER BY id DESC LIMIT ?",
            con, params=(int(limit),)
        )


def get_movements(limit=100):
    with connect() as con:
        return pd.read_sql_query(
            """SELECT p.name AS product,m.movement_type,m.quantity,m.note,m.created_at
               FROM stock_movements m JOIN products p ON p.id=m.product_id
               ORDER BY m.id DESC LIMIT ?""", con, params=(int(limit),)
        )


# ------------------------------ Export tools ------------------------------

def make_invoice_pdf(order_row, items_df):
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=18*mm, leftMargin=18*mm,
                            topMargin=18*mm, bottomMargin=18*mm)
    styles = getSampleStyleSheet()
    title = ParagraphStyle("InvoiceTitle", parent=styles["Title"], textColor=colors.HexColor("#087A50"))
    story = [
        Paragraph("STOREFLOW — SALES INVOICE", title),
        Spacer(1, 8*mm),
        Paragraph(f"<b>Invoice:</b> #{int(order_row['id'])}", styles["Normal"]),
        Paragraph(f"<b>Customer:</b> {str(order_row['customer_name'])}", styles["Normal"]),
        Paragraph(f"<b>Date:</b> {str(order_row['order_date'])}", styles["Normal"]),
        Spacer(1, 8*mm),
    ]
    data = [["Product", "Quantity", "Unit price", "Line total"]]
    for _, row in items_df.iterrows():
        data.append([str(row["product_name"]), str(int(row["quantity"])),
                     f"{float(row['unit_price']):.2f}", f"{float(row['line_total']):.2f}"])
    data.append(["", "", "TOTAL", f"{float(order_row['total']):.2f}"])
    table = Table(data, colWidths=[82*mm, 25*mm, 35*mm, 35*mm])
    table.setStyle(TableStyle([
        ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#087A50")),
        ("TEXTCOLOR", (0,0), (-1,0), colors.white),
        ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"),
        ("GRID", (0,0), (-1,-1), .4, colors.HexColor("#D5DDD8")),
        ("ALIGN", (1,1), (-1,-1), "RIGHT"),
        ("BACKGROUND", (0,-1), (-1,-1), colors.HexColor("#EAF3EE")),
        ("FONTNAME", (0,-1), (-1,-1), "Helvetica-Bold"),
        ("PADDING", (0,0), (-1,-1), 7),
    ]))
    story.extend([table, Spacer(1, 10*mm), Paragraph("Thank you for your business.", styles["Italic"])])
    doc.build(story)
    buffer.seek(0)
    return buffer.getvalue()


def make_excel(products_df, orders_df, movements_df):
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        products_df.to_excel(writer, sheet_name="Products", index=False)
        orders_df.to_excel(writer, sheet_name="Orders", index=False)
        movements_df.to_excel(writer, sheet_name="Stock Movements", index=False)
    buffer.seek(0)
    return buffer.getvalue()


# ---------------------------------- UI ------------------------------------

def money(value):
    return f"{float(value):,.2f}"


def main():
    init_db()
    st.sidebar.title("📦 StoreFlow")
    st.sidebar.caption("Sales & Inventory Management")
    page = st.sidebar.radio(
        "Navigation",
        ["Dashboard", "Products", "Orders", "Stock Control", "Reports & Export", "Activity Log"],
    )
    st.sidebar.divider()
    st.sidebar.caption("Demo mode · SQLite database · Local execution")

    products = get_products()
    orders = get_orders()

    if page == "Dashboard":
        st.title("Business Overview")
        st.caption("A live snapshot of sales, inventory and operational activity.")
        today = date.today().isoformat()
        today_sales = float(orders[orders["order_date"].str[:10] == today]["total"].sum()) if not orders.empty else 0
        total_sales = float(orders["total"].sum()) if not orders.empty else 0
        low_stock = int((products["stock"] <= products["min_stock"]).sum()) if not products.empty else 0
        total_units = int(products["stock"].sum()) if not products.empty else 0

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Today's sales", money(today_sales))
        c2.metric("All-time sales", money(total_sales))
        c3.metric("Products", len(products))
        c4.metric("Low-stock items", low_stock, delta_color="inverse")

        left, right = st.columns([1.35, 1])
        with left:
            st.subheader("Sales trend")
            if not orders.empty:
                trend = orders.copy()
                trend["day"] = pd.to_datetime(trend["order_date"]).dt.date.astype(str)
                daily = trend.groupby("day", as_index=False)["total"].sum().sort_values("day")
                st.line_chart(daily.set_index("day"))
            else:
                st.info("No sales yet. Create an order to populate the chart.")
        with right:
            st.subheader("Inventory by category")
            if not products.empty:
                category = products.groupby("category", as_index=False)["stock"].sum()
                st.bar_chart(category.set_index("category"))
            else:
                st.info("No products available.")
        st.subheader("Low-stock alerts")
        low = products[products["stock"] <= products["min_stock"]]
        if low.empty:
            st.success("All products are above their minimum stock levels.")
        else:
            st.dataframe(low[["sku", "name", "category", "stock", "min_stock"]], use_container_width=True, hide_index=True)
        st.caption(f"Total units currently in stock: {total_units:,}")

    elif page == "Products":
        st.title("Product Management")
        tab1, tab2, tab3 = st.tabs(["Add product", "Edit product", "Product list"])
        with tab1:
            with st.form("add_product_form", clear_on_submit=True):
                a, b = st.columns(2)
                sku = a.text_input("SKU", placeholder="SKU-1006")
                name = b.text_input("Product name")
                category = a.text_input("Category", value="General")
                price = b.number_input("Unit price", min_value=0.0, step=1.0, format="%.2f")
                stock = a.number_input("Opening stock", min_value=0, step=1)
                minimum = b.number_input("Minimum stock alert", min_value=0, step=1, value=5)
                submitted = st.form_submit_button("Add product", type="primary")
                if submitted:
                    try:
                        if not sku.strip() or not name.strip():
                            raise ValueError("SKU and product name are required.")
                        add_product(sku, name, category, price, stock, minimum)
                        st.success("Product added successfully.")
                        st.rerun()
                    except (ValueError, sqlite3.IntegrityError) as exc:
                        st.error(str(exc))
        with tab2:
            if products.empty:
                st.info("No products to edit.")
            else:
                product_map = {f"{r['sku']} — {r['name']}": int(r["id"]) for _, r in products.iterrows()}
                selected_label = st.selectbox("Select product", list(product_map))
                selected = products[products["id"] == product_map[selected_label]].iloc[0]
                with st.form("edit_product_form"):
                    a, b = st.columns(2)
                    new_sku = a.text_input("SKU", value=str(selected["sku"]))
                    new_name = b.text_input("Product name", value=str(selected["name"]))
                    new_category = a.text_input("Category", value=str(selected["category"]))
                    new_price = b.number_input("Unit price", min_value=0.0, value=float(selected["unit_price"]), step=1.0)
                    new_min = a.number_input("Minimum stock alert", min_value=0, value=int(selected["min_stock"]), step=1)
                    if st.form_submit_button("Save changes", type="primary"):
                        try:
                            update_product(int(selected["id"]), new_sku, new_name, new_category, new_price, new_min)
                            st.success("Product updated.")
                            st.rerun()
                        except sqlite3.IntegrityError as exc:
                            st.error(f"SKU must be unique. {exc}")
                if st.button("Delete selected product", type="secondary"):
                    try:
                        delete_product(int(selected["id"]))
                        st.success("Product deleted.")
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))
        with tab3:
            st.dataframe(products.drop(columns=["id", "created_at"], errors="ignore"),
                         use_container_width=True, hide_index=True)
            st.download_button("Download products CSV", products.to_csv(index=False).encode("utf-8-sig"),
                               "products.csv", "text/csv")

    elif page == "Orders":
        st.title("Order Management")
        st.caption("Create a sale. Stock availability is checked and inventory is reduced atomically.")
        if products.empty:
            st.warning("Add products before creating an order.")
        else:
            with st.form("create_order_form"):
                customer = st.text_input("Customer name")
                contact = st.text_input("Contact (optional)")
                notes = st.text_area("Notes (optional)")
                st.markdown("**Order items**")
                product_labels = {f"{r['sku']} — {r['name']} (stock: {int(r['stock'])})": int(r["id"])
                                  for _, r in products.iterrows()}
                selections = []
                cols = st.columns(2)
                labels = list(product_labels)
                for idx in range(min(4, len(labels))):
                    with cols[idx % 2]:
                        label = st.selectbox(f"Item {idx+1}", ["— None —"] + labels, key=f"order_product_{idx}")
                        qty = st.number_input(f"Quantity {idx+1}", min_value=1, value=1, step=1, key=f"order_qty_{idx}")
                        if label != "— None —":
                            selections.append((product_labels[label], int(qty)))
                submit_order = st.form_submit_button("Create order & update stock", type="primary")
                if submit_order:
                    try:
                        order_id = create_order(customer, contact, selections, notes)
                        st.success(f"Order #{order_id} created successfully.")
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))

        st.subheader("Recent orders")
        if orders.empty:
            st.info("No orders have been created.")
        else:
            st.dataframe(orders.drop(columns=["id"], errors="ignore"),
                         use_container_width=True, hide_index=True)
            order_options = {f"#{int(r['id'])} — {r['customer_name']} — {money(r['total'])}": int(r["id"])
                             for _, r in orders.iterrows()}
            chosen = st.selectbox("Select an order to download its invoice", list(order_options))
            oid = order_options[chosen]
            row = orders[orders["id"] == oid].iloc[0]
            items = get_order_items(oid)
            pdf_bytes = make_invoice_pdf(row, items)
            st.download_button("Download invoice PDF", pdf_bytes, f"invoice-{oid}.pdf", "application/pdf")

    elif page == "Stock Control":
        st.title("Stock Control")
        st.caption("Record stock receipts or manual adjustments. Negative stock is never allowed.")
        if products.empty:
            st.info("Add a product first.")
        else:
            product_map = {f"{r['sku']} — {r['name']} (current: {int(r['stock'])})": int(r["id"])
                           for _, r in products.iterrows()}
            with st.form("stock_adjust_form"):
                selected = st.selectbox("Product", list(product_map))
                movement = st.radio("Movement", ["Stock in", "Stock out"], horizontal=True)
                quantity = st.number_input("Quantity", min_value=1, value=1, step=1)
                note = st.text_input("Reason / reference")
                submit = st.form_submit_button("Apply stock movement", type="primary")
                if submit:
                    try:
                        adjust_stock(product_map[selected], movement, quantity, note)
                        st.success("Stock updated.")
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))
        st.subheader("Recent stock movements")
        movements = get_movements()
        if movements.empty:
            st.info("No stock movements recorded.")
        else:
            st.dataframe(movements, use_container_width=True, hide_index=True)

    elif page == "Reports & Export":
        st.title("Reports & Export")
        products = get_products()
        orders = get_orders()
        movements = get_movements(10000)
        c1, c2 = st.columns(2)
        with c1:
            st.subheader("Sales by date")
            if not orders.empty:
                report = orders.copy()
                report["date"] = pd.to_datetime(report["order_date"]).dt.date.astype(str)
                sales = report.groupby("date", as_index=False)["total"].sum()
                st.dataframe(sales, use_container_width=True, hide_index=True)
                st.bar_chart(sales.set_index("date"))
            else:
                st.info("No sales data yet.")
        with c2:
            st.subheader("Inventory valuation")
            products["inventory_value"] = products["stock"] * products["unit_price"]
            st.metric("Current inventory value", money(products["inventory_value"].sum()))
            st.dataframe(products[["sku", "name", "stock", "unit_price", "inventory_value"]],
                         use_container_width=True, hide_index=True)
        excel = make_excel(products, orders, movements)
        st.download_button("Download complete Excel workbook", excel,
                           "storeflow-management-report.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    elif page == "Activity Log":
        st.title("Activity Log")
        st.caption("Recent actions performed in the application.")
        logs = get_logs(250)
        if logs.empty:
            st.info("No activity has been recorded.")
        else:
            st.dataframe(logs, use_container_width=True, hide_index=True)
        st.subheader("Database location")
        st.code(str(DB_PATH), language="text")
        st.caption("The database is stored locally in the project's data folder.")


if __name__ == "__main__":
    main()
