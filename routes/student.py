
from datetime import datetime
from pathlib import Path

from flask import Blueprint, request, jsonify, current_app, send_file
from flask_login import login_required, current_user
from sqlalchemy import update
from celery.result import AsyncResult

from extensions import db, cache
from models import (
    Examination,
    ExaminationSlot,
    Booking,
    Evaluation,
    EvaluationCriterionMark
)
from tasks import export_student_history
from celery_app import celery


student_bp = Blueprint("student", __name__)


def student_access():
    return (
        current_user.is_authenticated
        and current_user.role == "student"
    )


def booking_window_open(exam):
    now = datetime.now()

    if exam.booking_start and now < exam.booking_start:
        return False, "Booking has not started"

    if exam.booking_end and now > exam.booking_end:
        return False, "Booking deadline has passed"

    return True, None


def safe_cache_get(key):
    try:
        return cache.get(key)
    except Exception:
        return None


def safe_cache_set(key, value, timeout=30):
    try:
        cache.set(key, value, timeout=timeout)
    except Exception:
        pass


def invalidate_exam_slots(exam_id):
    try:
        cache.delete(f"student_slots_{exam_id}")
    except Exception:
        pass


def get_student_export_file(task, student_id):
    """
    Validate that the completed Celery task belongs to
    the logged-in student's export file.
    """
    if task.state != "SUCCESS":
        return None

    result = task.result

    if not isinstance(result, dict) or result.get("error"):
        return None

    file_value = result.get("file")

    if not file_value:
        return None

    try:
        file_path = Path(file_value).resolve()
        export_dir = (
            Path(current_app.instance_path) / "exports"
        ).resolve()

        expected_name = f"student_history_{student_id}.csv"

        if file_path.parent != export_dir:
            return None

        if file_path.name != expected_name:
            return None

        if not file_path.is_file():
            return None

        return file_path

    except (OSError, TypeError, ValueError):
        return None


@student_bp.route("/dashboard", methods=["GET"])
@login_required
def dashboard():
    if not student_access():
        return jsonify({"error": "Access denied"}), 403

    available_examinations = Examination.query.filter_by(
        status="Booking Open"
    ).count()

    my_bookings = Booking.query.filter_by(
        student_id=current_user.id,
        status="Booked"
    ).count()

    completed_examinations = Booking.query.filter_by(
        student_id=current_user.id,
        status="Completed"
    ).count()

    published_results = Evaluation.query.join(
        Booking,
        Evaluation.booking_id == Booking.id
    ).filter(
        Booking.student_id == current_user.id,
        Evaluation.status == "Published"
    ).count()

    return jsonify({
        "available_examinations": available_examinations,
        "my_bookings": my_bookings,
        "completed_examinations": completed_examinations,
        "published_results": published_results
    })


@student_bp.route("/examinations", methods=["GET"])
@login_required
def examinations():
    if not student_access():
        return jsonify({"error": "Access denied"}), 403

    search = request.args.get("search", "").strip()
    cache_key = f"student_examinations_{search.lower()}"

    cached_result = safe_cache_get(cache_key)

    if cached_result is not None:
        result = []

        for item in cached_result:
            exam = db.session.get(Examination, item["id"])

            if exam:
                can_book, message = booking_window_open(exam)

                updated_item = dict(item)
                updated_item["booking_available"] = can_book
                updated_item["booking_message"] = message

                result.append(updated_item)

        return jsonify(result)

    query = Examination.query.filter_by(status="Booking Open")

    if search:
        query = query.filter(
            Examination.name.ilike(f"%{search}%")
        )

    exams = query.order_by(Examination.id.desc()).all()

    cached_data = []
    result = []

    for exam in exams:
        can_book, message = booking_window_open(exam)

        item = {
            "id": exam.id,
            "name": exam.name,
            "course": exam.course.name if exam.course else "",
            "exam_type": exam.exam_type,
            "duration": exam.duration,
            "max_marks": exam.max_marks,
            "status": exam.status,
            "booking_available": can_book,
            "booking_message": message
        }

        cached_data.append({
            "id": exam.id,
            "name": item["name"],
            "course": item["course"],
            "exam_type": item["exam_type"],
            "duration": item["duration"],
            "max_marks": item["max_marks"],
            "status": item["status"]
        })

        result.append(item)

    safe_cache_set(cache_key, cached_data, timeout=30)

    return jsonify(result)


