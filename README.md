# Examination Management App V2

A full-stack Examination Management Portal developed for MAD-2.

## Technologies
- Python Flask
- Vue.js 3
- Bootstrap 5
- SQLite
- SQLAlchemy
- Flask-Login
- Redis
- Celery

## Installation

Install Python dependencies:

pip install -r requirements.txt

Start Redis:

redis-server

Create database and demo users:

python seed.py

Start Flask:

python app.py

Open:

http://127.0.0.1:5000

## Demo Accounts

Admin:
admin@example.com
Admin123!

Examiner:
examiner@example.com
Examiner123!

Student:
student@example.com
Student123!

## Celery

Start worker:

celery -A celery_app.celery worker --loglevel=info

Start scheduler in another terminal:

celery -A celery_app.celery beat --loglevel=info