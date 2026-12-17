
from datetime import date, datetime, time
from types import SimpleNamespace

from flask import Blueprint, request, jsonify, current_app
from flask_login import login_required, current_user

from extensions import db, cache
from models import (
    Examination,
    ExaminationSlot,
    Booking,
    Evaluation,
    EvaluationCriterionMark,
    ExaminationAssignment,
    Rubric,
)

examiner_bp = Blueprint("examiner", __name__)


def examiner_access():
    return (
        current_user.is_authenticated
        and current_user.role == "examiner"
    )


def get_examiner_examinations():
    assignment_ids = {
        row[0]
        for row in db.session.query(
            ExaminationAssignment.examination_id
        ).filter_by(examiner_id=current_user.id).all()
    }

    slot_ids = {
        row[0]
        for row in db.session.query(
            ExaminationSlot.examination_id
        ).filter_by(examiner_id=current_user.id).all()
    }

    examination_ids = assignment_ids | slot_ids

    if not examination_ids:
        return []

    return Examination.query.filter(
        Examination.id.in_(examination_ids)
    ).order_by(Examination.id.desc()).all()


# =========================================================
# REDIS RUBRIC CACHE
# =========================================================

def get_booking_rubrics(exam):
    """
    Get examination rubrics from Redis cache.
    If they are not cached, fetch them from the database
    and store them in Redis for 60 seconds.
    """

    cache_key = f"exam_rubrics_{exam.id}"

    try:
        cached_rubrics = cache.get(cache_key)

        if cached_rubrics is not None:
            return [
                SimpleNamespace(**item)
                for item in cached_rubrics
            ]

    except Exception:
        # Continue using the database if Redis is unavailable.
        pass

    rubrics = Rubric.query.filter_by(
        examination_id=exam.id
    ).order_by(Rubric.id.asc()).all()

    rubric_data = [
        {
            "id": rubric.id,
            "examination_id": rubric.examination_id,
            "criterion": rubric.criterion,
            "description": rubric.description,
            "max_marks": float(rubric.max_marks),
        }
        for rubric in rubrics
    ]

    try:
        cache.set(
            cache_key,
            rubric_data,
            timeout=60
        )
    except Exception:
        pass

    return rubrics


def invalidate_rubric_cache(exam_id):
    """
    Remove cached rubrics after rubric changes.
    """
    try:
        cache.delete(f"exam_rubrics_{exam_id}")
    except Exception:
        pass


def serialize_rubrics(rubrics, saved_marks):
    return [
        {
            "id": rubric.id,
            "rubric_id": rubric.id,
            "criterion": rubric.criterion,
            "description": rubric.description or "",
            "max_marks": float(rubric.max_marks),
            "marks_awarded": saved_marks.get(rubric.id),
        }
        for rubric in rubrics
    ]


# =========================================================
# EXAMINER DASHBOARD
# =========================================================

@examiner_bp.route("/dashboard", methods=["GET"])
@login_required
def dashboard():
    if not examiner_access():
        return jsonify({"error": "Access denied"}), 403

    slots = ExaminationSlot.query.filter_by(
        examiner_id=current_user.id
    ).all()

    slot_ids = [slot.id for slot in slots]

    bookings_count = 0
    pending_evaluations = 0

    if slot_ids:
        bookings_count = Booking.query.filter(
            Booking.slot_id.in_(slot_ids),
            Booking.status == "Booked"
        ).count()

        pending_evaluations = Booking.query.filter(
            Booking.slot_id.in_(slot_ids),
            Booking.status.in_(["Booked", "Completed"]),
            ~Booking.id.in_(
                db.session.query(Evaluation.booking_id)
            )
        ).count()

    examinations = get_examiner_examinations()

    course_ids = {
        exam.course_id for exam in examinations
    }

    return jsonify({
        "total_slots": len(slots),
        "bookings": bookings_count,
        "pending_evaluations": pending_evaluations,
        "examinations": len(examinations),
        "courses": len(course_ids),
    })


# =========================================================
# ASSIGNED EXAMINATIONS
# =========================================================

@examiner_bp.route("/examinations", methods=["GET"])
@login_required
def available_examinations():
    if not examiner_access():
        return jsonify({"error": "Access denied"}), 403

    exams = get_examiner_examinations()

    return jsonify([
        {
            "id": exam.id,
            "name": exam.name,
            "course_id": exam.course_id,
            "course": exam.course.name if exam.course else "",
            "exam_type": exam.exam_type,
            "duration": exam.duration,
            "max_marks": exam.max_marks,
            "status": exam.status,
            "can_create_slot": exam.status == "Slot Creation",
        }
        for exam in exams
    ])


# =========================================================
# EXAMINATION SLOTS
# =========================================================

