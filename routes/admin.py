
from datetime import datetime

from flask import Blueprint, request, jsonify, current_app
from flask_login import login_required, current_user
from sqlalchemy import func

from extensions import db, cache
from models import (
    User,
    Course,
    Examination,
    ExaminationSlot,
    Booking,
    Evaluation,
    Rubric,
    ExaminationAssignment,
    Notification
)

admin_bp = Blueprint("admin", __name__)


# =========================================================
# ADMIN ACCESS
# =========================================================

def is_admin():
    return (
        current_user.is_authenticated
        and current_user.role == "admin"
    )


def admin_required():
    if not is_admin():
        return jsonify({"error": "Access denied"}), 403
    return None


def create_notification(
    user_id,
    title,
    message,
    notification_type="General"
):
    notification = Notification(
        user_id=user_id,
        title=title,
        message=message,
        notification_type=notification_type
    )
    db.session.add(notification)
    return notification


def slot_conflict(
    examiner_id,
    slot_date,
    start_time,
    end_time,
    exclude_id=None
):
    """
    Return an overlapping active slot for this examiner.
    Cancelled slots must not block a new or rescheduled slot.
    """
    query = ExaminationSlot.query.filter(
        ExaminationSlot.examiner_id == examiner_id,
        ExaminationSlot.date == slot_date,
        ExaminationSlot.status != "Cancelled",
        ExaminationSlot.start_time < end_time,
        ExaminationSlot.end_time > start_time
    )

    if exclude_id is not None:
        query = query.filter(
            ExaminationSlot.id != exclude_id
        )

    return query.first()


# =========================================================
# REDIS RUBRIC CACHE INVALIDATION
# =========================================================

def invalidate_rubric_cache(exam_id):
    """
    Delete cached rubrics after an admin changes them.
    Must use the same cache key as examiner.py.
    """
    try:
        cache.delete(f"exam_rubrics_{exam_id}")
    except Exception:
        current_app.logger.exception(
            "Unable to invalidate rubric cache for examination %s",
            exam_id
        )


# =========================================================
# ADMIN DASHBOARD
# =========================================================

@admin_bp.route("/dashboard", methods=["GET"])
@login_required
def dashboard():
    denied = admin_required()
    if denied:
        return denied

    return jsonify({
        "courses": Course.query.count(),
        "examinations": Examination.query.count(),
        "students": User.query.filter(
            func.lower(func.trim(User.role)) == "student"
        ).count(),
        "examiners": User.query.filter_by(
            role="examiner"
        ).count(),
        "slots": ExaminationSlot.query.count(),
        "bookings": Booking.query.count(),
        "assignments": ExaminationAssignment.query.count(),
        "notifications": Notification.query.count()
    })


# =========================================================
# COURSES
# =========================================================

@admin_bp.route("/courses", methods=["GET", "POST"])
@login_required
def courses():
    denied = admin_required()
    if denied:
        return denied

    if request.method == "POST":
        data = request.get_json(silent=True) or {}

        code = str(data.get("code", "")).strip()
        name = str(data.get("name", "")).strip()
        description = str(
            data.get("description", "")
        ).strip()

        if not code or not name:
            return jsonify({
                "error": "Course code and name are required"
            }), 400

        if Course.query.filter_by(code=code).first():
            return jsonify({
                "error": "Course code already exists"
            }), 409

        course = Course(
            code=code,
            name=name,
            description=description
        )

        try:
            db.session.add(course)
            db.session.commit()
        except Exception:
            db.session.rollback()
            return jsonify({
                "error": "Unable to create course"
            }), 500

        return jsonify({
            "message": "Course created successfully",
            "id": course.id
        }), 201

    all_courses = Course.query.order_by(
        Course.id.desc()
    ).all()

    return jsonify([
        {
            "id": course.id,
            "code": course.code,
            "name": course.name,
            "description": course.description,
            "status": course.status
        }
        for course in all_courses
    ])


