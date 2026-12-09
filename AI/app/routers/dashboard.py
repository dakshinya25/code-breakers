import json
from datetime import date, datetime, timedelta, timezone
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.config import get_settings
from app.database import get_db
from app.models import (
    ActivityLog,
    LearningMaterial,
    QuizAttempt,
    StudyTask,
    Subject,
    Topic,
    TutorSession,
)
from app.schemas import StudentUpdate
from app.seed import get_or_create_student

router = APIRouter(prefix="/api", tags=["Dashboard, Analytics & Profile"])


def _compute_analytics_payload(db: Session, student_id: int, daily_goal_minutes: int) -> dict:
    subjects = db.query(Subject).filter(Subject.student_id == student_id).all()
    all_topics = db.query(Topic).join(Subject).filter(Subject.student_id == student_id).all()
    attempts = (
        db.query(QuizAttempt)
        .filter(QuizAttempt.student_id == student_id)
        .order_by(QuizAttempt.created_at.desc())
        .all()
    )
    tasks = db.query(StudyTask).filter(StudyTask.student_id == student_id).all()
    activities = (
        db.query(ActivityLog)
        .filter(ActivityLog.student_id == student_id)
        .order_by(ActivityLog.created_at.desc())
        .all()
    )
    materials_count = db.query(LearningMaterial).filter(LearningMaterial.student_id == student_id).count()
    tutor_sessions_count = db.query(TutorSession).filter(TutorSession.student_id == student_id).count()

    topics_studied = sum(1 for t in all_topics if t.status in ("In Progress", "Completed"))
    topics_completed = sum(1 for t in all_topics if t.status == "Completed")
    avg_quiz_score = round(sum(a.score for a in attempts) / len(attempts), 1) if attempts else 0.0
    total_study_minutes = sum(a.study_minutes for a in activities)
    study_hours = round(total_study_minutes / 60, 1)

    today = date.today()
    today_minutes = sum(
        a.study_minutes
        for a in activities
        if a.created_at and a.created_at.date() == today
    )

    # Weekly learning chart (last 7 days)
    weekly_chart = []
    for offset in range(6, -1, -1):
        d = today - timedelta(days=offset)
        mins = sum(
            a.study_minutes
            for a in activities
            if a.created_at and a.created_at.date() == d
        )
        day_attempts = [
            a.score for a in attempts if a.created_at and a.created_at.date() == d
        ]
        weekly_chart.append(
            {
                "date": d.isoformat(),
                "day": d.strftime("%a"),
                "minutes": mins,
                "quiz_avg": round(sum(day_attempts) / len(day_attempts), 1) if day_attempts else None,
            }
        )

    # Strong topics vs topics needing revision (grounded strictly in real quiz attempts & topic status)
    strong_topics = []
    needs_revision = []
    for t in all_topics:
        if t.mastery_score is not None:
            entry = {
                "topic": t.name,
                "subject": t.subject.name if t.subject else "General",
                "score": round(t.mastery_score, 1),
                "quiz_count": t.quiz_count,
                "confidence_note": (
                    "Verified across multiple quizzes"
                    if t.quiz_count >= 2
                    else "Based on 1 quiz attempt — take another quiz to confirm mastery"
                ),
            }
            if t.mastery_score >= 75:
                strong_topics.append(entry)
            else:
                needs_revision.append(entry)

    # Also check weak subtopics logged in recent quiz attempts
    weak_subtopics_seen: list[str] = []
    for att in attempts[:5]:
        try:
            wt = json.loads(att.weak_topics_json or "[]")
            for item in wt:
                if item not in weak_subtopics_seen:
                    weak_subtopics_seen.append(item)
        except Exception:
            pass

    # Subject breakdown for Recharts
    subject_progress = []
    for s in subjects:
        s_topics = s.topics
        done = sum(1 for t in s_topics if t.status == "Completed")
        in_prog = sum(1 for t in s_topics if t.status == "In Progress")
        scored_topics = [t.mastery_score for t in s_topics if t.mastery_score is not None]
        subject_progress.append(
            {
                "subject": s.name,
                "color": s.color,
                "total_topics": len(s_topics),
                "completed_topics": done,
                "in_progress_topics": in_prog,
                "avg_score": round(sum(scored_topics) / len(scored_topics), 1) if scored_topics else 0,
            }
        )

    # Quiz trend
    quiz_trend = [
        {
            "attempt": f"#{idx + 1}",
            "topic": att.quiz.topic_name if att.quiz else "Quiz",
            "score": att.score,
            "date": att.created_at.strftime("%b %d") if att.created_at else "",
        }
        for idx, att in enumerate(reversed(attempts[:10]))
    ]

    # Honest AI-powered recommendations based strictly on actual data
    recommendations = []
    if len(attempts) < 2:
        recommendations.append(
            {
                "type": "calibration",
                "title": "Early Learning Signal — Avoid Premature Mastery Claims",
                "detail": (
                    f"You have completed {len(attempts)} quiz attempt(s) so far. "
                    "Complete at least 2 quizzes on a topic at different difficulty levels before marking it mastered."
                ),
                "action_route": "/quiz",
                "action_label": "Take a Practice Quiz",
            }
        )
    if needs_revision:
        first_weak = needs_revision[0]
        recommendations.append(
            {
                "type": "revision",
                "title": f"Revise {first_weak['topic']} ({first_weak['score']}%)",
                "detail": f"Your recent score in {first_weak['subject']} indicates gaps. Review key examples with AI Tutor before re-testing.",
                "action_route": "/tutor",
                "action_label": "Open AI Tutor",
            }
        )
    not_started = [t for t in all_topics if t.status == "Not Started"]
    if not_started:
        nxt = not_started[0]
        recommendations.append(
            {
                "type": "next_topic",
                "title": f"Recommended Next Topic: {nxt.name}",
                "detail": f"Part of {nxt.subject.name if nxt.subject else 'your study plan'}. Start with a Beginner explanation or upload lecture notes.",
                "action_route": "/tutor",
                "action_label": "Start Learning",
            }
        )
    pending_tasks = [t for t in tasks if t.status != "Completed"]
    if pending_tasks:
        t0 = pending_tasks[0]
        recommendations.append(
            {
                "type": "planner",
                "title": f"Upcoming Task: {t0.title}",
                "detail": f"Scheduled for {t0.target_date} ({t0.estimated_minutes} min) under {t0.subject_name}.",
                "action_route": "/planner",
                "action_label": "View Planner",
            }
        )

    return {
        "stats": {
            "topics_studied": topics_studied,
            "topics_completed": topics_completed,
            "total_topics": len(all_topics),
            "avg_quiz_score": avg_quiz_score,
            "total_quizzes": len(attempts),
            "study_hours": study_hours,
            "today_minutes": today_minutes,
            "daily_goal_minutes": daily_goal_minutes,
            "materials_uploaded": materials_count,
            "tutor_sessions": tutor_sessions_count,
            "completed_tasks": sum(1 for t in tasks if t.status == "Completed"),
            "total_tasks": len(tasks),
        },
        "weekly_chart": weekly_chart,
        "subject_progress": subject_progress,
        "quiz_trend": quiz_trend,
        "strong_topics": strong_topics,
        "needs_revision": needs_revision,
        "weak_subtopics": weak_subtopics_seen,
        "recommendations": recommendations,
        "recent_activities": [
            {
                "id": a.id,
                "activity_type": a.activity_type,
                "title": a.title,
                "description": a.description,
                "study_minutes": a.study_minutes,
                "created_at": a.created_at.isoformat() if a.created_at else None,
            }
            for a in activities[:8]
        ],
        "recent_attempts": [
            {
                "id": att.id,
                "quiz_id": att.quiz_id,
                "subject": att.quiz.subject_name if att.quiz else "",
                "topic": att.quiz.topic_name if att.quiz else "",
                "difficulty": att.quiz.difficulty if att.quiz else "",
                "score": att.score,
                "correct_count": att.correct_count,
                "total_questions": att.total_questions,
                "created_at": att.created_at.isoformat() if att.created_at else None,
            }
            for att in attempts[:8]
        ],
        "upcoming_tasks": [
            {
                "id": t.id,
                "subject_name": t.subject_name,
                "topic_name": t.topic_name,
                "title": t.title,
                "target_date": t.target_date,
                "estimated_minutes": t.estimated_minutes,
                "status": t.status,
                "priority": t.priority,
                "is_revision": t.is_revision,
            }
            for t in tasks
            if t.status != "Completed"
        ][:5],
    }