@examiner_bp.route("/slots", methods=["GET", "POST"])
@login_required
def slots():
    if not examiner_access():
        return jsonify({"error": "Access denied"}), 403

    if request.method == "POST":
        data = request.get_json(silent=True) or {}

        try:
            exam_id = int(data.get("examination_id"))
            slot_date = date.fromisoformat(data.get("date", ""))
            start = time.fromisoformat(data.get("start_time", ""))
            end = time.fromisoformat(data.get("end_time", ""))
            capacity = int(data.get("capacity"))

        except (ValueError, TypeError):
            return jsonify({
                "error": (
                    "Invalid slot details. Check examination, "
                    "date, time and capacity."
                )
            }), 400

        assignment = ExaminationAssignment.query.filter_by(
            examination_id=exam_id,
            examiner_id=current_user.id
        ).first()

        if not assignment:
            return jsonify({
                "error": (
                    "This examination has not been assigned "
                    "to you by the admin."
                )
            }), 403

        exam = db.session.get(Examination, exam_id)

        if not exam:
            return jsonify({
                "error": "Examination not found"
            }), 404

        if exam.status != "Slot Creation":
            return jsonify({
                "error": (
                    "Slot creation is not open for this examination. "
                    "Ask the admin to change its status to Slot Creation."
                )
            }), 400

        if slot_date < date.today():
            return jsonify({
                "error": "Cannot create a slot for a past date."
            }), 400

        if start >= end:
            return jsonify({
                "error": "End time must be after start time."
            }), 400

        if capacity < 1:
            return jsonify({
                "error": "Seat capacity must be at least 1."
            }), 400

        slot_start_datetime = datetime.combine(slot_date, start)
        slot_end_datetime = datetime.combine(slot_date, end)

        if exam.slot_start and slot_start_datetime < exam.slot_start:
            return jsonify({
                "error": "Slot is before the allowed examination period."
            }), 400

        if exam.slot_end and slot_end_datetime > exam.slot_end:
            return jsonify({
                "error": "Slot is after the allowed examination period."
            }), 400

        existing_slots = ExaminationSlot.query.filter_by(
            examiner_id=current_user.id,
            date=slot_date
        ).all()

        for existing in existing_slots:
            if (
                existing.status != "Cancelled"
                and start < existing.end_time
                and end > existing.start_time
            ):
                return jsonify({
                    "error": (
                        "You already have an overlapping "
                        "examination slot."
                    )
                }), 409

        slot = ExaminationSlot(
            examination_id=exam.id,
            examiner_id=current_user.id,
            date=slot_date,
            start_time=start,
            end_time=end,
            capacity=capacity,
            available_seats=capacity,
            status="Available",
        )

        try:
            db.session.add(slot)
            db.session.commit()

        except Exception:
            db.session.rollback()
            current_app.logger.exception("Unable to create slot")

            return jsonify({
                "error": "Unable to create examination slot."
            }), 500

        return jsonify({
            "message": "Examination slot created successfully.",
            "id": slot.id,
        }), 201

    result = ExaminationSlot.query.filter_by(
        examiner_id=current_user.id
    ).order_by(
        ExaminationSlot.date.asc(),
        ExaminationSlot.start_time.asc()
    ).all()

    return jsonify([
        {
            "id": slot.id,
            "examination": (
                slot.examination.name if slot.examination else ""
            ),
            "examination_id": slot.examination_id,
            "course": (
                slot.examination.course.name
                if slot.examination and slot.examination.course
                else ""
            ),
            "date": slot.date.isoformat(),
            "start_time": slot.start_time.isoformat(),
            "end_time": slot.end_time.isoformat(),
            "capacity": slot.capacity,
            "available_seats": slot.available_seats,
            "status": slot.status,
        }
        for slot in result
    ])


# =========================================================
# EXAMINER BOOKINGS AND RUBRICS
# =========================================================

@examiner_bp.route("/bookings", methods=["GET"])
@login_required
def bookings():
    if not examiner_access():
        return jsonify({"error": "Access denied"}), 403

    examiner_slots = ExaminationSlot.query.filter_by(
        examiner_id=current_user.id
    ).all()

    slot_ids = [slot.id for slot in examiner_slots]

    if not slot_ids:
        return jsonify([])

    result = Booking.query.filter(
        Booking.slot_id.in_(slot_ids),
        Booking.status.in_(["Booked", "Completed"])
    ).order_by(
        Booking.booking_date.asc()
    ).all()

    response = []

    for booking in result:
        exam = booking.slot.examination

        if not exam:
            continue

        rubrics = get_booking_rubrics(exam)

        evaluation = Evaluation.query.filter_by(
            booking_id=booking.id
        ).first()

        saved_marks = {}

        if evaluation:
            marks = EvaluationCriterionMark.query.filter_by(
                evaluation_id=evaluation.id
            ).all()

            saved_marks = {
                mark.rubric_id: float(mark.marks_awarded)
                for mark in marks
            }

        is_published = (
            evaluation is not None
            and evaluation.status == "Published"
        )

        response.append({
            "booking_id": booking.id,
            "student": booking.student.name,
            "student_name": booking.student.name,
            "email": booking.student.email,
            "examination": exam.name,
            "exam_name": exam.name,
            "slot_id": booking.slot_id,
            "date": booking.slot.date.isoformat(),
            "start_time": booking.slot.start_time.isoformat(),
            "end_time": booking.slot.end_time.isoformat(),
            "max_marks": exam.max_marks,
            "status": booking.status,

            "evaluation_status": (
                evaluation.status if evaluation else "Pending"
            ),
            "evaluation_locked": is_published,

            "total_marks": (
                float(evaluation.total_marks)
                if evaluation else None
            ),
            "remarks": (
                evaluation.remarks or ""
                if evaluation else ""
            ),

            "rubrics": serialize_rubrics(
                rubrics,
                saved_marks
            ),
        })

    return jsonify(response)


