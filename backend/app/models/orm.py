"""
SQLAlchemy async ORM models – Source of Truth (PostgreSQL).
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Column, DateTime, Enum, Float, ForeignKey, Integer, JSON, String, Text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, relationship
from sqlalchemy.sql import func

from app.models.schemas import ComponentType, Severity, WorkItemStatus


class Base(DeclarativeBase):
    pass


def _uuid() -> str:
    return str(uuid.uuid4())


class WorkItem(Base):
    __tablename__ = "work_items"

    id = Column(String(36), primary_key=True, default=_uuid)
    component_id = Column(String(128), nullable=False, index=True)
    component_type = Column(Enum(ComponentType), nullable=False)
    severity = Column(Enum(Severity), nullable=False)
    title = Column(String(512), nullable=False)
    status = Column(Enum(WorkItemStatus), nullable=False, default=WorkItemStatus.OPEN)
    signal_count = Column(Integer, default=1)
    assigned_to = Column(String(256), nullable=True)
    notes = Column(Text, nullable=True)
    mttr_seconds = Column(Float, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    rca = relationship("RCA", back_populates="work_item", uselist=False, cascade="all, delete-orphan")


class RCA(Base):
    __tablename__ = "rcas"

    id = Column(String(36), primary_key=True, default=_uuid)
    work_item_id = Column(String(36), ForeignKey("work_items.id", ondelete="CASCADE"), unique=True, nullable=False)
    incident_start = Column(DateTime(timezone=True), nullable=False)
    incident_end = Column(DateTime(timezone=True), nullable=False)
    root_cause_category = Column(String(64), nullable=False)
    root_cause_description = Column(Text, nullable=False)
    fix_applied = Column(Text, nullable=False)
    prevention_steps = Column(Text, nullable=False)
    submitted_by = Column(String(256), default="operator")
    submitted_at = Column(DateTime(timezone=True), server_default=func.now())
    mttr_seconds = Column(Float, nullable=True)

    work_item = relationship("WorkItem", back_populates="rca")
