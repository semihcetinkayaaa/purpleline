"""ariza_surecleri

Arıza kayıtları (incidents), katılımcılar ve kriz hattı durumları (incident_participants),
zaman çizelgesi (incident_events) ve alarmların arızaya bağlanması (alarms.incident_id).

Revision ID: 4c1d7a2e9b10
Revises: e2e2d6ef2fde
Create Date: 2026-12-08 12:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "4c1d7a2e9b10"
down_revision: Union[str, Sequence[str], None] = "e2e2d6ef2fde"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "incidents",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("team_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("severity", sa.Enum("sev1", "sev2", "sev3", name="incident_severity", native_enum=False, length=20),
                  nullable=False),
        sa.Column("status", sa.Enum("open", "investigating", "resolved", "closed", name="incident_status",
                                    native_enum=False, length=20), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("commander_id", sa.Integer(), nullable=True),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("root_cause", sa.Text(), nullable=True),
        sa.Column("resolution", sa.Text(), nullable=True),
        sa.Column("follow_ups", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["team_id"], ["teams.id"], name=op.f("fk_incidents_team_id_teams"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["commander_id"], ["users.id"], name=op.f("fk_incidents_commander_id_users"),
                                ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], name=op.f("fk_incidents_created_by_id_users"),
                                ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_incidents")),
    )
    op.create_index("ix_incidents_team_started", "incidents", ["team_id", "started_at"], unique=False)

    op.create_table(
        "incident_participants",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("incident_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(length=60), nullable=True),
        sa.Column("status", sa.Enum("added", "calling", "joined", "left", "declined", "unreached",
                                    name="participant_status", native_enum=False, length=20), nullable=False),
        sa.Column("note", sa.String(length=300), nullable=True),
        sa.Column("muted", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("call_id", sa.String(length=64), nullable=True),
        sa.Column("callback_hash", sa.String(length=64), nullable=True),
        sa.Column("called_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("left_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["incident_id"], ["incidents.id"],
                                name=op.f("fk_incident_participants_incident_id_incidents"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_incident_participants_user_id_users"),
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_incident_participants")),
        sa.UniqueConstraint("incident_id", "user_id", name="incident_user"),
        sa.UniqueConstraint("callback_hash", name=op.f("uq_incident_participants_callback_hash")),
    )
    op.create_index(op.f("ix_incident_participants_incident_id"), "incident_participants", ["incident_id"],
                    unique=False)

    op.create_table(
        "incident_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("incident_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=30), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("actor", sa.String(length=200), nullable=True),
        sa.Column("at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["incident_id"], ["incidents.id"], name=op.f("fk_incident_events_incident_id_incidents"),
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_incident_events")),
    )
    op.create_index(op.f("ix_incident_events_incident_id"), "incident_events", ["incident_id"], unique=False)

    op.add_column("alarms", sa.Column("incident_id", sa.Integer(), nullable=True))
    op.create_foreign_key(op.f("fk_alarms_incident_id_incidents"), "alarms", "incidents", ["incident_id"], ["id"],
                          ondelete="SET NULL")
    op.create_index(op.f("ix_alarms_incident_id"), "alarms", ["incident_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_alarms_incident_id"), table_name="alarms")
    op.drop_constraint(op.f("fk_alarms_incident_id_incidents"), "alarms", type_="foreignkey")
    op.drop_column("alarms", "incident_id")
    op.drop_index(op.f("ix_incident_events_incident_id"), table_name="incident_events")
    op.drop_table("incident_events")
    op.drop_index(op.f("ix_incident_participants_incident_id"), table_name="incident_participants")
    op.drop_table("incident_participants")
    op.drop_index("ix_incidents_team_started", table_name="incidents")
    op.drop_table("incidents")
