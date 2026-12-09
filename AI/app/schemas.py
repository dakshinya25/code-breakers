from datetime import datetime
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field, field_validator


class StudentUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=120)
    academic_level: Optional[str] = Field(None, min_length=1, max_length=100)
    learning_style: Optional[str] = Field(None, min_length=1, max_length=80)
    daily_goal_minutes: Optional[int] = Field(None, ge=10, le=600)
    selected_subjects: Optional[list[str]] = None


class SubjectCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    code: str = Field(default="GEN101", min_length=2, max_length=30)
    color: str = Field(default="#2563EB", min_length=4, max_length=30)
    description: str = Field(default="", max_length=500)


class TopicCreate(BaseModel):
    subject_id: int
    name: str = Field(..., min_length=2, max_length=160)
    description: str = Field(default="", max_length=500)


class TopicUpdate(BaseModel):
    status: Optional[Literal["Not Started", "In Progress", "Completed"]] = None


class TutorAskRequest(BaseModel):
    session_id: Optional[int] = None
    subject_name: str = Field(default="Computer Science", min_length=1, max_length=120)
    topic_name: str = Field(..., min_length=1, max_length=160)
    level: Literal["Beginner", "Intermediate", "Advanced"] = "Beginner"
    question: str = Field(..., min_length=2, max_length=2000)
    is_assessed_work: bool = False

    @field_validator("question", "topic_name", "subject_name")
    @classmethod
    def strip_non_empty(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Field cannot be empty or whitespace only.")
        return cleaned


class MaterialAskRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=1500)

    @field_validator("question")
    @classmethod
    def strip_question(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Question cannot be empty.")
        return cleaned


class QuizGenerateRequest(BaseModel):
    subject_name: str = Field(..., min_length=1, max_length=120)
    topic_name: str = Field(..., min_length=1, max_length=160)
    difficulty: Literal["Beginner", "Intermediate", "Advanced"] = "Intermediate"
    mcq_count: int = Field(default=3, ge=1, le=8)
    short_count: int = Field(default=2, ge=0, le=4)
    material_id: Optional[int] = None


class QuizAnswerItem(BaseModel):
    question_id: str
    answer: str


class QuizSubmitRequest(BaseModel):
    answers: list[QuizAnswerItem]
    time_spent_seconds: int = Field(default=120, ge=1, le=7200)


class StudyTaskCreate(BaseModel):
    subject_name: str = Field(..., min_length=1, max_length=120)
    topic_name: str = Field(..., min_length=1, max_length=160)
    title: str = Field(..., min_length=2, max_length=220)
    description: str = Field(default="", max_length=1000)
    target_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    estimated_minutes: int = Field(default=30, ge=5, le=480)
    plan_type: Literal["daily", "weekly"] = "daily"
    priority: Literal["low", "medium", "high"] = "medium"
    subtasks: list[str] = Field(default_factory=list)
    is_revision: bool = False


class StudyTaskUpdate(BaseModel):
    status: Optional[Literal["Not Started", "In Progress", "Completed"]] = None
    title: Optional[str] = Field(None, min_length=2, max_length=220)
    target_date: Optional[str] = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    estimated_minutes: Optional[int] = Field(None, ge=5, le=480)
    priority: Optional[Literal["low", "medium", "high"]] = None


class StudyPlanGenerateRequest(BaseModel):
    subject_name: str = Field(..., min_length=1, max_length=120)
    topic_name: str = Field(..., min_length=1, max_length=160)
    target_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    available_minutes_per_day: int = Field(default=60, ge=15, le=480)
    plan_type: Literal["daily", "weekly"] = "weekly"
    goal_notes: str = Field(default="", max_length=500)
