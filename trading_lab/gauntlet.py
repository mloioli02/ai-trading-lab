"""Frozen, long-only, chronological tests. Uses only prior turnover for capacity."""
from math import fsum
from random import Random

from .research import Rule
from .verification import STANDARDS
from .wall import ALLOCATION, check, exit_required


def probability(returns, block, draws=4999):
    """One-sided circular moving-block bootstrap against zero net daily return."""
    n = len(returns)
    if n < 10 * block or len(set(returns)) < 2 or fsum(returns) <= 0:
        return 1.
    rng = Random(712938)
    total = fsum(returns)
    centered = [v - total / n for v in returns] * 2
    blocks = [fsum(centered[i:i+block]) for i in range(n)]
    full, extra = divmod(n, block)
    hits = 0
    for _ in range(draws):
        sample = fsum(blocks[rng.randrange(n)] for _ in range(full))
        if extra:
            i = rng.randrange(n)
            sample += fsum(centered[i:i+extra])
        hits += sample >= total
    return (hits + 1) / (draws + 1)


def simulate(rule, known, segment, kind, stress=False):
    """Train and former forward windows only supply context, never future prices."""
    fee, slip = {"crypto": (.006, .001), "stock": (.0005, .001),
                 "etf": (.0005, .0005)}[kind]
    if stress:
        slip *= 3
    history = list(known)
    cash, units, previous, peak = 100., 0., 100., 100.
    closed = blocked = 0
    returns = []
    max_dd = 0.
    for i, bar in enumerate(segment):
        # The previous day's volume is known at the opening boundary. The
        # signal itself is deliberately delayed by a further complete session.
        price = bar.open
        exposure = units * price
        turnover = history[-1].volume * history[-1].close
        depth = turnover * (.00001 if stress else .0001)
        wants = rule.wants_long(history[:-1])
        if exit_required(cash + exposure, exposure, previous) or i == len(segment) - 1:
            wants = False
        if wants != bool(units):
            side = "buy" if wants else "sell"
            size = cash * ALLOCATION if wants else exposure
            reason = check(side, size, cash, exposure, previous, depth, 0, 0)
            if reason:
                blocked += 1
            elif wants:
                units = size / (price * (1 + slip) * (1 + fee))
                cash -= size
            else:
                cash += exposure * (1 - slip) * (1 - fee)
                closed += 1
                units = 0.
        equity = cash + units * bar.close
        peak = max(peak, equity)
        max_dd = max(max_dd, 1 - equity / peak)
        returns.append(equity / previous - 1)
        previous = equity
        history.append(bar)
    return dict(first=segment[0].day, last=segment[-1].day, days=len(segment),
                net=previous / 100 - 1, max_drawdown=max_dd, closes=closed,
                blocked=blocked, stranded=bool(units)), returns


def forward(config, dev, kind):
    """Three sequential, non-overlapping evaluation blocks with expanding past context."""
    train = STANDARDS[kind][0]
    splits = [train + i * (len(dev) - train) // 3 for i in range(4)]
    return [simulate(Rule(**config), dev[:a], dev[a:b], kind)[0]
            for a, b in zip(splits, splits[1:])]


def judge(candidate, review, folds, dev, holdout, kind, family):
    rule = Rule(**candidate["rule"])
    base, series = simulate(rule, dev, holdout, kind)
    stress, stressed = simulate(rule, dev, holdout, kind, stress=True)
    _, _, minimum, trades, block = STANDARDS[kind]
    raw = max(probability(series, block), probability(stressed, block))
    # 2 horizons x 2 directions. Spending 1/(j*(j+1)) across all future
    # market families bounds the total type-I budget even with dependencies.
    adjusted = min(1., raw * 4 * family * (family + 1))
    reasons = list(review["issues"])
    if len(folds) != 3 or sum(f["net"] > 0 for f in folds) < 2 or sum(f["net"] for f in folds) <= 0:
        reasons.append("weak walk-forward evidence")
    if base["days"] < minimum or min(base["closes"], stress["closes"]) < trades:
        reasons.append("insufficient closed trades or sessions")
    if any(x["stranded"] or x["blocked"] for x in [*folds, base, stress]):
        reasons.append("capacity or exit failure")
    if min(base["net"], stress["net"]) <= 0:
        reasons.append("nonpositive after costs or liquidity stress")
    if adjusted > .05:
        reasons.append("insufficient adjusted significance")
    return dict(status="rejected" if reasons else "accepted", reasons=reasons, validation=base,
                stress=stress, p_worst=raw, p_adjusted=adjusted, family=family, block=block)
