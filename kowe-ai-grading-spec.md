# Kowe EMS — AI Exam Setting & Automated Grading: Design Context

> **For Claude Code:** This document captures design decisions made during planning for an upcoming Kowe EMS feature. Treat it as the starting spec. Before implementing, read the existing Kowe codebase (models, apps, auth, task setup, storage) and adapt names and structure to match existing conventions. Where this spec conflicts with how the codebase already works, flag it and ask rather than silently overriding either. Do not build everything at once — follow the build order in section 9.

---

## 1. Goal

Add an "advanced AI" feature set to Kowe EMS that covers the full exam loop:

**set questions (AI-assisted) → generate marking scheme → print personalized answer booklets → scan completed booklets → OCR handwritten answers → AI-grade against marking scheme → teacher review → release results**

Core principle: **AI does only what requires AI** (reading handwriting, judging written answers, drafting questions). Everything else — identification, alignment, cropping, routing, MCQ marking — is deterministic and should never depend on a model.

Positioning: **teacher-assisted grading**, not fully autonomous grading. The system marks most scripts and routes uncertain ones to a teacher. A human approves every AI-generated question and has final say on every grade.

---

## 2. Tech stack decisions

- **Stay in Python/Django.** Rust was considered and rejected for this feature: OCR, LLM grading and PDF work are either already native code under the hood (Tesseract, PyTorch, MuPDF) or network/API-bound. Rust adds complexity with no meaningful gain here.
- **Async processing via Celery + Redis.** All OCR, grading and PDF generation runs in background workers, never inside a request. Scale by adding worker processes/containers.
- **Only revisit Rust (via PyO3 extension modules)** if profiling later reveals a genuine CPU hotspot in our own Python code.

### Libraries
| Purpose | Choice | Notes |
|---|---|---|
| Booklet PDF generation | **Typst** (Python bindings, `typst` on PyPI) or **ReportLab** | Avoid WeasyPrint for long/bulk docs — slow and memory-hungry |
| PDF reading/splitting (scanned uploads) | **PyMuPDF** | Not pypdf (pure Python, slow) |
| QR generation | `qrcode` / `segno` | |
| QR reading | OpenCV `QRCodeDetector` or `pyzbar` | |
| Alignment / deskew / cropping | **OpenCV** (+ ArUco markers) | |
| Handwriting OCR | Vision-language model — see section 5 | |
| Grading | LLM via API, structured JSON output | |

---

## 3. Answer booklet design (critical for OCR reliability)

The booklet is designed for the machine. Requirements:

1. **QR code on every page** encoding `booklet_code` + page number (booklet_code maps to exam + student). Booklets are **personalized per student** at print time. Pages can be scanned in any order and still be matched.
   - Fallback if personalization isn't possible: **OMR bubble grid for student ID** (JAMB-style). Never OCR handwritten names/IDs.
2. **Alignment markers** (solid squares or ArUco markers) in all four corners of every page, for deskew and template registration.
3. **Fixed answer zones per question**: a boxed region per question with the question number pre-printed. Box size is driven by `Question.answer_lines`. The pipeline crops each zone and OCRs it independently — the model never has to figure out which answer belongs to which question.
4. **Dropout-colour lines**: ruled lines and box borders printed in light blue or light red so they can be removed by colour filtering before OCR.
5. **Overflow/continuation pages** with an OMR bubble row for "continuing question number" (not handwritten).
6. **MCQ / true-false / short numeric answers use OMR bubbles**, not AI.
7. **Cover-page instructions**: black or dark-blue pen only (no pencil); cross out with a single line; stay inside boxes; write on one side only (or use thick paper to prevent show-through).
8. Keep examiner margins clear.

Layout coordinates for every zone must be stored (or deterministically derivable from the template) so the cropper knows exactly where each question's zone is after alignment.

---

## 4. Processing pipeline

Each step is a separate Celery task; intermediate outputs are persisted for auditability.

