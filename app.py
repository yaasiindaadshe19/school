import os
import sqlite3
from functools import wraps
from pathlib import Path
from flask import Flask, render_template, request, redirect, url_for, session, flash, send_from_directory, abort
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = os.environ.get("DATABASE_PATH", str(BASE_DIR / "school.db"))
UPLOAD_DIR = Path(os.environ.get("UPLOAD_FOLDER", str(BASE_DIR / "uploads")))
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
ALLOWED_EXTENSIONS = {"pdf", "doc", "docx", "ppt", "pptx", "txt", "png", "jpg", "jpeg"}

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "local-development-only-change-me")
app.config["MAX_CONTENT_LENGTH"] = 15 * 1024 * 1024

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db():
    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'student',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS courses(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            code TEXT NOT NULL,
            description TEXT DEFAULT '',
            teacher_id INTEGER,
            FOREIGN KEY(teacher_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS enrollments(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            course_id INTEGER NOT NULL,
            UNIQUE(student_id, course_id),
            FOREIGN KEY(student_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY(course_id) REFERENCES courses(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS assignments(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            course_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            details TEXT DEFAULT '',
            due_date TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(course_id) REFERENCES courses(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS submissions(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            assignment_id INTEGER NOT NULL,
            student_id INTEGER NOT NULL,
            filename TEXT NOT NULL,
            submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            grade TEXT DEFAULT '',
            feedback TEXT DEFAULT '',
            UNIQUE(assignment_id, student_id),
            FOREIGN KEY(assignment_id) REFERENCES assignments(id) ON DELETE CASCADE,
            FOREIGN KEY(student_id) REFERENCES users(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS announcements(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            author_id INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(author_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS timetable(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            course_id INTEGER NOT NULL,
            day TEXT NOT NULL,
            start_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            room TEXT DEFAULT '',
            FOREIGN KEY(course_id) REFERENCES courses(id) ON DELETE CASCADE
        );
        """)
        admin_email = os.environ.get("ADMIN_EMAIL", "").strip().lower()
        admin_password = os.environ.get("ADMIN_PASSWORD", "")
        admin_name = os.environ.get("ADMIN_NAME", "ABJAD Administrator")
        if admin_email and admin_password:
            exists = con.execute("SELECT id FROM users WHERE email=?", (admin_email,)).fetchone()
            if not exists:
                con.execute(
                    "INSERT INTO users(name,email,password,role) VALUES(?,?,?,?)",
                    (admin_name, admin_email, generate_password_hash(admin_password), "admin")
                )

def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper

def roles_required(*roles):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if "user_id" not in session:
                return redirect(url_for("login"))
            if session.get("role") not in roles:
                abort(403)
            return fn(*args, **kwargs)
        return wrapper
    return decorator

def current_user():
    if "user_id" not in session:
        return None
    with db() as con:
        return con.execute("SELECT id,name,email,role FROM users WHERE id=?", (session["user_id"],)).fetchone()

@app.context_processor
def inject_user():
    return {"current_user": current_user()}

@app.route("/")
def home():
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    return render_template("home.html")

@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if not name or not email or len(password) < 8:
            flash("Buuxi dhammaan meelaha. Password-ku ugu yaraan 8 xaraf ha ahaado.", "error")
        else:
            try:
                with db() as con:
                    con.execute("INSERT INTO users(name,email,password,role) VALUES(?,?,?,?)",
                                (name, email, generate_password_hash(password), "student"))
                flash("Account-ka waa la sameeyay. Hadda gal.", "success")
                return redirect(url_for("login"))
            except sqlite3.IntegrityError:
                flash("Email-kan horay ayaa loo isticmaalay.", "error")
    return render_template("auth.html", mode="signup")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        with db() as con:
            user = con.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if user and check_password_hash(user["password"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["name"] = user["name"]
            session["role"] = user["role"]
            return redirect(url_for("dashboard"))
        flash("Email ama password waa khalad.", "error")
    return render_template("auth.html", mode="login")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))

@app.route("/dashboard")
@login_required
def dashboard():
    u = current_user()
    with db() as con:
        if u["role"] == "admin":
            stats = {
                "students": con.execute("SELECT COUNT(*) FROM users WHERE role='student'").fetchone()[0],
                "teachers": con.execute("SELECT COUNT(*) FROM users WHERE role='teacher'").fetchone()[0],
                "courses": con.execute("SELECT COUNT(*) FROM courses").fetchone()[0],
                "assignments": con.execute("SELECT COUNT(*) FROM assignments").fetchone()[0],
            }
            courses = con.execute("""SELECT c.*,u.name AS teacher FROM courses c LEFT JOIN users u ON u.id=c.teacher_id ORDER BY c.id DESC LIMIT 5""").fetchall()
        elif u["role"] == "teacher":
            stats = {
                "courses": con.execute("SELECT COUNT(*) FROM courses WHERE teacher_id=?", (u["id"],)).fetchone()[0],
                "assignments": con.execute("""SELECT COUNT(*) FROM assignments a JOIN courses c ON c.id=a.course_id WHERE c.teacher_id=?""", (u["id"],)).fetchone()[0],
                "submissions": con.execute("""SELECT COUNT(*) FROM submissions s JOIN assignments a ON a.id=s.assignment_id JOIN courses c ON c.id=a.course_id WHERE c.teacher_id=?""", (u["id"],)).fetchone()[0],
            }
            courses = con.execute("SELECT * FROM courses WHERE teacher_id=? ORDER BY id DESC LIMIT 5", (u["id"],)).fetchall()
        else:
            stats = {
                "courses": con.execute("SELECT COUNT(*) FROM enrollments WHERE student_id=?", (u["id"],)).fetchone()[0],
                "assignments": con.execute("""SELECT COUNT(*) FROM assignments a JOIN enrollments e ON e.course_id=a.course_id WHERE e.student_id=?""", (u["id"],)).fetchone()[0],
                "submissions": con.execute("SELECT COUNT(*) FROM submissions WHERE student_id=?", (u["id"],)).fetchone()[0],
            }
            courses = con.execute("""SELECT c.* FROM courses c JOIN enrollments e ON e.course_id=c.id WHERE e.student_id=? ORDER BY c.id DESC LIMIT 5""", (u["id"],)).fetchall()
        announcements = con.execute("""SELECT a.*,u.name AS author FROM announcements a LEFT JOIN users u ON u.id=a.author_id ORDER BY a.id DESC LIMIT 5""").fetchall()
    return render_template("dashboard.html", stats=stats, courses=courses, announcements=announcements)

@app.route("/courses")
@login_required
def courses():
    u = current_user()
    with db() as con:
        if u["role"] == "admin":
            rows = con.execute("""SELECT c.*,u.name AS teacher FROM courses c LEFT JOIN users u ON u.id=c.teacher_id ORDER BY c.id DESC""").fetchall()
        elif u["role"] == "teacher":
            rows = con.execute("SELECT * FROM courses WHERE teacher_id=? ORDER BY id DESC", (u["id"],)).fetchall()
        else:
            rows = con.execute("""SELECT c.*,u.name AS teacher FROM courses c JOIN enrollments e ON e.course_id=c.id LEFT JOIN users u ON u.id=c.teacher_id WHERE e.student_id=? ORDER BY c.id DESC""", (u["id"],)).fetchall()
        teachers = con.execute("SELECT id,name FROM users WHERE role='teacher' ORDER BY name").fetchall() if u["role"] == "admin" else []
        students = con.execute("SELECT id,name FROM users WHERE role='student' ORDER BY name").fetchall() if u["role"] == "admin" else []
    return render_template("courses.html", courses=rows, teachers=teachers, students=students)

@app.route("/courses/create", methods=["POST"])
@roles_required("admin")
def create_course():
    title = request.form.get("title", "").strip()
    code = request.form.get("code", "").strip()
    description = request.form.get("description", "").strip()
    teacher_id = request.form.get("teacher_id") or None
    if title and code:
        with db() as con:
            con.execute("INSERT INTO courses(title,code,description,teacher_id) VALUES(?,?,?,?)",
                        (title, code, description, teacher_id))
    flash("Course-ka waa la sameeyay.", "success")
    return redirect(url_for("courses"))

@app.route("/courses/<int:course_id>/enroll", methods=["POST"])
@roles_required("admin")
def enroll_student(course_id):
    student_id = request.form.get("student_id")
    try:
        with db() as con:
            con.execute("INSERT OR IGNORE INTO enrollments(student_id,course_id) VALUES(?,?)",
                        (student_id, course_id))
        flash("Ardayga waa lagu daray course-ka.", "success")
    except sqlite3.Error:
        flash("Enrollment-ka lama samayn.", "error")
    return redirect(url_for("courses"))

@app.route("/assignments")
@login_required
def assignments():
    u = current_user()
    with db() as con:
        if u["role"] == "admin":
            rows = con.execute("""SELECT a.*,c.title AS course FROM assignments a JOIN courses c ON c.id=a.course_id ORDER BY a.id DESC""").fetchall()
        elif u["role"] == "teacher":
            rows = con.execute("""SELECT a.*,c.title AS course FROM assignments a JOIN courses c ON c.id=a.course_id WHERE c.teacher_id=? ORDER BY a.id DESC""", (u["id"],)).fetchall()
        else:
            rows = con.execute("""SELECT a.*,c.title AS course FROM assignments a JOIN enrollments e ON e.course_id=a.course_id JOIN courses c ON c.id=a.course_id WHERE e.student_id=? ORDER BY a.id DESC""", (u["id"],)).fetchall()
        course_rows = con.execute("SELECT id,title FROM courses" if u["role"]=="admin" else "SELECT id,title FROM courses WHERE teacher_id=?", (() if u["role"]=="admin" else (u["id"],))).fetchall() if u["role"] in ("admin","teacher") else []
        submitted = {r["assignment_id"]: r for r in con.execute("SELECT * FROM submissions WHERE student_id=?", (u["id"],)).fetchall()} if u["role"]=="student" else {}
    return render_template("assignments.html", assignments=rows, course_rows=course_rows, submitted=submitted)

@app.route("/assignments/create", methods=["POST"])
@roles_required("admin", "teacher")
def create_assignment():
    course_id = request.form.get("course_id")
    title = request.form.get("title", "").strip()
    details = request.form.get("details", "").strip()
    due_date = request.form.get("due_date", "")
    with db() as con:
        course = con.execute("SELECT * FROM courses WHERE id=?", (course_id,)).fetchone()
        if not course or (session["role"]=="teacher" and course["teacher_id"] != session["user_id"]):
            abort(403)
        if title:
            con.execute("INSERT INTO assignments(course_id,title,details,due_date) VALUES(?,?,?,?)",
                        (course_id, title, details, due_date))
    flash("Assignment-ka waa la daabacay.", "success")
    return redirect(url_for("assignments"))

def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

@app.route("/assignments/<int:assignment_id>/submit", methods=["POST"])
@roles_required("student")
def submit_assignment(assignment_id):
    file = request.files.get("file")
    if not file or not file.filename or not allowed_file(file.filename):
        flash("Dooro file la oggol yahay (PDF, DOCX, PPTX, TXT ama sawir).", "error")
        return redirect(url_for("assignments"))
    safe = secure_filename(file.filename)
    stored = f"{session['user_id']}_{assignment_id}_{safe}"
    file.save(UPLOAD_DIR / stored)
    with db() as con:
        con.execute("""INSERT INTO submissions(assignment_id,student_id,filename) VALUES(?,?,?)
            ON CONFLICT(assignment_id,student_id) DO UPDATE SET filename=excluded.filename, submitted_at=CURRENT_TIMESTAMP""",
            (assignment_id, session["user_id"], stored))
    flash("Shaqadaada waa la gudbiyay.", "success")
    return redirect(url_for("assignments"))

@app.route("/submissions")
@roles_required("admin", "teacher")
def submissions():
    with db() as con:
        if session["role"] == "admin":
            rows = con.execute("""SELECT s.*,u.name AS student,a.title AS assignment,c.title AS course FROM submissions s JOIN users u ON u.id=s.student_id JOIN assignments a ON a.id=s.assignment_id JOIN courses c ON c.id=a.course_id ORDER BY s.submitted_at DESC""").fetchall()
        else:
            rows = con.execute("""SELECT s.*,u.name AS student,a.title AS assignment,c.title AS course FROM submissions s JOIN users u ON u.id=s.student_id JOIN assignments a ON a.id=s.assignment_id JOIN courses c ON c.id=a.course_id WHERE c.teacher_id=? ORDER BY s.submitted_at DESC""", (session["user_id"],)).fetchall()
    return render_template("submissions.html", submissions=rows)

@app.route("/submissions/<int:submission_id>/grade", methods=["POST"])
@roles_required("admin", "teacher")
def grade_submission(submission_id):
    grade = request.form.get("grade", "").strip()
    feedback = request.form.get("feedback", "").strip()
    with db() as con:
        row = con.execute("""SELECT s.id,c.teacher_id FROM submissions s JOIN assignments a ON a.id=s.assignment_id JOIN courses c ON c.id=a.course_id WHERE s.id=?""", (submission_id,)).fetchone()
        if not row or (session["role"]=="teacher" and row["teacher_id"] != session["user_id"]):
            abort(403)
        con.execute("UPDATE submissions SET grade=?,feedback=? WHERE id=?", (grade, feedback, submission_id))
    flash("Natiijada waa la kaydiyay.", "success")
    return redirect(url_for("submissions"))

@app.route("/results")
@login_required
def results():
    u = current_user()
    with db() as con:
        if u["role"] == "student":
            rows = con.execute("""SELECT s.*,a.title AS assignment,c.title AS course FROM submissions s JOIN assignments a ON a.id=s.assignment_id JOIN courses c ON c.id=a.course_id WHERE s.student_id=? ORDER BY s.submitted_at DESC""", (u["id"],)).fetchall()
        elif u["role"] == "teacher":
            rows = con.execute("""SELECT s.*,u.name AS student,a.title AS assignment,c.title AS course FROM submissions s JOIN users u ON u.id=s.student_id JOIN assignments a ON a.id=s.assignment_id JOIN courses c ON c.id=a.course_id WHERE c.teacher_id=? ORDER BY s.submitted_at DESC""", (u["id"],)).fetchall()
        else:
            rows = con.execute("""SELECT s.*,u.name AS student,a.title AS assignment,c.title AS course FROM submissions s JOIN users u ON u.id=s.student_id JOIN assignments a ON a.id=s.assignment_id JOIN courses c ON c.id=a.course_id ORDER BY s.submitted_at DESC""").fetchall()
    return render_template("results.html", results=rows)

@app.route("/announcements", methods=["GET", "POST"])
@login_required
def announcements():
    if request.method == "POST":
        if session["role"] not in ("admin", "teacher"):
            abort(403)
        title = request.form.get("title", "").strip()
        body = request.form.get("body", "").strip()
        if title and body:
            with db() as con:
                con.execute("INSERT INTO announcements(title,body,author_id) VALUES(?,?,?)",
                            (title, body, session["user_id"]))
            flash("Ogeysiiska waa la daabacay.", "success")
        return redirect(url_for("announcements"))
    with db() as con:
        rows = con.execute("""SELECT a.*,u.name AS author FROM announcements a LEFT JOIN users u ON u.id=a.author_id ORDER BY a.id DESC""").fetchall()
    return render_template("announcements.html", announcements=rows)

@app.route("/timetable")
@login_required
def timetable():
    with db() as con:
        rows = con.execute("""SELECT t.*,c.title AS course,c.code FROM timetable t JOIN courses c ON c.id=t.course_id ORDER BY CASE t.day WHEN 'Monday' THEN 1 WHEN 'Tuesday' THEN 2 WHEN 'Wednesday' THEN 3 WHEN 'Thursday' THEN 4 WHEN 'Friday' THEN 5 WHEN 'Saturday' THEN 6 ELSE 7 END,t.start_time""").fetchall()
        courses = con.execute("SELECT id,title FROM courses").fetchall() if session["role"]=="admin" else []
    return render_template("timetable.html", timetable=rows, courses=courses)

@app.route("/timetable/create", methods=["POST"])
@roles_required("admin")
def create_timetable():
    with db() as con:
        con.execute("INSERT INTO timetable(course_id,day,start_time,end_time,room) VALUES(?,?,?,?,?)",
                    (request.form["course_id"], request.form["day"], request.form["start_time"], request.form["end_time"], request.form.get("room","")))
    flash("Jadwalka waa la kaydiyay.", "success")
    return redirect(url_for("timetable"))

@app.route("/users", methods=["GET", "POST"])
@roles_required("admin")
def users():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        role = request.form.get("role", "student")
        if role not in ("student", "teacher") or len(password) < 8 or not name or not email:
            flash("Hubi xogta; password-ku ugu yaraan 8 xaraf ha ahaado.", "error")
        else:
            try:
                with db() as con:
                    con.execute("INSERT INTO users(name,email,password,role) VALUES(?,?,?,?)",
                                (name,email,generate_password_hash(password),role))
                flash("User-ka waa la sameeyay.", "success")
            except sqlite3.IntegrityError:
                flash("Email-kan horay ayuu u jiray.", "error")
        return redirect(url_for("users"))
    with db() as con:
        rows = con.execute("SELECT id,name,email,role,created_at FROM users ORDER BY id DESC").fetchall()
    return render_template("users.html", users=rows)

@app.route("/uploads/<path:filename>")
@login_required
def download_upload(filename):
    with db() as con:
        row = con.execute("SELECT student_id FROM submissions WHERE filename=?", (filename,)).fetchone()
        if not row:
            abort(404)
        if session["role"] == "student" and row["student_id"] != session["user_id"]:
            abort(403)
    return send_from_directory(UPLOAD_DIR, filename, as_attachment=True)

@app.errorhandler(403)
def forbidden(_):
    return render_template("error.html", code=403, message="Ma haysatid oggolaanshaha qaybtaan."), 403

@app.errorhandler(404)
def not_found(_):
    return render_template("error.html", code=404, message="Bogga aad raadineyso lama helin."), 404

init_db()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)), debug=True)