@student_bp.route("/slots/<int:exam_id>", methods=["GET"])
@login_required
def available_slots(exam_id):
    if not student_access():
        return jsonify({"error": "Access denied"}), 403

    exam = db.session.get(Examination, exam_id)

    if not exam or exam.status != "Booking Open":
        return jsonify({
            "error": "Examination booking is not open"
        }), 400

    can_book, message = booking_window_open(exam)

    if not can_book:
        return jsonify({"error": message}), 400

    cache_key = f"student_slots_{exam_id}"

    cached_result = safe_cache_get(cache_key)

    if cached_result is not None:
        return jsonify(cached_result)

    slots = ExaminationSlot.query.filter_by(
        examination_id=exam_id,
        status="Available"
    ).filter(
        ExaminationSlot.available_seats > 0
    ).order_by(
        ExaminationSlot.date.asc(),
        ExaminationSlot.start_time.asc()
    ).all()

    result = [
        {
            "id": slot.id,
            "examiner": slot.examiner.name if slot.examiner else "",
            "date": slot.date.isoformat(),
            "start_time": slot.start_time.isoformat(),
            "end_time": slot.end_time.isoformat(),
            "capacity": slot.capacity,
            "available_seats": slot.available_seats
        }
        for slot in slots
    ]

    safe_cache_set(cache_key, result, timeout=15)

    return jsonify(result)


@student_bp.route("/book/<int:slot_id>", methods=["POST"])
@login_required
def book_slot(slot_id):
    if not student_access():
        return jsonify({"error": "Access denied"}), 403

    slot = db.session.get(ExaminationSlot, slot_id)

    if not slot or slot.status != "Available":
        return jsonify({"error": "Slot is unavailable"}), 400

    exam = slot.examination

    if not exam or exam.status != "Booking Open":
        return jsonify({"error": "Booking period is closed"}), 400

    can_book, message = booking_window_open(exam)

    if not can_book:
        return jsonify({"error": message}), 400

    existing = Booking.query.join(
        ExaminationSlot,
        Booking.slot_id == ExaminationSlot.id
    ).filter(
        Booking.student_id == current_user.id,
        ExaminationSlot.examination_id == slot.examination_id,
        Booking.status.in_(["Booked", "Completed"])
    ).first()

    if existing:
        return jsonify({
            "error": "You already have a booking for this examination"
        }), 409

    try:
        result = db.session.execute(
            update(ExaminationSlot)
            .where(
                ExaminationSlot.id == slot_id,
                ExaminationSlot.status == "Available",
                ExaminationSlot.available_seats > 0
            )
            .values(
                available_seats=ExaminationSlot.available_seats - 1
            )
        )

        if result.rowcount != 1:
            db.session.rollback()
            return jsonify({"error": "No seats available"}), 409

        slot = db.session.get(ExaminationSlot, slot_id)

        if slot.available_seats == 0:
            slot.status = "Full"

        booking = Booking(
            student_id=current_user.id,
            slot_id=slot_id,
            status="Booked"
        )

        db.session.add(booking)
        db.session.commit()

        invalidate_exam_slots(slot.examination_id)

    except Exception:
        db.session.rollback()
        current_app.logger.exception("Booking failed")
        return jsonify({
            "error": "Unable to complete booking"
        }), 500

    return jsonify({
        "message": "Slot booked successfully",
        "booking_id": booking.id
    }), 201


@student_bp.route("/bookings", methods=["GET"])
@login_required
def my_bookings():
    if not student_access():
        return jsonify({"error": "Access denied"}), 403

    bookings = Booking.query.filter_by(
        student_id=current_user.id
    ).order_by(
        Booking.booking_date.desc()
    ).all()

    result = []

    for booking in bookings:
        slot = booking.slot
        exam = slot.examination

        evaluation = Evaluation.query.filter_by(
            booking_id=booking.id
        ).first()

        result.append({
            "id": booking.id,
            "booking_id": booking.id,
            "examination": exam.name if exam else "",
            "course": (
                exam.course.name
                if exam and exam.course
                else ""
            ),
            "date": slot.date.isoformat(),
            "start_time": slot.start_time.isoformat(),
            "end_time": slot.end_time.isoformat(),
            "examiner": slot.examiner.name if slot.examiner else "",
            "status": booking.status,
            "evaluation_status": (
                evaluation.status if evaluation else "Pending"
            )
        })

    return jsonify(result)


