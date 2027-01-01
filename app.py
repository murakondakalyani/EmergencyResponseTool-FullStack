import hmac
import io
import mimetypes
import os
import re
import secrets
import threading
import time
import uuid
from datetime import datetime, timezone
from functools import wraps

from flask import (Flask, abort, jsonify, redirect, render_template, request,
                   send_file, send_from_directory, session, url_for)
from werkzeug.exceptions import HTTPException
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

from store import open_store

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
ALLOWED_PROOF = {"pdf", "png", "jpg", "jpeg", "webp"}

ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@gmail.com").lower()
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")

# Set PRODUCTION=1 when the app is online. The default password is public, so
# an online copy must not start with it.
PRODUCTION = os.environ.get("PRODUCTION") == "1"
if PRODUCTION and (ADMIN_PASSWORD == "admin123" or len(ADMIN_PASSWORD) < 12):
    raise SystemExit("Set ADMIN_PASSWORD to a private password of at least 12 characters.")

BLOOD_GROUPS = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]
URGENCY = ["Critical", "Urgent", "Planned"]

# A request moves Pending -> Approved -> Donor Assigned -> Completed.
# It can also end as Rejected (by the admin) or Cancelled (by the requester).
PENDING, APPROVED, ASSIGNED = "Pending", "Approved", "Donor Assigned"
COMPLETED, REJECTED, CANCELLED = "Completed", "Rejected", "Cancelled"


def load_secret_key():
    """Keep one random key on disk so logins survive a restart."""
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    path = os.path.join(BASE_DIR, "data", "secret_key")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(secrets.token_hex(32))
    with open(path) as f:
        return f.read()


app = Flask(__name__)
app.config.update(
    SECRET_KEY=load_secret_key(),
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SECURE=PRODUCTION,  # send the login cookie over HTTPS only
    MAX_CONTENT_LENGTH=8 * 1024 * 1024,
)
store = open_store(BASE_DIR)
write_lock = threading.Lock()  # for "check, then write" steps


# ---------------- HELPERS ----------------

@app.after_request
def safety_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response


@app.errorhandler(HTTPException)
def show_error(error):
    message = error.description
    if error.code == 413:
        message = "That file is too large. The limit is 8 MB."
    if request.method == "GET" and "text/html" in request.headers.get("Accept", ""):
        return render_template("error.html", code=error.code, message=message), error.code
    return jsonify({"msg": message}), error.code


def body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        abort(400, "The request could not be read.")
    return data


def text(data, key, label, limit=120):
    value = data.get(key)
    value = " ".join(value.split()) if isinstance(value, str) else ""
    if not value:
        abort(400, f"{label} is required.")
    if len(value) > limit:
        abort(400, f"{label} is too long.")
    return value


def choice(data, key, label, options):
    value = data.get(key)
    if value not in options:
        abort(400, f"Choose a valid {label}.")
    return value


def phone(data):
    value = text(data, "phone", "Phone number", 20)
    if not re.fullmatch(r"\+?[\d\s-]+", value) or not 10 <= len(re.sub(r"\D", "", value)) <= 15:
        abort(400, "Enter a valid phone number with 10 to 15 digits.")
    return value


def now():
    return datetime.now(timezone.utc).isoformat()


def same(a, b):
    return (a or "").strip().casefold() == (b or "").strip().casefold()


def group(value):
    return (value or "").strip().upper()


def can_give(donor_group, patient_group):
    """Red cells are safe when the donor has no antigen the patient lacks."""
    donor_group, patient_group = group(donor_group), group(patient_group)
    if donor_group not in BLOOD_GROUPS or patient_group not in BLOOD_GROUPS:
        return False
    antigens = lambda g: set(g) - {"O", "-"}
    return antigens(donor_group) <= antigens(patient_group)


def current_user():
    """The signed-in account, or None. Blocked accounts count as signed out."""
    if session.get("role") == "admin":
        return {"_id": "admin", "name": "Admin", "role": "admin"}
    if session.get("uid"):
        user = store.one("users", _id=session["uid"])
        if user and not user.get("blocked"):
            return user
    session.clear()
    return None


def page_for(role):
    def decorate(view):
        @wraps(view)
        def wrapped():
            user = current_user()
            if not user:
                return redirect(url_for("admin_login_page" if role == "admin" else "login_page"))
            if user["role"] != role:
                return redirect("/" + user["role"])
            return view(user)
        return wrapped
    return decorate


