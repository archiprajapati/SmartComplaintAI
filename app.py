from flask import (
    Flask, render_template, request,
    redirect, url_for, flash, session, jsonify
)

from werkzeug.security import (
    generate_password_hash,
    check_password_hash
)

from database.db import get_db_connection
from functools import wraps
from ai_analyzer import analyze_complaint
import uuid
import os


app = Flask(__name__)

# Set the SECRET_KEY environment variable before deployment.
# The fallback below is only for local development.
app.secret_key = os.environ.get(
    "SECRET_KEY",
    "smartcomplaintai-development-secret-change-before-deployment"
)


# =====================================================
# PREVENT BROWSER CACHE
# =====================================================

@app.after_request
def prevent_cache(response):

    response.headers["Cache-Control"] = (
        "no-cache, no-store, must-revalidate"
    )

    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"

    return response


# =====================================================
# CUSTOMER ACCESS PROTECTION
# =====================================================

def customer_required(route_function):

    @wraps(route_function)
    def wrapper(*args, **kwargs):

        if "user_id" not in session:
            flash("Please login first.", "error")
            return redirect(url_for("login_page"))

        if session.get("user_role") != "customer":
            flash("You are not authorized to access this page.", "error")
            return redirect(url_for("home"))

        return route_function(*args, **kwargs)

    return wrapper


# =====================================================
# ADMIN ACCESS PROTECTION
# =====================================================

def admin_required(route_function):

    @wraps(route_function)
    def wrapper(*args, **kwargs):

        if "user_id" not in session:
            flash("Please login first.", "error")
            return redirect(url_for("login_page"))

        if session.get("user_role") != "admin":
            flash("Admin access required.", "error")
            return redirect(url_for("home"))

        return route_function(*args, **kwargs)

    return wrapper


# =====================================================
# HOME PAGE - REAL DATABASE STATISTICS
# =====================================================

@app.route("/")
def home():

    connection = get_db_connection()

    if connection is None:

        flash("Unable to connect to the database.", "error")

        return render_template(
            "index.html",
            total_complaints=0,
            resolved_complaints=0,
            recent_complaints=[]
        )

    cursor = None

    try:

        cursor = connection.cursor(dictionary=True)

        # Actual complaint statistics
        cursor.execute("""
            SELECT
                COUNT(*) AS total_complaints,

                COALESCE(
                    SUM(
                        CASE
                            WHEN status = 'Resolved' THEN 1
                            ELSE 0
                        END
                    ),
                    0
                ) AS resolved_complaints

            FROM complaints
        """)

        statistics = cursor.fetchone()

        # Actual recent complaints
        cursor.execute("""
            SELECT
                ticket_id,
                title,
                category,
                priority,
                created_at

            FROM complaints

            ORDER BY created_at DESC

            LIMIT 3
        """)

        recent_complaints = cursor.fetchall()

        return render_template(
            "index.html",
            total_complaints=statistics["total_complaints"],
            resolved_complaints=statistics["resolved_complaints"],
            recent_complaints=recent_complaints
        )

    except Exception:

        app.logger.exception("Home Dashboard Error")

        return render_template(
            "index.html",
            total_complaints=0,
            resolved_complaints=0,
            recent_complaints=[]
        )

    finally:

        if cursor:
            cursor.close()

        connection.close()


# =====================================================
# HEALTH CHECK
# =====================================================

@app.route("/health")
def health():

    return {
        "status": "success",
        "message": "SmartComplaintAI is running!"
    }


# =====================================================
# CUSTOMER REGISTRATION
# =====================================================

@app.route("/register", methods=["GET", "POST"])
def register_page():

    if request.method == "POST":

        full_name = request.form.get(
            "full_name", ""
        ).strip()

        email = request.form.get(
            "email", ""
        ).strip().lower()

        phone = request.form.get(
            "phone", ""
        ).strip()

        password = request.form.get("password", "")

        confirm_password = request.form.get(
            "confirm_password", ""
        )

        if not full_name or not email or not password:

            flash("Please fill in all required fields.", "error")

            return redirect(url_for("register_page"))

        if password != confirm_password:

            flash("Passwords do not match.", "error")

            return redirect(url_for("register_page"))

        if len(password) < 8:

            flash(
                "Password must contain at least 8 characters.",
                "error"
            )

            return redirect(url_for("register_page"))

        connection = get_db_connection()

        if connection is None:

            flash("Database connection failed.", "error")

            return redirect(url_for("register_page"))

        cursor = None

        try:

            cursor = connection.cursor()

            cursor.execute(
                "SELECT id FROM users WHERE email = %s",
                (email,)
            )

            if cursor.fetchone():

                flash(
                    "This email is already registered.",
                    "error"
                )

                return redirect(url_for("register_page"))

            hashed_password = generate_password_hash(password)

            # Public registration always creates a customer.
            cursor.execute("""
                INSERT INTO users
                (
                    full_name,
                    email,
                    phone,
                    password,
                    role
                )

                VALUES (%s, %s, %s, %s, %s)
            """, (
                full_name,
                email,
                phone,
                hashed_password,
                "customer"
            ))

            connection.commit()

            flash(
                "Registration successful! Please log in.",
                "success"
            )

            return redirect(url_for("login_page"))

        except Exception:

            connection.rollback()

            app.logger.exception("Registration Error")

            flash(
                "Something went wrong. Please try again.",
                "error"
            )

            return redirect(url_for("register_page"))

        finally:

            if cursor:
                cursor.close()

            connection.close()

    return render_template("register.html")


