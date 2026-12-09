import json
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import ActivityLog, QuizAttempt, StudyTask, Subject
from app.schemas import StudyPlanGenerateRequest, StudyTaskCreate, StudyTaskUpdate
from app.seed import get_or_create_student
from app.services.ai_service import AIService

router = APIRouter(prefix="/api/planner", tags=["Study Planner"])
ai_service = AIService()


def _serialize_task(t: StudyTask) -> dict:
    return {
        "id": t.id,
        "subject_name": t.subject_name,
        "topic_name": t.topic_name,
        "title": t.title,
        "description": t.description,
        "subtasks": json.loads(t.subtasks_json or "[]"),
        "target_date": t.target_date,
        "estimated_minutes": t.estimated_minutes,
        "plan_type": t.plan_type,
        "status": t.status,
        "priority": t.priority,
        "is_revision": t.is_revision,
        "completed_at": t.completed_at.isoformat() if t.completed_at else None,
        "created_at": t.created_at.isoformat() if t.created_at else None,
    }


@router.get("/tasks")
def list_tasks(db: Session = Depends(get_db)):
    student = get_or_create_student(db)
    tasks = (
        db.query(StudyTask)
        .filter(StudyTask.student_id == student.id)
        .order_by(StudyTask.target_date.asc(), StudyTask.id.desc())
        .all()
    )
    # Also gather weak topics from recent quiz attempts to show revision suggestions
    attempts = (
        db.query(QuizAttempt)
        .filter(QuizAttempt.student_id == student.id)
        .order_by(QuizAttempt.created_at.desc())
        .limit(5)
        .all()
    )
    weak_suggestions = []
    for att in attempts:
        for w in json.loads(att.weak_topics_json or "[]"):
            if w not in weak_suggestions:
                weak_suggestions.append(w)

    return {
        "tasks": [_serialize_task(t) for t in tasks],
        "recommended_revisions": weak_suggestions,
    }


@router.post("/tasks")
def create_task(payload: StudyTaskCreate, db: Session = Depends(get_db)):
    student = get_or_create_student(db)
    subj = (
        db.query(Subject)
        .filter(Subject.student_id == student.id, Subject.name.ilike(payload.subject_name.strip()))
        .first()
    )
    task = StudyTask(
        student_id=student.id,
        subject_id=subj.id if subj else None,
        subject_name=payload.subject_name.strip(),
        topic_name=payload.topic_name.strip(),
        title=payload.title.strip(),
        description=payload.description.strip(),
        subtasks_json=json.dumps(payload.subtasks),
        target_date=payload.target_date,
        estimated_minutes=payload.estimated_minutes,
        plan_type=payload.plan_type,
        status="Not Started",
        priority=payload.priority,
        is_revision=payload.is_revision,
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    return _serialize_task(task)


@router.post("/generate")
async def generate_plan(payload: StudyPlanGenerateRequest, db: Session = Depends(get_db)):
    student = get_or_create_student(db)
    attempts = (
        db.query(QuizAttempt)
        .filter(QuizAttempt.student_id == student.id)
        .order_by(QuizAttempt.created_at.desc())
        .limit(5)
        .all()
    )
    weak_topics = []
    for att in attempts:
        for w in json.loads(att.weak_topics_json or "[]"):
            if w not in weak_topics:
                weak_topics.append(w)

    generated_tasks, used_mode = await ai_service.generate_study_plan(
        subject_name=payload.subject_name.strip(),
        topic_name=payload.topic_name.strip(),
        target_date_str=payload.target_date,
        available_minutes=payload.available_minutes_per_day,
        plan_type=payload.plan_type,
        weak_topics=weak_topics,
        goal_notes=payload.goal_notes,
    )

    subj = (
        db.query(Subject)
        .filter(Subject.student_id == student.id, Subject.name.ilike(payload.subject_name.strip()))
        .first()
    )

    created = []
    for item in generated_tasks:
        task = StudyTask(
            student_id=student.id,
            subject_id=subj.id if subj else None,
            subject_name=payload.subject_name.strip(),
            topic_name=payload.topic_name.strip(),
            title=item["title"],
            description=item["description"],
            subtasks_json=json.dumps(item["subtasks"]),
            target_date=item["target_date"],
            estimated_minutes=item["estimated_minutes"],
            plan_type=payload.plan_type,
            status="Not Started",
            priority=item["priority"],
            is_revision=item["is_revision"],
        )
        db.add(task)
        db.flush()
        created.append(task)

    db.add(
        ActivityLog(
            student_id=student.id,
            activity_type="planner",
            title=f"Generated {payload.plan_type} study plan: {payload.topic_name}",
            description=f"Created {len(created)} chunked tasks targeting {payload.target_date}.",
            study_minutes=10,
        )
    )
    db.commit()
    return {
        "ai_mode": used_mode,
        "created_tasks": [_serialize_task(t) for t in created],
    }


@router.patch("/tasks/{task_id}")
def update_task(task_id: int, payload: StudyTaskUpdate, db: Session = Depends(get_db)):
    student = get_or_create_student(db)
    task = (
        db.query(StudyTask)
        .filter(StudyTask.id == task_id, StudyTask.student_id == student.id)
        .first()
    )
    if not task:
        raise HTTPException(status_code=404, detail="Study task not found.")

    prev_status = task.status
    if payload.status is not None:
        task.status = payload.status
        if payload.status == "Completed" and prev_status != "Completed":
            task.completed_at = datetime.now(timezone.utc)
            db.add(
                ActivityLog(
                    student_id=student.id,
                    activity_type="planner",
                    title=f"Completed study task: {task.title}",
                    description=f"{task.subject_name} — {task.topic_name}",
                    study_minutes=task.estimated_minutes,
                )
            )
        elif payload.status != "Completed":
            task.completed_at = None

    if payload.title is not None:
        task.title = payload.title.strip()
    if payload.target_date is not None:
        task.target_date = payload.target_date
    if payload.estimated_minutes is not None:
        task.estimated_minutes = payload.estimated_minutes
    if payload.priority is not None:
        task.priority = payload.priority

    db.commit()
    db.refresh(task)
    return _serialize_task(task)


@router.delete("/tasks/{task_id}")
def delete_task(task_id: int, db: Session = Depends(get_db)):
    student = get_or_create_student(db)
    task = (
        db.query(StudyTask)
        .filter(StudyTask.id == task_id, StudyTask.student_id == student.id)
        .first()
    )
    if not task:
        raise HTTPException(status_code=404, detail="Study task not found.")
    db.delete(task)
    db.commit()
    return {"deleted": True, "id": task_id}
