"""Lead Management & Follow-up System. Mounted at /crm by the main app.py."""
import csv, io, os, re, secrets, sqlite3
from datetime import datetime, timedelta
from functools import wraps
from flask import Flask, g, render_template, request, redirect, url_for, session, flash, abort, jsonify
from werkzeug.security import generate_password_hash, check_password_hash

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.environ.get("CRM_DB", os.path.join(BASE, "crm.db"))
app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024
# Own cookie, so CRM login and Placement Portal login do not overwrite each other.
app.config["SESSION_COOKIE_NAME"] = "crm_session"

# Pipeline. The last three stages are reached only through the admission screens.
OPEN_STAGES = ["New Enquiry", "Contacted", "Interested", "Demo Scheduled", "Follow-up"]
ADMITTED = ["Admission Confirmed", "Fees Paid", "Student Enrolled"]
LOST = "Not Interested"
STAGES = OPEN_STAGES + ADMITTED + [LOST]
SOURCES = ["Walk-in", "Inbound Call", "Website", "Meta Ads", "Reference", "Bulk Upload"]
MODES = ["Phone Call", "WhatsApp", "Email", "Visit", "Demo"]
FU_STATUS = ["Pending", "Completed", "Rescheduled", "Cancelled"]


class Invalid(Exception):
    """A rule was broken; the message is safe to show to the user."""


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# ---------------- database ----------------
def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db


@app.teardown_appcontext
def close_db(_):
    conn = g.pop("db", None)
    if conn:
        conn.close()


def q(sql, args=()):
    return db().execute(sql, args).fetchall()


def one(sql, args=()):
    return db().execute(sql, args).fetchone()


def run(sql, args=()):
    return db().execute(sql, args).lastrowid


def init_db():
    with app.app_context():
        with open(os.path.join(BASE, "schema.sql"), encoding="utf-8") as f:
            db().executescript(f.read())
        if not one("SELECT 1 FROM users"):
            # Demo logins. Change these before real use.
            for name, username, role in [("Admin", "admin", "admin"), ("Manager", "manager", "manager"),
                                         ("Aditya", "aditya", "counsellor"), ("Sneha", "sneha", "counsellor"),
                                         ("Telecaller", "telecaller", "telecaller")]:
                run("INSERT INTO users(name,username,password,role) VALUES(?,?,?,?)",
                    (name, username, generate_password_hash(username + "123"), role))
        db().commit()


# ---------------- login, roles, safety ----------------
def is_manager():
    return session.get("role") in ("admin", "manager")


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "uid" not in session:
            if request.path.startswith("/api/"):
                return jsonify(error="Login required"), 401
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def manager_only(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if not is_manager():
            abort(403)
        return view(*args, **kwargs)
    return wrapped


@app.before_request
def csrf_check():
    if request.method == "POST" and not request.is_json:
        if not session.get("csrf") or request.form.get("csrf") != session["csrf"]:
            abort(400, "Form expired. Go back, refresh the page and try again.")


@app.context_processor
def helpers():
    def csrf():
        session.setdefault("csrf", secrets.token_hex(16))
        return session["csrf"]
    count = len(notifications()) if "uid" in session else 0
    return dict(csrf=csrf, STAGES=STAGES, OPEN_STAGES=OPEN_STAGES, SOURCES=SOURCES, MODES=MODES,
                FU_STATUS=FU_STATUS, is_manager=is_manager, alert_count=count)


@app.template_filter("dt")
def nice_date(value):
    if not value:
        return "-"
    d = datetime.fromisoformat(value)
    return d.strftime("%d %b %Y" if len(value) == 10 else "%d %b %Y, %I:%M %p")


@app.errorhandler(Invalid)
def on_invalid(error):
    db().rollback()
    if request.path.startswith("/api/"):
        return jsonify(error=str(error)), 400
    flash(str(error), "danger")
    return redirect(request.referrer or url_for("dashboard"))


def scope(alias="l"):
    """Counsellors and telecallers see only the leads assigned to them."""
    if is_manager():
        return "1=1", []
    return f"{alias}.assigned_to=?", [session["uid"]]


def get_lead(lead_id):
    where, args = scope()
    lead = one(f"SELECT l.*, u.name AS counsellor FROM leads l LEFT JOIN users u ON u.id=l.assigned_to "
               f"WHERE l.id=? AND {where}", [lead_id] + args)
    if not lead:
        abort(404)
    return lead


# ---------------- business rules ----------------
def log(lead_id, action):
    run("INSERT INTO activity_log(lead_id,action,user_id,created_at) VALUES(?,?,?,?)",
        (lead_id, action, session.get("uid"), now()))


def clean_mobile(value):
    digits = re.sub(r"\D", "", str(value or ""))
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) != 10:
        raise Invalid("Enter a valid 10 digit mobile number.")
    return digits


