"""Authentication: register (FR-01), login/logout (FR-02). Raw SQL only."""
import functools

from flask import (Blueprint, abort, flash, g, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from app.db import get_db, query

bp = Blueprint("auth", __name__, url_prefix="/auth")


def load_logged_in_user():
    """Load the logged-in user into g.user before every request."""
    user_id = session.get("user_id")
    if user_id is None:
        g.user = None
    else:
        g.user = query(
            "SELECT user_id, full_name, email, role, is_active "
            "FROM users WHERE user_id = %s",
            (user_id,), one=True)
        # auto-clear session if the account was deactivated
        if g.user and not g.user["is_active"]:
            session.clear()
            g.user = None


def login_required(view):
    """Redirect unauthenticated visitors to the login page."""
    @functools.wraps(view)
    def wrapped(**kwargs):
        if g.user is None:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("auth.login", next=request.path))
        return view(**kwargs)
    return wrapped


def roles_required(*roles):
    """Abort 403 unless the current user holds one of the given roles."""
    def decorator(view):
        @functools.wraps(view)
        def wrapped(**kwargs):
            if g.user is None:
                flash("Please log in to continue.", "warning")
                return redirect(url_for("auth.login", next=request.path))
            if g.user["role"] not in roles:
                abort(403)
            return view(**kwargs)
        return wrapped
    return decorator


# ── FR-01: Register ───────────────────────────────────────────────────────────

@bp.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("main.index"))

    if request.method == "POST":
        full_name     = request.form.get("full_name", "").strip()
        email         = request.form.get("email", "").strip().lower()
        password      = request.form.get("password", "")
        phone         = request.form.get("phone", "").strip() or None
        role          = request.form.get("role", "customer")
        company_title = request.form.get("company_title", "").strip() or None
        tax_number    = request.form.get("tax_number", "").strip() or None

        errors = []
        if not full_name:
            errors.append("Full name is required.")
        if not email or "@" not in email:
            errors.append("A valid e-mail address is required.")
        if len(password) < 8:
            errors.append("Password must be at least 8 characters.")
        if role not in ("customer", "owner"):
            errors.append("Invalid role selected.")
        if role == "owner" and not company_title:
            errors.append("Company title is required for owner accounts.")

        if not errors:
            if query("SELECT user_id FROM users WHERE email = %s", (email,), one=True):
                errors.append("That e-mail address is already registered.")

        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("auth/register.html", form=request.form)

        pw_hash = generate_password_hash(password)
        db = get_db()
        cur = db.cursor()
        try:
            cur.execute(
                "INSERT INTO users (full_name, email, password_hash, phone, role) "
                "VALUES (%s, %s, %s, %s, %s)",
                (full_name, email, pw_hash, phone, role))
            user_id = cur.lastrowid
            if role == "owner":
                cur.execute(
                    "INSERT INTO business_owners (user_id, company_title, tax_number) "
                    "VALUES (%s, %s, %s)",
                    (user_id, company_title, tax_number))
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            cur.close()

        flash("Account created. Please log in.", "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/register.html", form={})


# ── FR-02: Login / Logout ─────────────────────────────────────────────────────

@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("main.index"))

    if request.method == "POST":
        email    = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        next_url = request.form.get("next", "").strip() or url_for("main.index")

        user = query(
            "SELECT user_id, full_name, password_hash, role, is_active "
            "FROM users WHERE email = %s",
            (email,), one=True)

        if user is None or not check_password_hash(user["password_hash"], password):
            flash("Invalid e-mail or password.", "danger")
            return render_template("auth/login.html", form=request.form, next=next_url)

        if not user["is_active"]:
            flash("Your account has been deactivated. Contact support.", "danger")
            return render_template("auth/login.html", form=request.form, next=next_url)

        session.clear()
        session["user_id"] = user["user_id"]
        flash(f"Welcome back, {user['full_name']}!", "success")

        # Admin goes straight to the dashboard
        if user["role"] == "admin":
            return redirect(url_for("admin.stats"))
        return redirect(next_url)

    next_url = request.args.get("next", "")
    return render_template("auth/login.html", form={}, next=next_url)


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("auth.login"))
