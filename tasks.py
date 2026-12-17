
import csv
import os
import sys
import smtplib
import calendar

from pathlib import Path
from datetime import date, datetime
from email.message import EmailMessage
from html import escape

PROJECT_DIR = str(Path(__file__).resolve().parent)

if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

from celery_app import celery
from extensions import db
from models import Booking, ExaminationSlot, Evaluation, User


# --------------------------------------------------
# EMAIL FUNCTION
# --------------------------------------------------

def send_email(recipient, subject, body, html=False):
    host = os.environ.get("SMTP_HOST")
    username = os.environ.get("SMTP_USERNAME")
    password = os.environ.get("SMTP_PASSWORD")

    if not all([host, username, password, recipient]):
        return False

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = username
    message["To"] = recipient

    if html:
        message.set_content(
            "Please view this message in an HTML-compatible email client."
        )
        message.add_alternative(body, subtype="html")
    else:
        message.set_content(body)

    port = int(os.environ.get("SMTP_PORT", 587))

    with smtplib.SMTP(host, port, timeout=30) as server:
        server.starttls()
        server.login(username, password)
        server.send_message(message)

    return True


# --------------------------------------------------
# FLASK APP CONTEXT
# --------------------------------------------------

def get_flask_app():
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)

    from app import create_app

    return create_app()


# --------------------------------------------------
# DAILY EXAMINATION REMINDERS
# --------------------------------------------------

@celery.task(name="tasks.send_daily_reminders")
def send_daily_reminders():

    app = get_flask_app()

    with app.app_context():

        today = date.today()

        bookings = (
            Booking.query
            .join(ExaminationSlot)
            .filter(
                ExaminationSlot.date == today,
                Booking.status == "Booked"
            )
            .all()
        )

        sent = 0
        failed = 0

        for booking in bookings:

            try:
                slot = booking.slot
                student = booking.student
                examination = slot.examination
                examiner = slot.examiner

                body = (
                    f"Hello {student.name},\n\n"
                    "This is a reminder about your examination today.\n\n"
                    f"Examination: {examination.name}\n"
                    f"Date: {slot.date}\n"
                    f"Time: {slot.start_time} - {slot.end_time}\n"
                    f"Examiner: {examiner.name}\n\n"
                    "Please log in to your student dashboard "
                    "to review your examination details.\n\n"
                    "Regards,\n"
                    "Examination Management System"
                )

                email_sent = send_email(
                    student.email,
                    "Daily Examination Reminder",
                    body
                )

                if email_sent:
                    sent += 1
                else:
                    failed += 1

            except Exception as error:
                failed += 1
                print(
                    f"Reminder failed for booking "
                    f"{booking.id}: {error}"
                )

        return {
            "reminders_found": len(bookings),
            "emails_sent": sent,
            "emails_failed": failed
        }


# --------------------------------------------------
# MONTHLY EXAMINATION REPORT
# --------------------------------------------------

