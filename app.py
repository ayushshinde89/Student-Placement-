from flask import Flask, render_template, request, redirect, url_for, session, flash
from flask_mysqldb import MySQL
from werkzeug.utils import secure_filename
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.middleware.dispatcher import DispatcherMiddleware
from crm import app as crm_app
from functools import wraps
import os


# ==========================================================
# FLASK APP
# ==========================================================

app = Flask(__name__)

app.secret_key = "studentplacement"


# ==========================================================
# MYSQL CONFIGURATION
# ==========================================================

app.config["MYSQL_HOST"] = "127.0.0.1"
app.config["MYSQL_USER"] = "root"
app.config["MYSQL_PASSWORD"] = "ayush@123"
app.config["MYSQL_DB"] = "student_placement"
app.config["MYSQL_PORT"] = 3306


mysql = MySQL(app)

# Lead Management CRM, available at /crm
app.wsgi_app = DispatcherMiddleware(app.wsgi_app, {"/crm": crm_app})


# ==========================================================
# UPLOAD CONFIGURATION
# ==========================================================

UPLOAD_FOLDER = os.path.join(
    app.root_path,
    "static",
    "uploads"
)

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

# Maximum upload size = 10 MB
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

os.makedirs(
    UPLOAD_FOLDER,
    exist_ok=True
)


# ==========================================================
# ALLOWED RESUME
# ==========================================================

def allowed_resume(filename):

    if not filename:
        return False

    return filename.lower().endswith(".pdf")


# ==========================================================
# HOME
# ==========================================================

@app.route("/")
def home():

    return render_template("home.html")


# ==========================================================
# REGISTER
# ==========================================================

@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":

        registration_no = request.form.get(
            "registration_no", ""
        ).strip()

        first_name = request.form.get(
            "first_name", ""
        ).strip()

        last_name = request.form.get(
            "last_name", ""
        ).strip()

        email = request.form.get(
            "email", ""
        ).strip()

        password = request.form.get(
            "password", ""
        ).strip()

        phone = request.form.get(
            "phone", ""
        ).strip()

        branch = request.form.get(
            "branch", ""
        ).strip()

        cgpa = request.form.get(
            "cgpa", ""
        ).strip()

        skills = request.form.get(
            "skills", ""
        ).strip()

        resume = request.files.get("resume")


        # --------------------------------------------------
        # Required Validation
        # --------------------------------------------------

        if not registration_no:
            flash("Registration Number is required.", "danger")
            return render_template("register.html")

        if not first_name:
            flash("First Name is required.", "danger")
            return render_template("register.html")

        if not last_name:
            flash("Last Name is required.", "danger")
            return render_template("register.html")

        if not email:
            flash("Email is required.", "danger")
            return render_template("register.html")

        if not password:
            flash("Password is required.", "danger")
            return render_template("register.html")


        cur = mysql.connection.cursor()

        try:

            # --------------------------------------------------
            # Check Registration Number
            # --------------------------------------------------

            cur.execute(
                """
                SELECT id
                FROM students
                WHERE registration_no = %s
                """,
                (registration_no,)
            )

            if cur.fetchone():

                cur.close()

                flash("Registration Number already exists.", "danger")
                return render_template("register.html")


            # --------------------------------------------------
            # Check Email
            # --------------------------------------------------

            cur.execute(
                """
                SELECT id
                FROM students
                WHERE email = %s
                """,
                (email,)
            )

            if cur.fetchone():

                cur.close()

                flash("Email already registered.", "danger")
                return render_template("register.html")


            # --------------------------------------------------
            # Resume Upload
            # --------------------------------------------------

            filename = ""


            if resume and resume.filename:

                if not allowed_resume(resume.filename):

                    cur.close()

                    flash("Only PDF resume files are allowed.", "danger")
                    return render_template("register.html")


                clean_filename = secure_filename(
                    resume.filename
                )


                if not clean_filename:

                    cur.close()

                    flash("Invalid resume filename.", "danger")
                    return render_template("register.html")


                safe_email = secure_filename(email)

                filename = (
                    safe_email
                    + "_"
                    + clean_filename
                )


                file_path = os.path.join(
                    app.config["UPLOAD_FOLDER"],
                    filename
                )


                resume.save(file_path)


            # --------------------------------------------------
            # Insert Student
            # --------------------------------------------------

            cur.execute(
                """
                INSERT INTO students
                (
                    registration_no,
                    first_name,
                    last_name,
                    email,
                    password,
                    phone,
                    branch,
                    cgpa,
                    skills,
                    resume
                )
                VALUES
                (
                    %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s
                )
                """,
                (
                    registration_no,
                    first_name,
                    last_name,
                    email,
                    password,
                    phone,
                    branch,
                    cgpa if cgpa else None,
                    skills,
                    filename
                )
            )


            mysql.connection.commit()

            cur.close()


            flash(
                "Registration successful! Please login.",
                "success"
            )


            return redirect(
                url_for("login")
            )


        except Exception as error:

            mysql.connection.rollback()

            cur.close()

            flash(f"Registration error: {error}", "danger")
            return render_template("register.html")


    return render_template("register.html")


