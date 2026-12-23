# Online Retail Store — Flask Web Edition

Web version of the group's Tkinter + SQLite project. The original ten-table database schema and transaction logic are preserved in `database.py`. The web interface uses Flask, HTML, CSS and vanilla JavaScript. No Node.js or MySQL server is required.

## Run on Windows (VS Code / PowerShell)

1. Extract this ZIP, open the `online-retail-web` folder in VS Code, and open its terminal.
2. Run the following commands:

   ```powershell
   py -m pip install -r requirements.txt
   py app.py
   ```

   If `py` is not recognized, select your installed Python interpreter in VS Code and use its terminal, or use `python` instead if it is available on PATH. With uv, this also works: `uv run --with flask app.py`.

3. Open **http://127.0.0.1:5000** in your browser.
4. Stop the server using Ctrl+C.

The first run creates `ecommerce.db` with the original demo records, hashes the demo passwords, and generates a local secret file. No original database is overwritten by the ZIP. To use your existing group's SQLite database, stop the Flask server, make a backup of your original database, then copy that database into this project's folder as `ecommerce.db`. Restart the app. Do not copy a MySQL .sql file in place of the SQLite database.

## Demo accounts (fictional sample data)

| Role | Email | Password |
| --- | --- | --- |
| Administrator | maya@shop.test | admin123 |
| Seller | siti@shop.test | seller123 |
| Seller | budi@shop.test | seller123 |
| Buyer | rina@mail.test | buyer123 |
| Buyer | andi@mail.test | buyer123 |

These accounts are for local coursework/demo, not production. Use fictional registration and payment details.

## Features and business rules

- **Login / registration:** Buyer and Seller can register. The Administrator role cannot be self-registered. PBKDF2-HMAC-SHA256 password hashing with a random salt, and session authentication.
- **Administrator:** view all database tables, create/edit/delete categories, approve or reject products, verify pending payments, delete eligible Buyer/Seller accounts (not administrators or users with dependent records). Cannot add or edit User accounts directly.
- **Seller:** create and edit own products; eligible own products can also be deleted (FK constraints protect order history). New and edited listings return to Pending. Seller can view own orders/payments, prepare shipments only after payment completion and update shipments in order: Preparing → Shipped → Delivered. Tracking number is required for Shipped/Delivered.
- **Buyer:** browse approved products, create orders containing products from one seller only, and submit simulated payment records. The server checks stock, saves prices at purchase and deducts inventory in one transaction. Failed payments can be retried; duplicate pending/completed payments cannot be created.
- **All roles:** table browsing and search according to role; server-side authorization and validation; foreign-key integrity.

## Source structure

```
online-retail-web/
├── app.py              # Flask routes, JSON API, session and role checks
├── database.py         # SQLite schema, original validation and transaction functions
├── templates/
│   └── index.html      # Login, registration, table view and forms
├── static/
│   ├── style.css       # Responsive web layout
│   └── app.js          # Fetch requests to Flask API, rendering and interactions
├── requirements.txt
├── test_app.py         # automated API integration test (temporary DB)
├── .gitignore
└── README.md
```

## JSON API endpoints

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | /api/session | Current login session and CSRF token |
| POST | /api/login | Authenticate |
| POST | /api/register | Register Buyer or Seller |
| POST | /api/logout | End session |
| GET | /api/tables | List tables permitted for the current role |
| GET | /api/tables/<key>?q=... | Search role-scoped records |
| GET | /api/forms/<key>?id=... | Allowed form fields / options |
| POST | /api/tables/<key> | Create record or order |
| PATCH | /api/tables/<key>/<id> | Update permitted record |
| DELETE | /api/tables/<key>/<id> | Delete permitted record |
| GET | /api/order-products | Approved, in-stock products for Buyer |

Table keys: users, buyers, sellers, administrators, categories, products, orders, order-items, payments, shipments. JSON write requests include the session cookie and X-CSRF-Token header. The browser handles these automatically.

## Test

```powershell
py test_app.py
```

This test uses a temporary database, not your real `ecommerce.db`. It covers registration and hashing, login, role restrictions, admin deletes, category CRUD, product approval, search, order creation/stock rules, payment failure/retry/completion, shipment restrictions/status transitions, and FK protection.

## Scope

This is a local coursework application (no actual payment gateway, no production hosting). It intentionally uses the existing database schema and does not add any reporting dashboard. To deploy publicly, remove demo accounts, configure HTTPS, appropriately protect personal and payment information, configure secure secrets and deploy using a production WSGI server. Never commit the generated database or secret file.

No changes were made to Justin's GitHub repository.