# =====================================================
# LOGIN
# =====================================================

@app.route("/login", methods=["GET", "POST"])
def login_page():

    if request.method == "POST":

        email = request.form.get(
            "email", ""
        ).strip().lower()

        password = request.form.get("password", "")

        if not email or not password:

            flash(
                "Please enter email and password.",
                "error"
            )

            return redirect(url_for("login_page"))

        connection = get_db_connection()

        if connection is None:

            flash("Database connection failed.", "error")

            return redirect(url_for("login_page"))

        cursor = None

        try:

            cursor = connection.cursor(dictionary=True)

            cursor.execute(
                "SELECT * FROM users WHERE email = %s",
                (email,)
            )

            user = cursor.fetchone()

            if user and check_password_hash(
                user["password"],
                password
            ):

                session.clear()

                session["user_id"] = user["id"]
                session["user_name"] = user["full_name"]
                session["user_role"] = user["role"]

                flash(
                    "Login successful! Welcome back.",
                    "success"
                )

                if user["role"] == "admin":

                    return redirect(
                        url_for("admin_dashboard_page")
                    )

                return redirect(
                    url_for("my_complaints_page")
                )

            flash(
                "Invalid email or password.",
                "error"
            )

            return redirect(url_for("login_page"))

        except Exception:

            app.logger.exception("Login Error")

            flash(
                "Something went wrong. Please try again.",
                "error"
            )

            return redirect(url_for("login_page"))

        finally:

            if cursor:
                cursor.close()

            connection.close()

    return render_template("login.html")


# =====================================================
# LOGOUT
# =====================================================

@app.route("/logout")
def logout():

    session.clear()

    flash(
        "You have been logged out successfully.",
        "success"
    )

    return redirect(url_for("login_page"))


# =====================================================
# SUBMIT CUSTOMER COMPLAINT
# =====================================================