# ==========================================================
# LOGIN
# ==========================================================

@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        email = request.form.get(
            "email", ""
        ).strip()

        password = request.form.get(
            "password", ""
        ).strip()


        if not email or not password:

            flash("Email and Password are required.", "danger")
            return render_template("login.html")


        cur = mysql.connection.cursor()


        try:

            cur.execute(
                """
                SELECT *
                FROM students
                WHERE email = %s
                AND password = %s
                """,
                (
                    email,
                    password
                )
            )


            student = cur.fetchone()

            cur.close()


            if student:

                # Keep student, company and admin sessions mutually exclusive.
                session.clear()
                session["student_id"] = student[0]

                # Based on your existing students table
                session["student_name"] = student[2]


                return redirect(
                    url_for("dashboard")
                )


            flash("Invalid Email or Password.", "danger")
            return render_template("login.html")


        except Exception as error:

            cur.close()

            flash(f"Login error: {error}", "danger")
            return render_template("login.html")


    return render_template("login.html")


# ==========================================================
# DASHBOARD
# ==========================================================

@app.route("/dashboard")
def dashboard():

    if "student_id" not in session:

        return redirect(
            url_for("login")
        )


    student_id = session["student_id"]

    cur = mysql.connection.cursor()


    try:

        # --------------------------------------------------
        # Student Details
        # --------------------------------------------------

        cur.execute(
            """
            SELECT
                id,
                registration_no,
                first_name,
                last_name,
                email,
                phone,
                branch,
                cgpa,
                skills,
                resume,
                status
            FROM students
            WHERE id = %s
            """,
            (student_id,)
        )


        student = cur.fetchone()


        if not student:

            cur.close()

            session.clear()

            return redirect(
                url_for("login")
            )


        # --------------------------------------------------
        # Available Jobs
        # --------------------------------------------------

        cur.execute(
            """
            SELECT
                jobs.id,
                companies.company_name,
                jobs.job_title,
                jobs.job_type,
                jobs.package,
                jobs.eligibility_cgpa,
                jobs.required_skills,
                jobs.job_description,
                jobs.last_date,
                jobs.status
            FROM jobs
            INNER JOIN companies
                ON jobs.company_id = companies.id
            WHERE jobs.status = 'Open'
            ORDER BY jobs.id DESC
            """
        )


        jobs = cur.fetchall()


        # --------------------------------------------------
        # Company Count
        # --------------------------------------------------

        cur.execute(
            """
            SELECT COUNT(*)
            FROM companies
            """
        )

        company_result = cur.fetchone()

        company_count = (
            company_result[0]
            if company_result
            else 0
        )


        # --------------------------------------------------
        # Applied Count
        # --------------------------------------------------

        cur.execute(
            """
            SELECT COUNT(*)
            FROM applications
            WHERE student_id = %s
            """,
            (student_id,)
        )

        applied_result = cur.fetchone()

        applied_count = (
            applied_result[0]
            if applied_result
            else 0
        )


        # --------------------------------------------------
        # Selected Count
        # --------------------------------------------------

        cur.execute(
            """
            SELECT COUNT(*)
            FROM applications
            WHERE student_id = %s
            AND status = 'Selected'
            """,
            (student_id,)
        )

        selected_result = cur.fetchone()

        selected_count = (
            selected_result[0]
            if selected_result
            else 0
        )


        # --------------------------------------------------
        # Rejected Count
        # --------------------------------------------------

        cur.execute(
            """
            SELECT COUNT(*)
            FROM applications
            WHERE student_id = %s
            AND status = 'Rejected'
            """,
            (student_id,)
        )

        rejected_result = cur.fetchone()

        rejected_count = (
            rejected_result[0]
            if rejected_result
            else 0
        )


        cur.close()


        return render_template(
            "dashboard.html",

            student=student,

            student_name=student[2],

            email=student[4],

            branch=student[6],

            cgpa=student[7],

            skills=student[8],

            resume=student[9],

            status=student[10],

            jobs=jobs,

            company_count=company_count,

            applied_count=applied_count,

            selected_count=selected_count,

            rejected_count=rejected_count
        )


    except Exception as error:

        cur.close()

        return f"Dashboard error: {error}"


