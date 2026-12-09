import json
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import (
    ActivityLog,
    LearningMaterial,
    Quiz,
    QuizAttempt,
    Subject,
    Topic,
)
from app.schemas import QuizGenerateRequest, QuizSubmitRequest
from app.seed import get_or_create_student
from app.services.ai_service import AIService

router = APIRouter(prefix="/api/quizzes", tags=["Quiz & Practice"])
ai_service = AIService()


def _serialize_quiz(q: Quiz, hide_answers: bool = True) -> dict:
    raw_questions = json.loads(q.questions_json or "[]")
    questions_out = []
    for item in raw_questions:
        q_copy = {
            "id": item["id"],
            "type": item["type"],
            "question": item["question"],
            "options": item.get("options", []),
            "subtopic": item.get("subtopic", q.topic_name),
        }
        if not hide_answers:
            q_copy["correct_answer"] = item.get("correct_answer", "")
            q_copy["explanation"] = item.get("explanation", "")
        questions_out.append(q_copy)

    return {
        "id": q.id,
        "subject_name": q.subject_name,
        "topic_name": q.topic_name,
        "difficulty": q.difficulty,
        "ai_mode": q.ai_mode,
        "question_count": len(questions_out),
        "questions": questions_out,
        "created_at": q.created_at.isoformat() if q.created_at else None,
    }


@router.get("")
def list_quizzes(db: Session = Depends(get_db)):
    student = get_or_create_student(db)
    quizzes = (
        db.query(Quiz)
        .filter(Quiz.student_id == student.id)
        .order_by(Quiz.created_at.desc())
        .all()
    )
    return [_serialize_quiz(q, hide_answers=True) for q in quizzes]


@router.get("/attempts")
def list_attempts(db: Session = Depends(get_db)):
    student = get_or_create_student(db)
    attempts = (
        db.query(QuizAttempt)
        .filter(QuizAttempt.student_id == student.id)
        .order_by(QuizAttempt.created_at.desc())
        .all()
    )
    return [
        {
            "id": att.id,
            "quiz_id": att.quiz_id,
            "subject_name": att.quiz.subject_name if att.quiz else "",
            "topic_name": att.quiz.topic_name if att.quiz else "",
            "difficulty": att.quiz.difficulty if att.quiz else "",
            "score": att.score,
            "correct_count": att.correct_count,
            "total_questions": att.total_questions,
            "weak_topics": json.loads(att.weak_topics_json or "[]"),
            "evaluations": json.loads(att.evaluation_json or "[]"),
            "time_spent_seconds": att.time_spent_seconds,
            "created_at": att.created_at.isoformat() if att.created_at else None,
        }
        for att in attempts
    ]


@router.post("/generate")
async def generate_quiz(payload: QuizGenerateRequest, db: Session = Depends(get_db)):
    student = get_or_create_student(db)
    material_pages = None
    if payload.material_id is not None:
        mat = (
            db.query(LearningMaterial)
            .filter(LearningMaterial.id == payload.material_id, LearningMaterial.student_id == student.id)
            .first()
        )
        if not mat:
            raise HTTPException(status_code=404, detail="Selected study material not found.")
        material_pages = json.loads(mat.page_texts_json or "[]")

    questions, used_mode = await ai_service.generate_quiz(
        subject_name=payload.subject_name.strip(),
        topic_name=payload.topic_name.strip(),
        difficulty=payload.difficulty,
        mcq_count=payload.mcq_count,
        short_count=payload.short_count,
        material_pages=material_pages,
    )

    subj = (
        db.query(Subject)
        .filter(Subject.student_id == student.id, Subject.name.ilike(payload.subject_name.strip()))
        .first()
    )

    quiz = Quiz(
        student_id=student.id,
        subject_id=subj.id if subj else None,
        subject_name=payload.subject_name.strip(),
        topic_name=payload.topic_name.strip(),
        difficulty=payload.difficulty,
        questions_json=json.dumps(questions),
        ai_mode=used_mode,
    )
    db.add(quiz)
    db.commit()
    db.refresh(quiz)
    return _serialize_quiz(quiz, hide_answers=True)


@router.post("/{quiz_id}/submit")
async def submit_quiz(quiz_id: int, payload: QuizSubmitRequest, db: Session = Depends(get_db)):
    student = get_or_create_student(db)
    quiz = (
        db.query(Quiz)
        .filter(Quiz.id == quiz_id, Quiz.student_id == student.id)
        .first()
    )
    if not quiz:
        raise HTTPException(status_code=404, detail="Quiz not found.")

    questions = json.loads(quiz.questions_json or "[]")
    answers_map = {item.question_id: item.answer for item in payload.answers}

    result, eval_mode = await ai_service.evaluate_quiz(questions, answers_map)

    attempt = QuizAttempt(
        quiz_id=quiz.id,
        student_id=student.id,
        answers_json=json.dumps(answers_map),
        evaluation_json=json.dumps(result["evaluations"]),
        score=result["score"],
        correct_count=result["correct_count"],
        total_questions=result["total_questions"],
        weak_topics_json=json.dumps(result["weak_topics"]),
        time_spent_seconds=payload.time_spent_seconds,
    )
    db.add(attempt)

    # Update matching Topic mastery & status (never claim mastery from a single quiz if <2 attempts, just track score)
    subj = (
        db.query(Subject)
        .filter(Subject.student_id == student.id, Subject.name.ilike(quiz.subject_name))
        .first()
    )
    if subj:
        topic = (
            db.query(Topic)
            .filter(Topic.subject_id == subj.id, Topic.name.ilike(quiz.topic_name))
            .first()
        )
        if not topic:
            topic = Topic(
                subject_id=subj.id,
                name=quiz.topic_name,
                description=f"Added from {quiz.difficulty} practice quiz.",
                status="In Progress",
            )
            db.add(topic)
            db.flush()

        prev_count = topic.quiz_count or 0
        prev_score = topic.mastery_score or 0.0
        new_count = prev_count + 1
        topic.mastery_score = round(((prev_score * prev_count) + result["score"]) / new_count, 1)
        topic.quiz_count = new_count
        topic.last_studied_at = datetime.now(timezone.utc)
        if result["score"] >= 80 and new_count >= 2:
            topic.status = "Completed"
        elif topic.status == "Not Started":
            topic.status = "In Progress"

    study_mins = max(10, round(payload.time_spent_seconds / 60))
    db.add(
        ActivityLog(
            student_id=student.id,
            activity_type="quiz",
            title=f"Completed Quiz: {quiz.topic_name} ({result['score']}%)",
            description=f"{result['correct_count']}/{result['total_questions']} correct at {quiz.difficulty} difficulty.",
            study_minutes=study_mins,
        )
    )
    db.commit()
    db.refresh(attempt)

    revision_recommendation = (
        f"Review {', '.join(result['weak_topics'])} in AI Tutor before retaking."
        if result["weak_topics"]
        else "Great accuracy! Try a higher difficulty or test again later to confirm long-term retention."
    )

    return {
        "attempt_id": attempt.id,
        "quiz_id": quiz.id,
        "subject_name": quiz.subject_name,
        "topic_name": quiz.topic_name,
        "difficulty": quiz.difficulty,
        "ai_mode": eval_mode,
        "score": result["score"],
        "correct_count": result["correct_count"],
        "total_questions": result["total_questions"],
        "weak_topics": result["weak_topics"],
        "evaluations": result["evaluations"],
        "revision_recommendation": revision_recommendation,
        "mastery_note": "Note: A single quiz provides an initial signal; multiple attempts confirm lasting mastery.",
    }
