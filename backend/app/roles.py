"""The seven fixed participants. Identity comes from here, never from model output."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Role:
    id: str
    kind: Literal["advocate", "judge"]
    side: Literal["defence", "prosecution"] | None = None


ROLES = (
    Role("jon_snow", "advocate", "defence"),
    Role("tyrion_lannister", "advocate", "defence"),
    Role("daenerys_targaryen", "advocate", "prosecution"),
    Role("grey_worm", "advocate", "prosecution"),
    Role("judge_a", "judge"),
    Role("judge_b", "judge"),
    Role("judge_c", "judge"),
)
