import json
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import ActivityLog, Subject, Topic, TutorMessage, TutorSession
from app.schemas import TutorAskRequest
from app.seed import get_or_create_student
from app.services.ai_service import AIService

router = APIRouter(prefix="/api/tutor", tags=["AI Tutor"])
ai_service = AIService()


def _serialize_session(s: TutorSession) -> dict:
    return {
        "id": s.id,
        "subject_name": s.subject_name,
        "topic_name": s.topic_name,
        "level": s.level,
        "title": s.title,
        "created_at": s.created_at.isoformat() if s.created_at else None,
        "updated_at": s.updated_at.isoformat() if s.updated_at else None,
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "structured": json.loads(m.structured_json) if m.structured_json else None,
                "ai_mode": m.ai_mode,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in s.messages
        ],
    }


@router.get("/sessions")
def list_sessions(db: Session = Depends(get_db)):
    student = get_or_create_student(db)
    sessions = (
        db.query(TutorSession)
        .filter(TutorSession.student_id == student.id)
        .order_by(TutorSession.updated_at.desc())
        .all()
    )
    return [_serialize_session(s) for s in sessions]


@router.get("/sessions/{session_id}")
def get_session(session_id: int, db: Session = Depends(get_db)):
    student = get_or_create_student(db)
    session = (
        db.query(TutorSession)
        .filter(TutorSession.id == session_id, TutorSession.student_id == student.id)
        .first()
    )
    if not session:
        raise HTTPException(status_code=404, detail="Tutor session not found.")
    return _serialize_session(session)


@router.delete("/sessions/{session_id}")
def delete_session(session_id: int, db: Session = Depends(get_db)):
    student = get_or_create_student(db)
    session = (
        db.query(TutorSession)
        .filter(TutorSession.id == session_id, TutorSession.student_id == student.id)
        .first()
    )
    if not session:
        raise HTTPException(status_code=404, detail="Tutor session not found.")
    db.delete(session)
    db.commit()
    return {"deleted": True, "id": session_id}


@router.post("/ask")
async def ask_tutor(payload: TutorAskRequest, db: Session = Depends(get_db)):
    student = get_or_create_student(db)

    session: TutorSession | None = None
    if payload.session_id is not None:
        session = (
            db.query(TutorSession)
            .filter(TutorSession.id == payload.session_id, TutorSession.student_id == student.id)
            .first()
        )
        if not session:
            raise HTTPException(status_code=404, detail="Tutor session not found.")
        session.level = payload.level
    else:
        session = TutorSession(
            student_id=student.id,
            subject_name=payload.subject_name,
            topic_name=payload.topic_name,
            level=payload.level,
            title=f"{payload.topic_name} ({payload.level})",
        )
        db.add(session)
        db.flush()

    history = [{"role": m.role, "content": m.content} for m in session.messages]

    user_msg = TutorMessage(
        session_id=session.id,
        role="user",
        content=payload.question,
        ai_mode=ai_service.mode,
    )
    db.add(user_msg)
    db.flush()

    structured, used_mode = await ai_service.tutor_reply(
        subject_name=payload.subject_name,
        topic_name=payload.topic_name,
        level=payload.level,
        question=payload.question,
        history=history,
        is_assessed_work=payload.is_assessed_work,
    )

    assistant_msg = TutorMessage(
        session_id=session.id,
        role="assistant",
        content=structured.get("overview", ""),
        structured_json=json.dumps(structured),
        ai_mode=used_mode,
    )
    db.add(assistant_msg)
    session.updated_at = datetime.now(timezone.utc)

    # Mark matching topic as In Progress if Not Started
    subj = (
        db.query(Subject)
        .filter(Subject.student_id == student.id, Subject.name.ilike(payload.subject_name))
        .first()
    )
    if subj:
        topic = (
            db.query(Topic)
            .filter(Topic.subject_id == subj.id, Topic.name.ilike(payload.topic_name))
            .first()
        )
        if topic:
            if topic.status == "Not Started":
                topic.status = "In Progress"
            topic.last_studied_at = datetime.now(timezone.utc)

    db.add(
        ActivityLog(
            student_id=student.id,
            activity_type="tutor",
            title=f"AI Tutor: {payload.topic_name}",
            description=f"{payload.level} explanation for \"{payload.question[:90]}\"",
            study_minutes=15,
        )
    )
    db.commit()
    db.refresh(session)
    return _serialize_session(session)