@router.get("/dashboard")
def get_dashboard(db: Session = Depends(get_db)):
    student = get_or_create_student(db)
    settings = get_settings()
    selected = [
        s.name
        for s in db.query(Subject).filter(Subject.student_id == student.id, Subject.is_selected == True).all()
    ]
    analytics = _compute_analytics_payload(db, student.id, student.daily_goal_minutes)
    return {
        "student": {
            "id": student.id,
            "name": student.name,
            "academic_level": student.academic_level,
            "learning_style": student.learning_style,
            "daily_goal_minutes": student.daily_goal_minutes,
            "selected_subjects": selected,
        },
        "ai_mode": "live" if settings.ai_enabled else "demo",
        **analytics,
    }


@router.get("/analytics")
def get_analytics(db: Session = Depends(get_db)):
    student = get_or_create_student(db)
    settings = get_settings()
    analytics = _compute_analytics_payload(db, student.id, student.daily_goal_minutes)
    return {
        "ai_mode": "live" if settings.ai_enabled else "demo",
        "data_sufficiency_note": (
            "Mastery insights require multiple quiz attempts across topics. Single-quiz results are treated as preliminary."
        ),
        **analytics,
    }


@router.get("/profile")
def get_profile(db: Session = Depends(get_db)):
    student = get_or_create_student(db)
    settings = get_settings()
    subjects = db.query(Subject).filter(Subject.student_id == student.id).all()
    return {
        "id": student.id,
        "name": student.name,
        "academic_level": student.academic_level,
        "learning_style": student.learning_style,
        "daily_goal_minutes": student.daily_goal_minutes,
        "selected_subjects": [s.name for s in subjects if s.is_selected],
        "ai_mode": "live" if settings.ai_enabled else "demo",
        "privacy_note": "Cerevia AI stores only minimal learning preferences locally in SQLite — no unnecessary personal identifiers are collected.",
    }


@router.put("/profile")
def update_profile(payload: StudentUpdate, db: Session = Depends(get_db)):
    student = get_or_create_student(db)
    if payload.name is not None:
        student.name = payload.name.strip()
    if payload.academic_level is not None:
        student.academic_level = payload.academic_level.strip()
    if payload.learning_style is not None:
        student.learning_style = payload.learning_style.strip()
    if payload.daily_goal_minutes is not None:
        student.daily_goal_minutes = payload.daily_goal_minutes
    if payload.selected_subjects is not None:
        selected_set = {s.strip().lower() for s in payload.selected_subjects}
        subjects = db.query(Subject).filter(Subject.student_id == student.id).all()
        for subj in subjects:
            subj.is_selected = subj.name.lower() in selected_set
        student.selected_subjects_json = json.dumps([s.name for s in subjects if s.is_selected])

    student.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(student)
    return get_profile(db)
