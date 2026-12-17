
from app import app
from extensions import db
from models import Examination, Rubric, EvaluationCriterionMark


CRITERIA = [
    ("Subject Knowledge", 30, "Assessment of subject knowledge"),
    ("Practical Skills", 30, "Assessment of practical skills"),
    ("Problem Solving", 20, "Assessment of problem-solving ability"),
    ("Communication", 20, "Assessment of communication skills"),
]


with app.app_context():
    try:
        exams = Examination.query.filter(
            Examination.name.ilike("%dbms%")
        ).all()

        if len(exams) != 1:
            raise Exception(
                f"Expected one DBMS examination, found {len(exams)}"
            )

        exam = exams[0]

        if exam.max_marks != 100:
            raise Exception("DBMS examination must have 100 maximum marks")

        old_rubrics = Rubric.query.filter_by(
            examination_id=exam.id
        ).order_by(Rubric.id.asc()).all()

        expected = [
            (name, float(marks))
            for name, marks, description in CRITERIA
        ]

        current = [
            (r.criterion, float(r.max_marks))
            for r in old_rubrics
        ]

        if current == expected:
            print("DBMS rubric is already correct.")

        else:
            if len(old_rubrics) != 1:
                raise Exception(
                    "Expected exactly one old combined DBMS rubric. "
                    "No changes made."
                )

            old = old_rubrics[0]

            linked_marks = EvaluationCriterionMark.query.filter_by(
                rubric_id=old.id
            ).all()

            if any(float(m.marks_awarded) > 30 for m in linked_marks):
                raise Exception(
                    "Existing marks exceed the new Subject Knowledge "
                    "maximum. No changes made."
                )

            old.criterion = CRITERIA[0][0]
            old.max_marks = CRITERIA[0][1]
            old.description = CRITERIA[0][2]

            for name, marks, description in CRITERIA[1:]:
                db.session.add(
                    Rubric(
                        examination_id=exam.id,
                        criterion=name,
                        max_marks=marks,
                        description=description
                    )
                )

            db.session.commit()
            print("SUCCESS: DBMS rubric corrected.")

        print("\nFINAL DBMS RUBRIC")

        final_rubrics = Rubric.query.filter_by(
            examination_id=exam.id
        ).order_by(Rubric.id.asc()).all()

        for rubric in final_rubrics:
            print(f"{rubric.criterion}: {rubric.max_marks}")

        print(
            "TOTAL:",
            sum(float(r.max_marks) for r in final_rubrics)
        )

    except Exception as error:
        db.session.rollback()
        print("ERROR:", error)