@admin_bp.route(
    "/courses/<int:course_id>",
    methods=["PUT", "DELETE"]
)
@login_required
def manage_course(course_id):
    denied = admin_required()
    if denied:
        return denied

    course = db.session.get(Course, course_id)

    if not course:
        return jsonify({
            "error": "Course not found"
        }), 404

    if request.method == "DELETE":
        if course.examinations:
            return jsonify({
                "error": "Remove associated examinations first"
            }), 409

        try:
            db.session.delete(course)
            db.session.commit()
        except Exception:
            db.session.rollback()
            return jsonify({
                "error": "Unable to delete course"
            }), 500

        return jsonify({
            "message": "Course deleted successfully"
        })

    data = request.get_json(silent=True) or {}

    if "code" in data:
        code = str(data["code"]).strip()

        if not code:
            return jsonify({
                "error": "Course code cannot be empty"
            }), 400

        existing = Course.query.filter(
            Course.code == code,
            Course.id != course_id
        ).first()

        if existing:
            return jsonify({
                "error": "Course code already exists"
            }), 409

        course.code = code

    if "name" in data:
        name = str(data["name"]).strip()

        if not name:
            return jsonify({
                "error": "Course name cannot be empty"
            }), 400

        course.name = name

    if "description" in data:
        course.description = data["description"]

    if "status" in data:
        course.status = data["status"]

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        return jsonify({
            "error": "Unable to update course"
        }), 500

    return jsonify({
        "message": "Course updated successfully"
    })


# =========================================================
# EXAMINATIONS
# =========================================================

@admin_bp.route("/examinations", methods=["GET", "POST"])
@login_required
def examinations():
    denied = admin_required()
    if denied:
        return denied

    if request.method == "POST":
        data = request.get_json(silent=True) or {}

        required = [
            "course_id",
            "name",
            "exam_type",
            "duration",
            "max_marks"
        ]

        if not all(
            data.get(field) is not None
            for field in required
        ):
            return jsonify({
                "error": "All examination details are required"
            }), 400

        try:
            course_id = int(data["course_id"])
            duration = int(data["duration"])
            max_marks = int(data["max_marks"])
        except (ValueError, TypeError):
            return jsonify({
                "error": (
                    "Course ID, duration and marks "
                    "must be valid numbers"
                )
            }), 400

        name = str(data["name"]).strip()
        exam_type = str(data["exam_type"]).strip()

        if not name:
            return jsonify({
                "error": "Examination name is required"
            }), 400

        if exam_type not in ["Theory", "Practical", "Viva"]:
            return jsonify({
                "error": "Invalid examination type"
            }), 400

        if duration <= 0 or max_marks <= 0:
            return jsonify({
                "error": (
                    "Duration and maximum marks must be positive"
                )
            }), 400

        course = db.session.get(Course, course_id)

        if not course:
            return jsonify({
                "error": "Course not found"
            }), 404

        exam = Examination(
            course_id=course_id,
            name=name,
            exam_type=exam_type,
            duration=duration,
            max_marks=max_marks,
            status="Draft"
        )

        try:
            db.session.add(exam)
            db.session.commit()
        except Exception:
            db.session.rollback()
            return jsonify({
                "error": "Unable to create examination"
            }), 500

        return jsonify({
            "message": "Examination created successfully",
            "id": exam.id
        }), 201

    all_exams = Examination.query.order_by(
        Examination.id.desc()
    ).all()

    return jsonify([
        {
            "id": exam.id,
            "name": exam.name,
            "course_id": exam.course_id,
            "course": exam.course.name if exam.course else "",
            "exam_type": exam.exam_type,
            "duration": exam.duration,
            "max_marks": exam.max_marks,
            "status": exam.status
        }
        for exam in all_exams
    ])


@admin_bp.route(
    "/examinations/<int:exam_id>/status",
    methods=["PUT"]
)
@login_required
def update_exam_status(exam_id):
    denied = admin_required()
    if denied:
        return denied

    exam = db.session.get(Examination, exam_id)

    if not exam:
        return jsonify({
            "error": "Examination not found"
        }), 404

    data = request.get_json(silent=True) or {}

    allowed = [
        "Draft",
        "Slot Creation",
        "Booking Open",
        "Closed",
        "Completed"
    ]

    status = data.get("status")

    if status not in allowed:
        return jsonify({
            "error": "Invalid examination status"
        }), 400

    exam.status = status

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        return jsonify({
            "error": "Unable to update examination status"
        }), 500

    return jsonify({
        "message": "Examination status updated successfully",
        "status": exam.status
    })


