"""A strategy sees only the current close and its own past state."""

from collections import deque
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Protocol


class Strategy(Protocol):
    def wants_position(self, price: Decimal) -> bool: ...


@dataclass
class Baseline:
    previous: Decimal | None = None

    def wants_position(self, price: Decimal) -> bool:
        rising = self.previous is not None and price > self.previous
        self.previous = price
        return rising


@dataclass
class Conservative:
    previous: Decimal | None = None
    streak: int = 0

    def wants_position(self, price: Decimal) -> bool:
        rising = self.previous is not None and price > self.previous
        self.streak = self.streak + 1 if rising else 0
        self.previous = price
        return self.streak >= 3


@dataclass
class Memory:
    """Learn whether a move is followed by a gain *after* the next fill."""

    # Each key is a signal direction. Values count [non-gains, gains].
    counts: dict[str, list[int]] = field(default_factory=lambda: {
        "up": [0, 0], "flat": [0, 0], "down": [0, 0],
    })
    previous: Decimal | None = None
    recent: deque[str] = field(default_factory=lambda: deque(maxlen=2))

    def wants_position(self, price: Decimal) -> bool:
        previous, self.previous = self.previous, price
        if previous is None:
            return False
        direction = "up" if price > previous else "down" if price < previous else "flat"
        # At t the return from t-1 to t is known for the signal at t-2.
        if len(self.recent) == 2:
            self.counts[self.recent[0]][int(price > previous)] += 1
        self.recent.append(direction)
        misses, gains = self.counts[direction]
        return gains + misses >= 2 and gains > misses
