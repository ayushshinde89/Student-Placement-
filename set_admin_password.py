
from werkzeug.security import generate_password_hash
from app import app, mysql

with app.app_context():
    cur = mysql.connection.cursor()

    try:
        # Password securely hash kara
        hashed_password = generate_password_hash("Admin@123")

        # MySQL madhye password update kara
        cur.execute(
            "UPDATE admins SET password = %s WHERE username = %s",
            (hashed_password, "admin")
        )

        mysql.connection.commit()

        # Admin account verify kara
        cur.execute(
            "SELECT id, username, LENGTH(password) FROM admins WHERE username = %s",
            ("admin",)
        )

        admin = cur.fetchone()

        if admin:
            print("Admin password successfully updated!")
            print("Admin ID:", admin[0])
            print("Username:", admin[1])
            print("Password hash length:", admin[2])
        else:
            print("Admin account not found. Check admins table.")

    except Exception as error:
        mysql.connection.rollback()
        print("Error:", error)

    finally:
        cur.close()