# =========================================================
# EXAMINERS
# =========================================================

@admin_bp.route("/examiners", methods=["GET", "POST"])
@login_required
def examiners():
    denied = admin_required()
    if denied:
        return denied

    if request.method == "POST":
        data = request.get_json(silent=True) or {}

        name = str(data.get("name", "")).strip()
        email = str(
            data.get("email", "")
        ).strip().lower()
        password = data.get("password", "")

        if not name or not email or not password:
            return jsonify({
                "error": "Name, email and password are required"
            }), 400

        if len(password) < 8:
            return jsonify({
                "error": "Password must contain at least 8 characters"
            }), 400

        if User.query.filter_by(email=email).first():
            return jsonify({
                "error": "Email already exists"
            }), 409

        examiner = User(
            name=name,
            email=email,
            role="examiner",
            department=data.get("department", "")
        )

        examiner.set_password(password)

        try:
            db.session.add(examiner)
            db.session.commit()
        except Exception:
            db.session.rollback()
            return jsonify({
                "error": "Unable to create examiner account"
            }), 500

        return jsonify({
            "message": "Examiner created successfully",
            "id": examiner.id
        }), 201

    users = User.query.filter_by(
        role="examiner"
    ).order_by(
        User.name.asc()
    ).all()

    return jsonify([
        {
            "id": user.id,
            "name": user.name,
            "email": user.email,
            "department": user.department
        }
        for user in users
    ])


# =========================================================
# EXAMINER ASSIGNMENTS
# =========================================================

@admin_bp.route("/assignments", methods=["GET", "POST"])
@login_required
def assignments():
    denied = admin_required()
    if denied:
        return denied

    if request.method == "POST":
        data = request.get_json(silent=True) or {}

        try:
            exam_id = int(data.get("examination_id"))
            examiner_id = int(data.get("examiner_id"))
        except (ValueError, TypeError):
            return jsonify({
                "error": "Select a valid examination and examiner"
            }), 400

        exam = db.session.get(Examination, exam_id)
        examiner = db.session.get(User, examiner_id)

        if not exam:
            return jsonify({
                "error": "Examination not found"
            }), 404

        if not examiner or examiner.role != "examiner":
            return jsonify({
                "error": "Examiner not found"
            }), 404

        if not examiner.active:
            return jsonify({
                "error": "Examiner account is inactive"
            }), 400

        existing = ExaminationAssignment.query.filter_by(
            examination_id=exam_id,
            examiner_id=examiner_id
        ).first()

        if existing:
            return jsonify({
                "error": (
                    "This examination is already assigned "
                    "to this examiner"
                )
            }), 409

        assignment = ExaminationAssignment(
            examination_id=exam_id,
            examiner_id=examiner_id
        )

        try:
            db.session.add(assignment)

            create_notification(
                examiner.id,
                "New examination assigned",
                (
                    "You have been assigned to the examination: "
                    f"{exam.name}."
                ),
                "Assignment"
            )

            db.session.commit()
        except Exception:
            db.session.rollback()
            return jsonify({
                "error": "Unable to create assignment"
            }), 500

        return jsonify({
            "message": "Examination assigned successfully",
            "id": assignment.id
        }), 201

    records = ExaminationAssignment.query.order_by(
        ExaminationAssignment.id.desc()
    ).all()

    return jsonify([
        {
            "id": item.id,
            "examination_id": item.examination_id,
            "examination": item.examination.name,
            "examiner_id": item.examiner_id,
            "examiner": item.examiner.name,
            "email": item.examiner.email,
            "status": item.examination.status
        }
        for item in records
    ])


@admin_bp.route(
    "/assignments/<int:assignment_id>",
    methods=["DELETE"]
)
@login_required
def delete_assignment(assignment_id):
    denied = admin_required()
    if denied:
        return denied

    assignment = db.session.get(
        ExaminationAssignment,
        assignment_id
    )

    if not assignment:
        return jsonify({
            "error": "Assignment not found"
        }), 404

    existing_slots = ExaminationSlot.query.filter_by(
        examination_id=assignment.examination_id,
        examiner_id=assignment.examiner_id
    ).first()

    if existing_slots:
        return jsonify({
            "error": (
                "Cannot remove assignment while "
                "examination slots exist"
            )
        }), 409

    try:
        db.session.delete(assignment)
        db.session.commit()
    except Exception:
        db.session.rollback()
        return jsonify({
            "error": "Unable to remove assignment"
        }), 500

    return jsonify({
        "message": "Assignment removed successfully"
    })