@app.route("/submit-complaint", methods=["GET", "POST"])
@customer_required
def submit_complaint_page():

    if request.method == "GET":

        return render_template("submit_complaint.html")

    title = request.form.get(
        "title", ""
    ).strip()

    description = request.form.get(
        "description", ""
    ).strip()

    product_service = request.form.get(
        "product_service", ""
    ).strip()

    if not title or not description or not product_service:

        flash(
            "Please fill in all required fields.",
            "error"
        )

        return redirect(url_for("submit_complaint_page"))

    connection = get_db_connection()

    if connection is None:

        flash("Database connection failed.", "error")

        return redirect(url_for("submit_complaint_page"))

    cursor = None

    try:

        cursor = connection.cursor()

        # Generate unique ticket ID
        ticket_id = "SCA-" + uuid.uuid4().hex[:12].upper()

        # Analyze the real customer's complaint
        complaint_text = (
            title + " " +
            product_service + " " +
            description
        )

        prediction = None

        try:

            prediction = analyze_complaint(complaint_text)

        except Exception:

            app.logger.exception("AI Analysis Failed")

        # AI results or pending fallback
        if prediction:

            category = prediction["category"]
            priority = prediction["priority"]
            sentiment = prediction["sentiment"]

        else:

            category = "Pending AI Analysis"
            priority = "Medium"
            sentiment = "Pending"

        # Save actual complaint
        cursor.execute("""
            INSERT INTO complaints
            (
                ticket_id,
                user_id,
                title,
                description,
                product_service,
                category,
                priority,
                sentiment,
                status
            )

            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            ticket_id,
            session["user_id"],
            title,
            description,
            product_service,
            category,
            priority,
            sentiment,
            "Pending"
        ))

        complaint_id = cursor.lastrowid

        # Save AI prediction history
        if prediction:

            cursor.execute("""
                INSERT INTO ai_predictions
                (
                    complaint_id,
                    predicted_category,
                    predicted_priority,
                    predicted_sentiment,
                    confidence_score
                )

                VALUES (%s, %s, %s, %s, %s)
            """, (
                complaint_id,
                category,
                priority,
                sentiment,
                prediction["confidence_score"]
            ))

        connection.commit()

        if prediction:

            flash(
                f"Complaint submitted successfully! "
                f"Ticket ID: {ticket_id}. "
                f"AI category: {category}.",
                "success"
            )

        else:

            flash(
                f"Complaint saved successfully! "
                f"Ticket ID: {ticket_id}. "
                "AI analysis is pending.",
                "warning"
            )

        return redirect(url_for("my_complaints_page"))

    except Exception:

        connection.rollback()

        app.logger.exception("Complaint Submission Failed")

        flash(
            "Unable to submit complaint. Please try again.",
            "error"
        )

        return redirect(url_for("submit_complaint_page"))

    finally:

        if cursor:
            cursor.close()

        connection.close()
        # =====================================================
# CUSTOMER - MY COMPLAINTS
# =====================================================

@app.route("/my-complaints")
@customer_required
def my_complaints_page():

    connection = get_db_connection()

    if connection is None:

        flash("Database connection failed.", "error")

        return redirect(url_for("home"))

    cursor = None

    try:

        cursor = connection.cursor(dictionary=True)

        # Get unread notification count
        cursor.execute("""
            SELECT COUNT(*) AS unread_count
            FROM notifications
            WHERE user_id = %s
            AND is_read = FALSE
        """, (session["user_id"],))

        notification_data = cursor.fetchone()

        unread_count = notification_data["unread_count"]

        # Get customer's complaints.
        # These joins avoid subqueries inside JOIN ON,
        # which are not supported by TiDB.
        cursor.execute("""
            SELECT
                c.id,
                c.ticket_id,
                c.user_id,
                c.title,
                c.product_service,
                c.category,
                c.priority,
                c.sentiment,
                c.status,
                c.created_at,

                ap.confidence_score,
                cr.response AS admin_response

            FROM complaints c

            LEFT JOIN (
                SELECT complaint_id, MAX(id) AS latest_prediction_id
                FROM ai_predictions
                GROUP BY complaint_id
            ) latest_ap
                ON latest_ap.complaint_id = c.id

            LEFT JOIN ai_predictions ap
                ON ap.id = latest_ap.latest_prediction_id

            LEFT JOIN (
                SELECT complaint_id, MAX(id) AS latest_response_id
                FROM complaint_responses
                GROUP BY complaint_id
            ) latest_cr
                ON latest_cr.complaint_id = c.id

            LEFT JOIN complaint_responses cr
                ON cr.id = latest_cr.latest_response_id

            WHERE c.user_id = %s

            ORDER BY c.created_at DESC
        """, (session["user_id"],))

        complaints = cursor.fetchall()

        print(
            "Customer complaint count:",
            len(complaints)
        )

        return render_template(
            "my_complaints.html",
            complaints=complaints,
            unread_count=unread_count
        )

    except Exception:

        app.logger.exception("My Complaints Error")

        flash(
            "Unable to load your complaints.",
            "error"
        )

        return redirect(url_for("home"))

    finally:

        if cursor:
            cursor.close()

        connection.close()


# =====================================================
# ADMIN DASHBOARD - ALL CUSTOMER COMPLAINTS
# =====================================================

@app.route("/admin-dashboard")
@admin_required
def admin_dashboard_page():

    connection = get_db_connection()

    if connection is None:

        flash("Database connection failed.", "error")

        return redirect(url_for("home"))

    cursor = None

    try:

        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                c.id,
                c.ticket_id,
                c.title,
                c.description,
                c.product_service,
                c.category,
                c.priority,
                c.sentiment,
                c.status,
                c.created_at,

                ap.confidence_score,
                u.full_name,
                u.email,
                cr.response AS admin_response

            FROM complaints c

            INNER JOIN users u
                ON c.user_id = u.id

            LEFT JOIN (
                SELECT complaint_id, MAX(id) AS latest_prediction_id
                FROM ai_predictions
                GROUP BY complaint_id
            ) latest_ap
                ON latest_ap.complaint_id = c.id

            LEFT JOIN ai_predictions ap
                ON ap.id = latest_ap.latest_prediction_id

            LEFT JOIN (
                SELECT complaint_id, MAX(id) AS latest_response_id
                FROM complaint_responses
                GROUP BY complaint_id
            ) latest_cr
                ON latest_cr.complaint_id = c.id

            LEFT JOIN complaint_responses cr
                ON cr.id = latest_cr.latest_response_id

            ORDER BY c.created_at DESC
        """)

        complaints = cursor.fetchall()

        print(
            "Total complaints found:",
            len(complaints)
        )

        return render_template(
            "admin_dashboard.html",
            complaints=complaints
        )

    except Exception:

        app.logger.exception("Admin Dashboard Error")

        flash(
            "Unable to load dashboard data.",
            "error"
        )

        return redirect(url_for("home"))

    finally:

        if cursor:
            cursor.close()

        connection.close()
        # =====================================================