# ==========================================================
# PROFILE
# ==========================================================

@app.route("/profile")
def profile():

    if "student_id" not in session:

        return redirect(
            url_for("login")
        )


    cur = mysql.connection.cursor()


    try:

        cur.execute(
            """
            SELECT
                registration_no,
                first_name,
                last_name,
                email,
                phone,
                branch,
                cgpa,
                skills,
                resume,
                status
            FROM students
            WHERE id = %s
            """,
            (session["student_id"],)
        )


        row = cur.fetchone()

        cur.close()


        if not row:

            return redirect(
                url_for("dashboard")
            )


        student = {

            "registration_no": row[0],

            "first_name": row[1],

            "last_name": row[2],

            "email": row[3],

            "phone": row[4],

            "branch": row[5],

            "cgpa": row[6],

            "skills": row[7],

            "resume": row[8],

            "status": row[9]
        }


        return render_template(
            "profile.html",
            student=student
        )


    except Exception as error:

        cur.close()

        return f"Profile error: {error}"


# ==========================================================
# EDIT PROFILE
# ==========================================================

@app.route("/edit_profile", methods=["GET", "POST"])
def edit_profile():

    if "student_id" not in session:

        return redirect(
            url_for("login")
        )


    student_id = session["student_id"]

    cur = mysql.connection.cursor()


    # ======================================================
    # GET
    # ======================================================

    if request.method == "GET":

        try:

            cur.execute(
                """
                SELECT
                    id,
                    registration_no,
                    first_name,
                    last_name,
                    email,
                    phone,
                    branch,
                    cgpa,
                    skills,
                    resume
                FROM students
                WHERE id = %s
                """,
                (student_id,)
            )


            student = cur.fetchone()

            cur.close()


            if not student:

                flash(
                    "Student not found.",
                    "danger"
                )

                return redirect(
                    url_for("dashboard")
                )


            return render_template(
                "edit_profile.html",
                student=student
            )


        except Exception as error:

            cur.close()

            return f"Edit profile error: {error}"


    # ======================================================
    # POST
    # ======================================================

    first_name = request.form.get(
        "first_name", ""
    ).strip()

    last_name = request.form.get(
        "last_name", ""
    ).strip()

    email = request.form.get(
        "email", ""
    ).strip()

    phone = request.form.get(
        "phone", ""
    ).strip()

    branch = request.form.get(
        "branch", ""
    ).strip()

    cgpa = request.form.get(
        "cgpa", ""
    ).strip()

    skills = request.form.get(
        "skills", ""
    ).strip()

    resume_file = request.files.get(
        "resume"
    )


    # ------------------------------------------------------
    # Validation
    # ------------------------------------------------------

    if not first_name or not last_name or not email:

        cur.close()

        flash(
            "First Name, Last Name and Email are required.",
            "danger"
        )

        return redirect(
            url_for("edit_profile")
        )


    try:

        # --------------------------------------------------
        # Duplicate Email Check
        # --------------------------------------------------

        cur.execute(
            """
            SELECT id
            FROM students
            WHERE email = %s
            AND id != %s
            """,
            (
                email,
                student_id
            )
        )


        if cur.fetchone():

            cur.close()

            flash(
                "This email is already registered.",
                "danger"
            )

            return redirect(
                url_for("edit_profile")
            )


        # --------------------------------------------------
        # Resume
        # --------------------------------------------------

        new_resume_filename = None


        if resume_file and resume_file.filename:

            if not allowed_resume(
                resume_file.filename
            ):

                cur.close()

                flash(
                    "Only PDF files are allowed.",
                    "danger"
                )

                return redirect(
                    url_for("edit_profile")
                )


            clean_filename = secure_filename(
                resume_file.filename
            )


            if not clean_filename:

                cur.close()

                flash(
                    "Invalid resume filename.",
                    "danger"
                )

                return redirect(
                    url_for("edit_profile")
                )


            safe_email = secure_filename(
                email
            )


            new_resume_filename = (
                safe_email
                + "_"
                + clean_filename
            )


            file_path = os.path.join(
                app.config["UPLOAD_FOLDER"],
                new_resume_filename
            )


            resume_file.save(file_path)


        # --------------------------------------------------
        # UPDATE WITH RESUME
        # --------------------------------------------------

        if new_resume_filename:

            cur.execute(
                """
                UPDATE students
                SET
                    first_name = %s,
                    last_name = %s,
                    email = %s,
                    phone = %s,
                    branch = %s,
                    cgpa = %s,
                    skills = %s,
                    resume = %s
                WHERE id = %s
                """,
                (
                    first_name,
                    last_name,
                    email,
                    phone,
                    branch,
                    cgpa if cgpa else None,
                    skills,
                    new_resume_filename,
                    student_id
                )
            )


        # --------------------------------------------------
        # UPDATE WITHOUT RESUME
        # --------------------------------------------------

        else:

            cur.execute(
                """
                UPDATE students
                SET
                    first_name = %s,
                    last_name = %s,
                    email = %s,
                    phone = %s,
                    branch = %s,
                    cgpa = %s,
                    skills = %s
                WHERE id = %s
                """,
                (
                    first_name,
                    last_name,
                    email,
                    phone,
                    branch,
                    cgpa if cgpa else None,
                    skills,
                    student_id
                )
            )


        mysql.connection.commit()

        cur.close()


        session["student_name"] = first_name


        flash(
            "Profile updated successfully!",
            "success"
        )


        return redirect(
            url_for("profile")
        )


    except Exception as error:

        mysql.connection.rollback()

        cur.close()

        return f"Edit profile error: {error}"