# =========================================================
# ALL EXAMINATION SLOTS
# =========================================================

@admin_bp.route("/slots", methods=["GET"])
@login_required
def all_slots():
    denied = admin_required()
    if denied:
        return denied

    records = ExaminationSlot.query.order_by(
        ExaminationSlot.date.asc(),
        ExaminationSlot.start_time.asc()
    ).all()

    result = []

    for slot in records:
        exam = slot.examination
        examiner = db.session.get(User, slot.examiner_id)

        result.append({
            "id": slot.id,
            "examination_id": slot.examination_id,
            "examination": exam.name if exam else "",
            "course": (
                exam.course.name
                if exam and exam.course else ""
            ),
            "examiner_id": slot.examiner_id,
            "examiner": (
                examiner.name if examiner else "Not assigned"
            ),
            "date": slot.date.isoformat(),
            "start_time": slot.start_time.isoformat(),
            "end_time": slot.end_time.isoformat(),
            "capacity": slot.capacity,
            "available_seats": slot.available_seats,
            "status": slot.status
        })

    return jsonify(result)


# =========================================================
# EXAMINATION RUBRICS WITH REDIS CACHE INVALIDATION
# =========================================================

@admin_bp.route(
    "/examinations/<int:exam_id>/rubrics",
    methods=["GET", "POST"]
)
@login_required
def manage_rubrics(exam_id):
    denied = admin_required()
    if denied:
        return denied

    exam = db.session.get(Examination, exam_id)

    if not exam:
        return jsonify({
            "error": "Examination not found"
        }), 404

    if request.method == "POST":
        data = request.get_json(silent=True) or {}

        criterion = str(
            data.get("criterion", "")
        ).strip()

        if not criterion or data.get("max_marks") is None:
            return jsonify({
                "error": (
                    "Criterion and maximum marks are required"
                )
            }), 400

        try:
            marks = float(data["max_marks"])
        except (ValueError, TypeError):
            return jsonify({
                "error": "Invalid marks"
            }), 400

        if marks <= 0:
            return jsonify({
                "error": "Marks must be greater than zero"
            }), 400

        existing_marks = sum(
            float(rubric.max_marks)
            for rubric in exam.rubrics
        )

        if existing_marks + marks > float(exam.max_marks):
            return jsonify({
                "error": (
                    "Total rubric marks cannot exceed "
                    "examination maximum marks"
                )
            }), 400

        rubric = Rubric(
            examination_id=exam.id,
            criterion=criterion,
            max_marks=marks,
            description=data.get("description", "")
        )

        try:
            db.session.add(rubric)
            db.session.commit()

            # Clear the examiner's cached rubric data.
            invalidate_rubric_cache(exam.id)

        except Exception:
            db.session.rollback()
            current_app.logger.exception(
                "Unable to create examination rubric"
            )

            return jsonify({
                "error": "Unable to create rubric"
            }), 500

        return jsonify({
            "message": "Rubric created successfully",
            "id": rubric.id
        }), 201

    return jsonify([
        {
            "id": rubric.id,
            "criterion": rubric.criterion,
            "max_marks": rubric.max_marks,
            "description": rubric.description
        }
        for rubric in exam.rubrics
    ])


# =========================================================
# ALL BOOKINGS
# =========================================================

