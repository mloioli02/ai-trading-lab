"""Development-only research agent. Pure functions, no execution capability."""
from dataclasses import asdict, dataclass
from math import fsum


@dataclass(frozen=True)
class Rule:
    market: str
    version: int
    lookback: int
    direction: int
    lag: int = 2

    def wants_long(self, known):
        # Caller supplies only candles through t-2 before the paper fill at t.
        return self.direction * (known[-1].close / known[-1-self.lookback].close - 1) > 0


def propose(symbol, kind, train):
    """Fit a zero-intercept ridge slope to each prespecified horizon on training data."""
    candidates = []
    for window in ((7, 28) if kind == "crypto" else (5, 20)):
        pairs = [(train[i-2].close / train[i-2-window].close - 1,
                  train[i+1].open / train[i].open - 1)
                 for i in range(window + 2, len(train) - 1)]
        slope = fsum(x*y for x, y in pairs) / (1 + fsum(x*x for x, _ in pairs))
        rule = Rule(symbol, 1, window, 1 if slope >= 0 else -1)
        candidates.append(dict(rule=asdict(rule), slope=slope, n=len(pairs),
            train_end=train[-1].day, hypothesis="momentum" if slope >= 0 else "reversal",
            evidence="NBER w24877" if kind == "crypto" else "Moskowitz, Ooi & Pedersen (2012)",
            falsifier="unstable forward returns or failure after costs and multiplicity correction"))
    return candidates


def execution_study(observations):
    """Recurring diagnostic. Count $8 entry/exit pairs that clear a 50% depth shock."""
    total = blocked = 0
    for row in observations:
        total += 1
        available = min(row["bid"] * row["bid_size"], row["ask"] * row["ask_size"])
        if available < 16 or row["ask"] / row["bid"] - 1 > .005:
            blocked += 1
    return dict(books=total, constrained=blocked)