# ==========================================================
# VIEW RESUME
# ==========================================================

@app.route("/resume")
def view_resume():

    if "student_id" not in session:

        return redirect(
            url_for("login")
        )


    cur = mysql.connection.cursor()


    try:

        cur.execute(
            """
            SELECT resume
            FROM students
            WHERE id = %s
            """,
            (session["student_id"],)
        )


        result = cur.fetchone()

        cur.close()


        if not result or not result[0]:

            flash(
                "Resume not uploaded.",
                "warning"
            )

            return redirect(
                url_for("profile")
            )


        filename = result[0]


        file_path = os.path.join(
            app.config["UPLOAD_FOLDER"],
            filename
        )


        if not os.path.exists(file_path):

            flash(
                "Resume file not found.",
                "danger"
            )

            return redirect(
                url_for("profile")
            )


        return redirect(
            url_for(
                "static",
                filename="uploads/" + filename
            )
        )


    except Exception as error:

        cur.close()

        return f"Resume error: {error}"


# ==========================================================
# AVAILABLE COMPANIES
# ==========================================================

@app.route("/companies")
def companies():

    if "student_id" not in session:

        return redirect(
            url_for("login")
        )


    cur = mysql.connection.cursor()


    try:

        cur.execute(
            """
            SELECT
                id,
                company_name,
                job_role,
                package,
                location,
                cgpa_required,
                skills_required
            FROM companies
            ORDER BY id DESC
            """
        )


        company_list = cur.fetchall()

        cur.close()


        return render_template(
            "companies.html",
            companies=company_list
        )


    except Exception as error:

        cur.close()

        return f"Companies error: {error}"


# ==========================================================
# JOB DETAILS
# ==========================================================

@app.route("/job/<int:job_id>")
def job_details(job_id):

    if "student_id" not in session:

        return redirect(
            url_for("login")
        )


    cur = mysql.connection.cursor()


    try:

        cur.execute(
            """
            SELECT
                jobs.id,
                companies.company_name,
                jobs.job_title,
                jobs.job_type,
                jobs.package,
                jobs.eligibility_cgpa,
                jobs.required_skills,
                jobs.job_description,
                jobs.last_date,
                jobs.status
            FROM jobs
            INNER JOIN companies
                ON jobs.company_id = companies.id
            WHERE jobs.id = %s
            """,
            (job_id,)
        )


        job = cur.fetchone()

        cur.close()


        if not job:

            flash(
                "Job not found.",
                "danger"
            )

            return redirect(
                url_for("dashboard")
            )


        return render_template(
            "job_details.html",
            job=job
        )


    except Exception as error:

        cur.close()

        return f"Job details error: {error}"


# ==========================================================
# APPLY JOB
# ==========================================================