@admin_bp.route("/bookings", methods=["GET"])
@login_required
def all_bookings():
    denied = admin_required()
    if denied:
        return denied

    records = Booking.query.order_by(
        Booking.booking_date.desc()
    ).all()

    result = []

    for booking in records:
        slot = booking.slot
        exam = slot.examination
        examiner = db.session.get(User, slot.examiner_id)

        evaluation = Evaluation.query.filter_by(
            booking_id=booking.id
        ).first()

        result.append({
            "booking_id": booking.id,
            "student": booking.student.name,
            "student_name": booking.student.name,
            "email": booking.student.email,
            "examination": exam.name if exam else "",
            "course": (
                exam.course.name
                if exam and exam.course else ""
            ),
            "examiner": (
                examiner.name if examiner else "Not assigned"
            ),
            "date": slot.date.isoformat(),
            "start_time": slot.start_time.isoformat(),
            "end_time": slot.end_time.isoformat(),
            "max_marks": exam.max_marks if exam else 0,
            "total_marks": (
                evaluation.total_marks if evaluation else None
            ),
            "remarks": (
                evaluation.remarks if evaluation else ""
            ),
            "evaluation_status": (
                evaluation.status if evaluation else "Pending"
            ),
            "status": booking.status
        })

    return jsonify(result)


# =========================================================
# PUBLISH RESULT
# =========================================================

@admin_bp.route(
    "/results/<int:booking_id>/publish",
    methods=["PUT"]
)
@login_required
def publish_result(booking_id):
    denied = admin_required()
    if denied:
        return denied

    booking = db.session.get(Booking, booking_id)

    if not booking:
        return jsonify({
            "error": "Booking not found"
        }), 404

    evaluation = Evaluation.query.filter_by(
        booking_id=booking_id
    ).first()

    if not evaluation:
        return jsonify({
            "error": "Evaluation has not been submitted"
        }), 404

    if evaluation.status == "Published":
        return jsonify({
            "message": "Result is already published"
        }), 409

    try:
        evaluation.status = "Published"

        create_notification(
            booking.student_id,
            "Examination result published",
            (
                "Your result for "
                f"{booking.slot.examination.name} has been published."
            ),
            "Result"
        )

        db.session.commit()

    except Exception:
        db.session.rollback()
        return jsonify({
            "error": "Unable to publish result"
        }), 500

    return jsonify({
        "message": "Result published successfully",
        "booking_id": booking_id,
        "status": evaluation.status
    })


# =========================================================
# REOPEN PUBLISHED RESULT
# =========================================================

@admin_bp.route(
    "/results/<int:booking_id>/reopen",
    methods=["PUT"]
)
@login_required
def reopen_result(booking_id):
    denied = admin_required()
    if denied:
        return denied

    booking = db.session.get(Booking, booking_id)

    if not booking:
        return jsonify({
            "error": "Booking not found"
        }), 404

    evaluation = Evaluation.query.filter_by(
        booking_id=booking_id
    ).first()

    if not evaluation:
        return jsonify({
            "error": "Evaluation not found"
        }), 404

    if evaluation.status != "Published":
        return jsonify({
            "error": (
                "Only published evaluations can be reopened"
            )
        }), 409

    try:
        evaluation.status = "Reopened"

        examiner_id = (
            booking.slot.examiner_id
            if booking.slot else None
        )

        exam_name = (
            booking.slot.examination.name
            if booking.slot and booking.slot.examination
            else "your examination"
        )

        if examiner_id:
            create_notification(
                examiner_id,
                "Evaluation reopened",
                (
                    f"The evaluation for {exam_name} and student "
                    f"{booking.student.name} has been reopened. "
                    "Please review and update the criterion-wise marks."
                ),
                "Evaluation"
            )

        create_notification(
            booking.student_id,
            "Result reopened for correction",
            (
                f"Your result for {exam_name} has been reopened "
                "by the administrator for correction."
            ),
            "Result"
        )

        db.session.commit()

    except Exception:
        db.session.rollback()
        return jsonify({
            "error": "Unable to reopen evaluation"
        }), 500

    return jsonify({
        "message": "Evaluation reopened successfully",
        "booking_id": booking_id,
        "status": "Reopened"
    }), 200


# =========================================================
# RESCHEDULE SLOT
# =========================================================

