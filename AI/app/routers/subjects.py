import json
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import Subject, Topic
from app.schemas import SubjectCreate, TopicCreate, TopicUpdate
from app.seed import get_or_create_student

router = APIRouter(prefix="/api", tags=["Subjects & Topics"])


@router.get("/subjects")
def list_subjects(db: Session = Depends(get_db)):
    student = get_or_create_student(db)
    subjects = db.query(Subject).filter(Subject.student_id == student.id).order_by(Subject.id.asc()).all()
    return [
        {
            "id": s.id,
            "name": s.name,
            "code": s.code,
            "color": s.color,
            "description": s.description,
            "is_selected": s.is_selected,
            "topics": [
                {
                    "id": t.id,
                    "subject_id": t.subject_id,
                    "name": t.name,
                    "description": t.description,
                    "status": t.status,
                    "mastery_score": t.mastery_score,
                    "quiz_count": t.quiz_count,
                    "last_studied_at": t.last_studied_at.isoformat() if t.last_studied_at else None,
                }
                for t in s.topics
            ],
        }
        for s in subjects
    ]


@router.post("/subjects")
def create_subject(payload: SubjectCreate, db: Session = Depends(get_db)):
    student = get_or_create_student(db)
    existing = (
        db.query(Subject)
        .filter(Subject.student_id == student.id, Subject.name.ilike(payload.name.strip()))
        .first()
    )
    if existing:
        raise HTTPException(status_code=400, detail="Subject with this name already exists.")

    subj = Subject(
        student_id=student.id,
        name=payload.name.strip(),
        code=payload.code.strip().upper(),
        color=payload.color.strip(),
        description=payload.description.strip(),
        is_selected=True,
    )
    db.add(subj)

    selected = json.loads(student.selected_subjects_json or "[]")
    if subj.name not in selected:
        selected.append(subj.name)
        student.selected_subjects_json = json.dumps(selected)

    db.commit()
    db.refresh(subj)
    return {
        "id": subj.id,
        "name": subj.name,
        "code": subj.code,
        "color": subj.color,
        "description": subj.description,
        "is_selected": subj.is_selected,
        "topics": [],
    }


@router.patch("/subjects/{subject_id}/toggle")
def toggle_subject_selection(subject_id: int, db: Session = Depends(get_db)):
    student = get_or_create_student(db)
    subj = db.query(Subject).filter(Subject.id == subject_id, Subject.student_id == student.id).first()
    if not subj:
        raise HTTPException(status_code=404, detail="Subject not found.")
    subj.is_selected = not subj.is_selected

    all_selected = [
        s.name
        for s in db.query(Subject).filter(Subject.student_id == student.id).all()
        if (s.is_selected if s.id != subj.id else subj.is_selected)
    ]
    student.selected_subjects_json = json.dumps(all_selected)
    db.commit()
    return {"id": subj.id, "is_selected": subj.is_selected, "selected_subjects": all_selected}


@router.post("/topics")
def create_topic(payload: TopicCreate, db: Session = Depends(get_db)):
    student = get_or_create_student(db)
    subj = (
        db.query(Subject)
        .filter(Subject.id == payload.subject_id, Subject.student_id == student.id)
        .first()
    )
    if not subj:
        raise HTTPException(status_code=404, detail="Subject not found.")

    topic = Topic(
        subject_id=subj.id,
        name=payload.name.strip(),
        description=payload.description.strip(),
        status="Not Started",
    )
    db.add(topic)
    db.commit()
    db.refresh(topic)
    return {
        "id": topic.id,
        "subject_id": topic.subject_id,
        "name": topic.name,
        "description": topic.description,
        "status": topic.status,
        "mastery_score": topic.mastery_score,
        "quiz_count": topic.quiz_count,
    }


@router.patch("/topics/{topic_id}")
def update_topic(topic_id: int, payload: TopicUpdate, db: Session = Depends(get_db)):
    topic = db.query(Topic).filter(Topic.id == topic_id).first()
    if not topic:
        raise HTTPException(status_code=404, detail="Topic not found.")
    if payload.status:
        topic.status = payload.status
    db.commit()
    db.refresh(topic)
    return {"id": topic.id, "status": topic.status}
