import json
from datetime import date, datetime, timedelta, timezone
from sqlalchemy.orm import Session
from app.models import ActivityLog, Student, StudyTask, Subject, Topic


def get_or_create_student(db: Session) -> Student:
    student = db.query(Student).first()
    if student:
        return student

    selected = ["Computer Science", "Mathematics", "Physics", "Biology"]
    student = Student(
        name="Alex Rivera",
        academic_level="Undergraduate",
        learning_style="Visual & Step-by-Step",
        daily_goal_minutes=60,
        selected_subjects_json=json.dumps(selected),
    )
    db.add(student)
    db.flush()

    starter_subjects = [
        (
            "Computer Science",
            "CS201",
            "#2563EB",
            "Algorithms, data structures, and neural network foundations.",
            [
                ("Binary Search", "Divide-and-conquer search on sorted arrays.", "In Progress", None),
                ("Neural Networks", "Perceptrons, activations, and backpropagation.", "Not Started", None),
                ("Dynamic Programming", "Memoization and tabulation for optimal substructure.", "Not Started", None),
            ],
        ),
        (
            "Mathematics",
            "MATH204",
            "#7C3AED",
            "Calculus, linear algebra, and probability.",
            [
                ("Eigenvalues & Eigenvectors", "Matrix transformations and characteristic polynomials.", "Not Started", None),
                ("Chain Rule & Gradients", "Multivariable derivatives for optimization.", "In Progress", None),
            ],
        ),
        (
            "Physics",
            "PHY102",
            "#06B6D4",
            "Classical mechanics and electromagnetism.",
            [
                ("Newton's Laws of Motion", "Inertia, F=ma, and action-reaction pairs.", "Completed", 88.0),
                ("Conservation of Energy", "Kinetic, potential, and work-energy theorem.", "Not Started", None),
            ],
        ),
        (
            "Biology",
            "BIO110",
            "#10B981",
            "Cellular respiration, genetics, and photosynthesis.",
            [
                ("Photosynthesis", "Light-dependent reactions and Calvin cycle.", "Not Started", None),
                ("DNA Replication", "Enzymes, leading/lagging strands, proofreading.", "Not Started", None),
            ],
        ),
    ]

    for name, code, color, desc, topics in starter_subjects:
        subj = Subject(
            student_id=student.id,
            name=name,
            code=code,
            color=color,
            description=desc,
            is_selected=True,
        )
        db.add(subj)
        db.flush()
        for t_name, t_desc, t_status, t_score in topics:
            db.add(
                Topic(
                    subject_id=subj.id,
                    name=t_name,
                    description=t_desc,
                    status=t_status,
                    mastery_score=t_score,
                    quiz_count=1 if t_score is not None else 0,
                    last_studied_at=datetime.now(timezone.utc) if t_status != "Not Started" else None,
                )
            )

    today = date.today()
    starter_tasks = [
        StudyTask(
            student_id=student.id,
            subject_name="Computer Science",
            topic_name="Binary Search",
            title="Walk through Binary Search edge cases",
            description="Review off-by-one boundaries (low <= high vs low < high) with AI Tutor.",
            subtasks_json=json.dumps([
                "Trace binary search on a 1-element array",
                "Compare O(log n) vs linear O(n) growth",
            ]),
            target_date=today.isoformat(),
            estimated_minutes=30,
            plan_type="daily",
            status="In Progress",
            priority="high",
            is_revision=False,
        ),
        StudyTask(
            student_id=student.id,
            subject_name="Mathematics",
            topic_name="Chain Rule & Gradients",
            title="Practice 3 Chain Rule derivative exercises",
            description="Connect composite derivatives to backpropagation gradients.",
            subtasks_json=json.dumps([
                "Write out outer and inner functions explicitly",
                "Verify each derivative step-by-step",
            ]),
            target_date=(today + timedelta(days=1)).isoformat(),
            estimated_minutes=35,
            plan_type="weekly",
            status="Not Started",
            priority="medium",
            is_revision=False,
        ),
    ]
    for task in starter_tasks:
        db.add(task)

    now = datetime.now(timezone.utc)
    starter_logs = [
        ActivityLog(
            student_id=student.id,
            activity_type="planner",
            title="Started Computer Science study track",
            description="Selected Binary Search and Neural Networks for this week's focus.",
            study_minutes=20,
            created_at=now - timedelta(days=2),
        ),
        ActivityLog(
            student_id=student.id,
            activity_type="tutor",
            title="Reviewed Newton's Laws of Motion",
            description="Completed foundational intuition and free-body diagram check.",
            study_minutes=25,
            created_at=now - timedelta(days=1),
        ),
    ]
    for log in starter_logs:
        db.add(log)

    db.commit()
    db.refresh(student)
    return student