def next_counsellor():
    """Round robin: the available counsellor who was given a lead longest ago."""
    row = one("""SELECT u.id FROM users u WHERE u.role='counsellor' AND u.available=1
                 ORDER BY COALESCE((SELECT MAX(a.id) FROM activity_log a JOIN leads l ON l.id=a.lead_id
                          WHERE a.action='Assigned to ' || u.name), 0), u.id LIMIT 1""")
    return row["id"] if row else None


def assign(lead_id, user_id):
    user = one("SELECT * FROM users WHERE id=? AND role IN ('counsellor','telecaller') AND available=1", (user_id,))
    if not user:
        raise Invalid("Choose an available counsellor or telecaller.")
    run("UPDATE leads SET assigned_to=?, updated_at=? WHERE id=?", (user_id, now(), lead_id))
    log(lead_id, "Assigned to " + user["name"])


def create_lead(data, default_source="Walk-in"):
    """Returns (lead_id, is_new). A repeat mobile number is merged into the old lead."""
    field = lambda k: str(data.get(k) or "").strip()
    name, mobile = field("name"), clean_mobile(data.get("mobile"))
    source = field("source") or default_source
    if not name:
        raise Invalid("Name is required.")
    old = one("SELECT id FROM leads WHERE mobile=?", (mobile,))
    if old:
        lead_id, is_new = old["id"], False
        run("UPDATE leads SET email=COALESCE(NULLIF(email,''),?), city=COALESCE(NULLIF(city,''),?), "
            "course=COALESCE(NULLIF(course,''),?), updated_at=? WHERE id=?",
            (field("email"), field("city"), field("course"), now(), lead_id))
        log(lead_id, "Repeat enquiry merged (" + source + ")")
    else:
        is_new = True
        lead_id = run("INSERT INTO leads(name,mobile,email,course,city,source,created_at,updated_at) "
                      "VALUES(?,?,?,?,?,?,?,?)",
                      (name, mobile, field("email"), field("course"), field("city"), source, now(), now()))
        log(lead_id, "Enquiry created (" + source + ")")
        # A counsellor or telecaller who adds a lead keeps it; otherwise round robin.
        owner = session.get("uid") if session.get("role") in ("counsellor", "telecaller") else next_counsellor()
        if owner:
            assign(lead_id, owner)
    run("INSERT INTO enquiries(lead_id,course,source,note,created_at) VALUES(?,?,?,?,?)",
        (lead_id, field("course"), source, field("note"), now()))
    return lead_id, is_new


def set_status(lead, status, reason=""):
    if status not in OPEN_STAGES + [LOST]:
        raise Invalid("Admission stages are set from the admission form.")
    if lead["status"] in ADMITTED:
        raise Invalid("This student is already admitted.")
    if status == LOST and not reason.strip():
        raise Invalid("Give a reason for 'Not Interested'.")
    run("UPDATE leads SET status=?, lost_reason=?, updated_at=? WHERE id=?",
        (status, reason.strip() if status == LOST else None, now(), lead["id"]))
    log(lead["id"], f"Status changed: {lead['status']} -> {status}" + (f" ({reason.strip()})" if status == LOST else ""))


