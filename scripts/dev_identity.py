"""Local stand-in for the identity provider (Microsoft Entra ID in production).

    uv run python -m scripts.dev_identity init-keys
    uv run python -m scripts.dev_identity seed-users
    uv run python -m scripts.dev_identity token sara.alharbi@muqran.example

The API only ever sees the public key. The private key and this script do
not exist in a real deployment: tokens come from the provider's sign-in flow.
"""

import argparse
import time
import uuid
from pathlib import Path

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.storage.models import GroupMembership, User

# Fictional employees. The subject mimics an Entra object ID: stable and
# unrelated to the email address.
DIRECTORY = [
    ("sara.alharbi", "Sara Al-Harbi", "Sales", ["all_employees"], True),
    (
        "noura.alqahtani",
        "Noura Al-Qahtani",
        "HR",
        ["all_employees", "hr_managers"],
        True,
    ),
    ("khalid.alotaibi", "Khalid Al-Otaibi", "IT", ["all_employees", "it_admins"], True),
    (
        "faisal.alshehri",
        "Faisal Al-Shehri",
        "IT",
        ["all_employees", "it_managers"],
        True,
    ),
    (
        "omar.alzahrani",
        "Omar Al-Zahrani",
        "Operations",
        ["all_employees", "operations_managers"],
        True,
    ),
    (
        "reem.aldossary",
        "Reem Al-Dossary",
        "Executive Office",
        ["all_employees", "executives"],
        True,
    ),
    ("ahmed.former", "Ahmed (left the company)", "Sales", ["all_employees"], False),
]
DOMAIN = "muqran.example"


def subject_for(username: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{username}.{DOMAIN}"))


def init_keys(force: bool) -> None:
    private_path = Path(settings.auth_private_key_path)
    public_path = Path(settings.auth_public_key_path)
    if private_path.exists() and not force:
        print(f"{private_path} exists (use --force to rotate)")
        return
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_path.parent.mkdir(parents=True, exist_ok=True)
    private_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    private_path.chmod(0o600)
    public_path.write_bytes(
        key.public_key().public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
    )
    print(f"Wrote {private_path} and {public_path}")


def load_test_users(count: int) -> list[tuple]:
    """Synthetic employees for load tests: one identity per virtual user, so
    per-user rate limits behave as they would with real people."""
    return [
        (f"loadtest.{i:02d}", f"Load Test {i:02d}", "Sales", ["all_employees"], True)
        for i in range(1, count + 1)
    ]


def seed_users(directory=DIRECTORY) -> None:
    from app.storage.postgres import engine

    with Session(engine) as session, session.begin():
        for username, name, department, groups, active in directory:
            email = f"{username}@{DOMAIN}"
            user = session.scalar(select(User).where(User.email == email))
            if user is None:
                user = User(subject=subject_for(username), email=email)
                session.add(user)
            user.display_name = name
            user.department = department
            user.is_active = active
            session.flush()
            session.execute(
                delete(GroupMembership).where(GroupMembership.user_id == user.id)
            )
            session.add_all(
                GroupMembership(user_id=user.id, group_name=g) for g in groups
            )
    print(f"Seeded {len(directory)} users")


def issue_token(email: str, minutes: int) -> str:
    username = email.split("@")[0]
    now = int(time.time())
    claims = {
        "iss": settings.auth_issuer,
        "aud": settings.auth_audience,
        "sub": subject_for(username),
        "preferred_username": email,
        "iat": now,
        "nbf": now,
        "exp": now + minutes * 60,
        "jti": uuid.uuid4().hex,
        "scp": settings.auth_required_scope,
    }
    private_key = Path(settings.auth_private_key_path).read_text(encoding="utf-8")
    return jwt.encode(claims, private_key, algorithm="RS256")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    keys = sub.add_parser("init-keys")
    keys.add_argument("--force", action="store_true")
    sub.add_parser("seed-users")
    load = sub.add_parser("seed-load-users")
    load.add_argument("--count", type=int, default=20)
    token = sub.add_parser("token")
    token.add_argument("email")
    token.add_argument("--minutes", type=int, default=60)
    args = parser.parse_args()

    if args.command == "init-keys":
        init_keys(args.force)
    elif args.command == "seed-users":
        seed_users()
    elif args.command == "seed-load-users":
        seed_users(load_test_users(args.count))
    else:
        print(issue_token(args.email, args.minutes))


if __name__ == "__main__":
    main()
