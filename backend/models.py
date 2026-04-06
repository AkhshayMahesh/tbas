from __future__ import annotations

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import declarative_base

Base = declarative_base()


class Bill(Base):
    __tablename__ = "bills"

    id = Column(Integer, primary_key=True)
    filename = Column(String, nullable=False)
    file_path = Column(String, nullable=False)
    file_type = Column(String)  # pdf / png / jpg

    status = Column(String, default="UPLOADED")

    # Status enum values:
    #   UPLOADED | OCR_DONE | EXTRACTED | NEEDS_RESOLUTION
    #   RESOLVED | POSTED | FAILED | SKIPPED | NEEDS_TALLY_SETUP
    ocr_text = Column(Text)
    ocr_provider = Column(String)  # mistral / tesseract
    extracted_json = Column(Text)  # raw LLM JSON string
    resolved_json = Column(Text)  # after user disambiguation

    voucher_number = Column(String)  # Tally-assigned after posting
    tally_response = Column(Text)  # raw Tally XML response

    error_message = Column(Text)

    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())


class AuditLog(Base):
    __tablename__ = "audit_log"

    id = Column(Integer, primary_key=True)
    bill_id = Column(Integer, ForeignKey("bills.id"))
    action = Column(String)  # OCR_STARTED | LLM_CALLED | POSTED | etc.
    status = Column(String)  # SUCCESS | FAILED
    detail = Column(Text)
    created_at = Column(DateTime, default=func.now())


class MasterDataCache(Base):
    __tablename__ = "master_data_cache"

    id = Column(Integer, primary_key=True)
    data_json = Column(Text)  # full master dict as JSON string
    fetched_at = Column(DateTime, default=func.now())

