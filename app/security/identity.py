"""Resolve a verified token subject to a principal from the user directory."""

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.storage.models import GroupMembership, User


class AuthorizationError(Exception):
    """Authenticated, but not allowed (unknown or disabled user)."""


@dataclass(frozen=True)
class Principal:
    user_id: uuid.UUID
    subject: str
    email: str
    display_name: str
    department: str | None
    groups: tuple[str, ...]


class DirectoryResolver:
    """Looks the user up on every request, so disabling an account or
    removing a group takes effect on the next question, not when the token
    expires."""

    def __init__(self, engine: Engine):
        self.engine = engine

    def resolve(self, subject: str) -> Principal:
        with Session(self.engine) as session:
            user = session.scalar(select(User).where(User.subject == subject))
            if user is None or not user.is_active:
                raise AuthorizationError("unknown_or_disabled_user")
            groups = session.scalars(
                select(GroupMembership.group_name)
                .where(GroupMembership.user_id == user.id)
                .order_by(GroupMembership.group_name)
            ).all()
            return Principal(
                user_id=user.id,
                subject=user.subject,
                email=user.email,
                display_name=user.display_name,
                department=user.department,
                groups=tuple(groups),
            )
