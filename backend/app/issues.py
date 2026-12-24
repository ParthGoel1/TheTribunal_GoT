from dataclasses import dataclass


@dataclass(frozen=True)
class Issue:
    """One validation problem: where it is, a stable code, and how to fix it."""

    path: str
    code: str
    message: str