def add_followup(lead, data):
    try:
        due = datetime.fromisoformat(str(data.get("due_at") or "")).replace(tzinfo=None)
    except ValueError:
        raise Invalid("Choose the follow-up date and time.")
    mode = data.get("mode")
    if mode not in MODES:
        raise Invalid("Choose a valid follow-up mode.")
    run("INSERT INTO followups(lead_id,due_at,mode,remarks,created_by,created_at) VALUES(?,?,?,?,?,?)",
        (lead["id"], due.strftime("%Y-%m-%d %H:%M:%S"), mode, str(data.get("remarks") or "").strip(),
         session["uid"], now()))
    log(lead["id"], f"{'Demo' if mode == 'Demo' else 'Follow-up'} scheduled for {due:%d %b %I:%M %p}")
    if mode == "Demo" and lead["status"] in OPEN_STAGES:
        set_status(lead, "Demo Scheduled")


def notifications():
    where, args = scope()
    t = datetime.now()
    soon = (t + timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
    items = []
    for f in q(f"SELECT f.*, l.name, l.course FROM followups f JOIN leads l ON l.id=f.lead_id "
               f"WHERE f.status='Pending' AND f.due_at<=? AND {where} ORDER BY f.due_at", [soon] + args):
        late = f["due_at"] < now()
        kind = "Overdue follow-up" if late else ("Demo reminder" if f["mode"] == "Demo" else "Upcoming follow-up")
        items.append(dict(kind=kind, lead_id=f["lead_id"], when=f["due_at"],
                          text=f"{f['mode']} with {f['name']} regarding {f['course'] or 'admission'}"))
    for l in q(f"SELECT l.* FROM leads l WHERE l.documents_pending=1 AND l.status!=? AND {where}", [LOST] + args):
        items.append(dict(kind="Documents pending", lead_id=l["id"], when=None, text=f"Collect documents from {l['name']}"))
    for a in q(f"SELECT a.*, l.name FROM admissions a JOIN leads l ON l.id=a.lead_id WHERE a.paid<a.fees AND {where}", args):
        items.append(dict(kind="Fee payment", lead_id=a["lead_id"], when=None,
                          text=f"{a['name']} has Rs {a['fees'] - a['paid']:,.0f} pending"))
    return items


def dashboard_data():
    where, args = scope()
    today = datetime.now().strftime("%Y-%m-%d")
    count = lambda sql, extra=(): one(sql, list(extra) + args)[0]
    fu = f"SELECT COUNT(*) FROM followups f JOIN leads l ON l.id=f.lead_id WHERE {{}} AND {where}"
    marks = ",".join("?" * len(OPEN_STAGES))
    return {
        "total_leads": count(f"SELECT COUNT(*) FROM leads l WHERE {where}"),
        "todays_enquiries": count(f"SELECT COUNT(*) FROM leads l WHERE substr(l.created_at,1,10)=? AND {where}", [today]),
        "todays_followups": count(fu.format("f.status='Pending' AND substr(f.due_at,1,10)=?"), [today]),
        "missed_followups": count(fu.format("f.status='Pending' AND f.due_at<?"), [now()]),
        "pending_leads": count(f"SELECT COUNT(*) FROM leads l WHERE l.status IN ({marks}) AND {where}", OPEN_STAGES),
        "admissions_done": count(f"SELECT COUNT(*) FROM admissions a JOIN leads l ON l.id=a.lead_id WHERE {where}"),
        "calls_made": count(fu.format("f.status='Completed' AND f.mode='Phone Call'")),
    }


def search_leads(params):
    where, args = scope()
    sql = [where]
    for key, column in [("name", "l.name"), ("mobile", "l.mobile"), ("course", "l.course"), ("city", "l.city")]:
        if params.get(key):
            sql.append(f"{column} LIKE ?")
            args.append(f"%{params[key].strip()}%")
    for key, column in [("status", "l.status"), ("source", "l.source"), ("counsellor", "l.assigned_to")]:
        if params.get(key):
            sql.append(f"{column}=?")
            args.append(params[key])
    if params.get("from"):
        sql.append("substr(l.created_at,1,10)>=?")
        args.append(params["from"])
    if params.get("to"):
        sql.append("substr(l.created_at,1,10)<=?")
        args.append(params["to"])
    # Admitted students move to the Students module unless a status is asked for.
    if not params.get("status"):
        sql.append("l.status NOT IN (?,?,?)")
        args += ADMITTED
    return q("SELECT l.*, u.name AS counsellor FROM leads l LEFT JOIN users u ON u.id=l.assigned_to WHERE "
             + " AND ".join(sql) + " ORDER BY l.updated_at DESC, l.id DESC", args)


def staff():
    return q("SELECT * FROM users WHERE role IN ('counsellor','telecaller') ORDER BY name")


# ---------------- pages ----------------
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user = one("SELECT * FROM users WHERE username=?", (request.form.get("username", "").strip(),))
        if user and check_password_hash(user["password"], request.form.get("password", "")):
            session.clear()
            session.update(uid=user["id"], role=user["role"], name=user["name"])
            return redirect(url_for("dashboard"))
        flash("Invalid username or password.", "danger")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/")
@login_required
def dashboard():
    where, args = scope()
    today_end = datetime.now().strftime("%Y-%m-%d 23:59:59")
    due = q(f"SELECT f.*, l.name, l.mobile, l.course FROM followups f JOIN leads l ON l.id=f.lead_id "
            f"WHERE f.status='Pending' AND f.due_at<=? AND {where} ORDER BY f.due_at", [today_end] + args)
    stages = {r["status"]: r["n"] for r in q(f"SELECT status, COUNT(*) n FROM leads l WHERE {where} GROUP BY status", args)}
    return render_template("dashboard.html", d=dashboard_data(), due=due, stages=stages, now=now())


@app.route("/leads")
@login_required
def leads():
    return render_template("leads.html", leads=search_leads(request.args), staff=staff())


@app.route("/leads/new", methods=["GET", "POST"])
@login_required
def new_lead():
    if request.method == "POST":
        lead_id, is_new = create_lead(request.form)
        db().commit()
        flash("Lead created." if is_new else "This mobile number already exists. Enquiry added to its history.",
              "success" if is_new else "warning")
        where, args = scope()
        if one(f"SELECT 1 FROM leads l WHERE l.id=? AND {where}", [lead_id] + args):
            return redirect(url_for("lead", lead_id=lead_id))
        return redirect(url_for("leads"))
    return render_template("new_lead.html")


@app.route("/leads/upload", methods=["GET", "POST"])
@manager_only
def upload():
    result = None
    if request.method == "POST":
        file = request.files.get("file")
        if not file or not file.filename.lower().endswith(".csv"):
            raise Invalid("Choose a .csv file (in Excel: Save As > CSV).")
        try:
            rows = csv.DictReader(io.StringIO(file.read().decode("utf-8-sig")))
            result = {"total": 0, "added": 0, "duplicate": 0, "errors": []}
            for number, row in enumerate(rows, start=2):
                row = {str(k).strip().lower(): v for k, v in row.items() if k}
                result["total"] += 1
                try:
                    mobile = clean_mobile(row.get("mobile"))
                    if one("SELECT 1 FROM leads WHERE mobile=?", (mobile,)):
                        result["duplicate"] += 1
                        continue
                    create_lead(row, "Bulk Upload")
                    result["added"] += 1
                except Invalid as error:
                    result["errors"].append(f"Row {number}: {error}")
        except (UnicodeDecodeError, csv.Error):
            raise Invalid("Could not read the file. Save it as 'CSV UTF-8' and try again.")
        db().commit()
    return render_template("upload.html", result=result)


@app.route("/leads/<int:lead_id>")
@login_required
def lead(lead_id):
    row = get_lead(lead_id)
    return render_template(
        "lead.html", lead=row, staff=staff(), now=now(),
        followups=q("SELECT * FROM followups WHERE lead_id=? ORDER BY due_at DESC", (lead_id,)),
        enquiries=q("SELECT * FROM enquiries WHERE lead_id=? ORDER BY id DESC", (lead_id,)),
        activity=q("SELECT a.*, u.name FROM activity_log a LEFT JOIN users u ON u.id=a.user_id "
                   "WHERE lead_id=? ORDER BY a.id DESC", (lead_id,)),
        admission=one("SELECT * FROM admissions WHERE lead_id=?", (lead_id,)))


@app.post("/leads/<int:lead_id>/status")
@login_required
def lead_status(lead_id):
    set_status(get_lead(lead_id), request.form.get("status"), request.form.get("reason", ""))
    db().commit()
    flash("Status updated.", "success")
    return redirect(url_for("lead", lead_id=lead_id))


@app.post("/leads/<int:lead_id>/assign")
@manager_only
def lead_assign(lead_id):
    get_lead(lead_id)
    assign(lead_id, request.form.get("user_id"))
    db().commit()
    flash("Lead assigned.", "success")
    return redirect(url_for("lead", lead_id=lead_id))


@app.post("/leads/<int:lead_id>/documents")
@login_required
def lead_documents(lead_id):
    row = get_lead(lead_id)
    pending = 0 if row["documents_pending"] else 1
    run("UPDATE leads SET documents_pending=?, updated_at=? WHERE id=?", (pending, now(), lead_id))
    log(lead_id, "Documents marked pending" if pending else "Documents received")
    db().commit()
    return redirect(url_for("lead", lead_id=lead_id))


@app.post("/leads/<int:lead_id>/followups")
@login_required
def lead_followup(lead_id):
    add_followup(get_lead(lead_id), request.form)
    db().commit()
    flash("Follow-up scheduled.", "success")
    return redirect(url_for("lead", lead_id=lead_id))


@app.post("/followups/<int:followup_id>")
@login_required
def update_followup(followup_id):
    f = one("SELECT * FROM followups WHERE id=?", (followup_id,)) or abort(404)
    get_lead(f["lead_id"])
    status = request.form.get("status")
    remarks = request.form.get("remarks", "").strip()
    if f["status"] != "Pending" or status not in FU_STATUS[1:]:
        raise Invalid("Only a pending follow-up can be updated.")
    if status == "Completed" and not remarks:
        raise Invalid("Add a remark about the conversation.")
    if status == "Rescheduled" and not request.form.get("due_at"):
        raise Invalid("Choose the new date and time.")
    run("UPDATE followups SET status=?, remarks=?, completed_at=?, completed_by=? WHERE id=?",
        (status, remarks or f["remarks"], now(), session["uid"], followup_id))
    log(f["lead_id"], f"{f['mode']} {status.lower()}" + (f": {remarks}" if remarks else ""))
    lead_row = get_lead(f["lead_id"])
    if status == "Completed" and lead_row["status"] == "New Enquiry":
        set_status(lead_row, "Contacted")
        lead_row = get_lead(f["lead_id"])
    if request.form.get("due_at") and status in ("Completed", "Rescheduled"):
        add_followup(lead_row, {"due_at": request.form["due_at"], "mode": f["mode"], "remarks": ""})
    db().commit()
    flash("Follow-up updated.", "success")
    return redirect(url_for("lead", lead_id=f["lead_id"]))


@app.post("/leads/<int:lead_id>/admit")
@login_required
def admit(lead_id):
    row = get_lead(lead_id)
    if session["role"] == "telecaller":
        abort(403)
    if row["status"] in ADMITTED + [LOST]:
        raise Invalid("This lead cannot be admitted in its current status.")
    course, batch = request.form.get("course", "").strip(), request.form.get("batch", "").strip()
    try:
        fees, paid = float(request.form.get("fees", "")), float(request.form.get("paid") or 0)
    except ValueError:
        raise Invalid("Fees must be a number.")
    if not course or not batch or not (0 < fees < 1e8) or not (0 <= paid <= fees):
        raise Invalid("Course, batch and fees are required. Paid cannot exceed fees.")
    admission_id = run("INSERT INTO admissions(lead_id,course,batch,fees,paid,admission_date) VALUES(?,?,?,?,?,?)",
                       (lead_id, course, batch, fees, paid, now()[:10]))
    year = now()[:4]
    run("UPDATE admissions SET admission_no=?, student_id=? WHERE id=?",
        (f"ADM{year}{admission_id:04d}", f"STU{year}{admission_id:04d}", admission_id))
    status = "Fees Paid" if paid == fees else "Admission Confirmed"
    run("UPDATE leads SET status=?, course=?, updated_at=? WHERE id=?", (status, course, now(), lead_id))
    run("UPDATE followups SET status='Cancelled' WHERE lead_id=? AND status='Pending'", (lead_id,))
    log(lead_id, f"Admission confirmed: {course}, batch {batch}")
    db().commit()
    flash("Admission confirmed. The student is now in the Students module.", "success")
    return redirect(url_for("lead", lead_id=lead_id))


@app.post("/leads/<int:lead_id>/payment")
@login_required
def payment(lead_id):
    get_lead(lead_id)
    if session["role"] == "telecaller":
        abort(403)
    a = one("SELECT * FROM admissions WHERE lead_id=?", (lead_id,)) or abort(404)
    try:
        amount = float(request.form.get("amount", ""))
    except ValueError:
        raise Invalid("Enter the amount received.")
    if not 0 < amount <= a["fees"] - a["paid"]:
        raise Invalid("Amount must be more than 0 and not more than the pending fees.")
    run("UPDATE admissions SET paid=paid+? WHERE id=?", (amount, a["id"]))
    log(lead_id, f"Payment received: Rs {amount:,.0f}")
    if a["paid"] + amount >= a["fees"]:
        run("UPDATE leads SET status='Fees Paid', updated_at=? WHERE id=?", (now(), lead_id))
        log(lead_id, "Status changed: Fees Paid")
    db().commit()
    flash("Payment saved.", "success")
    return redirect(url_for("lead", lead_id=lead_id))


@app.post("/leads/<int:lead_id>/enrol")
@manager_only
def enrol(lead_id):
    if get_lead(lead_id)["status"] != "Fees Paid":
        raise Invalid("Fees must be fully paid before enrolment.")
    run("UPDATE leads SET status='Student Enrolled', updated_at=? WHERE id=?", (now(), lead_id))
    log(lead_id, "Status changed: Student Enrolled")
    db().commit()
    flash("Student enrolled.", "success")
    return redirect(url_for("lead", lead_id=lead_id))


@app.route("/students")
@login_required
def students():
    where, args = scope()
    rows = q(f"SELECT a.*, l.name, l.mobile, l.status FROM admissions a JOIN leads l ON l.id=a.lead_id "
             f"WHERE {where} ORDER BY a.id DESC", args)
    return render_template("students.html", rows=rows)


@app.route("/notifications")
@login_required
def alerts():
    return render_template("notifications.html", items=notifications())


@app.route("/reports")
@manager_only
def reports():
    admitted = "SUM(CASE WHEN a.id IS NOT NULL THEN 1 ELSE 0 END)"
    group = lambda column: q(f"SELECT COALESCE(NULLIF({column},''),'Not given') label, COUNT(*) leads, {admitted} admissions "
                             f"FROM leads l LEFT JOIN admissions a ON a.lead_id=l.id GROUP BY 1 ORDER BY 2 DESC")
    total = one("SELECT COUNT(*) FROM leads")[0]
    done = one("SELECT COUNT(*) FROM admissions")[0]
    return render_template(
        "reports.html", total=total, done=done, rate=round(done * 100 / total, 1) if total else 0,
        pending=one("SELECT COUNT(*) FROM followups WHERE status='Pending'")[0],
        lost=q("SELECT * FROM leads WHERE status=? ORDER BY updated_at DESC", (LOST,)),
        daily=q("SELECT substr(created_at,1,10) day, COUNT(*) n FROM enquiries GROUP BY 1 ORDER BY 1 DESC LIMIT 14"),
        source=group("l.source"), course=group("l.course"),
        performance=q(f"""SELECT u.name label, COUNT(l.id) leads, {admitted} admissions,
                         (SELECT COUNT(*) FROM followups f WHERE f.completed_by=u.id AND f.status='Completed' AND f.mode='Phone Call') calls
                         FROM users u LEFT JOIN leads l ON l.assigned_to=u.id LEFT JOIN admissions a ON a.lead_id=l.id
                         WHERE u.role IN ('counsellor','telecaller') GROUP BY u.id ORDER BY 3 DESC, 2 DESC"""))


@app.route("/team", methods=["GET", "POST"])
@manager_only
def team():
    if request.method == "POST":
        uid = request.form.get("user_id")
        user = one("SELECT * FROM users WHERE id=? AND role IN ('counsellor','telecaller')", (uid,)) or abort(404)
        run("UPDATE users SET available=? WHERE id=?", (0 if user["available"] else 1, uid))
        moved = 0
        if user["available"]:  # now unavailable: share the open leads among counsellors
            marks = ",".join("?" * len(OPEN_STAGES))
            for row in q(f"SELECT id FROM leads WHERE assigned_to=? AND status IN ({marks})", [uid] + OPEN_STAGES):
                target = next_counsellor()
                if target:
                    assign(row["id"], target)
                    moved += 1
        db().commit()
        flash(f"Availability updated. {moved} lead(s) reassigned.", "success")
        return redirect(url_for("team"))
    return render_template("team.html", staff=staff())


# ---------------- REST API (log in first) ----------------
def body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise Invalid("Send a JSON object.")
    return data


@app.post("/api/login")
def api_login():
    data = body()
    user = one("SELECT * FROM users WHERE username=?", (str(data.get("username", "")),))
    if not user or not check_password_hash(user["password"], str(data.get("password", ""))):
        return jsonify(error="Invalid username or password"), 401
    session.clear()
    session.update(uid=user["id"], role=user["role"], name=user["name"])
    return jsonify(name=user["name"], role=user["role"])


@app.post("/api/leads")
@login_required
def api_create_lead():
    lead_id, is_new = create_lead(body())
    db().commit()
    return jsonify(lead_id=lead_id, duplicate=not is_new), 201 if is_new else 200


@app.get("/api/leads")
@login_required
def api_search():
    return jsonify([dict(r) for r in search_leads(request.args)])


@app.patch("/api/leads/<int:lead_id>/status")
@login_required
def api_status(lead_id):
    data = body()
    set_status(get_lead(lead_id), data.get("status"), str(data.get("reason", "")))
    db().commit()
    return jsonify(ok=True)


@app.post("/api/leads/<int:lead_id>/followups")
@login_required
def api_followup(lead_id):
    add_followup(get_lead(lead_id), body())
    db().commit()
    return jsonify(ok=True), 201


@app.post("/api/leads/<int:lead_id>/assign")
@manager_only
def api_assign(lead_id):
    data = body()
    get_lead(lead_id)
    assign(lead_id, data.get("user_id") or next_counsellor())
    db().commit()
    return jsonify(ok=True)


@app.get("/api/dashboard")
@login_required
def api_dashboard():
    return jsonify(dashboard_data())


init_db()