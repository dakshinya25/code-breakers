import json
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session
from app.config import get_settings
from app.database import get_db
from app.models import ActivityLog, LearningMaterial, Subject
from app.schemas import MaterialAskRequest
from app.seed import get_or_create_student
from app.services.ai_service import AIService
from app.services.file_processor import extract_document_text

router = APIRouter(prefix="/api/materials", tags=["Study Materials"])
ai_service = AIService()


def _serialize_material(m: LearningMaterial, include_text: bool = False) -> dict:
    data = {
        "id": m.id,
        "subject_name": m.subject_name,
        "topic_name": m.topic_name,
        "filename": m.filename,
        "file_type": m.file_type,
        "file_size": m.file_size,
        "page_count": m.page_count,
        "summary": m.summary,
        "definitions": json.loads(m.definitions_json or "[]"),
        "key_concepts": json.loads(m.key_concepts_json or "[]"),
        "revision_notes": m.revision_notes,
        "ai_mode": m.ai_mode,
        "created_at": m.created_at.isoformat() if m.created_at else None,
    }
    if include_text:
        data["extracted_text"] = m.extracted_text
        data["pages"] = json.loads(m.page_texts_json or "[]")
    return data


@router.get("")
def list_materials(db: Session = Depends(get_db)):
    student = get_or_create_student(db)
    items = (
        db.query(LearningMaterial)
        .filter(LearningMaterial.student_id == student.id)
        .order_by(LearningMaterial.created_at.desc())
        .all()
    )
    return [_serialize_material(m, include_text=True) for m in items]


@router.get("/{material_id}")
def get_material(material_id: int, db: Session = Depends(get_db)):
    student = get_or_create_student(db)
    mat = (
        db.query(LearningMaterial)
        .filter(LearningMaterial.id == material_id, LearningMaterial.student_id == student.id)
        .first()
    )
    if not mat:
        raise HTTPException(status_code=404, detail="Study material not found.")
    return _serialize_material(mat, include_text=True)


@router.post("/upload")
async def upload_material(
    file: UploadFile = File(...),
    subject_name: str = Form("General"),
    topic_name: str = Form("Study Notes"),
    db: Session = Depends(get_db),
):
    student = get_or_create_student(db)
    settings = get_settings()

    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename provided.")

    content = await file.read()
    if len(content) > settings.MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail="File exceeds 10 MB limit.")

    try:
        doc = extract_document_text(file.filename, content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    pages_payload = [
        {"page_number": p.page_number, "label": p.label, "text": p.text}
        for p in doc.pages
    ]

    analysis, used_mode = await ai_service.analyze_material(
        filename=doc.filename,
        subject_name=subject_name.strip() or "General",
        pages=pages_payload,
    )

    subj = (
        db.query(Subject)
        .filter(Subject.student_id == student.id, Subject.name.ilike(subject_name.strip()))
        .first()
    )

    mat = LearningMaterial(
        student_id=student.id,
        subject_id=subj.id if subj else None,
        subject_name=subject_name.strip() or "General",
        topic_name=topic_name.strip() or doc.filename,
        filename=doc.filename,
        file_type=doc.file_type,
        file_size=doc.file_size,
        page_count=doc.page_count,
        extracted_text=doc.full_text,
        page_texts_json=json.dumps(pages_payload),
        summary=analysis.get("summary", ""),
        definitions_json=json.dumps(analysis.get("definitions", [])),
        key_concepts_json=json.dumps(analysis.get("key_concepts", [])),
        revision_notes=analysis.get("revision_notes", ""),
        ai_mode=used_mode,
    )
    db.add(mat)
    db.add(
        ActivityLog(
            student_id=student.id,
            activity_type="material",
            title=f"Uploaded & analyzed {doc.filename}",
            description=f"Extracted {doc.page_count} { 'page(s)' if doc.file_type == 'pdf' else 'section(s)' } for {subject_name}.",
            study_minutes=20,
        )
    )
    db.commit()
    db.refresh(mat)
    return _serialize_material(mat, include_text=True)


@router.post("/{material_id}/ask")
async def ask_material_question(
    material_id: int, payload: MaterialAskRequest, db: Session = Depends(get_db)
):
    student = get_or_create_student(db)
    mat = (
        db.query(LearningMaterial)
        .filter(LearningMaterial.id == material_id, LearningMaterial.student_id == student.id)
        .first()
    )
    if not mat:
        raise HTTPException(status_code=404, detail="Study material not found.")

    pages = json.loads(mat.page_texts_json or "[]")
    result, used_mode = await ai_service.ask_material(
        filename=mat.filename,
        pages=pages,
        question=payload.question,
    )

    db.add(
        ActivityLog(
            student_id=student.id,
            activity_type="material",
            title=f"Queried notes: {mat.filename}",
            description=payload.question[:100],
            study_minutes=10,
        )
    )
    db.commit()

    return {
        "material_id": mat.id,
        "filename": mat.filename,
        "question": payload.question,
        "ai_mode": used_mode,
        "verification_note": "Answers strictly distinguish extracted source excerpts from AI study tips. Verify citations directly in the extracted text panel.",
        **result,
    }


@router.delete("/{material_id}")
def delete_material(material_id: int, db: Session = Depends(get_db)):
    student = get_or_create_student(db)
    mat = (
        db.query(LearningMaterial)
        .filter(LearningMaterial.id == material_id, LearningMaterial.student_id == student.id)
        .first()
    )
    if not mat:
        raise HTTPException(status_code=404, detail="Study material not found.")
    db.delete(mat)
    db.commit()
    return {"deleted": True, "id": material_id}