# =========================================================
# EVALUATION
# =========================================================

@examiner_bp.route("/evaluate/<int:booking_id>", methods=["POST"])
@login_required
def evaluate(booking_id):
    if not examiner_access():
        return jsonify({"error": "Access denied"}), 403

    booking = db.session.get(Booking, booking_id)

    if not booking:
        return jsonify({
            "error": "Booking not found"
        }), 404

    if not booking.slot or booking.slot.examiner_id != current_user.id:
        return jsonify({
            "error": "You are not assigned to this booking."
        }), 403

    if booking.status not in ["Booked", "Completed"]:
        return jsonify({
            "error": "This booking is not available for evaluation."
        }), 400

    data = request.get_json(silent=True) or {}
    exam = booking.slot.examination

    if not exam:
        return jsonify({
            "error": "Examination not found."
        }), 404

    existing = Evaluation.query.filter_by(
        booking_id=booking_id
    ).first()

    # Published results cannot be changed by the examiner.
    if existing and existing.status == "Published":
        return jsonify({
            "error": (
                "This evaluation has already been published "
                "and cannot be edited."
            )
        }), 403

    rubrics = get_booking_rubrics(exam)

    remarks = str(data.get("remarks", "")).strip()
    criterion_marks = data.get("criterion_marks")

    submitted_marks = {}
    total_marks = 0.0

    if rubrics:
        if not isinstance(criterion_marks, list):
            return jsonify({
                "error": "Criterion-wise marks are required."
            }), 400

        rubric_map = {
            rubric.id: rubric
            for rubric in rubrics
        }

        for item in criterion_marks:
            if not isinstance(item, dict):
                return jsonify({
                    "error": "Invalid criterion marks format."
                }), 400

            try:
                rubric_id = int(item.get("rubric_id"))
                marks_awarded = float(item.get("marks_awarded"))

            except (ValueError, TypeError):
                return jsonify({
                    "error": (
                        "Each criterion must have a valid "
                        "rubric ID and marks."
                    )
                }), 400

            if rubric_id not in rubric_map:
                return jsonify({
                    "error": (
                        "A submitted criterion does not belong "
                        "to this examination."
                    )
                }), 400

            if rubric_id in submitted_marks:
                return jsonify({
                    "error": "Duplicate criterion marks were submitted."
                }), 400

            rubric = rubric_map[rubric_id]

            if (
                marks_awarded < 0
                or marks_awarded > float(rubric.max_marks)
            ):
                return jsonify({
                    "error": (
                        f"Marks for '{rubric.criterion}' must be "
                        f"between 0 and {rubric.max_marks}."
                    )
                }), 400

            submitted_marks[rubric_id] = marks_awarded
            total_marks += marks_awarded

        if len(submitted_marks) != len(rubrics):
            return jsonify({
                "error": (
                    "Please enter marks for every "
                    "examination criterion."
                )
            }), 400

    else:
        try:
            total_marks = float(data.get("total_marks"))

        except (ValueError, TypeError):
            return jsonify({
                "error": "Valid total marks are required."
            }), 400

    if total_marks < 0 or total_marks > float(exam.max_marks):
        return jsonify({
            "error": f"Total marks cannot exceed {exam.max_marks}."
        }), 400

    try:
        if existing:
            # Update an existing unpublished evaluation.
            evaluation = existing
            evaluation.total_marks = total_marks
            evaluation.remarks = remarks
            evaluation.status = "Submitted"

            EvaluationCriterionMark.query.filter_by(
                evaluation_id=evaluation.id
            ).delete(synchronize_session=False)

            message = "Evaluation updated successfully."
            response_status = 200

        else:
            evaluation = Evaluation(
                booking_id=booking.id,
                examiner_id=current_user.id,
                total_marks=total_marks,
                remarks=remarks,
                status="Submitted",
            )

            db.session.add(evaluation)
            db.session.flush()

            message = "Evaluation submitted successfully."
            response_status = 201

        for rubric_id, marks_awarded in submitted_marks.items():
            db.session.add(
                EvaluationCriterionMark(
                    evaluation_id=evaluation.id,
                    rubric_id=rubric_id,
                    marks_awarded=marks_awarded,
                )
            )

        booking.status = "Completed"
        db.session.commit()

    except Exception:
        db.session.rollback()
        current_app.logger.exception("Evaluation submission failed")

        return jsonify({
            "error": (
                "Unable to save evaluation. "
                "Check the server terminal for details."
            )
        }), 500

    return jsonify({
        "message": message,
        "booking_id": booking.id,
        "total_marks": total_marks,
        "max_marks": exam.max_marks,
        "status": evaluation.status,
    }), response_status