@admin_bp.route(
    "/slots/<int:slot_id>/reschedule",
    methods=["PUT"]
)
@login_required
def reschedule_slot(slot_id):
    denied = admin_required()
    if denied:
        return denied

    slot = db.session.get(ExaminationSlot, slot_id)

    if not slot:
        return jsonify({
            "error": "Slot not found"
        }), 404

    if Booking.query.filter_by(
        slot_id=slot_id,
        status="Booked"
    ).first():
        return jsonify({
            "error": (
                "Cannot reschedule a slot that has an active booking"
            )
        }), 409

    data = request.get_json(silent=True) or {}

    try:
        new_date = datetime.strptime(
            data.get("date", ""),
            "%Y-%m-%d"
        ).date()

        new_start = datetime.strptime(
            data.get("start_time", ""),
            "%H:%M"
        ).time()

        new_end = datetime.strptime(
            data.get("end_time", ""),
            "%H:%M"
        ).time()

    except (ValueError, TypeError):
        return jsonify({
            "error": "Use date YYYY-MM-DD and time HH:MM"
        }), 400

    if new_start >= new_end:
        return jsonify({
            "error": "End time must be later than start time"
        }), 400

    conflict = slot_conflict(
        slot.examiner_id,
        new_date,
        new_start,
        new_end,
        exclude_id=slot.id
    )

    if conflict:
        return jsonify({
            "error": (
                "Examiner already has another slot during this time"
            )
        }), 409

    slot.date = new_date
    slot.start_time = new_start
    slot.end_time = new_end

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        return jsonify({
            "error": "Unable to reschedule slot"
        }), 500

    return jsonify({
        "message": "Slot rescheduled successfully",
        "slot_id": slot.id
    })


# =========================================================
# REASSIGN SLOT
# =========================================================

@admin_bp.route(
    "/slots/<int:slot_id>/reassign",
    methods=["PUT"]
)
@login_required
def reassign_slot(slot_id):
    denied = admin_required()
    if denied:
        return denied

    slot = db.session.get(ExaminationSlot, slot_id)

    if not slot:
        return jsonify({
            "error": "Slot not found"
        }), 404

    data = request.get_json(silent=True) or {}

    try:
        examiner_id = int(data.get("examiner_id"))
    except (ValueError, TypeError):
        return jsonify({
            "error": "Valid examiner ID is required"
        }), 400

    examiner = db.session.get(User, examiner_id)

    if not examiner or examiner.role != "examiner":
        return jsonify({
            "error": "Examiner not found"
        }), 404

    if not examiner.active:
        return jsonify({
            "error": "Examiner account is inactive"
        }), 400

    if examiner.id == slot.examiner_id:
        return jsonify({
            "message": "This examiner is already assigned"
        }), 200

    if Booking.query.filter_by(
        slot_id=slot.id,
        status="Booked"
    ).first():
        return jsonify({
            "error": (
                "Cannot reassign a slot that has an active booking"
            )
        }), 409

    conflict = slot_conflict(
        examiner.id,
        slot.date,
        slot.start_time,
        slot.end_time,
        exclude_id=slot.id
    )

    if conflict:
        return jsonify({
            "error": (
                "Examiner already has another slot during this time"
            )
        }), 409

    assignment = ExaminationAssignment.query.filter_by(
        examination_id=slot.examination_id,
        examiner_id=examiner.id
    ).first()

    try:
        if not assignment:
            db.session.add(
                ExaminationAssignment(
                    examination_id=slot.examination_id,
                    examiner_id=examiner.id
                )
            )

        old_examiner_id = slot.examiner_id
        slot.examiner_id = examiner.id

        create_notification(
            examiner.id,
            "Examination slot assigned",
            (
                "You have been assigned a slot for "
                f"{slot.examination.name}."
            ),
            "Assignment"
        )

        if old_examiner_id:
            create_notification(
                old_examiner_id,
                "Examination slot reassigned",
                (
                    f"A slot for {slot.examination.name} "
                    "has been reassigned."
                ),
                "Assignment"
            )

        db.session.commit()

    except Exception:
        db.session.rollback()
        return jsonify({
            "error": "Unable to reassign slot"
        }), 500

    return jsonify({
        "message": "Slot reassigned successfully",
        "examiner_id": examiner.id,
        "examiner": examiner.name
    })


# =========================================================
# NOTIFICATIONS
# =========================================================

