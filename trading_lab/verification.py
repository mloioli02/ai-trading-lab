"""Independent checks. Does not call the proposer or trust its performance claims."""
from math import isclose, isfinite

from .datasets import BASE, CRYPTO, START, CUT, END, days, validate

# train prefix, forward minimum, holdout minimum, closed trades, dependence block
STANDARDS = {"crypto": (548, 500, 365, 12, 14), "stock": (378, 350, 245, 10, 10),
             "etf": (378, 350, 245, 8, 10)}


def inspect_data(manifest, development):
    asset, kind = manifest["symbol"], manifest["kind"]
    train, forward, hold, _, _ = STANDARDS[kind]
    dates = manifest["sessions"]
    if (manifest["start"], manifest["cut"], manifest["end"]) != tuple(map(str, (START, CUT, END))):
        raise ValueError("unregistered boundary")
    if not manifest["source"].startswith("https://") or (asset in CRYPTO) != (kind == "crypto"):
        raise ValueError("unverified universe")
    if kind == "crypto" and manifest["source"] != BASE + asset + "/candles":
        raise ValueError("unexpected venue")
    if kind == "crypto" and dates != days(START, END):
        raise ValueError("calendar gap")
    if len(set(dates)) != len(dates) or dates != sorted(dates) or not str(START) <= dates[0] < dates[-1] < str(END):
        raise ValueError("calendar integrity")
    validate(development, [d for d in dates if d < str(CUT)])
    if len(development) < train + forward or len(dates) - len(development) < hold:
        raise ValueError("insufficient history")
    return train


def challenge(proposal, manifest, dev):
    n = inspect_data(manifest, dev)
    rule = proposal["rule"]
    issues = []
    warnings = ["fixed surviving instruments only, no universe inference",
                "prior turnover proxies capacity, intraday fills and outages unknown",
                "direction fitted on training prefix, all four choices charged"]
    if manifest["kind"] != "crypto":
        warnings.append("corporate actions, membership and calendar need independent attestation")
    if (set(rule) != {"market", "version", "lookback", "direction", "lag"}
            or rule["market"] != manifest["symbol"] or rule["version"] != 1 or rule["lag"] != 2):
        issues.append("unregistered parameters or look-ahead risk")
    window = rule["lookback"]
    if window not in ((7, 28) if manifest["kind"] == "crypto" else (5, 20)):
        issues.append("unregistered lookback")
    else:
        # Recompute from raw prices with a separate indexing convention.
        numerator, denominator = 0., 1.
        for j in range(window, n - 3):
            x = (dev[j].close - dev[j-window].close) / dev[j-window].close
            y = (dev[j+3].open - dev[j+2].open) / dev[j+2].open
            numerator += x*y
            denominator += x*x
        beta = numerator / denominator
        if (proposal["train_end"] != dev[n-1].day or proposal["n"] != n - window - 3
                or not isfinite(proposal["slope"])
                or not isclose(beta, proposal["slope"], abs_tol=1e-12)
                or rule["direction"] != (1 if beta >= 0 else -1)):
            issues.append("training leakage or unsupported fitted direction")
    return dict(issues=issues, warnings=warnings)


def check_execution_study(observations, counts):
    """Recompute eligibility using the actual risk wall on each side."""
    from .wall import check
    blocked = 0
    last = 0
    for row in observations:
        age = row["received"] - row["stamp"]
        if not 0 <= age <= 15 or row["stamp"] <= last or not 0 < row["bid"] < row["ask"]:
            return False
        last = row["stamp"]
        spread = (row["ask"] - row["bid"]) / row["bid"]
        buy = check("buy", 8, 100, 0, 100, row["ask"]*row["ask_size"], age, spread)
        sell = check("sell", 8, 92, 8, 100, row["bid"]*row["bid_size"], age, spread)
        blocked += bool(buy or sell)
    return counts == {"books": len(observations), "constrained": blocked}
