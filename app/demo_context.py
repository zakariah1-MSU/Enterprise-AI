"""Hard-coded identity for the single-workspace demo (stands in for real authentication)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Principal:
    """The identity making a request, used for tenant isolation and access control.

    Attributes:
        subject: Unique user id; matched against a document's ``owner_sub``.
        tenant: Workspace id; selects the Pinecone namespace and DB rows.
        groups: Groups the user belongs to; matched against ``allowed_groups``.
        admin: Whether the user has administrative rights.
    """

    subject: str = "demo-operator"
    tenant: str = "demo-workspace"
    groups: tuple[str, ...] = ("workspace",)
    admin: bool = True


def principal() -> Principal:
    """Return the demo principal. Replace with real auth (e.g. JWT/OIDC) in production."""
    return Principal()
