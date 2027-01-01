"""Data storage.

MongoDB is used when it is running. When it is not, the app keeps its data in
data/db.json so it still works on a computer without MongoDB. Both stores offer
the same operations: find, one, insert, update, save_file, read_file.

Proof files go into MongoDB too, because free hosts erase the disk on a restart.

In `where` filters, a list means "any of these values".
"""
import json
import os
import threading
import uuid

from bson import ObjectId
from bson.errors import InvalidId


class MongoStore:
    name = "MongoDB"

    def __init__(self, db):
        self.db = db

    @staticmethod
    def _query(where):
        query = {}
        for key, value in where.items():
            if key == "_id":
                try:
                    value = ObjectId(value)
                except (InvalidId, TypeError):
                    pass
            query[key] = {"$in": value} if isinstance(value, list) else value
        return query

    def find(self, collection, **where):
        docs = list(self.db[collection].find(self._query(where)))
        for doc in docs:
            doc["_id"] = str(doc["_id"])
        return docs

    def one(self, collection, **where):
        doc = self.db[collection].find_one(self._query(where))
        if doc:
            doc["_id"] = str(doc["_id"])
        return doc

    def insert(self, collection, doc):
        return str(self.db[collection].insert_one(dict(doc)).inserted_id)

    def update(self, collection, where, changes):
        """Change the first match. Returns False when nothing matched."""
        result = self.db[collection].update_one(self._query(where), {"$set": changes})
        return result.matched_count > 0

    def save_file(self, name, data):
        self.db.files.insert_one({"_id": name, "data": data})

    def read_file(self, name):
        doc = self.db.files.find_one({"_id": name})
        return bytes(doc["data"]) if doc else None


class FileStore:
    name = "local file"

    def __init__(self, path, uploads=None):
        self.path = path
        self.uploads = uploads or os.path.join(os.path.dirname(path), "uploads")
        self.lock = threading.RLock()
        self.data = {}
        os.makedirs(os.path.dirname(path), exist_ok=True)
        os.makedirs(self.uploads, exist_ok=True)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                self.data = json.load(f)

    def _save(self):
        # Write to a second file first, so a crash can't leave a half-written one.
        temp = self.path + ".tmp"
        with open(temp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=2)
        os.replace(temp, self.path)

    @staticmethod
    def _matches(doc, where):
        return all(
            doc.get(key) in value if isinstance(value, list) else doc.get(key) == value
            for key, value in where.items()
        )

    def find(self, collection, **where):
        with self.lock:
            return [dict(d) for d in self.data.get(collection, []) if self._matches(d, where)]

    def one(self, collection, **where):
        found = self.find(collection, **where)
        return found[0] if found else None

    def insert(self, collection, doc):
        with self.lock:
            doc = {**doc, "_id": uuid.uuid4().hex}
            self.data.setdefault(collection, []).append(doc)
            self._save()
            return doc["_id"]

    def update(self, collection, where, changes):
        with self.lock:
            for doc in self.data.get(collection, []):
                if self._matches(doc, where):
                    doc.update(changes)
                    self._save()
                    return True
            return False

    def save_file(self, name, data):
        with open(os.path.join(self.uploads, name), "wb") as f:
            f.write(data)

    def read_file(self, name):
        path = os.path.join(self.uploads, name)
        if not os.path.isfile(path):
            return None
        with open(path, "rb") as f:
            return f.read()


def open_store(base_dir):
    """STORAGE=mongo or STORAGE=file forces one; otherwise MongoDB is tried first."""
    choice = os.environ.get("STORAGE", "auto").lower()
    if choice != "file":
        from pymongo import MongoClient
        from pymongo.errors import PyMongoError

        client = MongoClient(
            os.environ.get("MONGO_URI", "mongodb://localhost:27017/"),
            serverSelectionTimeoutMS=2000,
        )
        try:
            client.admin.command("ping")
            return MongoStore(client["emergency_db"])
        except PyMongoError:
            if choice == "mongo":
                raise
    return FileStore(os.path.join(base_dir, "data", "db.json"), os.path.join(base_dir, "uploads"))
