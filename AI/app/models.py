from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import relationship
from app.database import Base


def utcnow():
    return datetime.now(timezone.utc)


class Student(Base):
    __tablename__ = "students"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False, default="Alex Rivera")
    academic_level = Column(String(100), nullable=False, default="Undergraduate")
    learning_style = Column(String(80), nullable=False, default="Visual & Step-by-Step")
    daily_goal_minutes = Column(Integer, nullable=False, default=60)
    selected_subjects_json = Column(Text, nullable=False, default="[]")
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    subjects = relationship("Subject", back_populates="student", cascade="all, delete-orphan")
    materials = relationship("LearningMaterial", back_populates="student", cascade="all, delete-orphan")
    quizzes = relationship("Quiz", back_populates="student", cascade="all, delete-orphan")
    quiz_attempts = relationship("QuizAttempt", back_populates="student", cascade="all, delete-orphan")
    study_tasks = relationship("StudyTask", back_populates="student", cascade="all, delete-orphan")
    tutor_sessions = relationship("TutorSession", back_populates="student", cascade="all, delete-orphan")
    activities = relationship("ActivityLog", back_populates="student", cascade="all, delete-orphan")


class Subject(Base):
    __tablename__ = "subjects"

    id = Column(Integer, primary_key=True, index=True)
    student_id = Column(Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(120), nullable=False)
    code = Column(String(30), nullable=False, default="GEN101")
    color = Column(String(30), nullable=False, default="#2563EB")
    description = Column(Text, nullable=False, default="")
    is_selected = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=utcnow)

    student = relationship("Student", back_populates="subjects")
    topics = relationship("Topic", back_populates="subject", cascade="all, delete-orphan")


class Topic(Base):
    __tablename__ = "topics"

    id = Column(Integer, primary_key=True, index=True)
    subject_id = Column(Integer, ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(160), nullable=False)
    description = Column(Text, nullable=False, default="")
    status = Column(String(30), nullable=False, default="Not Started")  # Not Started | In Progress | Completed
    mastery_score = Column(Float, nullable=True)
    quiz_count = Column(Integer, nullable=False, default=0)
    last_studied_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow)

    subject = relationship("Subject", back_populates="topics")


class LearningMaterial(Base):
    __tablename__ = "learning_materials"

    id = Column(Integer, primary_key=True, index=True)
    student_id = Column(Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    subject_id = Column(Integer, ForeignKey("subjects.id", ondelete="SET NULL"), nullable=True)
    subject_name = Column(String(120), nullable=False, default="General")
    topic_name = Column(String(160), nullable=False, default="Study Notes")
    filename = Column(String(255), nullable=False)
    file_type = Column(String(20), nullable=False)  # pdf | txt
    file_size = Column(Integer, nullable=False, default=0)
    page_count = Column(Integer, nullable=False, default=1)
    extracted_text = Column(Text, nullable=False)
    page_texts_json = Column(Text, nullable=False, default="[]")
    summary = Column(Text, nullable=False, default="")
    definitions_json = Column(Text, nullable=False, default="[]")
    key_concepts_json = Column(Text, nullable=False, default="[]")
    revision_notes = Column(Text, nullable=False, default="")
    ai_mode = Column(String(20), nullable=False, default="demo")  # live | demo
    created_at = Column(DateTime, default=utcnow)

    student = relationship("Student", back_populates="materials")


class Quiz(Base):
    __tablename__ = "quizzes"

    id = Column(Integer, primary_key=True, index=True)
    student_id = Column(Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    subject_id = Column(Integer, ForeignKey("subjects.id", ondelete="SET NULL"), nullable=True)
    subject_name = Column(String(120), nullable=False)
    topic_name = Column(String(160), nullable=False)
    difficulty = Column(String(30), nullable=False, default="Intermediate")
    questions_json = Column(Text, nullable=False)
    ai_mode = Column(String(20), nullable=False, default="demo")
    created_at = Column(DateTime, default=utcnow)

    student = relationship("Student", back_populates="quizzes")
    attempts = relationship("QuizAttempt", back_populates="quiz", cascade="all, delete-orphan")


class QuizAttempt(Base):
    __tablename__ = "quiz_attempts"

    id = Column(Integer, primary_key=True, index=True)
    quiz_id = Column(Integer, ForeignKey("quizzes.id", ondelete="CASCADE"), nullable=False)
    student_id = Column(Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    answers_json = Column(Text, nullable=False)
    evaluation_json = Column(Text, nullable=False)
    score = Column(Float, nullable=False)
    correct_count = Column(Integer, nullable=False)
    total_questions = Column(Integer, nullable=False)
    weak_topics_json = Column(Text, nullable=False, default="[]")
    time_spent_seconds = Column(Integer, nullable=False, default=120)
    created_at = Column(DateTime, default=utcnow)

    quiz = relationship("Quiz", back_populates="attempts")
    student = relationship("Student", back_populates="quiz_attempts")


class StudyTask(Base):
    __tablename__ = "study_tasks"

    id = Column(Integer, primary_key=True, index=True)
    student_id = Column(Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    subject_id = Column(Integer, ForeignKey("subjects.id", ondelete="SET NULL"), nullable=True)
    subject_name = Column(String(120), nullable=False)
    topic_name = Column(String(160), nullable=False)
    title = Column(String(220), nullable=False)
    description = Column(Text, nullable=False, default="")
    subtasks_json = Column(Text, nullable=False, default="[]")
    target_date = Column(String(20), nullable=False)  # YYYY-MM-DD
    estimated_minutes = Column(Integer, nullable=False, default=30)
    plan_type = Column(String(20), nullable=False, default="daily")  # daily | weekly
    status = Column(String(30), nullable=False, default="Not Started")  # Not Started | In Progress | Completed
    priority = Column(String(20), nullable=False, default="medium")  # low | medium | high
    is_revision = Column(Boolean, nullable=False, default=False)
    completed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow)

    student = relationship("Student", back_populates="study_tasks")


class TutorSession(Base):
    __tablename__ = "tutor_sessions"

    id = Column(Integer, primary_key=True, index=True)
    student_id = Column(Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    subject_name = Column(String(120), nullable=False, default="General")
    topic_name = Column(String(160), nullable=False)
    level = Column(String(30), nullable=False, default="Beginner")  # Beginner | Intermediate | Advanced
    title = Column(String(200), nullable=False)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    student = relationship("Student", back_populates="tutor_sessions")
    messages = relationship(
        "TutorMessage",
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="TutorMessage.created_at.asc()",
    )


class TutorMessage(Base):
    __tablename__ = "tutor_messages"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("tutor_sessions.id", ondelete="CASCADE"), nullable=False)
    role = Column(String(20), nullable=False)  # user | assistant
    content = Column(Text, nullable=False)
    structured_json = Column(Text, nullable=True)
    ai_mode = Column(String(20), nullable=False, default="demo")
    created_at = Column(DateTime, default=utcnow)

    session = relationship("TutorSession", back_populates="messages")


class ActivityLog(Base):
    __tablename__ = "activity_logs"

    id = Column(Integer, primary_key=True, index=True)
    student_id = Column(Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    activity_type = Column(String(40), nullable=False)  # tutor | material | quiz | planner
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=False, default="")
    study_minutes = Column(Integer, nullable=False, default=15)
    created_at = Column(DateTime, default=utcnow)

    student = relationship("Student", back_populates="activities")
