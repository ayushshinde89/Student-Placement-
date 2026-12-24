import sqlite3

conn = sqlite3.connect("placement.db")

cursor = conn.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS students(

id INTEGER PRIMARY KEY AUTOINCREMENT,

name TEXT,

email TEXT UNIQUE,

password TEXT,

phone TEXT,

branch TEXT,

cgpa REAL,

skills TEXT

)
""")

cursor.execute("""

CREATE TABLE IF NOT EXISTS company(

id INTEGER PRIMARY KEY AUTOINCREMENT,

company_name TEXT,

job_role TEXT,

package TEXT,

branch TEXT,

cgpa REAL

)

""")

cursor.execute("""

CREATE TABLE IF NOT EXISTS application(

id INTEGER PRIMARY KEY AUTOINCREMENT,

student_id INTEGER,

company_id INTEGER,

status TEXT

)

""")

conn.commit()

conn.close()

print("Database Created Successfully")  