import os, sqlite3, secrets, csv, io, re
from pathlib import Path
from datetime import datetime, date
from functools import wraps
from flask import Flask, request, session, redirect, url_for, flash, render_template, abort, send_from_directory, make_response, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

BASE=Path(__file__).resolve().parent
(BASE/"instance").mkdir(exist_ok=True); (BASE/"uploads").mkdir(exist_ok=True)
app=Flask(__name__)
app.secret_key=os.getenv("SECRET_KEY") or secrets.token_hex(32)
app.config["MAX_CONTENT_LENGTH"]=int(os.getenv("MAX_CONTENT_LENGTH_MB","200"))*1024*1024
app.config["SESSION_COOKIE_HTTPONLY"]=True
app.config["SESSION_COOKIE_SAMESITE"]="Lax"
app.config["SESSION_COOKIE_SECURE"]=os.getenv("COOKIE_SECURE","0")=="1"
# Render persistent disks and other hosts can override these paths. Keep the DB and
# uploaded media on persistent storage in production.
DB=Path(os.getenv("NCC_DATABASE_PATH", str(BASE/"instance"/"ncc_portal.db"))).expanduser()
UP=Path(os.getenv("NCC_UPLOAD_DIR", str(BASE/"uploads"))).expanduser()
DB.parent.mkdir(parents=True, exist_ok=True)
UP.mkdir(parents=True, exist_ok=True)
COLLEGE=os.getenv("COLLEGE_NAME","PSV College of Engineering and Technology")
UNIT=os.getenv("NCC_UNIT","5TN AIR SQN TECH NCC Salem")
ROLES={"admin":"College Admin","ano":"ANO / CTO","suo":"SUO","juo":"JUO","cadet":"Cadet"}
IMG={"jpg","jpeg","png","webp","gif"}; VID={"mp4","webm","mov"}

def now(): return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
def connect():
    c=sqlite3.connect(DB); c.row_factory=sqlite3.Row; c.execute("PRAGMA foreign_keys=ON"); return c
