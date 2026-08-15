"""
SQLAlchemy ORM models for the Lecture Content Extractor database.

Tables:
    users        — Registered platform users
    jobs         — Extraction job records (one per video submission)
    job_status   — Real-time status snapshots for each job
    downloads    — Tracks file download events per job
    analytics    — Aggregated usage and performance metrics

All tables use UUID primary keys for distributed safety and include
created_at / updated_at timestamps managed by the database.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    Column,
    String,
    Text,
    Integer,
    Float,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Enum,
    JSON,
    BigInteger,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship, declarative_base

Base = declarative_base()


# ─────────────────────────────────────────────────────────────
# USERS
# ─────────────────────────────────────────────────────────────

class User(Base):
    """
    Registered platform users.

    Supports future authentication, job ownership, and per-user analytics.
    """
    __tablename__ = "users"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email = Column(String(320), unique=True, nullable=False, index=True)
    username = Column(String(100), unique=True, nullable=False, index=True)
    hashed_password = Column(String(255), nullable=False)
    full_name = Column(String(200), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    is_admin = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    # Relationships
    jobs = relationship("Job", back_populates="user", cascade="all, delete-orphan")
    analytics = relationship("Analytics", back_populates="user", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<User(id={self.id}, username={self.username})>"


# ─────────────────────────────────────────────────────────────
# JOBS
# ─────────────────────────────────────────────────────────────

class Job(Base):
    """
    Extraction job records.

    One row per video submission. Stores the input parameters,
    output paths, Celery task correlation ID, and final results.
    """
    __tablename__ = "jobs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)

    # Input
    video_path_or_url = Column(Text, nullable=False)
    video_title = Column(String(500), nullable=True)
    source_type = Column(
        Enum("local", "youtube", name="source_type_enum"),
        nullable=False,
        default="local",
    )

    # Processing parameters (JSON blob for flexibility)
    params = Column(JSON, nullable=True)

    # Execution tracking
    celery_task_id = Column(String(255), nullable=True, index=True)
    status = Column(
        Enum("pending", "running", "completed", "failed", "cancelled", name="job_status_enum"),
        nullable=False,
        default="pending",
        index=True,
    )
    error_message = Column(Text, nullable=True)

    # Output paths
    output_dir = Column(Text, nullable=True)
    slides_count = Column(Integer, default=0, nullable=False)
    pptx_path = Column(Text, nullable=True)
    pdf_path = Column(Text, nullable=True)
    pptx_size_bytes = Column(BigInteger, nullable=True)
    pdf_size_bytes = Column(BigInteger, nullable=True)

    # Timing
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    processing_duration_seconds = Column(Float, nullable=True)

    # Relationships
    user = relationship("User", back_populates="jobs")
    status_history = relationship("JobStatusHistory", back_populates="job", cascade="all, delete-orphan", order_by="JobStatusHistory.recorded_at")
    downloads = relationship("Download", back_populates="job", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_jobs_user_status", "user_id", "status"),
        Index("ix_jobs_created_at", "created_at"),
    )

    def __repr__(self):
        return f"<Job(id={self.id}, status={self.status}, slides={self.slides_count})>"


# ─────────────────────────────────────────────────────────────
# JOB STATUS (History / Snapshots)
# ─────────────────────────────────────────────────────────────

class JobStatusHistory(Base):
    """
    Time-series status snapshots for a job.

    Captures progress metrics at each stage transition and at periodic
    intervals during processing. Enables progress replay and debugging.
    """
    __tablename__ = "job_status"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id = Column(UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True)

    # Pipeline stage
    step_number = Column(Integer, nullable=False, default=0)
    step_name = Column(String(200), nullable=False, default="pending")
    status = Column(
        Enum("pending", "running", "completed", "failed", "cancelled", name="job_status_enum"),
        nullable=False,
        default="pending",
    )

    # Metrics at this point in time
    slides_found = Column(Integer, default=0, nullable=False)
    progress_percent = Column(Float, default=0.0, nullable=False)
    speed_fps = Column(Float, default=0.0, nullable=False)
    eta = Column(String(20), default="--:--:--", nullable=False)

    # Metadata
    message = Column(Text, nullable=True)
    recorded_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    # Relationships
    job = relationship("Job", back_populates="status_history")

    __table_args__ = (
        Index("ix_job_status_job_recorded", "job_id", "recorded_at"),
    )

    def __repr__(self):
        return f"<JobStatusHistory(job={self.job_id}, step={self.step_name}, progress={self.progress_percent}%)>"


# ─────────────────────────────────────────────────────────────
# DOWNLOADS
# ─────────────────────────────────────────────────────────────

class Download(Base):
    """
    Tracks file download events.

    Records who downloaded what file, when, and in which format.
    Enables download analytics and rate limiting.
    """
    __tablename__ = "downloads"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id = Column(UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)

    file_format = Column(
        Enum("pptx", "pdf", "slides_zip", name="download_format_enum"),
        nullable=False,
    )
    file_path = Column(Text, nullable=False)
    file_size_bytes = Column(BigInteger, nullable=True)

    # Request context
    ip_address = Column(String(45), nullable=True)     # IPv4 or IPv6
    user_agent = Column(String(500), nullable=True)

    downloaded_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    # Relationships
    job = relationship("Job", back_populates="downloads")

    __table_args__ = (
        Index("ix_downloads_job_format", "job_id", "file_format"),
        Index("ix_downloads_user_date", "user_id", "downloaded_at"),
    )

    def __repr__(self):
        return f"<Download(job={self.job_id}, format={self.file_format})>"


# ─────────────────────────────────────────────────────────────
# ANALYTICS
# ─────────────────────────────────────────────────────────────

class Analytics(Base):
    """
    Aggregated usage and performance metrics.

    Stores daily roll-up statistics per user for dashboard reporting,
    billing calculations, and system capacity planning.
    """
    __tablename__ = "analytics"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)

    # Time bucket
    date = Column(DateTime(timezone=True), nullable=False, index=True)

    # Job metrics
    jobs_submitted = Column(Integer, default=0, nullable=False)
    jobs_completed = Column(Integer, default=0, nullable=False)
    jobs_failed = Column(Integer, default=0, nullable=False)

    # Content metrics
    total_slides_extracted = Column(Integer, default=0, nullable=False)
    total_video_duration_seconds = Column(Float, default=0.0, nullable=False)
    total_processing_duration_seconds = Column(Float, default=0.0, nullable=False)

    # Download metrics
    total_downloads = Column(Integer, default=0, nullable=False)
    pptx_downloads = Column(Integer, default=0, nullable=False)
    pdf_downloads = Column(Integer, default=0, nullable=False)

    # Storage metrics
    total_output_size_bytes = Column(BigInteger, default=0, nullable=False)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    # Relationships
    user = relationship("User", back_populates="analytics")

    __table_args__ = (
        Index("ix_analytics_user_date", "user_id", "date", unique=True),
    )

    def __repr__(self):
        return f"<Analytics(user={self.user_id}, date={self.date}, jobs={self.jobs_submitted})>"
