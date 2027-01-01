"""Run with: .venv\\Scripts\\python -m unittest discover tests

Uses a temporary folder, so your real data is never touched.
"""
import io
import os
import sys
import tempfile
import unittest

os.environ["STORAGE"] = "file"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as tool  # noqa: E402
from store import FileStore, MongoStore  # noqa: E402


class ToolTest(unittest.TestCase):
    def make_store(self):
        return FileStore(os.path.join(self.temp.name, "db.json"))

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        tool.store = self.make_store()
        tool.UPLOAD_FOLDER = self.temp.name
        tool.failed_logins.clear()

    def account(self, name, role):
        client = tool.app.test_client()
        r = client.post("/register", json={"name": name, "email": f"{name}@x.com", "password": "password1", "role": role})
        self.assertEqual(r.status_code, 200, r.json)
        return client

    def donor(self, name, group="O-", city="Vijayawada"):
        client = self.account(name, "donor")
        r = client.post("/donor/register", json={"name": name, "blood_group": group, "area": "Benz Circle", "city": city, "phone": "9000000001"})
        self.assertEqual(r.status_code, 200, r.json)
        return client

    def admin(self):
        client = tool.app.test_client()
        r = client.post("/login", json={"email": tool.ADMIN_EMAIL, "password": tool.ADMIN_PASSWORD})
        self.assertEqual(r.json["role"], "admin")
        return client

    def ask(self, client, group="A+", filename="proof.pdf", **changes):
        form = {"patient": "Ravi", "blood_group": group, "urgency": "Critical", "units": "2", "hospital": "City Hospital",
                "area": "Benz Circle", "city": "vijayawada ", "phone": "9000000002", "proof": (io.BytesIO(b"%PDF"), filename), **changes}
        return client.post("/request", data=form)

    def test_full_journey(self):
        family, donor, admin = self.account("family", "user"), self.donor("donor"), self.admin()
        self.assertEqual(self.ask(family).status_code, 200)
        self.assertEqual(donor.get("/requests").json, [])  # hidden until approved
        rid = admin.get("/requests").json[0]["_id"]
        self.assertEqual(admin.post("/approve", json={"id": rid}).status_code, 200)

        seen = donor.get("/requests").json[0]
        self.assertNotIn("phone", seen)
        self.assertNotIn("patient", seen)
        self.assertEqual(donor.post("/accept", json={"id": rid}).status_code, 200)
        self.assertEqual(donor.get("/requests").json[0]["phone"], "9000000002")
        mine = family.get("/requests").json[0]
        self.assertEqual((mine["status"], mine["donor_phone"]), ("Donor Assigned", "9000000001"))

        self.assertEqual(family.post("/complete", json={"id": rid}).status_code, 200)
        self.assertEqual(family.post("/cancel", json={"id": rid}).status_code, 409)

    def test_only_one_donor_wins_and_can_withdraw(self):
        family, one, two, admin = self.account("family", "user"), self.donor("one"), self.donor("two"), self.admin()
        self.ask(family); self.ask(family)
        ids = [r["_id"] for r in admin.get("/requests").json]
        for rid in ids:
            admin.post("/approve", json={"id": rid})
        self.assertEqual(one.post("/accept", json={"id": ids[0]}).status_code, 200)
        self.assertEqual(two.post("/accept", json={"id": ids[0]}).status_code, 409)
        self.assertEqual(one.post("/accept", json={"id": ids[1]}).status_code, 409)  # already busy
        self.assertEqual(two.post("/withdraw", json={"id": ids[0]}).status_code, 409)
        self.assertEqual(one.post("/withdraw", json={"id": ids[0]}).status_code, 200)
        self.assertEqual(two.post("/accept", json={"id": ids[0]}).status_code, 200)

    def test_matching(self):
        family, admin = self.account("family", "user"), self.admin()
        far = self.donor("far", "A+", "Guntur")
        self.donor("near", "O-"); self.donor("exact", "A+"); wrong = self.donor("wrong", "B+")
        self.ask(family, "A+")
        rid = admin.get("/requests").json[0]["_id"]
        admin.post("/approve", json={"id": rid})
        matches = admin.get("/requests").json[0]["matches"]
        self.assertEqual([m["name"] for m in matches], ["exact", "near", "far"])
        self.assertEqual(far.get("/requests").json, [])
        self.assertEqual(wrong.post("/accept", json={"id": rid}).status_code, 400)
        self.assertEqual(admin.post("/assign", json={"id": rid, "donor_id": matches[2]["_id"]}).status_code, 200)
        self.assertEqual(len(far.get("/requests").json), 1)

    def test_blood_rules(self):
        can = {p: {d for d in tool.BLOOD_GROUPS if tool.can_give(d, p)} for p in tool.BLOOD_GROUPS}
        self.assertEqual(can["O-"], {"O-"})
        self.assertEqual(can["O+"], {"O-", "O+"})
        self.assertEqual(can["A-"], {"O-", "A-"})
        self.assertEqual(can["A+"], {"O-", "O+", "A-", "A+"})
        self.assertEqual(can["B-"], {"O-", "B-"})
        self.assertEqual(can["B+"], {"O-", "O+", "B-", "B+"})
        self.assertEqual(can["AB-"], {"O-", "A-", "B-", "AB-"})
        self.assertEqual(can["AB+"], set(tool.BLOOD_GROUPS))

    def test_access_rules(self):
        guest, family, other, donor = tool.app.test_client(), self.account("family", "user"), self.account("other", "user"), self.donor("donor")
        for url in ("/requests", "/donors", "/users"):
            self.assertEqual(guest.get(url).status_code, 401, url)
        for url in ("/donors", "/users"):
            self.assertEqual(family.get(url).status_code, 403, url)
        self.assertEqual(guest.get("/admin").headers["Location"], "/admin-login")
        self.assertEqual(family.get("/admin").headers["Location"], "/user")
        self.ask(family)
        req = family.get("/requests").json[0]
        self.assertEqual(donor.post("/approve", json={"id": req["_id"]}).status_code, 403)
        self.assertEqual(other.post("/cancel", json={"id": req["_id"]}).status_code, 409)
        self.assertEqual(other.get("/requests").json, [])
        self.assertEqual(other.get("/uploads/" + req["proof"]).status_code, 404)
        proof = family.get("/uploads/" + req["proof"])
        self.assertEqual((proof.status_code, proof.data, proof.mimetype), (200, b"%PDF", "application/pdf"))
        proof.close()

    def test_bad_input(self):
        family = self.account("family", "user")
        self.assertEqual(self.ask(family, filename="virus.html").status_code, 400)
        self.assertEqual(self.ask(family, group="Z").status_code, 400)
        self.assertEqual(self.ask(family, units="0").status_code, 400)
        self.assertEqual(self.ask(family, phone="call me").status_code, 400)
        guest = tool.app.test_client()
        self.assertEqual(guest.post("/login", json={"email": {"$ne": 1}, "password": {"$ne": 1}}).status_code, 400)
        again = {"name": "x", "email": "FAMILY@x.com", "password": "password1", "role": "user"}
        self.assertEqual(guest.post("/register", json=again).status_code, 409)
        self.assertEqual(guest.post("/register", json={**again, "email": "n@x.com", "role": "admin"}).status_code, 400)

    def test_block_and_old_passwords(self):
        admin, family = self.admin(), self.account("family", "user")
        uid = admin.get("/users").json[0]["_id"]
        admin.post("/users/block", json={"id": uid, "blocked": True})
        self.assertEqual(family.get("/requests").status_code, 401)
        tool.store.insert("users", {"name": "Old", "email": "old@x.com", "password": "plain", "role": "user"})
        guest = tool.app.test_client()
        self.assertEqual(guest.post("/login", json={"email": "old@x.com", "password": "nope"}).status_code, 401)
        self.assertEqual(guest.post("/login", json={"email": "old@x.com", "password": "plain"}).status_code, 200)
        self.assertTrue(tool.store.one("users", email="old@x.com")["password"].startswith("scrypt:"))

    def test_password_guessing_is_stopped(self):
        self.account("family", "user")
        guest = tool.app.test_client()
        login = lambda p: guest.post("/login", json={"email": "family@x.com", "password": p}).status_code
        self.assertEqual([login("wrong") for _ in range(10)], [401] * 10)
        self.assertEqual(login("password1"), 429)
        tool.failed_logins["family@x.com"][1] -= tool.LOCK_SECONDS + 1
        self.assertEqual(login("password1"), 200)

    def test_pages_open(self):
        guest = tool.app.test_client()
        for url in ("/", "/login", "/register-page", "/admin-login"):
            self.assertEqual(guest.get(url).status_code, 200, url)
        self.assertEqual(self.account("u", "user").get("/user").status_code, 200)
        self.assertEqual(self.account("d", "donor").get("/donor").status_code, 200)
        self.assertEqual(self.admin().get("/admin").status_code, 200)
        self.assertEqual(guest.get("/nope", headers={"Accept": "text/html"}).status_code, 404)


try:
    import mongomock
except ImportError:
    mongomock = None


@unittest.skipUnless(mongomock, "pip install mongomock to also test the MongoDB store")
class MongoToolTest(ToolTest):
    def make_store(self):
        return MongoStore(mongomock.MongoClient()["test"])


if __name__ == "__main__":
    unittest.main()
