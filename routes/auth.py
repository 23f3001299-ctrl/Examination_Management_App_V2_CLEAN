
import re

from flask import Blueprint, request, jsonify
from flask_login import (
    login_user,
    logout_user,
    login_required,
    current_user
)
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from extensions import db
from models import User


auth_bp = Blueprint("auth", __name__)


# --------------------------------------------------
# Helper Functions
# --------------------------------------------------

def get_request_data():
    """
    Safely get JSON request data.
    Returns an empty dictionary if the JSON is invalid
    or the request body is not a JSON object.
    """
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return {}

    return data


def valid_email(email):
    pattern = r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
    return bool(re.fullmatch(pattern, email))


def user_response(user):
    """
    Return public user information.
    Never return the password or password hash.
    """
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "role": user.role,
        "department": user.department,
        "phone": user.phone
    }


# --------------------------------------------------
# Register API
# POST /api/auth/register
# --------------------------------------------------

@auth_bp.route("/register", methods=["POST"])
def register():

    data = get_request_data()

    name = str(data.get("name") or "").strip()
    email = str(data.get("email") or "").strip().lower()
    password = data.get("password")

    # Check required fields
    if not name or not email or password is None:
        return jsonify({
            "error": "Name, email and password are required"
        }), 400

    # Validate name
    if len(name) > 100:
        return jsonify({
            "error": "Name cannot exceed 100 characters"
        }), 400

    # Validate password type
    if not isinstance(password, str):
        return jsonify({
            "error": "Password must be text"
        }), 400

    # Validate email
    if len(email) > 120 or not valid_email(email):
        return jsonify({
            "error": "Enter a valid email address"
        }), 400

    # Validate password length
    if len(password) < 8:
        return jsonify({
            "error": "Password must contain at least 8 characters"
        }), 400

    # Check whether email already exists
    existing_user = User.query.filter(
        func.lower(User.email) == email
    ).first()

    if existing_user:
        return jsonify({
            "error": "Email already registered"
        }), 409

    # Create new student account
    user = User(
        name=name,
        email=email,
        role="student"
    )

    user.set_password(password)

    try:
        db.session.add(user)
        db.session.commit()

    except IntegrityError:
        db.session.rollback()

        return jsonify({
            "error": "Email already registered"
        }), 409

    except Exception:
        db.session.rollback()

        return jsonify({
            "error": "Unable to register account. Please try again."
        }), 500

    return jsonify({
        "message": "Registration successful. Please login.",
        "user": user_response(user)
    }), 201


# --------------------------------------------------
# Login API
# POST /api/auth/login
# --------------------------------------------------

@auth_bp.route("/login", methods=["POST"])
def login():

    data = get_request_data()

    email = str(data.get("email") or "").strip().lower()
    password = data.get("password")

    # Check required fields
    if not email or password is None:
        return jsonify({
            "error": "Email and password are required"
        }), 400

    # Validate password type
    if not isinstance(password, str):
        return jsonify({
            "error": "Invalid email or password"
        }), 401

    # Find user by email
    user = User.query.filter(
        func.lower(User.email) == email
    ).first()

    # Check credentials
    if not user or not user.check_password(password):
        return jsonify({
            "error": "Invalid email or password"
        }), 401

    # Check account status
    if not user.active:
        return jsonify({
            "error": "Account is inactive"
        }), 403

    # Create login session
    login_user(user)

    return jsonify({
        "message": "Login successful",
        "user": user_response(user)
    }), 200


# --------------------------------------------------
# Logout API
# POST /api/auth/logout
# --------------------------------------------------

@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():

    logout_user()

    return jsonify({
        "message": "Logged out successfully"
    }), 200


# --------------------------------------------------
# Get Current User API
# GET /api/auth/me
# --------------------------------------------------

@auth_bp.route("/me", methods=["GET"])
@login_required
def me():

    return jsonify(
        user_response(current_user)
    ), 200


# --------------------------------------------------
# Update Profile API
# PUT /api/auth/me
# --------------------------------------------------

@auth_bp.route("/me", methods=["PUT"])
@login_required
def update_profile():

    data = get_request_data()

    # Update name
    if "name" in data:

        name = str(data.get("name") or "").strip()

        if not name or len(name) > 100:
            return jsonify({
                "error": "Name must contain between 1 and 100 characters"
            }), 400

        current_user.name = name

    # Update phone number
    if "phone" in data:

        phone = str(data.get("phone") or "").strip()

        if len(phone) > 20:
            return jsonify({
                "error": "Phone number cannot exceed 20 characters"
            }), 400

        current_user.phone = phone or None

    # Update department
    if "department" in data:

        department = str(data.get("department") or "").strip()

        if len(department) > 100:
            return jsonify({
                "error": "Department cannot exceed 100 characters"
            }), 400

        current_user.department = department or None

    # Save changes
    try:
        db.session.commit()

    except Exception:
        db.session.rollback()

        return jsonify({
            "error": "Unable to update profile"
        }), 500

    return jsonify({
        "message": "Profile updated successfully",
        "user": user_response(current_user)
    }), 200
