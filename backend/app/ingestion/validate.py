from __future__ import annotations

import io
import logging

from pypdf import PasswordType, PdfReader

from app.core.config import get_settings
from app.core.errors import AppError

logger = logging.getLogger("aerosage.ingestion")
_ACTIVE_CONTENT = (b"/JavaScript", b"/JS ", b"/Launch", b"/EmbeddedFile", b"/RichMedia")


def validate_pdf(data: bytes) -> int:
    s = get_settings()
    if len(data) == 0:
        raise AppError(400, "empty_file", "The file is empty.")
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise AppError(413, "file_too_large", f"Files are limited to {s.max_upload_mb} MB.")
    if not data[:1024].lstrip().startswith(b"%PDF-"):
        raise AppError(415, "not_a_pdf", "Only PDF files are accepted.")
    if any(marker in data for marker in _ACTIVE_CONTENT):
        raise AppError(422, "active_content", "PDFs with embedded scripts, launch actions or attachments are rejected.")
    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        # Many agency PDFs carry permissions-only encryption (an owner password, empty user password).
        # Those open without a password and are accepted; files that need a password to open are not.
        if reader.is_encrypted and reader.decrypt("") == PasswordType.NOT_DECRYPTED:
            raise AppError(422, "encrypted_pdf", "This PDF needs a password to open. Upload an unprotected copy.")
        pages = len(reader.pages)
    except AppError:
        raise
    except Exception as e:  # any parser failure is the file's problem, never a server error
        logger.warning("pdf parse failed: %s: %s", type(e).__name__, e)
        raise AppError(422, "unreadable_pdf", "The PDF could not be read. It may be damaged or use an unsupported format.") from e
    if pages == 0:
        raise AppError(422, "no_pages", "The PDF has no pages.")
    if pages > s.max_pdf_pages:
        raise AppError(413, "too_many_pages", f"PDFs are limited to {s.max_pdf_pages} pages.")
    return pages
