import io
import re
from dataclasses import dataclass
from pypdf import PdfReader


@dataclass
class ExtractedPage:
    page_number: int
    label: str
    text: str


@dataclass
class ExtractedDocument:
    filename: str
    file_type: str
    file_size: int
    page_count: int
    full_text: str
    pages: list[ExtractedPage]


def _clean_text(text: str) -> str:
    text = text.replace("\x00", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def extract_document_text(filename: str, content: bytes) -> ExtractedDocument:
    """
    Extract verified text and page/section structure from uploaded PDF or TXT files.
    Raises ValueError on unsupported or unreadable/empty files.
    """
    if not content:
        raise ValueError("Uploaded file is empty.")

    lower_name = filename.lower()
    file_size = len(content)

    if lower_name.endswith(".pdf"):
        try:
            reader = PdfReader(io.BytesIO(content))
        except Exception as exc:
            raise ValueError(f"Unable to parse PDF file: {exc}") from exc

        pages: list[ExtractedPage] = []
        for idx, page in enumerate(reader.pages, start=1):
            raw = page.extract_text() or ""
            cleaned = _clean_text(raw)
            if cleaned:
                pages.append(ExtractedPage(page_number=idx, label=f"Page {idx}", text=cleaned))

        if not pages:
            raise ValueError(
                "No extractable text was found in this PDF. If it is a scanned image PDF, please upload a text-based PDF or TXT file."
            )

        full_text = "\n\n".join(f"[{p.label}]\n{p.text}" for p in pages)
        return ExtractedDocument(
            filename=filename,
            file_type="pdf",
            file_size=file_size,
            page_count=len(reader.pages),
            full_text=full_text,
            pages=pages,
        )

    if lower_name.endswith(".txt"):
        decoded: str | None = None
        for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                decoded = content.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        if decoded is None:
            raise ValueError("Unable to decode TXT file as UTF-8 or Latin-1 text.")

        cleaned = _clean_text(decoded)
        if not cleaned:
            raise ValueError("The uploaded TXT file does not contain readable text.")

        # Split TXT into logical sections if paragraphs/headings exist, otherwise Section 1
        raw_sections = [s.strip() for s in re.split(r"\n\s*\n", cleaned) if s.strip()]
        # Group into chunks of ~1200 chars so section citations remain verifiable
        pages: list[ExtractedPage] = []
        current_chunk: list[str] = []
        current_len = 0
        sec_idx = 1
        for block in raw_sections:
            if current_chunk and current_len + len(block) > 1200:
                pages.append(
                    ExtractedPage(
                        page_number=sec_idx,
                        label=f"Section {sec_idx}",
                        text="\n\n".join(current_chunk),
                    )
                )
                sec_idx += 1
                current_chunk = [block]
                current_len = len(block)
            else:
                current_chunk.append(block)
                current_len += len(block)

        if current_chunk:
            pages.append(
                ExtractedPage(
                    page_number=sec_idx,
                    label=f"Section {sec_idx}",
                    text="\n\n".join(current_chunk),
                )
            )

        full_text = "\n\n".join(f"[{p.label}]\n{p.text}" for p in pages)
        return ExtractedDocument(
            filename=filename,
            file_type="txt",
            file_size=file_size,
            page_count=len(pages),
            full_text=full_text,
            pages=pages,
        )

    raise ValueError("Unsupported file format. Please upload a .pdf or .txt file.")