1. **Ingest** — accept scanned PDFs/images. Recommended scanning: sheet-fed document scanner (ADF), 300 DPI. Phone scans are discouraged.
2. **Split** pages (PyMuPDF).
3. **Identify** — read QR (or ID bubbles) → booklet + page.
4. **Align** — detect corner markers, perspective-correct to template.
5. **Crop** — extract each question zone; remove dropout colour; save the crop image.
6. **OMR** — mark bubble questions deterministically.
7. **Transcribe** — send each written-answer crop to the OCR model with a strict verbatim prompt (see 5).
8. **Grade** — compare transcript against the question's marking points (see 6).
9. **Flag for review** — set `needs_review` based on rules (see 6).
10. **Teacher review UI** — show crop image, transcript, AI score, matched points with evidence, side-by-side; teacher approves or adjusts.
11. **Release** results once all regions for an exam are finalized.

---

## 5. OCR (handwriting)

- Use **vision-language models**, not classic OCR. Tesseract/EasyOCR are poor at handwriting.
- Candidates (as of late 2026 — re-evaluate at build time, this space moves fast):
  - **API:** Gemini Flash-tier (cheap, strong) for volume; Gemini Pro / GPT-5-class as escalation for hard pages.
  - **Self-hosted (if data protection requires it):** olmOCR-2 (7B, open, needs GPU), PaddleOCR / PaddleOCR-VL (lighter).
- Make the OCR provider **pluggable** (a simple provider interface) so models can be swapped and compared.

### Critical: prevent auto-correction
VLMs tend to "fix" student errors (spelling, grammar, missing words). This corrupts grading. The transcription prompt must instruct:

> Transcribe exactly as written. Preserve all spelling and grammar errors. Preserve crossed-out text as `[crossed out: ...]` or omit per policy. Mark unreadable words as `[illegible]`. Do not correct, complete, or paraphrase anything.

- Keep **transcription and grading as separate steps**; store the transcript.
- Before go-live, **benchmark 2–3 models on ~50 real scanned scripts** from the target student population, compared against hand-transcribed ground truth. Public benchmarks use Western handwriting and don't reflect our users.

---

## 6. Grading

- Grade against **structured marking points**, never a vague "is this good" judgment.
- Each `MarkingPoint` is specific and checkable, e.g. *"States that plants convert light energy to chemical energy (1 mark)"* — not *"shows understanding of photosynthesis"*.
- LLM returns structured JSON: for each marking point → `awarded` (bool/partial), `marks`, and an **evidence quote** from the transcript. Total score is computed in code from the points, not trusted from the model.
- Use deterministic settings (temperature 0) and structured output.
- Include `accepted_variants` from the marking point in the prompt.

### Review routing (`needs_review = True` when any of):
- transcript contains `[illegible]`
- score is very low or full marks on essay-type questions (configurable)
- model output fails validation or evidence quotes don't appear in transcript
- question type is configured as "always review" (e.g. essays, opinion questions) until calibration shows reliable agreement

### Calibration (before trusting any question type)
- Teachers hand-mark a sample (a few hundred scripts); run the system on the same scripts; measure agreement **per question type**.
- Check for bias: ensure Nigerian English phrasing / locally accepted conventions aren't penalized.

### Learning loop
- In the review UI, when a teacher accepts an answer the scheme didn't anticipate, offer **"add as accepted variant"** → appends to `MarkingPoint.accepted_variants`.

---

## 7. AI question setting

- When the AI generates a question it must generate, together:
  1. question text
  2. marking scheme (checkable `MarkingPoint`s with marks)
  3. answer space (`answer_lines`)
  4. metadata: subject, topic, syllabus reference, difficulty, cognitive level
- **Ground generation in the actual syllabus**: load NERDC curriculum / WAEC / NECO syllabi as structured `Topic` records and generate per topic.
- The generator should **reject its own vague marking points** before a teacher sees them.
- **Hard approval gate**: an exam cannot move to `approved` while any question lacks `approved_by`.
- **Version lock**: once booklets are printed, questions and marking points are immutable; edits create a new exam version.