def api_for(*roles):
    def decorate(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            user = current_user()
            if not user:
                abort(401, "Please log in again.")
            if user["role"] not in roles:
                abort(403, "Your account can't do that.")
            return view(user, *args, **kwargs)
        return wrapped
    return decorate


# ---------------- PAGES ----------------

@app.route("/")
def home():
    return render_template("index.html", user=current_user(), groups=BLOOD_GROUPS)


@app.route("/login")
def login_page():
    user = current_user()
    return redirect("/" + user["role"]) if user else render_template("login.html")


@app.route("/register-page")
def register_page():
    user = current_user()
    return redirect("/" + user["role"]) if user else render_template("register.html")


@app.route("/admin-login")
def admin_login_page():
    user = current_user()
    if user and user["role"] == "admin":
        return redirect("/admin")
    return render_template("admin_login.html")


@app.route("/user")
@page_for("user")
def user_dashboard(user):
    return render_template("user_dashboard.html", user=user, groups=BLOOD_GROUPS, urgency=URGENCY)


@app.route("/donor")
@page_for("donor")
def donor_dashboard(user):
    return render_template("donor_dashboard.html", user=user, groups=BLOOD_GROUPS)


@app.route("/admin")
@page_for("admin")
def admin_dashboard(user):
    return render_template("admin_dashboard.html", user=user)


# ---------------- AUTH ----------------

def sign_in(uid, role):
    session.clear()
    session["uid"] = uid
    session["role"] = role


@app.post("/register")
def register():
    data = body()
    name = text(data, "name", "Name", 80)
    email = text(data, "email", "Email").lower()
    role = choice(data, "role", "account type", ["user", "donor"])
    password = data.get("password")
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        abort(400, "Enter a valid email address.")
    if not isinstance(password, str) or not 8 <= len(password) <= 128:
        abort(400, "Use a password with at least 8 characters.")

    hashed = generate_password_hash(password)
    with write_lock:
        if email == ADMIN_EMAIL or store.one("users", email=email):
            abort(409, "An account with this email already exists. Log in instead.")
        uid = store.insert("users", {
            "name": name, "email": email, "password": hashed,
            "role": role, "blocked": False, "created_at": now(),
        })
    sign_in(uid, role)
    return jsonify({"msg": "Account created", "role": role})


def password_matches(user, password):
    saved = user.get("password", "")
    if saved.startswith(("scrypt:", "pbkdf2:")):
        return check_password_hash(saved, password)
    # Accounts made by the first version stored the password itself: hash it now.
    if hmac.compare_digest(saved.encode(), password.encode()):
        store.update("users", {"_id": user["_id"]}, {"password": generate_password_hash(password)})
        return True
    return False


MAX_FAILS, LOCK_SECONDS = 10, 300
failed_logins = {}  # email -> [number of failures, time of the last one]


def too_many_failures(email):
    for key, (_, last) in list(failed_logins.items()):
        if time.time() - last > LOCK_SECONDS:
            failed_logins.pop(key, None)
    return failed_logins.get(email, [0])[0] >= MAX_FAILS


def login_failed(email):
    count = failed_logins.get(email, [0])[0]
    failed_logins[email] = [count + 1, time.time()]
    abort(401, "Email or password is incorrect.")


@app.post("/login")
def login():
    data = body()
    typed = text(data, "email", "Email")
    password = data.get("password")
    if not isinstance(password, str) or not password:
        abort(400, "Password is required.")
    email = typed.lower()
    if too_many_failures(email):
        abort(429, "Too many wrong passwords. Try again in 5 minutes.")

    if email == ADMIN_EMAIL:
        if hmac.compare_digest(password.encode(), ADMIN_PASSWORD.encode()):
            failed_logins.pop(email, None)
            sign_in("admin", "admin")
            return jsonify({"role": "admin"})
        login_failed(email)

    user = store.one("users", email=email) or store.one("users", email=typed)
    if not user or not password_matches(user, password):
        login_failed(email)
    failed_logins.pop(email, None)
    if user.get("blocked"):
        abort(403, "This account has been blocked. Contact the admin.")
    sign_in(user["_id"], user["role"])
    return jsonify({"role": user["role"]})


@app.post("/logout")
def logout():
    session.clear()
    return redirect("/")


# ---------------- REQUESTS ----------------

@app.post("/request")
@api_for("user")
def create_request(user):
    form = request.form
    doc = {
        "user_id": user["_id"],
        "requester": user["name"],
        "patient": text(form, "patient", "Patient name", 80),
        "blood_group": choice(form, "blood_group", "blood group", BLOOD_GROUPS),
        "urgency": choice(form, "urgency", "urgency", URGENCY),
        "hospital": text(form, "hospital", "Hospital"),
        "area": text(form, "area", "Area", 80),
        "city": text(form, "city", "City", 80),
        "phone": phone(form),
    }
    units = form.get("units", "")
    if not re.fullmatch(r"[0-9]{1,2}", units) or not 1 <= int(units) <= 10:
        abort(400, "Units must be between 1 and 10.")

    file = request.files.get("proof")
    if not file or not file.filename:
        abort(400, "Attach a proof document.")
    extension = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if extension not in ALLOWED_PROOF:
        abort(400, "Proof must be a PDF, PNG, JPG or WEBP file.")
    # A random prefix stops two people's files from overwriting each other.
    filename = f"{uuid.uuid4().hex[:12]}_{secure_filename(file.filename)[-80:]}"
    store.save_file(filename, file.read())

    store.insert("requests", {
        **doc, "units": int(units), "proof": filename, "status": PENDING,
        "donor": None, "donor_id": None, "donor_phone": None, "note": "",
        "created_at": now(), "updated_at": now(),
    })
    return jsonify({"msg": "Request sent. The admin will check it now."})


def busy_donors():
    return {r.get("donor_id") for r in store.find("requests", status=ASSIGNED)}


def free_donors():
    """Donors who are available, not blocked and not already on a request."""
    busy = busy_donors()
    blocked = {u["_id"] for u in store.find("users", blocked=True)}
    return [d for d in store.find("donors")
            if d.get("available", True) and d["_id"] not in busy
            and d.get("user_id") not in blocked]


def rank_matches(req, donors):
    """Compatible donors: same city first, then the exact blood group."""
    found = [{
        "_id": d["_id"], "name": d["name"], "blood_group": group(d["blood_group"]),
        "area": d.get("area", ""), "city": d.get("city", ""), "phone": d.get("phone", ""),
        "same_city": same(d.get("city"), req.get("city")),
    } for d in donors if can_give(d.get("blood_group"), req.get("blood_group"))]
    return sorted(found, key=lambda d: (
        not d["same_city"], d["blood_group"] != group(req["blood_group"]),
        not same(d["area"], req.get("area"))))


@app.get("/requests")
@api_for("user", "donor", "admin")
def get_requests(user):
    if user["role"] == "user":
        found = store.find("requests", user_id=user["_id"])
    elif user["role"] == "admin":
        found = store.find("requests")
        donors = free_donors()
        for r in found:
            if r["status"] == APPROVED:
                r["matches"] = rank_matches(r, donors)
    else:
        donor = store.one("donors", user_id=user["_id"])
        if not donor:
            return jsonify([])
        found = store.find("requests", donor_id=donor["_id"])
        if donor.get("available", True):
            for r in store.find("requests", status=APPROVED):
                if same(r.get("city"), donor["city"]) and can_give(donor["blood_group"], r.get("blood_group")):
                    # Contact details stay private until the donor accepts.
                    for key in ("phone", "patient", "proof", "user_id", "requester"):
                        r.pop(key, None)
                    found.append(r)
        for r in found:
            r.pop("proof", None)
    order = {"Critical": 0, "Urgent": 1}
    found.sort(key=lambda r: r.get("created_at", ""), reverse=True)
    if user["role"] != "user":
        found.sort(key=lambda r: order.get(r.get("urgency"), 2))
    return jsonify(found)


def move(request_id, allowed, changes, **extra):
    """Change a request only if it is still in one of the allowed states.

    The state check and the change happen together, so two people acting at the
    same moment can't both succeed.
    """
    if not isinstance(request_id, str):
        abort(400, "Request id is missing.")
    where = {"_id": request_id, "status": allowed, **extra}
    if not store.update("requests", where, {**changes, "updated_at": now()}):
        abort(409, "This request has already changed. The list has been refreshed.")


NO_DONOR = {"donor": None, "donor_id": None, "donor_phone": None}


@app.post("/complete")
@api_for("user", "admin")
def complete(user):
    owner = {} if user["role"] == "admin" else {"user_id": user["_id"]}
    move(body().get("id"), [ASSIGNED], {"status": COMPLETED}, **owner)
    return jsonify({"msg": "Marked as completed"})


@app.post("/cancel")
@api_for("user")
def cancel(user):
    move(body().get("id"), [PENDING, APPROVED, ASSIGNED], {"status": CANCELLED}, user_id=user["_id"])
    return jsonify({"msg": "Request cancelled"})


@app.get("/uploads/<filename>")
@api_for("user", "admin")
def uploaded_file(user, filename):
    owner = {} if user["role"] == "admin" else {"user_id": user["_id"]}
    if not store.one("requests", proof=filename, **owner):
        abort(404, "That file was not found.")
    data = store.read_file(filename)
    if data is None:  # files saved by an earlier version are still in the folder
        return send_from_directory(UPLOAD_FOLDER, filename)
    kind = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    return send_file(io.BytesIO(data), mimetype=kind, download_name=filename)


# ---------------- DONOR ----------------

@app.get("/donor/me")
@api_for("donor")
def donor_me(user):
    return jsonify(store.one("donors", user_id=user["_id"]))


@app.post("/donor/register")
@api_for("donor")
def donor_register(user):
    data = body()
    profile = {
        "name": text(data, "name", "Name", 80),
        "blood_group": choice(data, "blood_group", "blood group", BLOOD_GROUPS),
        "area": text(data, "area", "Area", 80),
        "city": text(data, "city", "City", 80),
        "phone": phone(data),
    }
    with write_lock:
        if not store.update("donors", {"user_id": user["_id"]}, profile):
            store.insert("donors", {**profile, "user_id": user["_id"],
                                    "available": True, "created_at": now()})
    return jsonify({"msg": "Donor profile saved"})


@app.post("/donor/availability")
@api_for("donor")
def donor_availability(user):
    available = body().get("available") is True
    if not store.update("donors", {"user_id": user["_id"]}, {"available": available}):
        abort(400, "Save your donor profile first.")
    return jsonify({"msg": "You will see new requests" if available else "You are paused"})


def give_to(request_id, donor):
    with write_lock:
        req = store.one("requests", _id=request_id) if isinstance(request_id, str) else None
        if not req:
            abort(404, "That request was not found.")
        if not can_give(donor["blood_group"], req["blood_group"]):
            abort(400, f"{donor['blood_group']} blood can't be given to a {req['blood_group']} patient.")
        if donor["_id"] in busy_donors():
            abort(409, "This donor is already helping with another request.")
        move(request_id, [APPROVED], {
            "status": ASSIGNED, "donor": donor["name"],
            "donor_id": donor["_id"], "donor_phone": donor.get("phone"),
        })


@app.post("/accept")
@api_for("donor")
def accept(user):
    donor = store.one("donors", user_id=user["_id"])
    if not donor:
        abort(400, "Save your donor profile first.")
    give_to(body().get("id"), donor)
    return jsonify({"msg": "Accepted. Please call the family now."})


@app.post("/withdraw")
@api_for("donor")
def withdraw(user):
    donor = store.one("donors", user_id=user["_id"])
    if not donor:
        abort(400, "Save your donor profile first.")
    move(body().get("id"), [ASSIGNED], {"status": APPROVED, **NO_DONOR}, donor_id=donor["_id"])
    return jsonify({"msg": "Released. Other donors can now accept it."})


# ---------------- ADMIN ----------------

@app.post("/approve")
@api_for("admin")
def approve(user):
    move(body().get("id"), [PENDING], {"status": APPROVED})
    return jsonify({"msg": "Approved. Matching donors can see it now."})


@app.post("/reject")
@api_for("admin")
def reject(user):
    data = body()
    move(data.get("id"), [PENDING, APPROVED],
         {"status": REJECTED, "note": text(data, "note", "Reason", 200)})
    return jsonify({"msg": "Request rejected"})


@app.post("/assign")
@api_for("admin")
def assign(user):
    data = body()
    donor_id = data.get("donor_id")
    donor = next((d for d in free_donors() if d["_id"] == donor_id), None)
    if not donor:
        abort(409, "That donor is no longer available. Choose another.")
    give_to(data.get("id"), donor)
    return jsonify({"msg": f"{donor['name']} assigned"})


@app.get("/donors")
@api_for("admin")
def get_donors(user):
    busy = busy_donors()
    donors = store.find("donors")
    for d in donors:
        d["busy"] = d["_id"] in busy
    return jsonify(donors)


@app.get("/users")
@api_for("admin")
def users(user):
    found = store.find("users")
    for u in found:
        u.pop("password", None)
    return jsonify(found)


@app.post("/users/block")
@api_for("admin")
def block_user(user):
    data = body()
    blocked = data.get("blocked") is True
    if not isinstance(data.get("id"), str) or not store.update("users", {"_id": data["id"]}, {"blocked": blocked}):
        abort(404, "That account was not found.")
    return jsonify({"msg": "Account blocked" if blocked else "Account unblocked"})


# ---------------- RUN ----------------

if __name__ == "__main__":
    print(f"\n  Storage: {store.name}")
    if ADMIN_PASSWORD == "admin123":
        print("  Admin is using the default password. Set ADMIN_PASSWORD before sharing this app.")
    print("  Open http://127.0.0.1:5000\n")
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1", use_reloader=False)
