"""Independent, deterministic controls. No risk parameters in agent output."""
import math
import os
from pathlib import Path

ALLOCATION = .08
MAX_EXPOSURE = .10
MAX_LOSS = .02
MAX_AGE = 15
MAX_SPREAD = .005


def stopped(directory=None):
    path = Path(directory or os.getenv("LAB_CONTROLS", "controls"))
    try:
        os.stat(path)
        if not path.is_dir():
            return True
        os.lstat(path / "STOP")
        return True
    except FileNotFoundError:
        # Existing local benchmarks historically had no controls directory.
        return (directory is not None or "LAB_CONTROLS" in os.environ) and not path.is_dir()
    except OSError:
        return True


def check(side, amount, cash, exposure, opening, depth, age, spread, *, kill=False):
    """Each research account holds exactly one instrument, fully funded."""
    if kill:
        return "operator stop"
    if side not in ("buy", "sell") or not all(math.isfinite(x) for x in
            (amount, cash, exposure, opening, depth, age, spread)):
        return "invalid inputs"
    if not 0 <= age <= MAX_AGE:
        return "stale or future data"
    if not 0 <= spread <= MAX_SPREAD:
        return "spread limit"
    if min(cash, exposure) < 0 or opening <= 0 or amount <= 0:
        return "invalid balance"
    # Require ability to fill even after losing half the displayed depth.
    if amount > depth * .5:
        return "stressed liquidity"
    if side == "sell":
        return "unfunded sale" if amount > exposure + 1e-9 else None
    equity = cash + exposure
    if equity <= opening * (1 - MAX_LOSS):
        return "daily loss limit"
    if exposure or amount > cash or amount > equity * MAX_EXPOSURE:
        return "exposure limit"
    return None


def exit_required(equity, exposure, opening):
    if equity <= opening * (1 - MAX_LOSS):
        return "daily loss limit"
    if exposure > MAX_EXPOSURE * equity:
        return "exposure limit"
    return None
