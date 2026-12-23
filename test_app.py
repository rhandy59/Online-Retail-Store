"""End-to-end API tests on an isolated temporary SQLite database."""
import os
import tempfile
import unittest
from pathlib import Path

temp = tempfile.TemporaryDirectory()
os.environ["RETAIL_DB_PATH"] = str(Path(temp.name) / "test.db")
os.environ["RETAIL_SECRET_KEY"] = "temporary-test-only-secret"

from app import app
import database as db


class RetailFlowTest(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.csrf = self.client.get("/api/session").json["csrf"]

    def call(self, path, method="GET", data=None, expected=200):
        r = self.client.open("/api/" + path, method=method, json=data, headers={"X-CSRF-Token": self.csrf})
        self.assertEqual(r.status_code, expected, r.get_data(as_text=True))
        j = r.json
        if "csrf" in j:
            self.csrf = j["csrf"]
        return j

    def login(self, email, password):
        return self.call("login","POST", {"email":email,"password":password})["user"]

    def test_full_workflow(self):
        # Authentication and registration.
        self.call("tables","GET",expected=401)
        self.call("login","POST",{"email":"rina@mail.test","password":"wrong"},401)
        self.call("register","POST",{"full_name":"Demo Buyer","email":"demo@buyer.test","password":"newbuyer123","phone_number":"","role":"Administrator","shipping_address":"Demo"},400)
        buyer = self.call("register","POST",{"full_name":"Demo Buyer","email":"demo@buyer.test","password":"newbuyer123","phone_number":"","role":"Buyer","shipping_address":"Demo address"},201)["user_id"]
        unused = self.call("register","POST",{"full_name":"Unused Buyer","email":"unused@buyer.test","password":"newbuyer123","phone_number":"","role":"Buyer","shipping_address":"Demo address"},201)["user_id"]
        with db.connect() as conn:
            stored = conn.execute('SELECT password FROM "User" WHERE user_id=?',(buyer,)).fetchone()[0]
            self.assertNotEqual(stored,"newbuyer123")
            self.assertTrue(db.verify_password("newbuyer123",stored))
        # Seller adds a product; cannot approve or edit another seller's item.
        self.login("siti@shop.test","seller123")
        self.call("tables/users",expected=403)
        self.call("tables/products/1","PATCH",{"category_id":"1","product_name":"Hacked","description":"","price":"1","stock_quantity":"1"},403)
        product = {"category_id":"2","product_name":"Demo Bag","description":"Test item","price":"50000","stock_quantity":"8"}
        self.call("tables/products","POST",dict(product,approval_status="Approved"),400)
        self.call("tables/products","POST",product,201)
        with db.connect() as conn:
            pid=conn.execute("SELECT product_id FROM Product WHERE product_name='Demo Bag'").fetchone()[0]
        self.call("logout","POST")
        self.login("demo@buyer.test","newbuyer123")
        self.assertNotIn("Demo Bag",str(self.call("tables/products")))
        self.call("tables/orders","POST",{"items":[{"product_id":pid,"quantity":1}]},400)
        self.call("logout","POST")
        # Admin manages users and categories and approves products only.
        self.login("maya@shop.test","admin123")
        self.call("tables/users/1","DELETE",expected=403)
        self.call("tables/users/4","DELETE",expected=409)
        self.call(f"tables/users/{unused}","DELETE")
        self.call("tables/categories","POST",{"category_name":"Test category"},201)
        with db.connect() as conn:
            cid=conn.execute("SELECT category_id FROM Category WHERE category_name='Test category'").fetchone()[0]
        self.call(f"tables/categories/{cid}","PATCH",{"category_name":"Edited category"})
        self.call(f"tables/categories/{cid}","DELETE")
        self.call(f"tables/products/{pid}","PATCH",{"price":"1","approval_status":"Approved"},400)
        self.call(f"tables/products/{pid}","PATCH",{"approval_status":"Approved"})
        self.call("logout","POST")
        # Buyer orders, with stock and single-seller validation.
        self.login("demo@buyer.test","newbuyer123")
        self.assertIn("Demo Bag",str(self.call("tables/products?q=demo")))
        self.call("tables/orders","POST",{"items":[{"product_id":pid,"quantity":100}]},400)
        self.call("tables/orders","POST",{"items":[{"product_id":pid,"quantity":1},{"product_id":1,"quantity":1}]},400)
        oid=self.call("tables/orders","POST",{"items":[{"product_id":pid,"quantity":2},{"product_id":3,"quantity":1}]},201)["order_id"]
        with db.connect() as conn:
            self.assertEqual(conn.execute("SELECT stock_quantity FROM Product WHERE product_id=?",(pid,)).fetchone()[0],6)
            self.assertEqual(str(db.order_total(conn,oid)),"189000.00")
        self.call("tables/payments","POST",{"order_id":"1","payment_method":"Demo"},400)
        self.call("tables/payments","POST",{"order_id":str(oid),"payment_method":"Bank Transfer"},201)
        self.call("tables/payments","POST",{"order_id":str(oid),"payment_method":"Bank Transfer"},400)
        with db.connect() as conn:
            pay=conn.execute("SELECT payment_id FROM Payment WHERE order_id=?",(oid,)).fetchone()[0]
        self.call("logout","POST")
        self.login("siti@shop.test","seller123")
        self.call("tables/shipments","POST",{"order_id":str(oid),"tracking_number":""},400)
        self.call("logout","POST")
        self.login("maya@shop.test","admin123")
        self.call(f"tables/payments/{pay}","PATCH",{"payment_status":"Failed"})
        self.call("logout","POST")
        self.login("demo@buyer.test","newbuyer123")
        self.call("tables/payments","POST",{"order_id":str(oid),"payment_method":"Cash"},201)
        self.call("logout","POST")
        self.login("maya@shop.test","admin123")
        with db.connect() as conn:
            pay=conn.execute("SELECT MAX(payment_id) FROM Payment WHERE order_id=?",(oid,)).fetchone()[0]
        self.call(f"tables/payments/{pay}","PATCH",{"payment_status":"Completed"})
        self.call(f"tables/payments/{pay}","PATCH",{"payment_status":"Failed"},403)
        self.call("logout","POST")
        self.login("siti@shop.test","seller123")
        self.call("tables/shipments","POST",{"order_id":str(oid),"tracking_number":""},201)
        with db.connect() as conn:
            sid=conn.execute("SELECT shipping_id FROM Shipment WHERE order_id=?",(oid,)).fetchone()[0]
        self.call(f"tables/shipments/{sid}","PATCH",{"shipping_status":"Delivered","tracking_number":"TEST123"},400)
        self.call(f"tables/shipments/{sid}","PATCH",{"shipping_status":"Shipped","tracking_number":""},400)
        self.call(f"tables/shipments/{sid}","PATCH",{"shipping_status":"Shipped","tracking_number":"TEST123"})
        self.call(f"tables/shipments/{sid}","PATCH",{"shipping_status":"Delivered","tracking_number":"TEST123"})
        self.call(f"tables/products/{pid}","DELETE",expected=409)
        self.call("logout","POST")
        self.login("demo@buyer.test","newbuyer123")
        self.assertIn("Delivered",str(self.call("tables/shipments")))
        self.assertNotIn("TRK001",str(self.call("tables/shipments")))
        self.call("tables/order-items",expected=200)
        self.assertEqual(self.client.post("/api/logout").status_code,403)
        self.assertEqual(self.client.get("/").status_code,200)


if __name__ == "__main__":
    unittest.main(verbosity=2)
