
import os
from functools import wraps

from flask import (
    Flask, render_template, request,
    redirect, url_for, flash
)

from flask_login import (
    LoginManager, login_user, login_required,
    logout_user, current_user
)

from dotenv import load_dotenv
from models import db, User, AccessRequest


# Load environment variables
load_dotenv()


# Flask application setup
app = Flask(__name__, instance_relative_config=True)

app.config["SECRET_KEY"] = os.getenv(
    "SECRET_KEY", "local-development-key"
)

app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///consentchain.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

os.makedirs(app.instance_path, exist_ok=True)

db.init_app(app)


# Login manager setup
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


# Role-based access control
def role_required(required_role):

    def decorator(function):

        @wraps(function)
        @login_required
        def wrapper(*args, **kwargs):

            if current_user.role != required_role:
                flash(
                    "You are not authorized to access this page.",
                    "error"
                )
                return redirect(url_for("home"))

            return function(*args, **kwargs)

        return wrapper

    return decorator


# Home page
@app.route("/")
def home():

    if current_user.is_authenticated:

        if current_user.role == "customer":
            return redirect(url_for("customer_dashboard"))

        return redirect(url_for("organization_dashboard"))

    return redirect(url_for("login"))


# Registration
@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")
        role = request.form.get("role", "")

        if not name or not email or not password:
            flash("Please complete all required fields.", "error")
            return redirect(url_for("register"))

        if role not in ["customer", "organization"]:
            flash("Please select a valid account type.", "error")
            return redirect(url_for("register"))

        if len(password) < 8:
            flash(
                "Password must contain at least 8 characters.",
                "error"
            )
            return redirect(url_for("register"))

        if password != confirm_password:
            flash("Passwords do not match.", "error")
            return redirect(url_for("register"))

        existing_user = User.query.filter_by(email=email).first()

        if existing_user:
            flash("This email is already registered.", "error")
            return redirect(url_for("register"))

        new_user = User(
            name=name,
            email=email,
            role=role
        )

        new_user.set_password(password)

        db.session.add(new_user)
        db.session.commit()

        flash(
            "Account created successfully. Please sign in.",
            "success"
        )

        return redirect(url_for("login"))

    return render_template("register.html")


# Login
@app.route("/login", methods=["GET", "POST"])
def login():

    if current_user.is_authenticated:
        return redirect(url_for("home"))

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = User.query.filter_by(email=email).first()

        if user and user.check_password(password):

            login_user(user)

            return redirect(url_for("home"))

        flash("Invalid email or password.", "error")

    return render_template("login.html")


# Customer dashboard
@app.route("/customer/dashboard")
@role_required("customer")
def customer_dashboard():

    requests = AccessRequest.query.filter_by(
        customer_id=current_user.id
    ).order_by(
        AccessRequest.created_at.desc()
    ).all()

    active_count = sum(
        r.status == "approved" for r in requests
    )

    pending_count = sum(
        r.status == "pending" for r in requests
    )

    withdrawn_count = sum(
        r.status == "withdrawn" for r in requests
    )

    return render_template(
        "customer_dashboard.html",
        user=current_user,
        requests=requests,
        active_count=active_count,
        pending_count=pending_count,
        withdrawn_count=withdrawn_count
    )


# Organisation dashboard
@app.route("/organization/dashboard")
@role_required("organization")
def organization_dashboard():

    all_requests = AccessRequest.query.all()

    print("\n========== DEBUG INFO ==========")
    print("Logged-in organization ID:", current_user.id)
    print("Total requests in database:", len(all_requests))

    for r in all_requests:
        print(
            "Request ID:", r.id,
            "| Customer ID:", r.customer_id,
            "| Organization ID:", r.organization_id,
            "| Status:", r.status
        )

    requests = AccessRequest.query.filter_by(
        organization_id=current_user.id
    ).order_by(
        AccessRequest.created_at.desc()
    ).all()

    print("Requests for this organization:", len(requests))
    print("================================\n")

    total_count = len(requests)

    approved_count = sum(
        r.status == "approved" for r in requests
    )

    pending_count = sum(
        r.status == "pending" for r in requests
    )

    return render_template(
        "organization_dashboard.html",
        user=current_user,
        requests=requests,
        total_count=total_count,
        approved_count=approved_count,
        pending_count=pending_count
    )



