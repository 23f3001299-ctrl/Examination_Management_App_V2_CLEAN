from app import app
from extensions import db
from models import User

def create_user(name, email, password, role, department=None):
    user = User.query.filter_by(email=email).first()

    if user:
        return

    user = User(
        name=name,
        email=email,
        role=role,
        department=department
    )

    user.set_password(password)
    db.session.add(user)


with app.app_context():
    create_user("Administrator", "admin@example.com", "Admin123!", "admin")
    create_user("Demo Examiner", "examiner@example.com", "Examiner123!", "examiner", "Computer Science")
    create_user("Demo Student", "student@example.com", "Student123!", "student")

    db.session.commit()

    print("Demo users created successfully.")
    print("Admin: admin@example.com")
    print("Examiner: examiner@example.com")
    print("Student: student@example.com")