@celery.task(name="tasks.generate_monthly_report")
def generate_monthly_report():

    app = get_flask_app()

    with app.app_context():

        today = date.today()

        # The report runs on the first day of the month.
        # Therefore, it reports the PREVIOUS month.

        if today.month == 1:
            report_year = today.year - 1
            report_month = 12
        else:
            report_year = today.year
            report_month = today.month - 1

        month_start = date(
            report_year,
            report_month,
            1
        )

        last_day = calendar.monthrange(
            report_year,
            report_month
        )[1]

        next_month = (
            date(report_year + 1, 1, 1)
            if report_month == 12
            else date(report_year, report_month + 1, 1)
        )

        start = datetime.combine(
            month_start,
            datetime.min.time()
        )

        end = datetime.combine(
            next_month,
            datetime.min.time()
        )

        # Evaluations submitted during the reporting month.

        monthly_evaluations = Evaluation.query.filter(
            Evaluation.evaluation_date >= start,
            Evaluation.evaluation_date < end
        )

        examinations_conducted = monthly_evaluations.join(
            Evaluation.booking
        ).join(
            Booking.slot
        ).with_entities(
            ExaminationSlot.examination_id
        ).distinct().count()

        students_evaluated = monthly_evaluations.join(
            Evaluation.booking
        ).with_entities(
            Booking.student_id
        ).distinct().count()

        # Completed bookings for examination slots
        # scheduled during the reporting month.

        completed_bookings = (
            Booking.query
            .join(ExaminationSlot)
            .filter(
                ExaminationSlot.date >= month_start,
                ExaminationSlot.date < next_month,
                Booking.status == "Completed"
            )
            .count()
        )

        # Pending evaluations for booked examinations
        # scheduled during the reporting month.

        evaluated_booking_ids = db.session.query(
            Evaluation.booking_id
        ).subquery()

        pending_evaluations = (
            Booking.query
            .join(ExaminationSlot)
            .filter(
                ExaminationSlot.date >= month_start,
                ExaminationSlot.date < next_month,
                Booking.status == "Booked",
                ~Booking.id.in_(evaluated_booking_ids)
            )
            .count()
        )

        # Most active examiners during the reporting month.

        active_examiners = (
            db.session.query(
                User.name,
                db.func.count(Evaluation.id).label("total")
            )
            .join(
                Evaluation,
                Evaluation.examiner_id == User.id
            )
            .filter(
                Evaluation.evaluation_date >= start,
                Evaluation.evaluation_date < end
            )
            .group_by(User.id, User.name)
            .order_by(db.desc("total"))
            .all()
        )

        rows = ""

        for name, total in active_examiners:
            rows += (
                "<tr>"
                f"<td>{escape(str(name))}</td>"
                f"<td>{total}</td>"
                "</tr>"
            )

        if not rows:
            rows = (
                "<tr>"
                "<td colspan='2'>No examiner activity</td>"
                "</tr>"
            )

        # HTML report.

        report = f"""
        <html>
        <body>

        <h2>Monthly Examination Report</h2>

        <p>
            Report month:
            {month_start.strftime('%B %Y')}
        </p>

        <h3>Examination Statistics</h3>

        <table border="1" cellpadding="8">

            <tr>
                <th>Metric</th>
                <th>Total</th>
            </tr>

            <tr>
                <td>Examinations Conducted</td>
                <td>{examinations_conducted}</td>
            </tr>

            <tr>
                <td>Students Evaluated</td>
                <td>{students_evaluated}</td>
            </tr>

            <tr>
                <td>Completed Bookings</td>
                <td>{completed_bookings}</td>
            </tr>

            <tr>
                <td>Pending Evaluations</td>
                <td>{pending_evaluations}</td>
            </tr>

        </table>

        <h3>Most Active Examiners</h3>

        <table border="1" cellpadding="8">

            <tr>
                <th>Examiner</th>
                <th>Evaluations</th>
            </tr>

            {rows}

        </table>

        <p>
            Generated by Examination Management System.
        </p>

        </body>
        </html>
        """

        # Save report locally.

        report_dir = Path(app.instance_path) / "reports"
        report_dir.mkdir(parents=True, exist_ok=True)

        report_file = report_dir / (
            f"report_{report_year}_{report_month:02d}.html"
        )

        report_file.write_text(
            report,
            encoding="utf-8"
        )

        # Email report to admin.

        admin = User.query.filter_by(
            role="admin"
        ).first()

        email_sent = False

        if admin:
            try:
                email_sent = send_email(
                    admin.email,
                    "Monthly Examination Report",
                    report,
                    html=True
                )
            except Exception as error:
                print(
                    f"Monthly report email failed: {error}"
                )

        return {
            "report": str(report_file),
            "report_month": month_start.strftime("%B %Y"),
            "examinations_conducted": examinations_conducted,
            "students_evaluated": students_evaluated,
            "completed_bookings": completed_bookings,
            "pending_evaluations": pending_evaluations,
            "email_sent": email_sent
        }


# --------------------------------------------------
# STUDENT HISTORY CSV EXPORT
# --------------------------------------------------

@celery.task(name="tasks.export_student_history")
def export_student_history(student_id):

    app = get_flask_app()

    with app.app_context():

        student = db.session.get(
            User,
            student_id
        )

        if not student or student.role != "student":
            return {
                "error": "Student not found"
            }

        export_dir = Path(app.instance_path) / "exports"
        export_dir.mkdir(parents=True, exist_ok=True)

        file_path = export_dir / (
            f"student_history_{student_id}.csv"
        )

        bookings = (
            Booking.query
            .filter_by(student_id=student_id)
            .order_by(Booking.booking_date.desc())
            .all()
        )

        booking_ids = [
            booking.id for booking in bookings
        ]

        evaluations = {}

        if booking_ids:
            evaluation_records = Evaluation.query.filter(
                Evaluation.booking_id.in_(booking_ids)
            ).all()

            evaluations = {
                evaluation.booking_id: evaluation
                for evaluation in evaluation_records
            }

        with open(
            file_path,
            "w",
            newline="",
            encoding="utf-8-sig"
        ) as file:

            writer = csv.writer(file)

            # Required CSV columns.

            writer.writerow([
                "Student ID",
                "Examination Name",
                "Course",
                "Examination Date",
                "Examiner",
                "Marks Obtained",
                "Booking Status"
            ])

            for booking in bookings:

                slot = booking.slot
                examination = slot.examination
                evaluation = evaluations.get(booking.id)

                writer.writerow([
                    student.id,
                    examination.name if examination else "",
                    (
                        examination.course.name
                        if examination and examination.course
                        else ""
                    ),
                    slot.date if slot else "",
                    (
                        slot.examiner.name
                        if slot and slot.examiner
                        else ""
                    ),
                    (
                        evaluation.total_marks
                        if evaluation
                        else "Pending"
                    ),
                    booking.status
                ])

        # Send completion alert to the student.

        email_sent = False

        try:
            email_sent = send_email(
                student.email,
                "Your Examination History Export is Ready",
                (
                    f"Hello {student.name},\n\n"
                    "Your examination history CSV export "
                    "has been generated successfully.\n\n"
                    "You can download it from your "
                    "student dashboard.\n\n"
                    "Regards,\n"
                    "Examination Management System"
                )
            )

        except Exception as error:
            print(
                f"CSV completion email failed: {error}"
            )

        return {
            "file": str(file_path),
            "status": "completed",
            "email_sent": email_sent,
            "records_exported": len(bookings)
        }
