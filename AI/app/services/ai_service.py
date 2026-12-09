import json
import re
from collections import Counter
from datetime import date, datetime, timedelta
from typing import Any
import httpx
from app.config import get_settings

STOPWORDS = {
    "the", "and", "for", "that", "with", "this", "from", "are", "was", "were",
    "have", "has", "had", "into", "your", "about", "what", "when", "where",
    "which", "their", "there", "these", "those", "been", "being", "will",
    "would", "could", "should", "also", "such", "than", "then", "them", "they",
    "can", "not", "but", "you", "all", "any", "each", "more", "most", "some",
    "only", "other", "over", "very", "just", "like", "make", "used", "using",
    "between", "through", "because", "while", "how", "why", "who", "does",
    "did", "its", "one", "two", "three", "may", "might",
}

TOPIC_KNOWLEDGE_BASE: dict[str, dict[str, Any]] = {
    "binary search": {
        "analogy": "Finding a word in a paper dictionary by opening to the middle, checking if your word comes before or after, and discarding half the book every step.",
        "steps": [
            "Start with two pointers: `low` at index 0 and `high` at the last index of a **sorted** array.",
            "Compute the middle index `mid = (low + high) // 2` and inspect `arr[mid]`.",
            "If `arr[mid] == target`, return `mid`. If `target < arr[mid]`, set `high = mid - 1`; otherwise set `low = mid + 1`.",
            "Repeat until `low > high`, which means the target is absent.",
        ],
        "key_points": [
            "Requires the dataset to be sorted beforehand.",
            "Time complexity is O(log n) because the search space halves each step.",
            "Space complexity is O(1) iteratively or O(log n) recursively.",
        ],
        "guiding_question": "If a sorted list has 1,024 items, what is the maximum number of comparisons binary search will ever need?",
    },
    "neural network": {
        "analogy": "A team of specialists reviewing an image: the first row spots edges, the next combines edges into shapes, and the final lead decides whether it is a cat or a dog.",
        "steps": [
            "Inputs enter the **input layer** as numbers (e.g., pixel brightness or student study hours).",
            "Each connection multiplies the input by a **weight**, adds a **bias**, and passes the sum through an **activation function** like ReLU.",
            "The **output layer** produces a prediction, and a **loss function** measures how wrong it was.",
            "**Backpropagation** and gradient descent nudge the weights slightly to reduce error on the next pass.",
        ],
        "key_points": [
            "Weights and biases are the learnable parameters adjusted during training.",
            "Non-linear activation functions allow networks to learn complex patterns.",
            "Training happens iteratively via forward pass -> loss -> backpropagation -> update.",
        ],
        "guiding_question": "Why wouldn't stacking 10 linear layers without any activation function work better than a single linear layer?",
    },
    "photosynthesis": {
        "analogy": "A solar-powered bakery inside plant leaves: sunlight is the electricity, water and CO2 are the raw ingredients, and glucose is the baked energy bread.",
        "steps": [
            "Chlorophyll in chloroplasts absorbs light energy (mostly red and blue wavelengths).",
            "In the **light-dependent reactions** (thylakoid membranes), water splits to release oxygen (O2) and generates ATP and NADPH.",
            "In the **Calvin cycle** (stroma), ATP and NADPH power enzymes like RuBisCO to fix CO2 into glucose (C6H12O6).",
        ],
        "key_points": [
            "Overall equation: 6CO2 + 6H2O + light -> C6H12O6 + 6O2.",
            "Takes place inside chloroplasts across two linked stages.",
            "Produces both chemical fuel (glucose) for plants and oxygen for aerobic life.",
        ],
        "guiding_question": "If you place a plant in complete darkness while supplying plenty of water and CO2, which stage stops first and why?",
    },
    "newton": {
        "analogy": "Pushing an empty shopping cart versus a loaded one: the loaded cart has more mass, so the same push produces smaller acceleration.",
        "steps": [
            "First Law (Inertia): An object keeps its velocity unless a net external force acts on it.",
            "Second Law (F = ma): Net force equals mass times acceleration; acceleration points in the direction of net force.",
            "Third Law (Action-Reaction): Every force exerted by object A on B produces an equal and opposite force from B on A.",
        ],
        "key_points": [
            "Force is measured in Newtons (1 N = 1 kg*m/s^2).",
            "Action-reaction pairs act on *different* objects, so they do not cancel each other out on a single body.",
            "Free-body diagrams help sum all forces before applying F = ma.",
        ],
        "guiding_question": "When you jump upward, your feet push down on Earth. Why does Earth barely move while you accelerate upward?",
    },
}