def init():
    with connect() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,reg_no TEXT UNIQUE,name TEXT,email TEXT UNIQUE,phone TEXT DEFAULT '',password_hash TEXT,role TEXT DEFAULT 'cadet',status TEXT DEFAULT 'pending',can_publish INTEGER DEFAULT 0,department TEXT DEFAULT '',year TEXT DEFAULT '',rank TEXT DEFAULT 'Cadet',created_at TEXT);
        CREATE TABLE IF NOT EXISTS posts(id INTEGER PRIMARY KEY,title TEXT,body TEXT,category TEXT,event_date TEXT,visibility TEXT,status TEXT,author_id INTEGER,created_at TEXT,FOREIGN KEY(author_id) REFERENCES users(id));
        CREATE TABLE IF NOT EXISTS media(id INTEGER PRIMARY KEY,post_id INTEGER,filename TEXT,original_name TEXT,kind TEXT,FOREIGN KEY(post_id) REFERENCES posts(id) ON DELETE CASCADE);
        CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,title TEXT,description TEXT,event_date TEXT,venue TEXT,audience TEXT,created_by INTEGER,created_at TEXT);
        CREATE TABLE IF NOT EXISTS attendance(id INTEGER PRIMARY KEY,user_id INTEGER,event_label TEXT,attendance_date TEXT,status TEXT,marked_by INTEGER,created_at TEXT,UNIQUE(user_id,event_label,attendance_date));
        CREATE TABLE IF NOT EXISTS notices(id INTEGER PRIMARY KEY,title TEXT,body TEXT,audience TEXT,created_by INTEGER,created_at TEXT);
        CREATE TABLE IF NOT EXISTS awards(id INTEGER PRIMARY KEY,user_id INTEGER,title TEXT,details TEXT,award_date TEXT,created_by INTEGER,created_at TEXT);
        CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,actor_id INTEGER,action TEXT,detail TEXT,ip TEXT,created_at TEXT);
        """)
        # Safe schema migration for existing SQLite databases created by earlier editions.
        user_columns={row[1] for row in c.execute("PRAGMA table_info(users)").fetchall()}
        if "rank" not in user_columns:
            c.execute("ALTER TABLE users ADD COLUMN rank TEXT DEFAULT 'Cadet'")
        if c.execute("SELECT COUNT(*) n FROM users").fetchone()["n"]==0:
            reg=os.getenv("NCC_ADMIN_REG","ANO001").upper()
            pw=os.getenv("NCC_ADMIN_PASSWORD") or secrets.token_urlsafe(15)
            if not os.getenv("NCC_ADMIN_PASSWORD"): print("INITIAL ANO LOGIN",reg,"TEMP PASSWORD:",pw)
            c.execute("INSERT INTO users(reg_no,name,email,password_hash,role,status,can_publish,created_at) VALUES(?,?,?,?,?,?,?,?)",
                      (reg,"NCC Administrator","admin@localhost",generate_password_hash(pw),"ano","approved",1,now()))
            print("Initial ANO account:",reg)
init()

def user():
    if not session.get("uid"): return None
    with connect() as c: return c.execute("SELECT * FROM users WHERE id=?",(session["uid"],)).fetchone()
def audit(action,detail=""):
    with connect() as c: c.execute("INSERT INTO audit(actor_id,action,detail,ip,created_at) VALUES(?,?,?,?,?)",(session.get("uid"),action,detail,request.remote_addr or "",now()))
def csrf():
    if "_csrf" not in session: session["_csrf"]=secrets.token_urlsafe(32)
    return session["_csrf"]
@app.context_processor
def globals_(): return dict(college=COLLEGE,unit=UNIT,me=user(),roles=ROLES,csrf=csrf)
@app.before_request
def check_csrf():
    if request.method=="POST":
        if not session.get("_csrf") or not secrets.compare_digest(session["_csrf"],request.form.get("_csrf","")): abort(400)

@app.after_request
def security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    return response
def login_required(f):
    @wraps(f)
    def w(*a,**k):
        u=user()
        if not u: return redirect(url_for("login",next=request.path))
        if u["status"]!="approved": session.clear(); flash("Account awaiting approval.","warning"); return redirect(url_for("login"))
        return f(*a,**k)
    return w
def roles(*allowed):
    def deco(f):
        @login_required
        @wraps(f)
        def w(*a,**k):
            if user()["role"] not in allowed: abort(403)
            return f(*a,**k)
        return w
    return deco
def publisher(u):
    # The ANO/college admin and the appointed Senior Under Officer can publish.
    # JUO publishing remains an explicit permission granted by the ANO.
    return bool(u and (u["role"] in ("admin","ano","suo") or (u["role"]=="juo" and u["can_publish"])))
def save_media(post_id):
    with connect() as c:
        for f in request.files.getlist("media"):
            if not f or not f.filename: continue
            original=secure_filename(f.filename); ext=original.rsplit(".",1)[-1].lower() if "." in original else ""
            kind="image" if ext in IMG else "video" if ext in VID else ""
            if not kind: continue
            name=secrets.token_hex(18)+"."+ext; f.save(UP/name)
            c.execute("INSERT INTO media(post_id,filename,original_name,kind) VALUES(?,?,?,?)",(post_id,name,original,kind))
@app.route("/")
def home():
    with connect() as c:
        posts=c.execute("SELECT p.*,u.name author FROM posts p JOIN users u ON u.id=p.author_id WHERE p.status='published' AND p.visibility='public' ORDER BY p.id DESC LIMIT 6").fetchall()
        events=c.execute("SELECT * FROM events WHERE audience='public' AND event_date>=? ORDER BY event_date LIMIT 4",(date.today().isoformat(),)).fetchall()
        stats=[c.execute("SELECT COUNT(*) n FROM users WHERE role='cadet' AND status='approved'").fetchone()["n"],c.execute("SELECT COUNT(*) n FROM posts WHERE status='published' AND visibility='public'").fetchone()["n"],c.execute("SELECT COUNT(*) n FROM events WHERE audience='public'").fetchone()["n"]]
    return render_template("home.html",posts=posts,events=events,stats=stats)
@app.route("/activities")
def activities():
    with connect() as c: rows=c.execute("SELECT p.*,u.name author FROM posts p JOIN users u ON u.id=p.author_id WHERE p.status='published' AND p.visibility='public' ORDER BY p.id DESC").fetchall()
    return render_template("activities.html",posts=rows)
@app.route("/activity/<int:i>")
def activity(i):
    with connect() as c:
        p=c.execute("SELECT p.*,u.name author FROM posts p JOIN users u ON u.id=p.author_id WHERE p.id=? AND p.status='published' AND p.visibility='public'",(i,)).fetchone()
        if not p: abort(404)
        media=c.execute("SELECT * FROM media WHERE post_id=?",(i,)).fetchall()
    return render_template("activity.html",p=p,media=media)
@app.route("/media/<name>")
def media(name):
    # Public media is available to visitors. Internal media requires an approved
    # signed-in member; drafts/archived posts are never served.
    with connect() as c:
        item=c.execute("SELECT p.visibility,p.status FROM media m JOIN posts p ON p.id=m.post_id WHERE m.filename=?",(name,)).fetchone()
    if not item or item["status"]!="published": abort(404)
    if item["visibility"]!="public":
        current=user()
        if not current or current["status"]!="approved": abort(404)
    return send_from_directory(UP,name)

@app.route("/healthz")
def healthz():
    try:
        with connect() as c:
            c.execute("SELECT 1").fetchone()
        return jsonify(status="ok", database="ok"), 200
    except Exception:
        app.logger.exception("Health check failed")
        return jsonify(status="error"), 503
@app.route("/events")
def events():
    with connect() as c: rows=c.execute("SELECT * FROM events WHERE audience='public' ORDER BY event_date DESC").fetchall()
    return render_template("events.html",events=rows)
@app.route("/register",methods=["GET","POST"])
def register():
    if request.method=="POST":
        v=[request.form.get(x,"").strip() for x in ("reg_no","name","email","phone","department","year")]
        pw=request.form.get("password","")
        if not all(v[:3]) or len(pw)<10: flash("Required fields missing or password shorter than 10 characters.","danger")
        elif not re.fullmatch(r"[A-Za-z0-9/_-]{3,30}",v[0]): flash("Invalid registration number format.","danger")
        else:
            try:
                with connect() as c: c.execute("INSERT INTO users(reg_no,name,email,phone,department,year,password_hash,role,status,created_at) VALUES(?,?,?,?,?,?,?,'cadet','pending',?)",(*v,generate_password_hash(pw),now()))
                flash("Registration submitted. ANO approval is required before login.","success"); return redirect(url_for("login"))
            except sqlite3.IntegrityError: flash("Registration number or email already exists.","danger")
    return render_template("register.html")
@app.route("/login",methods=["GET","POST"])
def login():
    if request.method=="POST":
        reg=request.form.get("reg_no","").strip().upper(); pw=request.form.get("password","")
        with connect() as c: u=c.execute("SELECT * FROM users WHERE reg_no=?",(reg,)).fetchone()
        if u and check_password_hash(u["password_hash"],pw):
            if u["status"]!="approved": flash("Your registration is awaiting administrator approval.","warning")
            else:
                session.clear(); session["uid"]=u["id"]; session["_csrf"]=secrets.token_urlsafe(32); audit("login",reg)
                nxt=request.args.get("next",""); return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else url_for("dashboard"))
        else: flash("Invalid registration number or password.","danger")
    return render_template("login.html")
@app.route("/logout",methods=["POST"])
@login_required
def logout():
    audit("logout"); session.clear(); flash("Signed out.","success"); return redirect(url_for("home"))
@app.route("/dashboard")
@login_required
def dashboard():
    u=user()
    with connect() as c:
        pending=c.execute("SELECT COUNT(*) n FROM users WHERE status='pending'").fetchone()["n"]
        total=c.execute("SELECT COUNT(*) n FROM users WHERE role='cadet' AND status='approved'").fetchone()["n"]
        notices=c.execute("SELECT * FROM notices WHERE audience IN ('public','cadets') ORDER BY id DESC LIMIT 8").fetchall()
        recent=c.execute("SELECT * FROM audit ORDER BY id DESC LIMIT 10").fetchall() if u["role"] in ("admin","ano") else []
        att=c.execute("SELECT COUNT(*) n FROM attendance WHERE user_id=? AND status='Present'",(u["id"],)).fetchone()["n"]
    return render_template("dashboard.html",u=u,pending=pending,total=total,notices=notices,recent=recent,att=att)
@app.route("/profile",methods=["GET","POST"])
@login_required
def profile():
    u=user()
    if request.method=="POST":
        name=request.form.get("name","").strip(); phone=request.form.get("phone","").strip()
        if name:
            with connect() as c: c.execute("UPDATE users SET name=?,phone=? WHERE id=?",(name,phone,u["id"]))
            flash("Profile updated.","success"); return redirect(url_for("profile"))
    return render_template("profile.html",u=u)
@app.route("/management/cadets")
@roles("admin","ano","suo","juo")
def cadets():
    q=request.args.get("q",""); st=request.args.get("status","approved")
    with connect() as c:
        sql="SELECT * FROM users WHERE role='cadet'"; args=[]
        if st in ("pending","approved","rejected","suspended"): sql+=" AND status=?"; args.append(st)
        if q: sql+=" AND (name LIKE ? OR reg_no LIKE ? OR department LIKE ?)"; args += [f"%{q}%"]*3
        rows=c.execute(sql+" ORDER BY name",args).fetchall()
    return render_template("cadets.html",rows=rows,q=q,st=st,rank_options=["Cadet","Lance Corporal","Corporal","Sergeant","Company Quartermaster Sergeant","Junior Under Officer","Senior Under Officer"])
@app.route("/management/cadet/<int:i>/rank",methods=["POST"])
@roles("admin","ano")
def cadet_rank_update(i):
    rank=request.form.get("rank","").strip()
    allowed={"Cadet","Lance Corporal","Corporal","Sergeant","Company Quartermaster Sergeant","Junior Under Officer","Senior Under Officer"}
    if rank not in allowed: abort(400)
    with connect() as c:
        target=c.execute("SELECT id,name,reg_no FROM users WHERE id=? AND role='cadet'",(i,)).fetchone()
        if not target: abort(404)
        c.execute("UPDATE users SET rank=? WHERE id=?",(rank,i))
    audit("cadet_rank_assigned",f"{target['reg_no']}:{rank}")
    flash(f"Rank updated for {target['name']}.","success")
    return redirect(url_for("cadets",status=request.form.get("return_status","approved")))

@app.route("/management/cadet/<int:i>",methods=["POST"])
@roles("admin","ano")
def cadet_update(i):
    st=request.form.get("status")
    if st not in ("approved","rejected","suspended"): abort(400)
    with connect() as c: c.execute("UPDATE users SET status=? WHERE id=? AND role='cadet'",(st,i))
    audit("cadet_status",f"{i}:{st}"); flash("Cadet status updated.","success"); return redirect(url_for("cadets",status="pending"))
@app.route("/management/staff",methods=["GET","POST"])
@roles("admin","ano")
def staff():
    if request.method=="POST":
        reg=request.form.get("reg_no","").strip().upper(); name=request.form.get("name","").strip(); email=request.form.get("email","").strip().lower(); role=request.form.get("role"); pw=request.form.get("password",""); pub=int(request.form.get("can_publish")=="on")
        if role not in ("suo","juo") or not all((reg,name,email)) or len(pw)<10: flash("Check staff details; password must be 10+ characters.","danger")
        else:
            try:
                with connect() as c: c.execute("INSERT INTO users(reg_no,name,email,password_hash,role,status,can_publish,created_at) VALUES(?,?,?,?,?,'approved',?,?)",(reg,name,email,generate_password_hash(pw),role,pub,now()))
                audit("staff_created",reg); flash("Staff account created.","success"); return redirect(url_for("staff"))
            except sqlite3.IntegrityError: flash("Registration number or email already exists.","danger")
    with connect() as c: rows=c.execute("SELECT * FROM users WHERE role IN ('admin','ano','suo','juo') ORDER BY role").fetchall()
    return render_template("staff.html",rows=rows)
@app.route("/management/staff/<int:i>",methods=["POST"])
@roles("admin","ano")
def staff_permission(i):
    pub=int(request.form.get("can_publish")=="on")
    with connect() as c: c.execute("UPDATE users SET can_publish=? WHERE id=? AND role IN ('suo','juo')",(pub,i))
    audit("staff_permission",str(i)); flash("Permission updated.","success"); return redirect(url_for("staff"))
@app.route("/management/posts")
@roles("admin","ano","suo","juo")
def post_list():
    with connect() as c: rows=c.execute("SELECT p.*,u.name author FROM posts p JOIN users u ON u.id=p.author_id ORDER BY p.id DESC").fetchall()
    return render_template("post_list.html",rows=rows)
@app.route("/management/posts/new",methods=["GET","POST"])
@roles("admin","ano","suo","juo")
def post_new():
    if not publisher(user()): abort(403)
    if request.method=="POST":
        title=request.form.get("title","").strip(); body=request.form.get("body","").strip(); cat=request.form.get("category","Activity"); day=request.form.get("event_date",""); vis=request.form.get("visibility","public")
        if not title or not body or vis not in ("public","internal"): flash("Enter title and description.","danger")
        else:
            with connect() as c:
                cur=c.execute("INSERT INTO posts(title,body,category,event_date,visibility,status,author_id,created_at) VALUES(?,?,?,?,?,'published',?,?)",(title,body,cat,day,vis,user()["id"],now())); pid=cur.lastrowid
            save_media(pid); audit("post_published",str(pid)); flash("Post published.","success"); return redirect(url_for("post_list"))
    return render_template("post_new.html")
@app.route("/management/posts/<int:i>/moderate",methods=["POST"])
@roles("admin","ano")
def post_moderate(i):
    vis=request.form.get("visibility"); st=request.form.get("status")
    if vis not in ("public","internal") or st not in ("published","draft","archived"): abort(400)
    with connect() as c: c.execute("UPDATE posts SET visibility=?,status=? WHERE id=?",(vis,st,i))
    audit("post_moderation",str(i)); flash("Post updated.","success"); return redirect(url_for("post_list"))
@app.route("/management/events",methods=["GET","POST"])
@roles("admin","ano","suo","juo")
def event_manage():
    if request.method=="POST":
        v=[request.form.get(k,"").strip() for k in ("title","description","event_date","venue")]; aud=request.form.get("audience","public")
        if all(v[:3]) and aud in ("public","cadets","staff"):
            with connect() as c: c.execute("INSERT INTO events(title,description,event_date,venue,audience,created_by,created_at) VALUES(?,?,?,?,?,?,?)",(*v,aud,user()["id"],now()))
            audit("event_created",v[0]); flash("Event saved.","success"); return redirect(url_for("event_manage"))
        flash("Title, description and date required.","danger")
    with connect() as c: rows=c.execute("SELECT * FROM events ORDER BY event_date DESC").fetchall()
    return render_template("event_manage.html",rows=rows)
@app.route("/management/attendance",methods=["GET","POST"])
@roles("admin","ano","suo","juo")
def attendance():
    with connect() as c: cad=c.execute("SELECT id,reg_no,name FROM users WHERE role='cadet' AND status='approved' ORDER BY name").fetchall()
    if request.method=="POST":
        uid=request.form.get("user_id",type=int); label=request.form.get("event_label","").strip(); day=request.form.get("attendance_date",""); st=request.form.get("status")
        if uid not in [x["id"] for x in cad] or not label or st not in ("Present","Absent","Permission"): flash("Invalid attendance details.","danger")
        else:
            with connect() as c: c.execute("INSERT INTO attendance(user_id,event_label,attendance_date,status,marked_by,created_at) VALUES(?,?,?,?,?,?) ON CONFLICT(user_id,event_label,attendance_date) DO UPDATE SET status=excluded.status,marked_by=excluded.marked_by",(uid,label,day,st,user()["id"],now()))
            audit("attendance",f"{uid}:{label}:{day}:{st}"); flash("Attendance saved.","success"); return redirect(url_for("attendance"))
    with connect() as c: rows=c.execute("SELECT a.*,u.name,u.reg_no FROM attendance a JOIN users u ON u.id=a.user_id ORDER BY a.attendance_date DESC LIMIT 150").fetchall()
    return render_template("attendance.html",cad=cad,rows=rows)
@app.route("/management/notices",methods=["GET","POST"])
@roles("admin","ano","suo","juo")
def notice_manage():
    if request.method=="POST":
        title=request.form.get("title","").strip(); body=request.form.get("body","").strip(); aud=request.form.get("audience","cadets")
        if title and body and aud in ("public","cadets","staff"):
            with connect() as c: c.execute("INSERT INTO notices(title,body,audience,created_by,created_at) VALUES(?,?,?,?,?)",(title,body,aud,user()["id"],now()))
            audit("notice",title); flash("Notice published.","success"); return redirect(url_for("notice_manage"))
        flash("Enter a title and notice.","danger")
    with connect() as c: rows=c.execute("SELECT * FROM notices ORDER BY id DESC").fetchall()
    return render_template("notices.html",rows=rows,management=True)
@app.route("/notices")
@login_required
def notices():
    u=user(); audiences=("public","cadets") if u["role"]=="cadet" else ("public","cadets","staff")
    with connect() as c: rows=c.execute("SELECT * FROM notices WHERE audience IN ("+",".join("?" for _ in audiences)+") ORDER BY id DESC",audiences).fetchall()
    return render_template("notices.html",rows=rows,management=False)
@app.route("/management/achievements",methods=["GET","POST"])
@roles("admin","ano")
def achievements():
    if request.method=="POST":
        uid=request.form.get("user_id",type=int); title=request.form.get("title","").strip(); details=request.form.get("details",""); day=request.form.get("award_date","")
        with connect() as c:
            valid=c.execute("SELECT id FROM users WHERE id=? AND role='cadet' AND status='approved'",(uid,)).fetchone()
            if valid and title: c.execute("INSERT INTO awards(user_id,title,details,award_date,created_by,created_at) VALUES(?,?,?,?,?,?)",(uid,title,details,day,user()["id"],now()))
            else: flash("Choose a valid cadet and enter a title.","danger"); return redirect(url_for("achievements"))
        audit("achievement",title); flash("Achievement saved.","success"); return redirect(url_for("achievements"))
    with connect() as c:
        cad=c.execute("SELECT id,name,reg_no FROM users WHERE role='cadet' AND status='approved' ORDER BY name").fetchall()
        rows=c.execute("SELECT a.*,u.name,u.reg_no FROM awards a JOIN users u ON u.id=a.user_id ORDER BY a.id DESC").fetchall()
    return render_template("achievements.html",cad=cad,rows=rows)
@app.route("/my-records")
@login_required
def my_records():
    with connect() as c:
        a=c.execute("SELECT * FROM attendance WHERE user_id=? ORDER BY attendance_date DESC",(user()["id"],)).fetchall()
        w=c.execute("SELECT * FROM awards WHERE user_id=? ORDER BY award_date DESC",(user()["id"],)).fetchall()
    return render_template("my_records.html",a=a,w=w)
@app.route("/management/reports")
@roles("admin","ano")
def reports():
    with connect() as c:
        cad=c.execute("SELECT status,COUNT(*) n FROM users WHERE role='cadet' GROUP BY status").fetchall()
        att=c.execute("SELECT status,COUNT(*) n FROM attendance GROUP BY status").fetchall()
    return render_template("reports.html",cad=cad,att=att)
@app.route("/management/cadets.csv")
@roles("admin","ano")
def export():
    with connect() as c: rows=c.execute("SELECT reg_no,name,email,phone,department,year,rank,status FROM users WHERE role='cadet' ORDER BY name").fetchall()
    s=io.StringIO(); w=csv.writer(s); w.writerow(["Registration","Name","Email","Phone","Department","Year","Rank","Status"]); w.writerows([tuple(r) for r in rows])
    r=make_response("\ufeff"+s.getvalue()); r.headers["Content-Type"]="text/csv; charset=utf-8"; r.headers["Content-Disposition"]="attachment; filename=ncc_cadets.csv"; return r
@app.route("/management/audit")
@roles("admin","ano")
def audit_view():
    with connect() as c: rows=c.execute("SELECT a.*,u.name actor FROM audit a LEFT JOIN users u ON u.id=a.actor_id ORDER BY a.id DESC LIMIT 200").fetchall()
    return render_template("audit.html",rows=rows)
@app.errorhandler(403)
def e403(e): return render_template("error.html",code=403,msg="You do not have permission to access this page."),403
@app.errorhandler(404)
def e404(e): return render_template("error.html",code=404,msg="Page not found."),404
@app.errorhandler(413)
def e413(e): return render_template("error.html",code=413,msg="Upload exceeds the configured request limit."),413
if __name__=="__main__": app.run(host="127.0.0.1",port=int(os.getenv("PORT","5000")),debug=os.getenv("FLASK_DEBUG")=="1")