# Create access request
@app.route("/create-request", methods=["GET", "POST"])
@role_required("organization")
def create_request():

    if request.method == "POST":

        customer_email = request.form.get(
            "customer_email", ""
        ).strip().lower()

        data_requested = request.form.get(
            "data_requested", ""
        ).strip()

        purpose = request.form.get(
            "purpose", ""
        ).strip()

        duration_days = request.form.get(
            "duration_days", type=int
        )

        # Find customer
        customer = User.query.filter_by(
            email=customer_email,
            role="customer"
        ).first()

        if not customer:
            flash(
                "No customer account found with that email.",
                "error"
            )
            return redirect(url_for("create_request"))

        # Validate requested data
        valid_data = [
                "Account balance",
                  "Transaction history",
                  "Income details",
                  "Account statement"
                  ]
    

        if data_requested not in valid_data:
            flash("Please select valid financial data.", "error")
            return redirect(url_for("create_request"))

        # Validate purpose and duration
        if not purpose or duration_days not in [1, 7, 30]:
            flash(
                "Please enter a purpose and select a valid duration.",
                "error"
            )
            return redirect(url_for("create_request"))

        # Create new request
        new_request = AccessRequest(
            customer_id=customer.id,
            organization_id=current_user.id,
            data_requested=data_requested,
            purpose=purpose,
            duration_days=duration_days,
            status="pending"
        )

        db.session.add(new_request)
        db.session.commit()

        flash(
            "Access request sent to the customer.",
            "success"
        )

        return redirect(url_for("organization_dashboard"))

    return render_template("create_request.html")


# Customer approves or rejects a request
@app.route(
    "/customer/request/<int:request_id>/<action>",
    methods=["POST"]
)
@role_required("customer")
def respond_to_request(request_id, action):

    access_request = db.session.get(
        AccessRequest, request_id
    )

    if (
        not access_request
        or access_request.customer_id != current_user.id
    ):
        flash("Request not found.", "error")
        return redirect(url_for("customer_dashboard"))

    if access_request.status != "pending":
        flash(
            "This request has already been processed.",
            "error"
        )
        return redirect(url_for("customer_dashboard"))

    if action == "approve":

        access_request.status = "approved"

        flash(
            "You approved the access request.",
            "success"
        )

    elif action == "reject":

        access_request.status = "rejected"

        flash(
            "You rejected the access request.",
            "success"
        )

    else:

        flash("Invalid action.", "error")
        return redirect(url_for("customer_dashboard"))

    db.session.commit()

    return redirect(url_for("customer_dashboard"))

# Customer withdraws previously approved permission
@app.route(
    "/customer/withdraw/<int:request_id>",
    methods=["POST"]
)
@role_required("customer")
def withdraw_consent(request_id):

    access_request = db.session.get(
        AccessRequest, request_id
    )

    if (
        not access_request
        or access_request.customer_id != current_user.id
    ):
        flash("Request not found.", "error")
        return redirect(url_for("customer_dashboard"))

    if access_request.status != "approved":
        flash(
            "Only approved permissions can be withdrawn.",
            "error"
        )
        return redirect(url_for("customer_dashboard"))

    access_request.status = "withdrawn"

    db.session.commit()

    flash(
        "Permission withdrawn successfully.",
        "success"
    )

    return redirect(url_for("customer_dashboard"))



# Logout
@app.route("/logout", methods=["POST"])
@login_required
def logout():

    logout_user()

    flash("You have been logged out.", "success")

    return redirect(url_for("login"))


# Create database tables
with app.app_context():
    db.create_all()


# Run application
if __name__ == "__main__":
    app.run(debug=True, port=5001)

