"""Create or update an administrator account interactively."""
from getpass import getpass
from werkzeug.security import generate_password_hash
from app import app, mysql

username = input("Admin username: ").strip()
password = getpass("Admin password (min 8 characters): ")
if not username or len(password) < 8:
    raise SystemExit("Username is required and password must be at least 8 characters.")

with app.app_context():
    cur = mysql.connection.cursor()
    try:
        cur.execute(
            "INSERT INTO admins (username, password) VALUES (%s, %s) "
            "ON DUPLICATE KEY UPDATE password = VALUES(password)",
            (username, generate_password_hash(password)),
        )
        mysql.connection.commit()
        print(f"Admin account '{username}' is ready.")
    except Exception:
        mysql.connection.rollback()
        raise
    finally:
        cur.close()
