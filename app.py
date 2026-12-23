"""Flask web interface and JSON API for the Online Retail Store."""
import os
import secrets
import sqlite3
from functools import wraps
from pathlib import Path

from flask import Flask, abort, g, jsonify, render_template, request, session
from werkzeug.exceptions import HTTPException

import database as db

app = Flask(__name__)
# A persistent local cookie-signing secret, never committed to Git.
secret_path = Path(__file__).with_name(".flask-secret")
if not os.environ.get("RETAIL_SECRET_KEY") and not secret_path.exists():
    try:
        with secret_path.open("x") as file:
            file.write(secrets.token_hex(32))
    except FileExistsError:
        pass
app.config.update(
    SECRET_KEY=os.environ.get("RETAIL_SECRET_KEY") or secret_path.read_text().strip(),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("RETAIL_HTTPS") == "1",
    MAX_CONTENT_LENGTH=256 * 1024,
)
db.ensure_db()


def connection():
    if "db" not in g:
        g.db = db.connect()
    return g.db


@app.teardown_appcontext
def close_connection(error=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


@app.before_request
def load_user():
    g.user = None
    uid = session.get("user_id")
    if uid is not None:
        g.user = connection().execute(
            'SELECT user_id, full_name, email, user_role, phone_number FROM "User" WHERE user_id=?',
            (uid,),
        ).fetchone()
    if request.path.startswith("/api/") and request.method not in ("GET", "HEAD", "OPTIONS"):
        token = request.headers.get("X-CSRF-Token", "")
        if not token or not secrets.compare_digest(token, csrf_token()):
            abort(403, "Session security token expired. Reload the page.")


@app.after_request
def response_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    if request.path.startswith("/api/") or request.path == "/":
        response.headers["Cache-Control"] = "no-store"
    return response


@app.errorhandler(HTTPException)
def http_error(error):
    if request.path.startswith("/api/"):
        return jsonify(error=error.description), error.code
    return error


@app.errorhandler(ValueError)
def value_error(error):
    return jsonify(error=str(error)), 400


@app.errorhandler(sqlite3.IntegrityError)
def integrity_error(error):
    return jsonify(error=db.friendly_error(error)), 409


@app.errorhandler(sqlite3.OperationalError)
def operational_error(error):
    app.logger.warning("Database operation failed: %s", error)
    return jsonify(error="Database is busy or unavailable. Please try again."), 503


def signed_in(func):
    @wraps(func)
    def wrapped(*args, **kwargs):
        if g.user is None:
            abort(401, "Please sign in first.")
        return func(*args, **kwargs)
    return wrapped


def body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        abort(400, "Expected a JSON object.")
    return data


def string_fields(data, names):
    result = {}
    for name in names:
        value = data.get(name, "")
        if not isinstance(value, str):
            abort(400, f"{name} must be text.")
        result[name] = value
    return result


def get_spec(key):
    spec = db.TABLE_BY_KEY.get(key)
    if spec is None:
        abort(404, "Table not found.")
    if spec["table"] not in db.ROLE_PERMISSIONS[g.user["user_role"]]:
        abort(403, "You cannot access this table.")
    return spec


def parse_pk(spec, value):
    pk = db.parse_pk(spec, value)
    if pk is None or any(n <= 0 or n > db.INT_MAX for n in pk):
        abort(404, "Invalid record ID.")
    return pk


def can_write(conn, spec, mode, pk=None):
    """All authorization is checked on the server, not just in the UI."""
    role, uid = g.user["user_role"], g.user["user_id"]
    table = spec["table"]
    if table not in db.ROLE_PERMISSIONS[role]:
        return False
    row = db.fetch_row(conn, spec, pk) if pk else None
    if mode != "add" and row is None:
        return False
    if table == "User":
        # Final user-delete rule requested after the original code upload.
        return (role == "Administrator" and mode == "delete" and
                row["user_id"] != uid and row["user_role"] in ("Buyer", "Seller"))
    if table == "Category":
        return role == "Administrator"
    if table == "Product":
        if role == "Administrator":
            return mode == "edit"
        return role == "Seller" and (mode == "add" or
                (mode in ("edit", "delete") and row["seller_id"] == uid))
    if table == "Order":
        return role == "Buyer" and mode == "add"
    if table == "Payment":
        return ((role == "Buyer" and mode == "add") or
                (role == "Administrator" and mode == "edit" and row["payment_status"] == "Pending"))
    if table == "Shipment" and role == "Seller":
        if mode == "add":
            return True
        if mode == "edit":
            return conn.execute(
                'SELECT 1 FROM "Order" WHERE order_id=? AND seller_id=?',
                (row["order_id"], uid),
            ).fetchone() is not None
    return False


def require_write(conn, spec, mode, pk=None):
    if not can_write(conn, spec, mode, pk):
        abort(403, "You do not have permission to perform this action.")


def form_spec(spec, mode):
    role = g.user["user_role"]
    if spec["table"] == "Product":
        return db.product_form_spec(spec, role)
    if spec["table"] in ("Payment", "Shipment"):
        return db.transaction_spec(spec, role, mode)
    return spec


def available_orders(conn, table):
    if table == "Payment":
        return {r[0] for r in conn.execute("""
          SELECT o.order_id FROM "Order" o WHERE o.buyer_id=?
          AND NOT EXISTS (SELECT 1 FROM Payment p WHERE p.order_id=o.order_id
                          AND p.payment_status IN ('Pending','Completed'))
          """, (g.user["user_id"],))}
    return {r[0] for r in conn.execute("""
      SELECT o.order_id FROM "Order" o WHERE o.seller_id=?
      AND EXISTS (SELECT 1 FROM Payment p WHERE p.order_id=o.order_id AND p.payment_status='Completed')
      AND NOT EXISTS (SELECT 1 FROM Shipment s WHERE s.order_id=o.order_id)
      """, (g.user["user_id"],))}


@app.get("/")
def index():
    return render_template("index.html", csrf=csrf_token())


@app.get("/api/session")
def get_session():
    return jsonify(user=dict(g.user) if g.user else None, csrf=csrf_token())


@app.post("/api/login")
def login():
    vals = string_fields(body(), ("email", "password"))
    if len(vals["password"]) > 255 or len(vals["email"]) > 100:
        abort(401, "Invalid email or password.")
    user = db.authenticate(vals["email"], vals["password"])
    if user is None:
        abort(401, "Invalid email or password.")
    session.clear()
    session["user_id"] = user["user_id"]
    safe_user = {k: user[k] for k in ("user_id", "full_name", "email", "user_role", "phone_number")}
    return jsonify(user=safe_user, csrf=csrf_token())


@app.post("/api/register")
def register():
    data = string_fields(body(), ("full_name", "email", "password", "phone_number",
                                 "role", "shipping_address", "store_name", "bank_account_number"))
    uid = db.register_user(**data)
    return jsonify(user_id=uid, message="Account created. You can now sign in."), 201


@app.post("/api/logout")
def logout():
    session.clear()
    return jsonify(csrf=csrf_token())


@app.get("/api/tables")
@signed_in
def tables():
    return jsonify(tables=[{"key": s["key"], "title": s["title"], "singular": s["singular"]}
                       for s in db.TABLES if s["table"] in db.ROLE_PERMISSIONS[g.user["user_role"]]])


@app.get("/api/tables/<key>")
@signed_in
def table_rows(key):
    spec, conn = get_spec(key), connection()
    query = request.args.get("q", "").strip()[:200]
    rows, total = db.list_rows(conn, spec, query, g.user)
    visible = [i for i, c in enumerate(spec["columns"]) if c["name"] != "password"]
    for row in rows:
        pk = parse_pk(spec, row["pk"])
        row["cells"] = [row["cells"][i] for i in visible]
        row["actions"] = [mode for mode in ("edit", "delete") if can_write(conn, spec, mode, pk)]
    return jsonify(key=key, title=spec["title"], singular=spec["singular"],
                   columns=[{"name": spec["columns"][i]["name"], "label": spec["columns"][i]["label"]}
                            for i in visible], rows=rows, total=total, can_add=can_write(conn, spec, "add"))


@app.get("/api/forms/<key>")
@signed_in
def form_fields(key):
    spec, conn = get_spec(key), connection()
    index = request.args.get("id")
    mode = "edit" if index else "add"
    pk = parse_pk(spec, index) if index else None
    require_write(conn, spec, mode, pk)
    if key == "orders":
        abort(400, "Use the order builder.")
    selected_spec = form_spec(spec, mode)
    original = db.fetch_row(conn, spec, pk) if pk else None
    saved = db.values_from_row(original, selected_spec) if original else {}
    values = saved if original else {c["name"]: c.get("default", "") for c in db.form_columns(selected_spec, mode)}
    fields = db.fields_for(conn, selected_spec, mode, values, saved)
    for field in fields:
        if field["name"] == "order_id" and mode == "add":
            eligible = available_orders(conn, spec["table"])
            field["options"] = [o for o in field["options"] if int(o["id"]) in eligible]
        if field["name"] == "payment_status":
            field["choices"] = ["Completed", "Failed"]
            field["value"] = "Completed"
        if field["name"] == "shipping_status" and original:
            stages = ["Preparing", "Shipped", "Delivered"]
            stage = stages.index(original["shipping_status"])
            field["choices"] = stages[stage:stage+2]
    return jsonify(fields=fields, title=("Add " if mode == "add" else "Edit ") + spec["singular"])


def save_record(key, pk=None):
    spec, conn = get_spec(key), connection()
    mode = "edit" if pk else "add"
    require_write(conn, spec, mode, pk)
    data = body()
    if spec["table"] == "Order":
        items = data.get("items")
        if not isinstance(items, list) or not items or len(items) > 100:
            abort(400, "Select between 1 and 100 products.")
        ordered = {}
        for item in items:
            if not isinstance(item, dict):
                abort(400, "Invalid order item.")
            pid, qty = item.get("product_id"), item.get("quantity")
            if type(pid) is not int or not 0 < pid <= db.INT_MAX or type(qty) is not int or not 0 < qty <= db.INT_MAX or pid in ordered:
                abort(400, "Invalid or duplicate item.")
            ordered[pid] = qty
        oid = db.create_order(conn, g.user, ordered)
        return jsonify(message=f"Order #{oid} created.", order_id=oid), 201
    selected_spec = form_spec(spec, mode)
    names = {c["name"] for c in db.form_columns(selected_spec, mode)}
    if set(data) - names:
        abort(400, "Unexpected fields in submission.")
    values = string_fields(data, names)
    saved = db.values_from_row(db.fetch_row(conn, spec, pk), selected_spec) if pk else {}
    errors, cleaned = db.parse_submission(selected_spec, values, mode, conn, saved)
    if errors:
        abort(400, " ".join(errors))
    if spec["table"] == "Product":
        db.save_product(conn, g.user, mode, cleaned, pk)
    elif spec["table"] in ("Payment", "Shipment"):
        db.save_transaction(conn, g.user, spec["table"], mode, cleaned, pk)
    else:
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            require_write(conn, spec, mode, pk)
            if mode == "add":
                db.insert_row(conn, spec, cleaned)
            else:
                db.update_row(conn, spec, cleaned, pk)
    return jsonify(message=f"{spec['singular']} {'added' if mode == 'add' else 'updated'}."), 201 if mode == "add" else 200


@app.post("/api/tables/<key>")
@signed_in
def add_record(key):
    return save_record(key)


@app.patch("/api/tables/<key>/<path:record_id>")
@signed_in
def edit_record(key, record_id):
    return save_record(key, parse_pk(get_spec(key), record_id))


@app.delete("/api/tables/<key>/<path:record_id>")
@signed_in
def delete_record(key, record_id):
    spec, conn = get_spec(key), connection()
    pk = parse_pk(spec, record_id)
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        require_write(conn, spec, "delete", pk)
        where = " AND ".join(f"{db.qident(n)}=?" for n in spec["pk"])
        conn.execute(f"DELETE FROM {db.qident(spec['table'])} WHERE {where}", pk)
    return jsonify(message=f"{spec['singular']} deleted.")


@app.get("/api/order-products")
@signed_in
def order_products():
    if g.user["user_role"] != "Buyer":
        abort(403, "Only buyers may create orders.")
    rows = connection().execute("""
        SELECT p.product_id,p.product_name,p.seller_id,s.store_name,p.price,p.stock_quantity
        FROM Product p JOIN Seller s ON p.seller_id=s.seller_id
        WHERE p.approval_status='Approved' AND p.stock_quantity>0
        ORDER BY s.store_name,p.product_name
        """).fetchall()
    return jsonify(products=[dict(r) for r in rows])


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", "5000")), debug=False)