class AIService:
    """
    Unified AI service supporting Google Gemini REST API when GEMINI_API_KEY is set,
    with a transparent, clearly-labelled Demo Mode fallback when running without an API key.
    """

    def __init__(self) -> None:
        self.settings = get_settings()

    @property
    def mode(self) -> str:
        return "live" if self.settings.ai_enabled else "demo"

    async def _call_gemini_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any] | None:
        if not self.settings.ai_enabled:
            return None

        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.settings.GEMINI_MODEL}:generateContent"
        )
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": 0.35,
                "responseMimeType": "application/json",
            },
        }
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(
                    url,
                    headers={
                        "Content-Type": "application/json",
                        "x-goog-api-key": self.settings.GEMINI_API_KEY,
                    },
                    json=payload,
                )
                resp.raise_for_status()
                data = resp.json()
                text = (
                    data.get("candidates", [{}])[0]
                    .get("content", {})
                    .get("parts", [{}])[0]
                    .get("text", "")
                )
                if not text:
                    return None
                return json.loads(text)
        except Exception:
            return None

    # ------------------------------------------------------------------
    # 1. AI CONCEPT TUTOR
    # ------------------------------------------------------------------
    async def tutor_reply(
        self,
        subject_name: str,
        topic_name: str,
        level: str,
        question: str,
        history: list[dict[str, str]],
        is_assessed_work: bool = False,
    ) -> tuple[dict[str, Any], str]:
        system_prompt = (
            "You are Cerevia AI, a patient academic tutor. Teach students how to understand concepts "
            "instead of just giving away final answers. Never fabricate citations or page numbers. "
            "If the student indicates assessed/graded work, provide guiding hints, conceptual scaffolding, "
            "and a similar practice analogy rather than a direct copy-paste answer. "
            "Respond strictly as JSON with keys: "
            "overview (string), step_by_step (array of strings), real_life_example (string), "
            "key_points (array of strings), summary (string), guiding_question (string), "
            "hint_mode_active (boolean)."
        )
        history_text = "\n".join(f"{m['role'].upper()}: {m['content']}" for m in history[-6:])
        user_prompt = (
            f"Subject: {subject_name}\n"
            f"Topic: {topic_name}\n"
            f"Explanation Level: {level}\n"
            f"Assessed Work / Hint-Only Mode: {is_assessed_work}\n"
            f"Recent Conversation:\n{history_text or 'None'}\n\n"
            f"Student Question: {question}"
        )

        live_result = await self._call_gemini_json(system_prompt, user_prompt)
        if live_result and isinstance(live_result, dict) and live_result.get("overview"):
            live_result.setdefault("step_by_step", [])
            live_result.setdefault("key_points", [])
            live_result.setdefault("real_life_example", "")
            live_result.setdefault("summary", "")
            live_result.setdefault("guiding_question", "")
            live_result["hint_mode_active"] = bool(is_assessed_work)
            live_result["verification_note"] = "AI-generated educational guidance — verify key formulas and definitions against your syllabus."
            return live_result, "live"

        return self._demo_tutor_reply(subject_name, topic_name, level, question, history, is_assessed_work), "demo"

    def _demo_tutor_reply(
        self,
        subject_name: str,
        topic_name: str,
        level: str,
        question: str,
        history: list[dict[str, str]],
        is_assessed_work: bool,
    ) -> dict[str, Any]:
        combined = f"{topic_name} {question}".lower()
        kb_entry = None
        for key, val in TOPIC_KNOWLEDGE_BASE.items():
            if key in combined:
                kb_entry = val
                break

        assessed_keywords = ("homework", "assignment", "exam", "graded", "quiz answer", "solve this for me")
        hint_mode = is_assessed_work or any(k in question.lower() for k in assessed_keywords)

        level_note = {
            "Beginner": "We will build intuition first with plain everyday language and avoid heavy jargon.",
            "Intermediate": "We will connect core principles to formal mechanisms, edge cases, and structured reasoning.",
            "Advanced": "We will analyze formal tradeoffs, underlying invariants, and deeper theoretical implications.",
        }.get(level, "")

        is_followup = len(history) > 0
        followup_prefix = (
            f"Building on our earlier discussion about **{topic_name}**, let's unpack your follow-up question: "
            if is_followup
            else f"Let's explore **{topic_name}** in **{subject_name}** at the **{level}** level. "
        )

        if hint_mode:
            overview = (
                f"{followup_prefix}Since this relates to assessed or practice work, I will guide you with "
                f"hints and conceptual scaffolding rather than handing over a copy-paste final solution. {level_note}"
            )
            steps = [
                f"Identify what is given and what goal you are trying to prove or compute in '{topic_name}'.",
                "Write down the governing rule, definition, or invariant from your class notes before plugging in numbers.",
                "Test your reasoning on the smallest possible example case first to verify the pattern.",
                "Draft your first attempt and reply here with your reasoning step—I will check where your logic holds or slips.",
            ]
            example = (
                kb_entry["analogy"]
                if kb_entry
                else f"Think of solving a {topic_name} problem like checking a recipe: confirm your ingredients (inputs) and oven temperature (constraints) before mixing."
            )
            key_points = (
                kb_entry["key_points"]
                if kb_entry
                else [
                    f"Break {topic_name} questions into: known inputs, core principle, and verification.",
                    "Showing intermediate reasoning earns understanding—and prevents subtle edge-case errors.",
                ]
            )
            summary = f"Use the 3-step scaffold above on '{question[:80]}' and share your draft step for targeted feedback."
            guiding_q = (
                kb_entry["guiding_question"]
                if kb_entry
                else f"Which core rule or definition from {topic_name} do you think applies first here, and why?"
            )
        elif kb_entry:
            overview = f"{followup_prefix}{level_note}"
            steps = list(kb_entry["steps"])
            if level == "Advanced":
                steps.append(f"Formal check: evaluate boundary conditions, assumptions, and failure modes when applying {topic_name}.")
            example = f"[AI-Generated Analogy] {kb_entry['analogy']}"
            key_points = kb_entry["key_points"]
            summary = f"{topic_name} works reliably when you follow its core sequence and verify its assumptions at each step."
            guiding_q = kb_entry["guiding_question"]
        else:
            overview = (
                f"{followup_prefix}{level_note} Your question asks: \"{question}\". "
                f"To master {topic_name}, focus on how its core mechanism transforms inputs into predictable outcomes."
            )
            steps = [
                f"**Step 1 — Core Definition:** Clarify what {topic_name} is trying to solve or explain within {subject_name}.",
                f"**Step 2 — Mechanism:** Trace how the main variables or components interact step by step when addressing '{question[:70]}'.",
                f"**Step 3 — Boundary Cases ({level}):** Check when this concept holds true and what assumptions must be satisfied.",
                "**Step 4 — Self-Check:** Explain the idea back in one sentence without looking at notes.",
            ]
            example = (
                f"[AI-Generated Analogy] Imagine {topic_name} as a well-labeled transit map: "
                "once you know your starting station (given facts) and transfer rules (core principles), "
                "you can navigate to any destination instead of memorizing every route."
            )
            key_points = [
                f"Anchor {topic_name} around its core cause-and-effect relationship.",
                f"At the {level} level, always check assumptions before applying rules.",
                "Connect new ideas to one concrete real-world scenario for stronger recall.",
            ]
            summary = f"Master {topic_name} by separating the core principle, the step-by-step mechanism, and boundary checks."
            guiding_q = f"In your own words, what changes first if we alter one key assumption in {topic_name}?"

        return {
            "overview": overview,
            "step_by_step": steps,
            "real_life_example": example,
            "key_points": key_points,
            "summary": summary,
            "guiding_question": guiding_q,
            "hint_mode_active": hint_mode,
            "verification_note": "Demo Mode response — verify technical definitions against your course materials, or configure GEMINI_API_KEY for live Gemini tutoring.",
        }

    # ------------------------------------------------------------------
    # 2. STUDY MATERIAL ANALYSIS & GROUNDED Q&A
    # ------------------------------------------------------------------
    async def analyze_material(
        self, filename: str, subject_name: str, pages: list[dict[str, Any]]
    ) -> tuple[dict[str, Any], str]:
        condensed_text = "\n\n".join(
            f"[{p['label']}]\n{p['text'][:2500]}" for p in pages[:12]
        )[:18000]

        system_prompt = (
            "You are an academic study assistant analyzing a student's uploaded document. "
            "Use ONLY the provided extracted document text. Cite ONLY exact [Page X] or [Section X] "
            "labels that appear in the input. Never invent page numbers or outside facts as source content. "
            "Return strict JSON with keys: "
            "summary (string), definitions (array of {term, definition, citation}), "
            "key_concepts (array of {concept, explanation, citation}), revision_notes (string)."
        )
        user_prompt = (
            f"Filename: {filename}\nSubject: {subject_name}\n\n"
            f"Extracted Document Content:\n{condensed_text}"
        )

        live_result = await self._call_gemini_json(system_prompt, user_prompt)
        if live_result and isinstance(live_result, dict) and live_result.get("summary"):
            live_result.setdefault("definitions", [])
            live_result.setdefault("key_concepts", [])
            live_result.setdefault("revision_notes", "")
            return live_result, "live"

        return self._demo_analyze_material(filename, subject_name, pages), "demo"

    def _split_sentences(self, text: str) -> list[str]:
        raw = re.split(r"(?<=[.!?])\s+|\n+", text)
        return [s.strip() for s in raw if len(s.strip()) >= 20]

    def _demo_analyze_material(
        self, filename: str, subject_name: str, pages: list[dict[str, Any]]
    ) -> dict[str, Any]:
        # Extract real sentences and citations directly from uploaded pages
        all_sentences: list[tuple[str, str]] = []
        for p in pages:
            for s in self._split_sentences(p["text"]):
                all_sentences.append((s, p["label"]))

        # Word frequency scoring (excluding stopwords)
        words = re.findall(r"\b[a-zA-Z][a-zA-Z0-9-]{2,}\b", " ".join(p["text"] for p in pages))
        freq = Counter(w.lower() for w in words if w.lower() not in STOPWORDS)
        top_keywords = [w for w, _ in freq.most_common(12)]

        # Score sentences by keyword density to build a faithful extractive summary
        scored: list[tuple[float, int, str, str]] = []
        for idx, (sent, label) in enumerate(all_sentences):
            tokens = re.findall(r"\b[a-zA-Z][a-zA-Z0-9-]{2,}\b", sent.lower())
            if not tokens:
                continue
            score = sum(freq.get(t, 0) for t in tokens) / (len(tokens) ** 0.6)
            scored.append((score, idx, sent, label))

        top_summary_items = sorted(sorted(scored, reverse=True)[:5], key=lambda x: x[1])
        if top_summary_items:
            summary_lines = [f"{sent} ({label})" for _, _, sent, label in top_summary_items]
            summary = " ".join(summary_lines)
        else:
            first_excerpt = pages[0]["text"][:450] if pages else ""
            summary = f"Extracted content from {filename} ({pages[0]['label'] if pages else 'Document'}): {first_excerpt}"

        # Extract definitions using common academic patterns ("X is ...", "X: ...", "X refers to ...")
        definitions: list[dict[str, str]] = []
        seen_terms: set[str] = set()
        def_pattern = re.compile(
            r"^([A-Z][A-Za-z0-9\s\-/()]{2,45}?)\s+(?:is defined as|refers to|means|is a|is an|is the|:)\s+(.{18,220})"
        )
        for sent, label in all_sentences:
            m = def_pattern.match(sent)
            if m:
                term = m.group(1).strip(" :-")
                desc = m.group(2).strip()
                if term.lower() not in seen_terms and len(term.split()) <= 6:
                    seen_terms.add(term.lower())
                    definitions.append({"term": term, "definition": desc, "citation": label})
                if len(definitions) >= 6:
                    break

        if not definitions and top_keywords:
            # Fallback: pick sentences mentioning top keywords, explicitly labelled as extracted context
            for kw in top_keywords[:4]:
                for sent, label in all_sentences:
                    if re.search(rf"\b{re.escape(kw)}\b", sent, re.IGNORECASE):
                        definitions.append(
                            {
                                "term": kw.title(),
                                "definition": sent[:220],
                                "citation": label,
                            }
                        )
                        break

        # Key concepts from top distinct sentences/pages
        key_concepts: list[dict[str, str]] = []
        used_sents: set[str] = set()
        for kw in top_keywords[:8]:
            for _, _, sent, label in sorted(scored, reverse=True):
                if sent in used_sents:
                    continue
                if re.search(rf"\b{re.escape(kw)}\b", sent, re.IGNORECASE):
                    used_sents.add(sent)
                    key_concepts.append(
                        {
                            "concept": kw.title(),
                            "explanation": sent[:240],
                            "citation": label,
                        }
                    )
                    break
            if len(key_concepts) >= 5:
                break

        revision_bullets = [
            f"- [{c['citation']}] **{c['concept']}**: {c['explanation']}"
            for c in key_concepts
        ]
        revision_notes = (
            f"### Revision Notes for {filename} ({subject_name})\n"
            + ("\n".join(revision_bullets) if revision_bullets else f"- Review extracted text in {pages[0]['label'] if pages else 'document'}.")
            + "\n\n*Note: Citations above map directly to extracted pages/sections of your uploaded file.*"
        )

        return {
            "summary": summary,
            "definitions": definitions,
            "key_concepts": key_concepts,
            "revision_notes": revision_notes,
        }

    async def ask_material(
        self, filename: str, pages: list[dict[str, Any]], question: str
    ) -> tuple[dict[str, Any], str]:
        condensed = "\n\n".join(f"[{p['label']}]\n{p['text'][:2500]}" for p in pages[:12])[:18000]
        system_prompt = (
            "You answer student questions strictly using the provided uploaded study material. "
            "Rules: (1) Only cite [Page X] or [Section X] labels that actually exist in the document and support the claim. "
            "(2) If the answer is NOT in the uploaded material, set found_in_material=false and clearly state that the uploaded document does not cover it. "
            "(3) Separate verified source_excerpts from any optional ai_study_tip. "
            "Return strict JSON: {answer, found_in_material (boolean), citations (array of strings), source_excerpts (array of {citation, excerpt}), ai_study_tip (string)}."
        )
        user_prompt = f"Document: {filename}\n\nContent:\n{condensed}\n\nStudent Question: {question}"

        live_result = await self._call_gemini_json(system_prompt, user_prompt)
        if live_result and isinstance(live_result, dict) and "answer" in live_result:
            live_result.setdefault("found_in_material", True)
            live_result.setdefault("citations", [])
            live_result.setdefault("source_excerpts", [])
            live_result.setdefault("ai_study_tip", "")
            return live_result, "live"

        return self._demo_ask_material(filename, pages, question), "demo"

    def _demo_ask_material(
        self, filename: str, pages: list[dict[str, Any]], question: str
    ) -> dict[str, Any]:
        q_tokens = {
            t for t in re.findall(r"\b[a-zA-Z0-9-]{3,}\b", question.lower()) if t not in STOPWORDS
        }
        matches: list[tuple[int, str, str]] = []
        for p in pages:
            for sent in self._split_sentences(p["text"]):
                s_lower = sent.lower()
                overlap = sum(1 for t in q_tokens if re.search(rf"\b{re.escape(t)}\b", s_lower))
                if overlap > 0:
                    matches.append((overlap, p["label"], sent))

        matches.sort(key=lambda x: x[0], reverse=True)
        top = matches[:3]

        if not top:
            return {
                "answer": (
                    f"I could not find reliable information answering \"{question}\" inside your uploaded file "
                    f"({filename}). To avoid guessing or inventing citations, please check whether that topic "
                    "appears in another lecture note or ask the AI Tutor for a general explanation."
                ),
                "found_in_material": False,
                "citations": [],
                "source_excerpts": [],
                "ai_study_tip": "Try rephrasing with exact terms from your notes, or upload the section covering this topic.",
            }

        citations = list(dict.fromkeys(label for _, label, _ in top))
        excerpts = [{"citation": label, "excerpt": sent} for _, label, sent in top]
        synthesized = " ".join(f"{sent} [{label}]" for _, label, sent in top)

        return {
            "answer": f"Based strictly on your uploaded material ({filename}): {synthesized}",
            "found_in_material": True,
            "citations": citations,
            "source_excerpts": excerpts,
            "ai_study_tip": "AI Study Tip (not from your file): Summarize those quoted lines in your own words to test recall.",
        }

    # ------------------------------------------------------------------
    # 3. AI QUIZ GENERATION & EVALUATION
    # ------------------------------------------------------------------
    async def generate_quiz(
        self,
        subject_name: str,
        topic_name: str,
        difficulty: str,
        mcq_count: int,
        short_count: int,
        material_pages: list[dict[str, Any]] | None = None,
    ) -> tuple[list[dict[str, Any]], str]:
        material_context = ""
        if material_pages:
            material_context = "\n\nBase questions on this uploaded material where possible:\n" + "\n".join(
                f"[{p['label']}] {p['text'][:1500]}" for p in material_pages[:6]
            )

        system_prompt = (
            "You are an educational assessment designer. Generate accurate, clear quiz questions. "
            "Every MCQ must have exactly 4 distinct options and 1 unambiguous correct_answer matching one option verbatim. "
            "Short-answer questions must include a concise reference_answer and keywords array for rubric grading. "
            "Return strict JSON: {questions: [{id, type ('mcq'|'short'), question, options (array of 4 strings for mcq, [] for short), "
            "correct_answer (string), keywords (array of strings), explanation (string), subtopic (string)}]}."
        )
        user_prompt = (
            f"Subject: {subject_name}\nTopic: {topic_name}\nDifficulty: {difficulty}\n"
            f"Generate {mcq_count} multiple-choice questions and {short_count} short-answer questions."
            f"{material_context}"
        )

        live_result = await self._call_gemini_json(system_prompt, user_prompt)
        if live_result and isinstance(live_result.get("questions"), list) and len(live_result["questions"]) > 0:
            cleaned = []
            for idx, q in enumerate(live_result["questions"], start=1):
                q_type = "short" if q.get("type") == "short" else "mcq"
                opts = q.get("options", []) if q_type == "mcq" else []
                if q_type == "mcq" and len(opts) != 4:
                    continue
                cleaned.append(
                    {
                        "id": str(q.get("id") or f"q{idx}"),
                        "type": q_type,
                        "question": str(q.get("question", "")),
                        "options": [str(o) for o in opts],
                        "correct_answer": str(q.get("correct_answer", "")),
                        "keywords": [str(k) for k in q.get("keywords", [])],
                        "explanation": str(q.get("explanation", "")),
                        "subtopic": str(q.get("subtopic") or topic_name),
                    }
                )
            if cleaned:
                return cleaned, "live"

        return self._demo_generate_quiz(subject_name, topic_name, difficulty, mcq_count, short_count, material_pages), "demo"

    def _demo_generate_quiz(
        self,
        subject_name: str,
        topic_name: str,
        difficulty: str,
        mcq_count: int,
        short_count: int,
        material_pages: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        questions: list[dict[str, Any]] = []
        t_low = topic_name.lower()

        # Curated rich banks for common topics + dynamic generator for any topic/material
        bank_mcqs: list[dict[str, Any]] = []
        bank_shorts: list[dict[str, Any]] = []

        if "binary search" in t_low:
            bank_mcqs = [
                {
                    "question": "What precondition MUST hold before applying binary search on an array?",
                    "options": [
                        "The elements must be sorted in monotonic order",
                        "All elements must be positive integers",
                        "The array length must be a power of two",
                        "The array must be stored as a linked list",
                    ],
                    "correct_answer": "The elements must be sorted in monotonic order",
                    "explanation": "Binary search discards half the search space by comparing the middle value, which is only valid when elements are ordered.",
                    "subtopic": "Preconditions",
                },
                {
                    "question": "What is the worst-case time complexity of binary search on n elements?",
                    "options": ["O(log n)", "O(n)", "O(n log n)", "O(1)"],
                    "correct_answer": "O(log n)",
                    "explanation": "Each comparison halves the remaining search interval, leading to at most floor(log2(n)) + 1 steps.",
                    "subtopic": "Time Complexity",
                },
                {
                    "question": "In iterative binary search, when target < arr[mid], how should the search bounds update?",
                    "options": [
                        "Set high = mid - 1",
                        "Set low = mid + 1",
                        "Set high = mid + 1",
                        "Reset low = 0 and high = mid",
                    ],
                    "correct_answer": "Set high = mid - 1",
                    "explanation": "Since arr[mid] is already greater than target, the target can only lie strictly to the left of mid.",
                    "subtopic": "Pointer Updates",
                },
            ]
            bank_shorts = [
                {
                    "question": "Explain in 1-2 sentences why binary search is inefficient on a standard singly linked list.",
                    "correct_answer": "A singly linked list does not support O(1) random access to the middle element, so finding mid takes O(n) traversal.",
                    "keywords": ["random access", "middle", "traverse", "o(n)", "pointer", "index"],
                    "explanation": "Without O(1) indexing, locating the middle node each step degrades total time to O(n).",
                    "subtopic": "Data Structure Tradeoffs",
                }
            ]
        elif "neural" in t_low or "machine learning" in t_low:
            bank_mcqs = [
                {
                    "question": "What is the primary role of a non-linear activation function (such as ReLU) in a neural network?",
                    "options": [
                        "Enable the network to learn non-linear relationships",
                        "Sort the training dataset before epochs begin",
                        "Eliminate the need for training labels",
                        "Guarantee zero overfitting on test data",
                    ],
                    "correct_answer": "Enable the network to learn non-linear relationships",
                    "explanation": "Without non-linear activations, stacked linear layers collapse into a single linear transformation.",
                    "subtopic": "Activation Functions",
                },
                {
                    "question": "Which algorithm computes gradients of the loss with respect to weights across layers?",
                    "options": [
                        "Backpropagation",
                        "Binary search",
                        "K-means clustering",
                        "Breadth-first traversal",
                    ],
                    "correct_answer": "Backpropagation",
                    "explanation": "Backpropagation applies the chain rule backward from the loss to compute weight gradients.",
                    "subtopic": "Training & Optimization",
                },
                {
                    "question": "What does a loss function measure during neural network training?",
                    "options": [
                        "The discrepancy between predicted outputs and true targets",
                        "The number of CPU cores available",
                        "The file size of the saved weights",
                        "The total number of hidden layers",
                    ],
                    "correct_answer": "The discrepancy between predicted outputs and true targets",
                    "explanation": "Optimization minimizes the loss function so predictions align closely with ground-truth labels.",
                    "subtopic": "Loss Functions",
                },
            ]
            bank_shorts = [
                {
                    "question": "Briefly explain what happens if the learning rate in gradient descent is set too high.",
                    "correct_answer": "Weight updates overshoot the minimum of the loss function, causing divergence or unstable oscillations.",
                    "keywords": ["overshoot", "diverge", "unstable", "minimum", "oscillate", "loss"],
                    "explanation": "Large steps jump past the valley of low loss instead of settling into it.",
                    "subtopic": "Gradient Descent",
                }
            ]

        # If material pages are provided, also craft grounded questions from extracted sentences
        material_snippets: list[tuple[str, str]] = []
        if material_pages:
            for p in material_pages:
                for s in self._split_sentences(p["text"]):
                    if 40 <= len(s) <= 180:
                        material_snippets.append((p["label"], s))

        while len(bank_mcqs) < mcq_count:
            idx = len(bank_mcqs) + 1
            if material_snippets and idx - 1 < len(material_snippets):
                label, snippet = material_snippets[idx - 1]
                words = [w for w in re.findall(r"\b[A-Za-z]{5,}\b", snippet) if w.lower() not in STOPWORDS]
                target_word = words[0] if words else topic_name.split()[0]
                blanked = re.sub(rf"\b{re.escape(target_word)}\b", "______", snippet, count=1)
                distractors = [
                    "Unrelated external assumption",
                    "Random unverified constant",
                    "Deprecated legacy artifact",
                ]
                options = [target_word] + distractors
                # Rotate options deterministically so correct answer isn't always index 0
                shift = idx % 4
                options = options[shift:] + options[:shift]
                bank_mcqs.append(
                    {
                        "question": f"From your study notes ({label}), complete this statement: \"{blanked}\"",
                        "options": options,
                        "correct_answer": target_word,
                        "explanation": f"Verified in {label} of your uploaded material: \"{snippet}\"",
                        "subtopic": f"Material Recall ({label})",
                    }
                )
            else:
                focus_templates = [
                    (
                        f"When studying {topic_name} at the {difficulty} level in {subject_name}, what is the most reliable first step?",
                        f"Identify the core principle, preconditions, and constraints of {topic_name}",
                        [
                            "Memorize isolated numbers without checking conditions",
                            "Skip edge cases and assume every input behaves identically",
                            "Ignore definitions and guess the final output immediately",
                        ],
                        f"Strong understanding of {topic_name} starts by verifying core definitions and preconditions before applying procedures.",
                        f"{topic_name} Foundations",
                    ),
                    (
                        f"Which study strategy best reveals conceptual gaps while practicing {topic_name}?",
                        "Explaining each step aloud and testing boundary or counter-examples",
                        [
                            "Re-reading the same highlighted paragraph passively",
                            "Copying solved examples without testing variations",
                            "Avoiding practice problems until the night before an exam",
                        ],
                        "Active recall and boundary-case testing expose hidden misconceptions in any academic subject.",
                        f"{topic_name} Application",
                    ),
                    (
                        f"Why is checking assumptions essential when applying {topic_name} in {subject_name}?",
                        "Violating preconditions invalidates conclusions even if calculations look neat",
                        [
                            "Assumptions only matter for formatting headings",
                            "Checking assumptions automatically doubles computation speed",
                            "Assumptions can be safely ignored at advanced levels",
                        ],
                        f"Every model or method in {subject_name} relies on preconditions; checking them prevents false results.",
                        f"{topic_name} Reasoning",
                    ),
                ]
                q_text, ans, dist, exp, sub = focus_templates[(idx - 1) % len(focus_templates)]
                options = [ans] + dist
                shift = idx % 4
                options = options[shift:] + options[:shift]
                bank_mcqs.append(
                    {
                        "question": q_text,
                        "options": options,
                        "correct_answer": ans,
                        "explanation": exp,
                        "subtopic": sub,
                    }
                )

        while len(bank_shorts) < short_count:
            idx = len(bank_shorts) + 1
            bank_shorts.append(
                {
                    "question": f"In 1-2 sentences, explain a key principle or real-world use of {topic_name} in {subject_name}.",
                    "correct_answer": f"{topic_name} provides a structured principle in {subject_name} that links key inputs/assumptions to verifiable outcomes.",
                    "keywords": [w.lower() for w in topic_name.split() if len(w) > 2] + ["principle", "example", "condition", "result", "process", "system"],
                    "explanation": f"A strong short answer names what {topic_name} does, when it applies, and gives a concrete example.",
                    "subtopic": f"{topic_name} Synthesis",
                }
            )

        q_num = 1
        for m in bank_mcqs[:mcq_count]:
            questions.append(
                {
                    "id": f"q{q_num}",
                    "type": "mcq",
                    "question": m["question"],
                    "options": m["options"],
                    "correct_answer": m["correct_answer"],
                    "keywords": [],
                    "explanation": m["explanation"],
                    "subtopic": m["subtopic"],
                }
            )
            q_num += 1

        for s in bank_shorts[:short_count]:
            questions.append(
                {
                    "id": f"q{q_num}",
                    "type": "short",
                    "question": s["question"],
                    "options": [],
                    "correct_answer": s["correct_answer"],
                    "keywords": s["keywords"],
                    "explanation": s["explanation"],
                    "subtopic": s["subtopic"],
                }
            )
            q_num += 1

        return questions

    async def evaluate_quiz(
        self, questions: list[dict[str, Any]], answers_map: dict[str, str]
    ) -> tuple[dict[str, Any], str]:
        evaluations: list[dict[str, Any]] = []
        weak_topics: list[str] = []
        correct_count = 0
        used_live = False

        # Grade MCQs deterministically; grade short answers with Gemini if live, else keyword/length rubric
        short_items = []
        for q in questions:
            qid = q["id"]
            user_ans = (answers_map.get(qid) or "").strip()
            if q["type"] == "mcq":
                is_correct = user_ans.lower() == q["correct_answer"].strip().lower()
                if is_correct:
                    correct_count += 1
                else:
                    weak_topics.append(q.get("subtopic") or "Core Concepts")
                evaluations.append(
                    {
                        "question_id": qid,
                        "type": "mcq",
                        "question": q["question"],
                        "user_answer": user_ans or "(No answer submitted)",
                        "correct_answer": q["correct_answer"],
                        "is_correct": is_correct,
                        "explanation": q["explanation"],
                        "subtopic": q.get("subtopic") or "Core Concepts",
                    }
                )
            else:
                short_items.append((q, user_ans))

        if short_items and self.settings.ai_enabled:
            system_prompt = (
                "Grade student short answers fairly against the reference answer. "
                "Return strict JSON: {results: [{question_id, is_correct (boolean), feedback (string)}]}."
            )
            user_prompt = json.dumps(
                [
                    {
                        "question_id": q["id"],
                        "question": q["question"],
                        "reference_answer": q["correct_answer"],
                        "student_answer": ua,
                    }
                    for q, ua in short_items
                ]
            )
            live_eval = await self._call_gemini_json(system_prompt, user_prompt)
            if live_eval and isinstance(live_eval.get("results"), list):
                used_live = True
                by_id = {str(r.get("question_id")): r for r in live_eval["results"]}
                for q, ua in short_items:
                    r = by_id.get(q["id"], {})
                    is_correct = bool(r.get("is_correct", False))
                    if is_correct:
                        correct_count += 1
                    else:
                        weak_topics.append(q.get("subtopic") or "Short Answer Synthesis")
                    evaluations.append(
                        {
                            "question_id": q["id"],
                            "type": "short",
                            "question": q["question"],
                            "user_answer": ua or "(No answer submitted)",
                            "correct_answer": q["correct_answer"],
                            "is_correct": is_correct,
                            "explanation": str(r.get("feedback") or q["explanation"]),
                            "subtopic": q.get("subtopic") or "Short Answer Synthesis",
                        }
                    )
                short_items = []

        # Deterministic rubric fallback for any remaining short items
        for q, ua in short_items:
            ua_low = ua.lower()
            keywords = [k.lower() for k in q.get("keywords", []) if k]
            hits = sum(1 for k in keywords if k in ua_low)
            ref_tokens = {
                t for t in re.findall(r"\b[a-zA-Z]{4,}\b", q["correct_answer"].lower()) if t not in STOPWORDS
            }
            ref_hits = sum(1 for t in ref_tokens if t in ua_low)
            is_correct = len(ua.split()) >= 4 and (hits >= 1 or ref_hits >= 2)
            if is_correct:
                correct_count += 1
            else:
                weak_topics.append(q.get("subtopic") or "Short Answer Synthesis")
            evaluations.append(
                {
                    "question_id": q["id"],
                    "type": "short",
                    "question": q["question"],
                    "user_answer": ua or "(No answer submitted)",
                    "correct_answer": q["correct_answer"],
                    "is_correct": is_correct,
                    "explanation": q["explanation"],
                    "subtopic": q.get("subtopic") or "Short Answer Synthesis",
                }
            )

        total = max(len(questions), 1)
        score = round((correct_count / total) * 100, 1)
        unique_weak = list(dict.fromkeys(weak_topics))

        return (
            {
                "evaluations": evaluations,
                "correct_count": correct_count,
                "total_questions": len(questions),
                "score": score,
                "weak_topics": unique_weak,
            },
            "live" if used_live else self.mode,
        )

    # ------------------------------------------------------------------
    # 4. PERSONALIZED STUDY PLAN GENERATOR
    # ------------------------------------------------------------------
    async def generate_study_plan(
        self,
        subject_name: str,
        topic_name: str,
        target_date_str: str,
        available_minutes: int,
        plan_type: str,
        weak_topics: list[str],
        goal_notes: str = "",
    ) -> tuple[list[dict[str, Any]], str]:
        system_prompt = (
            "Create a practical, chunked study plan dividing a topic into smaller actionable tasks. "
            "Return strict JSON: {tasks: [{title, description, subtasks (array of strings), "
            "day_offset (int >= 0), estimated_minutes (int), priority ('low'|'medium'|'high'), is_revision (boolean)}]}."
        )
        user_prompt = (
            f"Subject: {subject_name}\nTopic: {topic_name}\nTarget Date: {target_date_str}\n"
            f"Available Minutes/Day: {available_minutes}\nPlan Type: {plan_type}\n"
            f"Recent Weak Topics Needing Revision: {weak_topics}\nNotes: {goal_notes}"
        )

        live_result = await self._call_gemini_json(system_prompt, user_prompt)
        today = date.today()
        try:
            end_d = datetime.strptime(target_date_str, "%Y-%m-%d").date()
        except ValueError:
            end_d = today + timedelta(days=5)
        span_days = max((end_d - today).days, 1)

        if live_result and isinstance(live_result.get("tasks"), list) and len(live_result["tasks"]) > 0:
            tasks_out = []
            for t in live_result["tasks"][:6]:
                offset = min(max(int(t.get("day_offset", 0)), 0), span_days)
                d_str = (today + timedelta(days=offset)).isoformat()
                tasks_out.append(
                    {
                        "title": str(t.get("title", f"Study {topic_name}")),
                        "description": str(t.get("description", "")),
                        "subtasks": [str(s) for s in t.get("subtasks", [])],
                        "target_date": d_str,
                        "estimated_minutes": min(max(int(t.get("estimated_minutes", 30)), 10), available_minutes),
                        "priority": t.get("priority") if t.get("priority") in ("low", "medium", "high") else "medium",
                        "is_revision": bool(t.get("is_revision", False)),
                    }
                )
            return tasks_out, "live"

        # Demo intelligent chunked planner
        chunk_templates = [
            (
                f"Core Concepts & Intuition: {topic_name}",
                f"Build foundational understanding of {topic_name} in {subject_name} using AI Tutor Beginner/Intermediate explanations.",
                [
                    f"Ask AI Tutor for a step-by-step overview of {topic_name}",
                    "Write 3 key definitions in your own words",
                    "Identify 1 real-life example",
                ],
                "high",
                False,
            ),
            (
                f"Notes Synthesis & Definitions: {topic_name}",
                "Upload lecture notes or textbook excerpts and verify key terminology.",
                [
                    "Upload PDF or TXT notes to My Study Materials",
                    "Review extracted definitions and revision notes",
                    "Ask 2 clarification questions grounded in your notes",
                ],
                "medium",
                False,
            ),
            (
                f"Active Practice Quiz: {topic_name}",
                "Test conceptual retention with mixed MCQs and short-answer prompts.",
                [
                    f"Generate an Intermediate quiz on {topic_name}",
                    "Review explanations for every missed item",
                    "Log any weak subtopics for targeted review",
                ],
                "high",
                False,
            ),
            (
                f"Spaced Revision & Edge Cases: {topic_name}",
                "Reinforce weaker subtopics and verify readiness before target date.",
                [
                    "Re-attempt missed concepts without looking at notes",
                    "Complete an Advanced challenge explanation in AI Tutor",
                ],
                "medium",
                True,
            ),
        ]

        if weak_topics:
            weak_str = ", ".join(weak_topics[:2])
            chunk_templates.append(
                (
                    f"Targeted Revision: {weak_str}",
                    f"Recommended automatically from recent quiz performance to strengthen {weak_str}.",
                    [
                        f"Revisit {weak_str} in AI Tutor",
                        "Solve 2 practice questions focusing on explanations",
                    ],
                    "high",
                    True,
                )
            )

        count = 3 if plan_type == "daily" else len(chunk_templates)
        tasks_out = []
        for idx, (title, desc, subtasks, prio, is_rev) in enumerate(chunk_templates[:count]):
            offset = 0 if plan_type == "daily" else min(idx * max(1, span_days // count), span_days)
            tasks_out.append(
                {
                    "title": title,
                    "description": desc,
                    "subtasks": subtasks,
                    "target_date": (today + timedelta(days=offset)).isoformat(),
                    "estimated_minutes": min(max(available_minutes // (2 if plan_type == "daily" else 1), 15), 90),
                    "priority": prio,
                    "is_revision": is_rev,
                }
            )
        return tasks_out, "demo"
