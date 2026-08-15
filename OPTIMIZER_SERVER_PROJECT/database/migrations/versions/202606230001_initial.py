"""Initial migration creating users, jobs, job_status, downloads, and analytics tables.

Revision ID: 202606230001
Revises: None
Create Date: 2026-06-23 05:15:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "202606230001"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Create Users Table
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("username", sa.String(length=100), nullable=False),
        sa.Column("hashed_password", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=200), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("is_admin", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)
    op.create_index("ix_users_username", "users", ["username"], unique=True)

    # 3. Create Jobs Table
    op.create_table(
        "jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("video_path_or_url", sa.Text(), nullable=False),
        sa.Column("video_title", sa.String(length=500), nullable=True),
        sa.Column(
            "source_type",
            sa.Enum("local", "youtube", name="source_type_enum"),
            nullable=False,
            server_default="local",
        ),
        sa.Column("params", sa.JSON(), nullable=True),
        sa.Column("celery_task_id", sa.String(length=255), nullable=True),
        sa.Column(
            "status",
            sa.Enum("pending", "running", "completed", "failed", "cancelled", name="job_status_enum"),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("output_dir", sa.Text(), nullable=True),
        sa.Column("slides_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("pptx_path", sa.Text(), nullable=True),
        sa.Column("pdf_path", sa.Text(), nullable=True),
        sa.Column("pptx_size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("pdf_size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("processing_duration_seconds", sa.Float(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_jobs_celery_task_id", "jobs", ["celery_task_id"], unique=False)
    op.create_index("ix_jobs_status", "jobs", ["status"], unique=False)
    op.create_index("ix_jobs_user_status", "jobs", ["user_id", "status"], unique=False)
    op.create_index("ix_jobs_created_at", "jobs", ["created_at"], unique=False)

    # 4. Create Job Status Table
    op.create_table(
        "job_status",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("step_number", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("step_name", sa.String(length=200), nullable=False, server_default="pending"),
        sa.Column(
            "status",
            sa.Enum("pending", "running", "completed", "failed", "cancelled", name="job_status_enum"),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("slides_found", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("progress_percent", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("speed_fps", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("eta", sa.String(length=20), nullable=False, server_default="--:--:--"),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column("recorded_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_job_status_job_recorded", "job_status", ["job_id", "recorded_at"], unique=False)

    # 5. Create Downloads Table
    op.create_table(
        "downloads",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "file_format",
            sa.Enum("pptx", "pdf", "slides_zip", name="download_format_enum"),
            nullable=False,
        ),
        sa.Column("file_path", sa.Text(), nullable=False),
        sa.Column("file_size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("ip_address", sa.String(length=45), nullable=True),
        sa.Column("user_agent", sa.String(length=500), nullable=True),
        sa.Column("downloaded_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )


    op.create_index("ix_downloads_job_format", "downloads", ["job_id", "file_format"], unique=False)
    op.create_index("ix_downloads_user_date", "downloads", ["user_id", "downloaded_at"], unique=False)

    # 6. Create Analytics Table
    op.create_table(
        "analytics",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("jobs_submitted", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("jobs_completed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("jobs_failed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_slides_extracted", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_video_duration_seconds", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("total_processing_duration_seconds", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("total_downloads", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("pptx_downloads", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("pdf_downloads", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_output_size_bytes", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_analytics_user_date", "analytics", ["user_id", "date"], unique=True)


def downgrade() -> None:
    # Drop Tables
    op.drop_table("analytics")
    op.drop_table("downloads")
    op.drop_table("job_status")
    op.drop_table("jobs")
    op.drop_table("users")

    # Drop Enums
    download_format_enum = postgresql.ENUM("pptx", "pdf", "slides_zip", name="download_format_enum")
    download_format_enum.drop(op.get_bind(), checkfirst=True)

    job_status_enum = postgresql.ENUM(
        "pending", "running", "completed", "failed", "cancelled", name="job_status_enum"
    )
    job_status_enum.drop(op.get_bind(), checkfirst=True)

    source_type_enum = postgresql.ENUM("local", "youtube", name="source_type_enum")
    source_type_enum.drop(op.get_bind(), checkfirst=True)
