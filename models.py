
from datetime import datetime

from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

from extensions import db, login_manager


# =========================
# USER MODEL
# =========================

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False)
    department = db.Column(db.String(100))
    phone = db.Column(db.String(20))
    active = db.Column(db.Boolean, default=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def get_id(self):
        return str(self.id)

    @property
    def is_active(self):
        return self.active


# =========================
# COURSE MODEL
# =========================

class Course(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(30), unique=True, nullable=False)
    name = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text)
    status = db.Column(db.String(20), default="Active")


# =========================
# EXAMINATION MODEL
# =========================

class Examination(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    course_id = db.Column(
        db.Integer,
        db.ForeignKey("course.id"),
        nullable=False
    )

    name = db.Column(db.String(150), nullable=False)
    exam_type = db.Column(db.String(50), nullable=False)
    duration = db.Column(db.Integer, nullable=False)
    max_marks = db.Column(db.Integer, nullable=False)

    slot_start = db.Column(db.DateTime)
    slot_end = db.Column(db.DateTime)
    booking_start = db.Column(db.DateTime)
    booking_end = db.Column(db.DateTime)

    status = db.Column(db.String(30), default="Draft")

    course = db.relationship(
        "Course",
        backref="examinations"
    )


# =========================
# RUBRIC MODEL
# =========================

class Rubric(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    examination_id = db.Column(
        db.Integer,
        db.ForeignKey("examination.id"),
        nullable=False
    )

    criterion = db.Column(db.String(150), nullable=False)
    max_marks = db.Column(db.Float, nullable=False)
    description = db.Column(db.Text)

    examination = db.relationship(
        "Examination",
        backref="rubrics"
    )


# =========================
# EXAMINATION ASSIGNMENT
# =========================

class ExaminationAssignment(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    examination_id = db.Column(
        db.Integer,
        db.ForeignKey("examination.id"),
        nullable=False
    )

    examiner_id = db.Column(
        db.Integer,
        db.ForeignKey("user.id"),
        nullable=False
    )

    examination = db.relationship(
        "Examination",
        backref="assignments"
    )

    examiner = db.relationship(
        "User",
        foreign_keys=[examiner_id]
    )

    __table_args__ = (
        db.UniqueConstraint(
            "examination_id",
            "examiner_id",
            name="unique_examination_examiner"
        ),
    )


# =========================
# EXAMINATION SLOT MODEL
# =========================

class ExaminationSlot(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    examination_id = db.Column(
        db.Integer,
        db.ForeignKey("examination.id"),
        nullable=False
    )

    examiner_id = db.Column(
        db.Integer,
        db.ForeignKey("user.id"),
        nullable=False
    )

    date = db.Column(db.Date, nullable=False)
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)

    capacity = db.Column(db.Integer, nullable=False)
    available_seats = db.Column(db.Integer, nullable=False)

    status = db.Column(db.String(30), default="Available")
    meeting_link = db.Column(db.String(255))

    examination = db.relationship(
        "Examination",
        backref="slots"
    )

    examiner = db.relationship(
        "User",
        foreign_keys=[examiner_id]
    )


# =========================
# BOOKING MODEL
# =========================

class Booking(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    student_id = db.Column(
        db.Integer,
        db.ForeignKey("user.id"),
        nullable=False
    )

    slot_id = db.Column(
        db.Integer,
        db.ForeignKey("examination_slot.id"),
        nullable=False
    )

    booking_date = db.Column(
        db.DateTime,
        default=datetime.utcnow
    )

    status = db.Column(
        db.String(30),
        default="Booked"
    )

    student = db.relationship(
        "User",
        foreign_keys=[student_id]
    )

    slot = db.relationship(
        "ExaminationSlot",
        backref="bookings"
    )


# =========================
# EVALUATION MODEL
# =========================

class Evaluation(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    booking_id = db.Column(
        db.Integer,
        db.ForeignKey("booking.id"),
        unique=True,
        nullable=False
    )

    examiner_id = db.Column(
        db.Integer,
        db.ForeignKey("user.id"),
        nullable=False
    )

    total_marks = db.Column(db.Float, nullable=False)
    remarks = db.Column(db.Text)

    evaluation_date = db.Column(
        db.DateTime,
        default=datetime.utcnow
    )

    status = db.Column(
        db.String(30),
        default="Submitted"
    )

    booking = db.relationship(
        "Booking",
        backref="evaluation"
    )

    examiner = db.relationship(
        "User",
        foreign_keys=[examiner_id]
    )


# =========================
# EVALUATION CRITERION MARKS
# =========================

class EvaluationCriterionMark(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    evaluation_id = db.Column(
        db.Integer,
        db.ForeignKey("evaluation.id"),
        nullable=False
    )

    rubric_id = db.Column(
        db.Integer,
        db.ForeignKey("rubric.id"),
        nullable=False
    )

    marks_awarded = db.Column(
        db.Float,
        nullable=False
    )

    evaluation = db.relationship(
        "Evaluation",
        backref="criterion_marks"
    )

    rubric = db.relationship("Rubric")


# =========================
# NOTIFICATION MODEL
# =========================

class Notification(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("user.id"),
        nullable=False
    )

    title = db.Column(db.String(150), nullable=False)
    message = db.Column(db.Text, nullable=False)

    notification_type = db.Column(
        db.String(50),
        default="General"
    )

    is_read = db.Column(
        db.Boolean,
        default=False
    )

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow
    )

    user = db.relationship(
        "User",
        backref="notifications"
    )


# =========================
# LOGIN MANAGER
# =========================

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))
