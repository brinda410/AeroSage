"""Synthetic PDFs for tests. Not real regulatory text."""
from __future__ import annotations

import io

from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas


def make_pdf(pages: list[str]) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    for text in pages:
        y = 740
        for line in text.splitlines():
            c.drawString(50, y, line)
            y -= 14
        c.showPage()
    c.save()
    return buf.getvalue()


def blank_pdf(n: int = 1) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    for _ in range(n):
        c.showPage()
    c.save()
    return buf.getvalue()


AD_PAGES = [
    "TEST FIXTURE - SYNTHETIC AIRWORTHINESS DIRECTIVE\n"
    "AD 2099-01-01 Example Aircraft Company Model EX-100 Airplanes\n"
    "Effective Date\nThis AD is effective January 15, 2099.\n"
    "Unsafe Condition\n"
    "This AD was prompted by reports of cracking in the main landing gear trunnion fitting.\n",
    "Required Actions\n"
    "Within 100 hours time-in-service, do a detailed visual inspection of the main landing gear\n"
    "trunnion fitting for cracking, and repeat the inspection every 500 hours time-in-service.\n"
    "If any crack is found, replace the trunnion fitting before further flight.\n"
    "Refer to 14 CFR 39.19 for alternative methods of compliance.\n",
]

AD_PAGES_V2 = [
    AD_PAGES[0].replace("January 15, 2099", "March 1, 2099"),
    AD_PAGES[1].replace("every 500 hours", "every 250 hours"),
]

NTSB_PAGES = [
    "TEST FIXTURE - SYNTHETIC AVIATION INVESTIGATION REPORT\n"
    "National Transportation Safety Board case ERA99LA001, registration N123XY.\n"
    "History of Flight\n"
    "The pilot reported a total loss of engine power during cruise flight.\n"
    "Both fuel tanks were found empty during the examination of the airplane.\n",
    "Probable Cause and Findings\n"
    "The pilot's inadequate preflight fuel planning, which resulted in fuel exhaustion.\n",
]