@admin_bp.route(
    "/notifications",
    methods=["GET", "POST"]
)
@login_required
def notifications():
    denied = admin_required()
    if denied:
        return denied

    if request.method == "POST":
        data = request.get_json(silent=True) or {}

        title = str(data.get("title", "")).strip()
        message = str(data.get("message", "")).strip()

        notification_type = str(
            data.get("notification_type", "General")
        ).strip()

        if not title or not message:
            return jsonify({
                "error": (
                    "Notification title and message are required"
                )
            }), 400

        recipients = []

        if data.get("user_id") is not None:
            try:
                user_id = int(data["user_id"])
            except (ValueError, TypeError):
                return jsonify({
                    "error": "Invalid user ID"
                }), 400

            user = db.session.get(User, user_id)

            if not user or not user.active:
                return jsonify({
                    "error": "Active user not found"
                }), 404

            recipients = [user]

        else:
            role = str(
                data.get(
                    "recipient_role",
                    data.get("role", "")
                )
            ).strip().lower()

            if role in ["all", "all_users"]:
                recipients = User.query.filter_by(
                    active=True
                ).all()

            elif role in ["student", "examiner", "admin"]:
                recipients = User.query.filter(
                    func.lower(func.trim(User.role)) == role,
                    User.active.is_(True)
                ).all()

            elif data.get("all_users") is True:
                recipients = User.query.filter_by(
                    active=True
                ).all()

            else:
                return jsonify({
                    "error": (
                        "Select a user, recipient role, or all users"
                    )
                }), 400

        if not recipients:
            return jsonify({
                "error": "No active recipients found"
            }), 404

        try:
            for user in recipients:
                create_notification(
                    user.id,
                    title,
                    message,
                    notification_type
                )

            db.session.commit()

        except Exception:
            db.session.rollback()
            return jsonify({
                "error": "Unable to send notifications"
            }), 500

        return jsonify({
            "message": "Notifications sent successfully",
            "sent_count": len(recipients)
        }), 201

    records = Notification.query.order_by(
        Notification.created_at.desc()
    ).all()

    return jsonify([
        {
            "id": item.id,
            "user_id": item.user_id,
            "user_name": (
                item.user.name if item.user else ""
            ),
            "user_email": (
                item.user.email if item.user else ""
            ),
            "user_role": (
                item.user.role if item.user else ""
            ),
            "recipient_role": (
                item.user.role if item.user else ""
            ),
            "title": item.title,
            "message": item.message,
            "notification_type": item.notification_type,
            "is_read": item.is_read,
            "created_at": item.created_at.isoformat()
        }
        for item in records
    ])


# =========================================================
# MARK NOTIFICATION AS READ
# =========================================================

@admin_bp.route(
    "/notifications/<int:notification_id>/read",
    methods=["PUT"]
)
@login_required
def mark_notification_read(notification_id):
    denied = admin_required()
    if denied:
        return denied

    notification = db.session.get(
        Notification,
        notification_id
    )

    if not notification:
        return jsonify({
            "error": "Notification not found"
        }), 404

    notification.is_read = True

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        return jsonify({
            "error": "Unable to update notification"
        }), 500

    return jsonify({
        "message": "Notification marked as read"
    })


# =========================================================
# DELETE NOTIFICATION
# =========================================================

@admin_bp.route(
    "/notifications/<int:notification_id>",
    methods=["DELETE"]
)
@login_required
def delete_notification(notification_id):
    denied = admin_required()
    if denied:
        return denied

    notification = db.session.get(
        Notification,
        notification_id
    )

    if not notification:
        return jsonify({
            "error": "Notification not found"
        }), 404

    try:
        db.session.delete(notification)
        db.session.commit()
    except Exception:
        db.session.rollback()
        return jsonify({
            "error": "Unable to delete notification"
        }), 500

    return jsonify({
        "message": "Notification deleted successfully"
    })


# =========================================================
# STUDENTS
# =========================================================

@admin_bp.route("/students", methods=["GET"])
@login_required
def students():
    denied = admin_required()
    if denied:
        return denied

    users = User.query.filter(
        func.lower(func.trim(User.role)) == "student"
    ).order_by(
        User.name.asc()
    ).all()

    return jsonify([
        {
            "id": user.id,
            "name": user.name,
            "email": user.email,
            "role": user.role
        }
        for user in users
    ])
