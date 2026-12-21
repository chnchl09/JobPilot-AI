"""Private resume storage and text extraction for supported document types."""

from io import BytesIO
import re
import tempfile
from pathlib import Path
from uuid import uuid4
import zipfile
import xml.etree.ElementTree as ET

from pypdf import PdfReader
from werkzeug.utils import secure_filename


MAX_RESUME_BYTES = 5 * 1024 * 1024
MAX_EXTRACTED_CHARACTERS = 100_000
MIME_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain",
}
STORAGE_NAME_PATTERN = re.compile(r"[0-9a-f]{32}\.(pdf|docx|txt)\Z")


class ResumeValidationError(ValueError):
    """A resume cannot be safely stored or parsed."""


def safe_filename(filename):
    basename = (filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    normalized = secure_filename(Path(basename).name)
    if not normalized or len(normalized) > 180:
        raise ResumeValidationError("Use a filename with at most 180 safe characters")
    extension = Path(normalized).suffix.lower()
    if extension not in MIME_TYPES:
        raise ResumeValidationError("Upload a PDF, DOCX, or UTF-8 TXT resume")
    return normalized, extension


def extract_resume_text(raw, extension):
    try:
        if extension == ".txt":
            text = raw.decode("utf-8-sig")
            if "\x00" in text:
                raise ResumeValidationError("The text file contains binary data")
        elif extension == ".pdf":
            reader = PdfReader(BytesIO(raw), strict=False)
            if reader.is_encrypted:
                raise ResumeValidationError(
                    "Password-protected PDF files are not supported"
                )
            if len(reader.pages) > 100:
                raise ResumeValidationError(
                    "A resume must contain no more than 100 pages"
                )
            text = "\n".join(page.extract_text() or "" for page in reader.pages)
        else:
            text = _extract_docx(raw)
    except ResumeValidationError:
        raise
    except Exception as error:
        raise ResumeValidationError(
            "The uploaded document could not be parsed"
        ) from error

    text = "\n".join(line.rstrip() for line in text.splitlines()).strip()
    if len(text) > MAX_EXTRACTED_CHARACTERS:
        text = text[:MAX_EXTRACTED_CHARACTERS]
    status = "parsed" if text else "no_text"
    return text, status


def _extract_docx(raw):
    with zipfile.ZipFile(BytesIO(raw)) as archive:
        try:
            document = archive.getinfo("word/document.xml")
        except KeyError as error:
            raise ResumeValidationError("The DOCX file has no document body") from error
        if document.file_size > 2 * 1024 * 1024:
            raise ResumeValidationError("The DOCX document body is too large")
        root = ET.fromstring(archive.read(document))
    namespace = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    paragraphs = []
    for paragraph in root.iter(f"{namespace}p"):
        words = [node.text or "" for node in paragraph.iter(f"{namespace}t")]
        paragraphs.append("".join(words))
    return "\n".join(paragraphs)


def write_resume_file(directory, storage_name, raw):
    if not STORAGE_NAME_PATTERN.fullmatch(storage_name):
        raise ResumeValidationError("Invalid internal resume storage key")
    path = Path(directory).resolve()
    path.mkdir(parents=True, exist_ok=True)
    destination = path / storage_name
    with tempfile.NamedTemporaryFile(
        dir=path, prefix=".resume-", delete=False
    ) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(raw)
            handle.flush()
        except OSError:
            temporary.unlink(missing_ok=True)
            raise
    try:
        temporary.replace(destination)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise
    return destination


def resume_file_path(directory, storage_name):
    if not STORAGE_NAME_PATTERN.fullmatch(storage_name):
        raise ResumeValidationError("Invalid internal resume storage key")
    root = Path(directory).resolve()
    path = (root / storage_name).resolve()
    if path.parent != root:
        raise ResumeValidationError("Invalid internal resume storage path")
    return path


def new_storage_name(extension):
    return f"{uuid4().hex}{extension}"