---

## 8. Data model sketch

Adapt to existing Kowe models (School, Subject, Student, User, etc.).

```python
class Exam(models.Model):
    school = models.ForeignKey("School", on_delete=models.CASCADE)
    subject = models.ForeignKey("Subject", on_delete=models.PROTECT)
    title = models.CharField(max_length=200)
    status = models.CharField(choices=[
        ("draft", "Draft"), ("approved", "Approved"),
        ("printed", "Printed"), ("grading", "Grading"),
        ("released", "Released"),
    ])
    version = models.PositiveIntegerField(default=1)  # immutable once printed

class Question(models.Model):
    exam = models.ForeignKey(Exam, related_name="questions", on_delete=models.CASCADE)
    number = models.CharField(max_length=10)           # "3", "3b"
    type = models.CharField(choices=[("mcq","MCQ"), ("short","Short"), ("essay","Essay")])
    text = models.TextField()
    total_marks = models.DecimalField(max_digits=5, decimal_places=1)
    answer_lines = models.PositiveIntegerField()       # drives booklet zone size
    topic = models.ForeignKey("Topic", on_delete=models.PROTECT)
    cognitive_level = models.CharField(max_length=20)  # recall / apply / analyse ...
    ai_generated = models.BooleanField(default=False)
    approved_by = models.ForeignKey("User", null=True, on_delete=models.SET_NULL)

class MarkingPoint(models.Model):
    question = models.ForeignKey(Question, related_name="points", on_delete=models.CASCADE)
    description = models.TextField()
    marks = models.DecimalField(max_digits=4, decimal_places=1)
    accepted_variants = models.JSONField(default=list)

class Booklet(models.Model):
    exam = models.ForeignKey(Exam, on_delete=models.PROTECT)
    student = models.ForeignKey("Student", on_delete=models.PROTECT)
    code = models.CharField(max_length=32, unique=True)  # encoded in QR

class AnswerRegion(models.Model):
    booklet = models.ForeignKey(Booklet, on_delete=models.CASCADE)
    question = models.ForeignKey(Question, on_delete=models.PROTECT)
    image = models.ImageField()                      # cropped, cleaned zone
    transcript = models.TextField(blank=True)
    ocr_provider = models.CharField(max_length=50, blank=True)
    ai_score = models.DecimalField(null=True, max_digits=5, decimal_places=1)
    ai_evidence = models.JSONField(default=dict)     # per-point results + quotes
    final_score = models.DecimalField(null=True, max_digits=5, decimal_places=1)
    reviewed_by = models.ForeignKey("User", null=True, on_delete=models.SET_NULL)
    needs_review = models.BooleanField(default=False)
```

Likely additions: `Topic` (syllabus-linked), `ScanBatch` (upload tracking + status), page-level records for unmatched/failed pages, and a processing-status field on `AnswerRegion`.

---

## 9. Build order

Each stage is useful on its own and earns school trust before the next.

1. Exam / Question / MarkingPoint models + **manual** question entry
2. Booklet PDF generation (QR codes, alignment markers, answer zones, dropout colours)
3. Scan ingestion: split → QR identify → align → crop (+ OMR for bubble questions)
4. OCR transcription + **teacher review UI** (valuable even before AI grading)
5. AI grading against marking points + review routing
6. AI question generation (last)

---

## 10. Compliance & operations

- Student scripts are personal data under Nigeria's data protection law (NDPA). Sending scans to cloud APIs needs proper consent/agreements from schools (and parents where applicable). Self-hosted OCR is the fallback if this is a blocker.
- Keep full traceability: every grade links to crop image, transcript, model/provider used, evidence, and reviewer.
- Grades must always be explainable when a parent or student disputes a result.

## 11. Non-goals (for now)

- Fully autonomous final grading with no human check
- Handwritten name/ID recognition
- Phone-camera scanning as the primary path
- Rust services
