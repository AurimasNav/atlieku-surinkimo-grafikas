"""Converts the published nemenkom.lt waste collection schedules into app-ready JSON."""

# Every PDF any module reads gets the characters its fonts don't name the same way (pdf_chars).
from . import pdf_chars  # noqa: F401
