# Student Placement Portal — Admin and Company Dashboards

The existing Student login, dashboard, profile, jobs and application pages are retained. This update adds a separate Admin login/dashboard and Company self-registration/login/dashboard.

## 1. Configure MySQL

The Flask app uses the MySQL database configured near the top of `app.py`. Ensure your existing database and tables (`students`, `companies`, `jobs`, `applications`) are present. The existing app expects these columns:

- `companies`: `id`, `company_name`, `job_role`, `package`, `location`, `cgpa_required`, `skills_required`
- `jobs`: `id`, `company_id`, `job_title`, `job_type`, `package`, `eligibility_cgpa`, `required_skills`, `job_description`, `last_date`, `status`
- `applications`: `id`, `student_id`, `job_id`, `status`, `applied_at`

Run the new role tables migration against the same database:

```bash
mysql -u root -p student_placement < setup_roles.sql
```

If your MySQL username/database differs, adjust the command accordingly. Back up your database before applying schema changes.

## 2. Create the first Admin

From this project directory run:

```bash
python create_admin.py
```

Enter a username and a password of at least 8 characters. Passwords are stored as Werkzeug password hashes. Do not use the old `set_admin_password.py` with this setup.

## 3. Install and run

```bash
pip install Flask Flask-MySQLdb Werkzeug
python app.py
```

Open the home page, then use the relevant portal:

- Student: `/login` and `/register`
- Admin: `/admin/login`
- Company: `/company/register` then `/company/login`

## Notes

- Companies can create their own account. Registration creates a company profile and its login account.
- A company can only view its own job posts and applicants; applicant status updates are scoped to that company's jobs.
- Admin can view dashboard totals, student/company lists, and all applications at `/admin/applications`.
- Existing student authentication is left unchanged to avoid breaking existing student accounts. For production, migrate student passwords to password hashes and add CSRF protection, secure cookie settings, and environment-based database credentials.
- Company registration/job posting SQL uses the schema already referenced by the original app. If your local MySQL tables differ, compare the columns listed above before running the app.
