# Lead CRM (Meeting 4 task)

Run the project as before: `python app.py`, then open http://127.0.0.1:5000/crm/

Demo logins (change before real use):
admin / admin123, manager / manager123, aditya / aditya123, sneha / sneha123, telecaller / telecaller123

Try it: log in as manager and upload crm/sample_leads.csv (3 added, 1 duplicate).
Then log in as aditya: schedule a follow-up, complete it, convert to admission, add payment.

- The CRM keeps its data in crm/crm.db (SQLite, created automatically). It does not use your MySQL tables.
- crm/schema_mysql.sql is a MySQL version of the schema for your submission (not used by the app).
- crm/DESIGN.md: pipeline, workflows, schema, API list and wireframes. API paths start with /crm.