@student_bp.route("/cancel/<int:booking_id>", methods=["POST"])
@login_required
def cancel_booking(booking_id):
    if not student_access():
        return jsonify({"error": "Access denied"}), 403

    booking = db.session.get(Booking, booking_id)

    if not booking or booking.student_id != current_user.id:
        return jsonify({"error": "Booking not found"}), 404

    if booking.status != "Booked":
        return jsonify({
            "error": "Booking cannot be cancelled"
        }), 400

    slot = booking.slot
    exam = slot.examination

    if exam.booking_end and datetime.now() > exam.booking_end:
        return jsonify({
            "error": "Cancellation deadline has passed"
        }), 400

    try:
        booking.status = "Cancelled"

        slot.available_seats = min(
            slot.available_seats + 1,
            slot.capacity
        )

        if slot.status == "Full":
            slot.status = "Available"

        db.session.commit()

        invalidate_exam_slots(slot.examination_id)

    except Exception:
        db.session.rollback()
        current_app.logger.exception("Booking cancellation failed")

        return jsonify({
            "error": "Unable to cancel booking"
        }), 500

    return jsonify({
        "message": "Booking cancelled successfully"
    }), 200


@student_bp.route("/results", methods=["GET"])
@login_required
def results():
    if not student_access():
        return jsonify({"error": "Access denied"}), 403

    evaluations = Evaluation.query.join(
        Booking,
        Evaluation.booking_id == Booking.id
    ).filter(
        Booking.student_id == current_user.id,
        Evaluation.status == "Published"
    ).order_by(
        Evaluation.evaluation_date.desc()
    ).all()

    results_data = []

    for evaluation in evaluations:
        exam = evaluation.booking.slot.examination

        criterion_marks = EvaluationCriterionMark.query.filter_by(
            evaluation_id=evaluation.id
        ).all()

        breakdown = [
            {
                "rubric_id": mark.rubric_id,
                "criterion": mark.rubric.criterion,
                "description": mark.rubric.description or "",
                "marks_awarded": mark.marks_awarded,
                "max_marks": mark.rubric.max_marks
            }
            for mark in criterion_marks
        ]

        results_data.append({
            "booking_id": evaluation.booking_id,
            "examination": exam.name,
            "course": exam.course.name if exam.course else "",
            "exam_type": exam.exam_type,
            "marks": evaluation.total_marks,
            "maximum_marks": exam.max_marks,
            "remarks": evaluation.remarks or "",
            "examiner": (
                evaluation.examiner.name
                if evaluation.examiner else ""
            ),
            "date": (
                evaluation.evaluation_date.isoformat()
                if evaluation.evaluation_date else None
            ),
            "status": evaluation.status,
            "criterion_marks": breakdown
        })

    return jsonify(results_data)


# =========================================================
# ASYNCHRONOUS CSV EXPORT
# =========================================================

@student_bp.route("/export", methods=["POST"])
@login_required
def export_history():
    if not student_access():
        return jsonify({"error": "Access denied"}), 403

    try:
        task = export_student_history.delay(current_user.id)

        return jsonify({
            "message": "Export job started",
            "task_id": task.id,
            "status": "pending"
        }), 202

    except Exception:
        current_app.logger.exception(
            "Unable to start student CSV export"
        )

        return jsonify({
            "error": "Unable to start export. Please try again later."
        }), 503


@student_bp.route("/export/status/<task_id>", methods=["GET"])
@login_required
def export_status(task_id):
    if not student_access():
        return jsonify({"error": "Access denied"}), 403

    try:
        task = AsyncResult(task_id, app=celery)

        if task.state == "SUCCESS":
            file_path = get_student_export_file(
                task,
                current_user.id
            )

            if file_path is None:
                return jsonify({
                    "status": "failed",
                    "message": "Export file not found or invalid"
                }), 404

            return jsonify({
                "status": "completed",
                "download_url": (
                    f"/api/student/export/download/{task_id}"
                )
            }), 200

        if task.state in ("FAILURE", "REVOKED"):
            return jsonify({
                "status": "failed",
                "message": "CSV export could not be completed"
            }), 500

        return jsonify({
            "status": task.state.lower()
        }), 200

    except Exception:
        current_app.logger.exception(
            "Unable to check CSV export status"
        )

        return jsonify({
            "error": "Unable to check export status"
        }), 503


@student_bp.route("/export/download/<task_id>", methods=["GET"])
@login_required
def download_export(task_id):
    if not student_access():
        return jsonify({"error": "Access denied"}), 403

    try:
        task = AsyncResult(task_id, app=celery)

        if task.state != "SUCCESS":
            return jsonify({
                "error": "Export is not ready"
            }), 400

        file_path = get_student_export_file(
            task,
            current_user.id
        )

        if file_path is None:
            return jsonify({
                "error": "Export file not found or access denied"
            }), 404

        return send_file(
            file_path,
            as_attachment=True,
            download_name="student_history.csv",
            mimetype="text/csv"
        )

    except Exception:
        current_app.logger.exception(
            "Unable to download student CSV export"
        )

        return jsonify({
            "error": "Unable to download export"
        }), 503
