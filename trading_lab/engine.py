"""Long-only paper accounts. A signal can fill only on a later observation."""

from dataclasses import dataclass, field, replace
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
class Experiment:
    """Rates are fractions. None for position size keeps the original caps."""

    allocation: Decimal | None = None
    fee: Decimal = FEE
    fixed_fee: Decimal = ZERO
    slippage: Decimal = ZERO
    liquidity_fraction: Decimal = Decimal("0.01")
    require_liquidity: bool = False
    memory_enabled: bool = True

    def __post_init__(self):
        for value in (self.fee, self.slippage):
            if not value.is_finite() or not ZERO <= value < 1:
                raise ValueError("fee and slippage must be in [0, 10000) basis points")
        if not self.fixed_fee.is_finite() or not ZERO <= self.fixed_fee <= START:
            raise ValueError("fixed fee must be between 0 and 100 USD")
        fractions = [self.liquidity_fraction]
        if self.allocation is not None:
            fractions.append(self.allocation)
        for value in fractions:
            if not isinstance(value, Decimal) or not value.is_finite() or not ZERO < value <= 1:
                raise ValueError("position and liquidity percentages must be in (0, 100]")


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
    price: Decimal


@dataclass
class Account:
    name: str
    strategy: Strategy
    limits: Limits
    experiment: Experiment = Experiment()
    memory: Memory | None = None
    rejected: str | None = field(default=None, init=False)
    rejections: int = field(default=0, init=False)
    vetoed: bool = field(default=False, init=False)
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
        rules = self.experiment
        buying = order.side == "buy"
        price = bar.close * (1 + rules.slippage if buying else 1 - rules.slippage)
        if buying:
            if self.halted or self.quantity:
                return self._reject("entry_blocked")
            budget = self.cash * self.limits.allocation
            available = max(ZERO, budget - rules.fixed_fee)
            size = (available / (price * (1 + rules.fee))).quantize(LOT, rounding=ROUND_DOWN)
        else:
            size = self.quantity

        notional = size * price
        fee = notional * rules.fee + rules.fixed_fee
        if not bar.fill_allowed:
            return self._reject("fill_unavailable")
        if size <= ZERO:
            return self._reject("below_lot")
        if bar.liquidity_usd is None:
            if rules.require_liquidity or bar.liquidity_column or bar.mint:
                return self._reject("liquidity_unknown")
        elif max(notional, size * bar.close) > bar.liquidity_usd * rules.liquidity_fraction:
            return self._reject("liquidity_limit")

        if buying:
            if notional + fee > budget:
                return self._reject("budget")
            self.cash -= notional + fee
            self.quantity, self.entry = size, price
        else:
            if self.cash + notional < fee:
                return self._reject("insufficient_cash")
            self.cash += notional - fee
            self.quantity = self.entry = ZERO
        self.fills += 1
        return Fill(order, bar, size, fee, self.cash, self.quantity, price)

    def _reject(self, reason: str) -> None:
        self.rejected = reason
        self.rejections += 1

    def step(self, bar: Observation) -> Fill | None:
        if self.last_time is not None and bar.timestamp <= self.last_time:
            raise ValueError("account observations must strictly increase")
        if not bar.close.is_finite() or bar.close <= 0:
            raise ValueError("account requires a positive finite price")
        self.last_time = bar.timestamp
        self.rejected = None
        self.vetoed = False
        attempted = self.pending
        fill = self._fill(bar)
        value = self.equity(bar.close)
        self.peak = max(self.peak, value)
        if value <= self.peak * (1 - self.limits.drawdown):
            self.halted = True

        wants_long = self.strategy.wants_position(bar.close)
        # Train every bar, including when flat or halted. Memory can only
        # veto a baseline entry. It never creates an entry or changes an exit.
        approved = self.memory.wants_position(bar.close) if self.memory is not None else True
        if self.quantity:
            if self.halted:
                self.pending = Order(bar.timestamp, "sell", "drawdown")
            elif self.rejected and attempted and attempted.reason == "stop_loss":
                self.pending = Order(bar.timestamp, "sell", "stop_loss")
            elif bar.close <= self.entry * (1 - self.limits.stop_loss):
                self.pending = Order(bar.timestamp, "sell", "stop_loss")
            elif not wants_long:
                self.pending = Order(bar.timestamp, "sell", "strategy")
        elif wants_long and not self.halted:
            self.vetoed = self.experiment.memory_enabled and not approved
            if not self.vetoed:
                self.pending = Order(bar.timestamp, "buy", "strategy")
        return fill


def accounts(memory: Memory, experiment: Experiment | None = None) -> list[Account]:
    rules = experiment or Experiment()
    standard, cautious = STANDARD, CAUTIOUS
    if rules.allocation is not None:
        standard = replace(STANDARD, allocation=rules.allocation)
        cautious = replace(CAUTIOUS, allocation=min(CAUTIOUS.allocation, rules.allocation))
    control = Account("baseline", Baseline(), standard, rules)
    if experiment is None:
        learner = Account("memory", memory, standard)  # Phase 1 replay compatibility
    else:
        learner = Account("memory", Baseline(), standard, rules, memory)
    return [control, learner, Account("conservative", Conservative(), cautious, rules)]