@app.route("/apply_job/<int:job_id>")
def apply_job(job_id):

    if "student_id" not in session:

        return redirect(
            url_for("login")
        )


    student_id = session["student_id"]

    cur = mysql.connection.cursor()


    try:

        # --------------------------------------------------
        # Get Job
        # --------------------------------------------------

        cur.execute(
            """
            SELECT
                id,
                company_id,
                job_title,
                eligibility_cgpa,
                status
            FROM jobs
            WHERE id = %s
            """,
            (job_id,)
        )


        job = cur.fetchone()


        if not job:

            cur.close()

            flash(
                "Job not found.",
                "danger"
            )

            return redirect(
                url_for("dashboard")
            )


        # --------------------------------------------------
        # Check Open
        # --------------------------------------------------

        if job[4] != "Open":

            cur.close()

            flash(
                "This job is currently closed.",
                "warning"
            )

            return redirect(
                url_for("dashboard")
            )


        # --------------------------------------------------
        # Get Student CGPA
        # --------------------------------------------------

        cur.execute(
            """
            SELECT cgpa
            FROM students
            WHERE id = %s
            """,
            (student_id,)
        )


        student = cur.fetchone()


        if not student:

            cur.close()

            session.clear()

            return redirect(
                url_for("login")
            )


        student_cgpa = student[0]

        required_cgpa = job[3]


        # --------------------------------------------------
        # CGPA Eligibility
        # --------------------------------------------------

        if (
            required_cgpa is not None
            and
            (
                student_cgpa is None
                or float(student_cgpa) < float(required_cgpa)
            )
        ):

            cur.close()

            flash(
                "You are not eligible for this job. "
                f"Required CGPA: {required_cgpa}",
                "danger"
            )

            return redirect(
                url_for("dashboard")
            )


        # --------------------------------------------------
        # Duplicate Application
        # --------------------------------------------------

        cur.execute(
            """
            SELECT id
            FROM applications
            WHERE student_id = %s
            AND job_id = %s
            """,
            (
                student_id,
                job_id
            )
        )


        if cur.fetchone():

            cur.close()

            flash(
                "You have already applied for this job.",
                "warning"
            )

            return redirect(
                url_for("dashboard")
            )


        # --------------------------------------------------
        # Insert Application
        # --------------------------------------------------

        cur.execute(
            """
            INSERT INTO applications
            (
                student_id,
                job_id,
                status
            )
            VALUES
            (
                %s,
                %s,
                'Applied'
            )
            """,
            (
                student_id,
                job_id
            )
        )


        mysql.connection.commit()

        cur.close()


        flash(
            "Application submitted successfully!",
            "success"
        )


        return redirect(
            url_for("dashboard")
        )


    except Exception as error:

        mysql.connection.rollback()

        cur.close()

        return f"Application error: {error}"


# ==========================================================
# OLD / SHORT APPLY URL
# ==========================================================
# This is kept as an alias so old dashboard buttons
# using url_for('apply') also continue working.
# ==========================================================

@app.route("/apply/<int:job_id>")
def apply(job_id):

    return redirect(
        url_for(
            "apply_job",
            job_id=job_id
        )
    )


# ==========================================================
# MY APPLICATIONS
# ==========================================================

@app.route("/applications")
def applications():

    if "student_id" not in session:

        return redirect(
            url_for("login")
        )


    student_id = session["student_id"]

    cur = mysql.connection.cursor()


    try:

        cur.execute(
            """
            SELECT
                applications.id,
                companies.company_name,
                jobs.job_title,
                jobs.job_type,
                jobs.package,
                applications.status,
                applications.applied_at,
                jobs.last_date
            FROM applications
            INNER JOIN jobs
                ON applications.job_id = jobs.id
            INNER JOIN companies
                ON jobs.company_id = companies.id
            WHERE applications.student_id = %s
            ORDER BY applications.applied_at DESC
            """,
            (student_id,)
        )


        application_list = cur.fetchall()

        cur.close()


        return render_template(
            "my_applications.html",
            applications=application_list
        )


    except Exception as error:

        cur.close()

        return f"Applications error: {error}"


# ==========================================================
# MY APPLICATIONS ALIAS
# ==========================================================
# Your current browser URL is /my_applications.
# Keep this route so it does not break.
# ==========================================================

@app.route("/my_applications")
def my_applications():

    return redirect(
        url_for("applications")
    )


