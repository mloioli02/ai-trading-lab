"""Long-only paper accounts. A signal can fill only on a later observation."""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import ROUND_DOWN, Decimal

from .history import Observation
from .strategies import Baseline, Conservative, Memory, Strategy

START = Decimal("100.00")
FEE = Decimal("0.001")
LOT = Decimal("0.00000001")
ZERO = Decimal(0)


@dataclass(frozen=True)
class Limits:
    allocation: Decimal
    stop_loss: Decimal
    drawdown: Decimal

    def __post_init__(self):
        for limit in (self.allocation, self.stop_loss, self.drawdown):
            if not limit.is_finite() or not ZERO < limit <= 1:
                raise ValueError("risk fractions must be in (0, 1]")


STANDARD = Limits(Decimal("0.25"), Decimal("0.05"), Decimal("0.05"))
CAUTIOUS = Limits(Decimal("0.10"), Decimal("0.03"), Decimal("0.025"))


@dataclass(frozen=True)
class Order:
    signal_time: datetime
    side: str
    reason: str


@dataclass(frozen=True)
class Fill:
    order: Order
    observation: Observation
    quantity: Decimal
    fee: Decimal
    cash: Decimal
    position: Decimal


@dataclass
class Account:
    name: str
    strategy: Strategy
    limits: Limits
    cash: Decimal = field(default=START, init=False)
    quantity: Decimal = field(default=ZERO, init=False)
    entry: Decimal = field(default=ZERO, init=False)
    peak: Decimal = field(default=START, init=False)
    halted: bool = field(default=False, init=False)
    pending: Order | None = field(default=None, init=False)
    fills: int = field(default=0, init=False)
    last_time: datetime | None = field(default=None, init=False)

    def equity(self, price: Decimal) -> Decimal:
        return self.cash + self.quantity * price

    def _fill(self, bar: Observation) -> Fill | None:
        order, self.pending = self.pending, None
        if order is None:
            return None
        price = bar.close
        if order.side == "buy":
            if self.halted or self.quantity:
                return None
            budget = self.cash * self.limits.allocation
            size = (budget / (price * (1 + FEE))).quantize(LOT, rounding=ROUND_DOWN)
            cost = size * price
            fee = cost * FEE
            if not size or cost + fee > budget:
                return None
            self.cash -= cost + fee
            self.quantity, self.entry = size, price
        else:
            if not self.quantity:
                return None
            size = self.quantity
            proceeds = size * price
            fee = proceeds * FEE
            self.cash += proceeds - fee
            self.quantity = self.entry = ZERO
        self.fills += 1
        return Fill(order, bar, size, fee, self.cash, self.quantity)

    def step(self, bar: Observation) -> Fill | None:
        if self.last_time is not None and bar.timestamp <= self.last_time:
            raise ValueError("account observations must strictly increase")
        if not bar.close.is_finite() or bar.close <= 0:
            raise ValueError("account requires a positive finite price")
        self.last_time = bar.timestamp
        fill = self._fill(bar)
        value = self.equity(bar.close)
        self.peak = max(self.peak, value)
        if value <= self.peak * (1 - self.limits.drawdown):
            self.halted = True

        wants_long = self.strategy.wants_position(bar.close)
        if self.quantity:
            if self.halted:
                self.pending = Order(bar.timestamp, "sell", "drawdown")
            elif bar.close <= self.entry * (1 - self.limits.stop_loss):
                self.pending = Order(bar.timestamp, "sell", "stop_loss")
            elif not wants_long:
                self.pending = Order(bar.timestamp, "sell", "strategy")
        elif wants_long and not self.halted:
            self.pending = Order(bar.timestamp, "buy", "strategy")
        return fill


def accounts(memory: Memory) -> list[Account]:
    return [
        Account("baseline", Baseline(), STANDARD),
        Account("memory", memory, STANDARD),
        Account("conservative", Conservative(), CAUTIOUS),
    ]