# ADMIN - UPDATE COMPLAINT STATUS
# =====================================================

@app.route(
    "/update-complaint-status/<int:complaint_id>",
    methods=["POST"]
)
@admin_required
def update_complaint_status(complaint_id):

    new_status = request.form.get("status", "").strip()

    allowed_statuses = [
        "Pending",
        "In Progress",
        "Resolved"
    ]

    if new_status not in allowed_statuses:
        flash("Invalid complaint status.", "error")
        return redirect(url_for("admin_dashboard_page"))

    connection = get_db_connection()

    if connection is None:
        flash("Database connection failed.", "error")
        return redirect(url_for("admin_dashboard_page"))

    cursor = None

    try:

        cursor = connection.cursor()

        cursor.execute("""
            SELECT user_id, status
            FROM complaints
            WHERE id = %s
        """, (complaint_id,))

        complaint = cursor.fetchone()

        if not complaint:
            flash("Complaint not found.", "error")
            return redirect(url_for("admin_dashboard_page"))

        customer_id = complaint[0]
        old_status = complaint[1]

        cursor.execute("""
            UPDATE complaints
            SET status = %s
            WHERE id = %s
        """, (new_status, complaint_id))

        # Create notification only when status actually changes.
        if old_status != new_status:

            notification_message = (
                f"Your complaint status has been updated "
                f"from {old_status} to {new_status}."
            )

            cursor.execute("""
                INSERT INTO notifications
                (
                    user_id,
                    complaint_id,
                    message,
                    notification_type
                )
                VALUES (%s, %s, %s, %s)
            """, (
                customer_id,
                complaint_id,
                notification_message,
                "Status Update"
            ))

        connection.commit()

        if old_status != new_status:
            flash(
                "Complaint status and customer notification updated successfully!",
                "success"
            )
        else:
            flash(
                "Complaint status is unchanged.",
                "success"
            )

    except Exception:

        connection.rollback()
        app.logger.exception("Status Update Error")

        flash(
            "Unable to update complaint status.",
            "error"
        )

    finally:

        if cursor:
            cursor.close()

        connection.close()

    return redirect(url_for("admin_dashboard_page"))


# =====================================================
# ADMIN - SEND RESPONSE TO CUSTOMER
# =====================================================

@app.route(
    "/admin-response/<int:complaint_id>",
    methods=["POST"]
)
@admin_required
def admin_response(complaint_id):

    response_text = request.form.get(
        "response", ""
    ).strip()

    if not response_text:
        flash(
            "Please enter a response before submitting.",
            "error"
        )
        return redirect(url_for("admin_dashboard_page"))

    connection = get_db_connection()

    if connection is None:
        flash("Database connection failed.", "error")
        return redirect(url_for("admin_dashboard_page"))

    cursor = None

    try:

        cursor = connection.cursor()

        # Find the customer who submitted this complaint.
        cursor.execute("""
            SELECT user_id
            FROM complaints
            WHERE id = %s
        """, (complaint_id,))

        complaint = cursor.fetchone()

        if not complaint:
            flash("Complaint not found.", "error")
            return redirect(url_for("admin_dashboard_page"))

        customer_id = complaint[0]

        # Save admin response.
        cursor.execute("""
            INSERT INTO complaint_responses
            (
                complaint_id,
                admin_id,
                response
            )
            VALUES (%s, %s, %s)
        """, (
            complaint_id,
            session["user_id"],
            response_text
        ))

        # Create customer notification.
        notification_message = (
            f"The admin has responded to your complaint. "
            f"Response: {response_text}"
        )

        cursor.execute("""
            INSERT INTO notifications
            (
                user_id,
                complaint_id,
                message,
                notification_type
            )
            VALUES (%s, %s, %s, %s)
        """, (
            customer_id,
            complaint_id,
            notification_message,
            "Admin Response"
        ))

        connection.commit()

        flash(
            "Response sent and customer notified successfully!",
            "success"
        )

    except Exception:

        connection.rollback()
        app.logger.exception("Admin Response Error")

        flash(
            "Unable to submit response.",
            "error"
        )

    finally:

        if cursor:
            cursor.close()

        connection.close()

    return redirect(url_for("admin_dashboard_page"))