# ==========================================================
# SELECTED COMPANIES
# ==========================================================

@app.route("/selected_companies")
def selected_companies():

    if "student_id" not in session:

        return redirect(
            url_for("login")
        )


    student_id = session["student_id"]

    cur = mysql.connection.cursor()


    try:

        cur.execute(
            """
            SELECT
                applications.id,
                companies.company_name,
                jobs.job_title,
                jobs.job_type,
                jobs.package,
                applications.status,
                applications.applied_at
            FROM applications
            INNER JOIN jobs
                ON applications.job_id = jobs.id
            INNER JOIN companies
                ON jobs.company_id = companies.id
            WHERE applications.student_id = %s
            AND applications.status = 'Selected'
            ORDER BY applications.applied_at DESC
            """,
            (student_id,)
        )


        selected_list = cur.fetchall()

        cur.close()


        return render_template(
            "selected_companies.html",
            applications=selected_list
        )


    except Exception as error:

        cur.close()

        return f"Selected companies error: {error}"


# ==========================================================
# REJECTED COMPANIES
# ==========================================================

@app.route("/rejected_companies")
def rejected_companies():

    if "student_id" not in session:

        return redirect(
            url_for("login")
        )


    student_id = session["student_id"]

    cur = mysql.connection.cursor()


    try:

        cur.execute(
            """
            SELECT
                applications.id,
                companies.company_name,
                jobs.job_title,
                jobs.job_type,
                jobs.package,
                applications.status,
                applications.applied_at
            FROM applications
            INNER JOIN jobs
                ON applications.job_id = jobs.id
            INNER JOIN companies
                ON jobs.company_id = companies.id
            WHERE applications.student_id = %s
            AND applications.status = 'Rejected'
            ORDER BY applications.applied_at DESC
            """,
            (student_id,)
        )


        rejected_list = cur.fetchall()

        cur.close()


        return render_template(
            "rejected_companies.html",
            applications=rejected_list
        )


    except Exception as error:

        cur.close()

        return f"Rejected companies error: {error}"




# ==========================================================
# ROLE HELPERS
# ==========================================================
def require_role(role):
    """Protect routes using a role-specific session key."""
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if role == "admin" and "admin_id" not in session:
                return redirect(url_for("admin_login"))
            if role == "company" and "company_id" not in session:
                return redirect(url_for("company_login"))
            if role == "student" and "student_id" not in session:
                return redirect(url_for("login"))
            return view(*args, **kwargs)
        return wrapped
    return decorator


