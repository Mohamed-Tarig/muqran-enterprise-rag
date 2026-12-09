"""Bearer token verification.

The API trusts exactly one thing from the caller: a token signed by the
identity provider. Everything else (groups, department, role) is looked up
server-side from the subject in that token.
"""

from dataclasses import dataclass
from pathlib import Path

import jwt

ALGORITHMS = ["RS256"]  # never "none", never a symmetric algorithm


class AuthenticationError(Exception):
    """Missing, malformed, expired or untrusted credentials."""


class InsufficientScopeError(Exception):
    """A valid token that was not issued for this operation (HTTP 403)."""


@dataclass(frozen=True)
class TokenClaims:
    subject: str
    token_id: str | None


class TokenVerifier:
    def __init__(
        self,
        public_key: str,
        issuer: str,
        audience: str,
        leeway_seconds: int = 60,
        required_scope: str | None = None,
    ):
        self.public_key = public_key
        self.required_scope = required_scope
        self.issuer = issuer
        self.audience = audience
        self.leeway = leeway_seconds

    @classmethod
    def from_file(cls, path: str | Path, **kwargs) -> "TokenVerifier":
        return cls(Path(path).read_text(encoding="utf-8"), **kwargs)

    def verify(self, token: str) -> TokenClaims:
        try:
            claims = jwt.decode(
                token,
                self.public_key,
                algorithms=ALGORITHMS,
                audience=self.audience,
                issuer=self.issuer,
                leeway=self.leeway,
                options={"require": ["exp", "iat", "iss", "aud", "sub"]},
            )
        except jwt.PyJWTError as exc:
            # The reason goes to logs, not to the caller.
            raise AuthenticationError(type(exc).__name__) from exc

        subject = claims.get("sub")
        if not isinstance(subject, str) or not subject:
            raise AuthenticationError("InvalidSubject")
        if self.required_scope:
            # A correctly signed token for the same audience may have been
            # issued for another operation; ID tokens carry no scope at all.
            scopes = claims.get("scp")
            if not isinstance(scopes, str) or self.required_scope not in scopes.split():
                raise InsufficientScopeError(self.required_scope)
        return TokenClaims(subject=subject, token_id=claims.get("jti"))