# =====================================================
# CUSTOMER - VIEW NOTIFICATIONS
# =====================================================

@app.route("/notifications")
@customer_required
def customer_notifications():

    connection = get_db_connection()

    if connection is None:
        flash("Database connection failed.", "error")
        return redirect(url_for("home"))

    cursor = None

    try:

        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                n.id,
                n.complaint_id,
                n.message,
                n.notification_type,
                n.is_read,
                n.created_at,
                c.ticket_id

            FROM notifications n

            INNER JOIN complaints c
                ON n.complaint_id = c.id

            WHERE n.user_id = %s

            ORDER BY n.created_at DESC
        """, (session["user_id"],))

        notifications = cursor.fetchall()

        unread_count = sum(
            1 for notification in notifications
            if not notification["is_read"]
        )

        return render_template(
            "notifications.html",
            notifications=notifications,
            unread_count=unread_count
        )

    except Exception:

        app.logger.exception("Customer Notifications Error")

        flash(
            "Unable to load notifications.",
            "error"
        )

        return redirect(url_for("home"))

    finally:

        if cursor:
            cursor.close()

        connection.close()


# =====================================================
# CUSTOMER - MARK NOTIFICATION AS READ
# =====================================================

@app.route(
    "/mark-notification-read/<int:notification_id>",
    methods=["POST"]
)
@customer_required
def mark_notification_read(notification_id):

    connection = get_db_connection()

    if connection is None:
        flash("Database connection failed.", "error")
        return redirect(url_for("customer_notifications"))

    cursor = None

    try:

        cursor = connection.cursor()

        cursor.execute("""
            UPDATE notifications

            SET is_read = TRUE

            WHERE id = %s
            AND user_id = %s
        """, (
            notification_id,
            session["user_id"]
        ))

        if cursor.rowcount == 0:

            flash(
                "Notification not found.",
                "error"
            )

        else:

            connection.commit()

            flash(
                "Notification marked as read.",
                "success"
            )

    except Exception:

        connection.rollback()
        app.logger.exception("Mark Notification Read Error")

        flash(
            "Unable to update notification.",
            "error"
        )

    finally:

        if cursor:
            cursor.close()

        connection.close()

    return redirect(url_for("customer_notifications"))


# =====================================================
# CUSTOMER - MARK ALL NOTIFICATIONS AS READ
# =====================================================

@app.route(
    "/mark-all-notifications-read",
    methods=["POST"]
)
@customer_required
def mark_all_notifications_read():

    connection = get_db_connection()

    if connection is None:
        flash("Database connection failed.", "error")
        return redirect(url_for("customer_notifications"))

    cursor = None

    try:

        cursor = connection.cursor()

        cursor.execute("""
            UPDATE notifications
            SET is_read = TRUE
            WHERE user_id = %s
            AND is_read = FALSE
        """, (session["user_id"],))

        connection.commit()

        flash(
            "All notifications marked as read.",
            "success"
        )

    except Exception:

        connection.rollback()
        app.logger.exception("Mark All Notifications Read Error")

        flash(
            "Unable to mark all notifications as read.",
            "error"
        )

    finally:

        if cursor:
            cursor.close()

        connection.close()

    return redirect(url_for("customer_notifications"))


# =====================================================
# CUSTOMER - CHECK NOTIFICATION UPDATES
# =====================================================

@app.route("/notification-status")
@customer_required
def notification_status():

    connection = get_db_connection()

    if connection is None:
        return jsonify({
            "success": False,
            "unread_count": 0
        }), 500

    cursor = None

    try:

        # dictionary=True is required because the result
        # is accessed by column name.
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT COUNT(*) AS unread_count
            FROM notifications
            WHERE user_id = %s
            AND is_read = FALSE
        """, (session["user_id"],))

        result = cursor.fetchone()

        return jsonify({
            "success": True,
            "unread_count": result["unread_count"]
        })

    except Exception:

        app.logger.exception("Notification Status Error")

        return jsonify({
            "success": False,
            "unread_count": 0
        }), 500

    finally:

        if cursor:
            cursor.close()

        connection.close()


# =====================================================
# RUN APPLICATION
# =====================================================

if __name__ == "__main__":

    app.run(debug=True) 