# ==========================================================
# ADMIN AUTHENTICATION AND DASHBOARD
# ==========================================================
@app.route("/admin/login", methods=["GET", "POST"])
@app.route("/admin_login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        cur = mysql.connection.cursor()
        try:
            cur.execute("SELECT id, username, password FROM admins WHERE username = %s", (username,))
            admin = cur.fetchone()
            cur.close()
            if admin and (check_password_hash(admin[2], password) if str(admin[2]).startswith(("scrypt:", "pbkdf2:")) else admin[2] == password):
                session.clear()
                session["admin_id"] = admin[0]
                session["admin_username"] = admin[1]
                return redirect(url_for("admin_dashboard"))
            flash("Invalid admin username or password.", "danger")
        except Exception as error:
            cur.close()
            flash("Admin login error: " + str(error), "danger")
    return render_template("admin_login.html")


@app.route("/admin/dashboard")
@app.route("/admin_dashboard")
@require_role("admin")
def admin_dashboard():
    cur = mysql.connection.cursor()
    try:
        cur.execute("SELECT COUNT(*) FROM students")
        student_count = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM companies")
        company_count = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM jobs")
        job_count = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM applications")
        application_count = cur.fetchone()[0]
        cur.execute("SELECT id, company_name, job_role, package, location FROM companies ORDER BY id DESC")
        companies = cur.fetchall()
        cur.execute("SELECT id, registration_no, first_name, last_name, email, branch, cgpa FROM students ORDER BY id DESC")
        students = cur.fetchall()
        cur.close()
        return render_template("admin_dashboard.html", student_count=student_count, company_count=company_count, job_count=job_count, application_count=application_count, companies=companies, students=students)
    except Exception as error:
        cur.close()
        return "Admin dashboard error: " + str(error)


@app.route("/admin/companies/<int:company_id>/delete", methods=["POST"])
@require_role("admin")
def admin_delete_company(company_id):
    cur = mysql.connection.cursor()
    try:
        cur.execute("DELETE FROM company_accounts WHERE company_id = %s", (company_id,))
        cur.execute("DELETE FROM companies WHERE id = %s", (company_id,))
        mysql.connection.commit()
        flash("Company removed.", "success")
    except Exception as error:
        mysql.connection.rollback()
        flash("Could not remove company: " + str(error), "danger")
    finally:
        cur.close()
    return redirect(url_for("admin_dashboard"))


# ==========================================================
# COMPANY REGISTRATION, LOGIN AND DASHBOARD
# ==========================================================
@app.route("/company/register", methods=["GET", "POST"])
def company_register():
    if request.method == "POST":
        name = request.form.get("company_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        role = request.form.get("job_role", "").strip()
        package = request.form.get("package", "").strip()
        location = request.form.get("location", "").strip()
        cgpa = request.form.get("cgpa_required", "").strip()
        skills = request.form.get("skills_required", "").strip()
        if not all([name, email, password]):
            flash("Company name, email and password are required.", "danger")
            return render_template("company_register.html")
        cur = mysql.connection.cursor()
        try:
            cur.execute("SELECT id FROM company_accounts WHERE email = %s", (email,))
            if cur.fetchone():
                flash("This email is already registered.", "danger")
                return render_template("company_register.html")
            cur.execute("INSERT INTO companies (company_name, job_role, package, location, cgpa_required, skills_required) VALUES (%s, %s, %s, %s, %s, %s)", (name, role, package, location, float(cgpa) if cgpa else None, skills))
            company_id = cur.lastrowid
            cur.execute("INSERT INTO company_accounts (company_id, email, password_hash) VALUES (%s, %s, %s)", (company_id, email, generate_password_hash(password)))
            mysql.connection.commit()
            flash("Company registered successfully. Please log in.", "success")
            return redirect(url_for("company_login"))
        except Exception as error:
            mysql.connection.rollback()
            flash("Registration error: " + str(error), "danger")
        finally:
            cur.close()
    return render_template("company_register.html")


@app.route("/company/login", methods=["GET", "POST"])
def company_login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        cur = mysql.connection.cursor()
        try:
            cur.execute("SELECT ca.company_id, ca.password_hash, c.company_name FROM company_accounts ca JOIN companies c ON c.id = ca.company_id WHERE ca.email = %s", (email,))
            account = cur.fetchone()
            cur.close()
            if account and check_password_hash(account[1], password):
                session.clear()
                session["company_id"] = account[0]
                session["company_name"] = account[2]
                return redirect(url_for("company_dashboard"))
            flash("Invalid company email or password.", "danger")
        except Exception as error:
            cur.close()
            flash("Company login error: " + str(error), "danger")
    return render_template("company_login.html")


@app.route("/company/dashboard")
@require_role("company")
def company_dashboard():
    company_id = session["company_id"]
    cur = mysql.connection.cursor()
    try:
        cur.execute("SELECT id, job_title, job_type, package, eligibility_cgpa, status, last_date FROM jobs WHERE company_id = %s ORDER BY id DESC", (company_id,))
        jobs = cur.fetchall()
        cur.execute("SELECT COUNT(*) FROM applications a JOIN jobs j ON j.id = a.job_id WHERE j.company_id = %s", (company_id,))
        applicant_count = cur.fetchone()[0]
        cur.execute("SELECT a.id, s.first_name, s.last_name, s.email, j.job_title, a.status, a.applied_at FROM applications a JOIN students s ON s.id = a.student_id JOIN jobs j ON j.id = a.job_id WHERE j.company_id = %s ORDER BY a.id DESC", (company_id,))
        applicants = cur.fetchall()
        cur.close()
        return render_template("company_dashboard.html", jobs=jobs, applicants=applicants, applicant_count=applicant_count)
    except Exception as error:
        cur.close()
        return "Company dashboard error: " + str(error)


@app.route("/company/job/create", methods=["POST"])
@require_role("company")
def company_create_job():
    title = request.form.get("job_title", "").strip()
    job_type = request.form.get("job_type", "Full-time").strip()
    package = request.form.get("package", "").strip()
    cgpa = request.form.get("eligibility_cgpa", "").strip()
    skills = request.form.get("required_skills", "").strip()
    description = request.form.get("job_description", "").strip()
    last_date = request.form.get("last_date", "").strip() or None
    if not title:
        flash("Job title is required.", "danger")
        return redirect(url_for("company_dashboard"))
    cur = mysql.connection.cursor()
    try:
        cur.execute("INSERT INTO jobs (company_id, job_title, job_type, package, eligibility_cgpa, required_skills, job_description, last_date, status) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'Open')", (session["company_id"], title, job_type, package, float(cgpa) if cgpa else None, skills, description, last_date))
        mysql.connection.commit()
        flash("Job posted successfully.", "success")
    except Exception as error:
        mysql.connection.rollback()
        flash("Could not post job: " + str(error), "danger")
    finally:
        cur.close()
    return redirect(url_for("company_dashboard"))


@app.route("/company/application/<int:application_id>/<string:new_status>", methods=["POST"])
@require_role("company")
def company_update_application(application_id, new_status):
    if new_status not in ("Selected", "Rejected"):
        flash("Invalid status.", "danger")
        return redirect(url_for("company_dashboard"))
    cur = mysql.connection.cursor()
    try:
        cur.execute("UPDATE applications a JOIN jobs j ON j.id = a.job_id SET a.status = %s WHERE a.id = %s AND j.company_id = %s", (new_status, application_id, session["company_id"]))
        if cur.rowcount == 0:
            flash("Application not found for your company.", "warning")
        else:
            mysql.connection.commit()
            flash("Applicant status updated.", "success")
    except Exception as error:
        mysql.connection.rollback()
        flash("Status update error: " + str(error), "danger")
    finally:
        cur.close()
    return redirect(url_for("company_dashboard"))


# ==========================================================
# ADMIN APPLICATIONS
# ==========================================================

@app.route("/admin/applications")
def admin_applications():

    if "admin_id" not in session:

        return redirect(
            url_for("admin_login")
        )


    cur = mysql.connection.cursor()


    try:

        cur.execute(
            """
            SELECT
                a.id,
                CONCAT(
                    s.first_name,
                    ' ',
                    s.last_name
                ) AS student_name,
                c.company_name,
                j.job_title,
                a.status,
                a.applied_at
            FROM applications a
            INNER JOIN students s
                ON a.student_id = s.id
            INNER JOIN jobs j
                ON a.job_id = j.id
            INNER JOIN companies c
                ON j.company_id = c.id
            ORDER BY a.id DESC
            """
        )


        application_list = cur.fetchall()

        cur.close()


        return render_template(
            "admin_applications.html",
            applications=application_list
        )


    except Exception as error:

        cur.close()

        return f"Admin applications error: {error}"


# ==========================================================
# ADMIN UPDATE APPLICATION STATUS
# ==========================================================

@app.route(
    "/admin/application/<int:application_id>/<string:new_status>",
    methods=["POST"]
)
def update_application_status(
    application_id,
    new_status
):

    if "admin_id" not in session:

        return redirect(
            url_for("admin_login")
        )


    # ------------------------------------------------------
    # Only these statuses are allowed
    # ------------------------------------------------------

    if new_status not in [
        "Selected",
        "Rejected"
    ]:

        flash(
            "Invalid application status.",
            "danger"
        )

        return redirect(
            url_for("admin_applications")
        )


    cur = mysql.connection.cursor()


    try:

        # --------------------------------------------------
        # Check Application
        # --------------------------------------------------

        cur.execute(
            """
            SELECT id
            FROM applications
            WHERE id = %s
            """,
            (application_id,)
        )


        application = cur.fetchone()


        if not application:

            cur.close()

            flash(
                "Application not found.",
                "danger"
            )

            return redirect(
                url_for("admin_applications")
            )


        # --------------------------------------------------
        # Update Status
        # --------------------------------------------------

        cur.execute(
            """
            UPDATE applications
            SET status = %s
            WHERE id = %s
            """,
            (
                new_status,
                application_id
            )
        )


        mysql.connection.commit()

        cur.close()


        if new_status == "Selected":

            flash(
                "Student application selected successfully.",
                "success"
            )

        else:

            flash(
                "Student application rejected.",
                "warning"
            )


        return redirect(
            url_for("admin_applications")
        )


    except Exception as error:

        mysql.connection.rollback()

        cur.close()

        return f"Status update error: {error}"


# ==========================================================
# LOGOUT
# ==========================================================

@app.route("/logout")
def logout():

    session.clear()

    return redirect(
        url_for("home")
    )


# ==========================================================
# RUN APPLICATION
# ==========================================================

if __name__ == "__main__":

    app.run(
        debug=True
    )