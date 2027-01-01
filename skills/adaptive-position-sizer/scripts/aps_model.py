"""Expanding, session-safe Ridge sizing on validated UTC reference trades."""

import math
from collections import defaultdict, deque
from statistics import quantiles


def _solve(gram, rhs):
    """Solve a positive definite Ridge system by Cholesky factorization."""
    n = len(rhs)
    lower = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1):
            v = gram[i][j] - math.fsum(lower[i][k] * lower[j][k] for k in range(j))
            if not math.isfinite(v) or (i == j and v <= 0):
                raise ValueError("Unstable Ridge fit. Check features and ridge_alpha.")
            lower[i][j] = math.sqrt(v) if i == j else v / lower[j][j]
    b = list(rhs)
    for i in range(n):
        b[i] = (b[i] - math.fsum(lower[i][j] * b[j] for j in range(i))) / lower[i][i]
    for i in reversed(range(n)):
        b[i] = (b[i] - math.fsum(lower[j][i] * b[j] for j in range(i + 1, n))) / lower[i][i]
    return b


class _Moments:
    """Online centered cross-products of [X, net_R]. Never rescan earlier trades."""

    def __init__(self, width):
        self.n = 0
        self.mean = [0.0] * (width + 1)
        self.cross = [[0.0] * (width + 1) for _ in self.mean]

    def add(self, x, y):
        if not math.isfinite(y):
            raise ValueError("Nonfinite training net_r")
        self.n += 1
        delta = [v - m for v, m in zip((*x, y), self.mean)]
        # Multivariate Welford update. Only the lower triangle is needed.
        for i, d in enumerate(delta):
            self.mean[i] += d / self.n
            step = d * ((self.n - 1) / self.n)
            for j in range(i + 1):
                self.cross[i][j] += step * delta[j]

    def fit(self, alpha):
        """Population z-scores, unpenalized intercept, zero constant-column weights."""
        width = len(self.mean) - 1
        scale = [math.sqrt(self.cross[i][i] / self.n) or 1.0 for i in range(width)]
        gram = [
            [self.cross[i][j] / scale[i] / scale[j] for j in range(i + 1)] for i in range(width)
        ]
        for i in range(width):
            gram[i][i] += alpha
        beta = _solve(gram, [self.cross[-1][i] / scale[i] for i in range(width)])
        # Freeze copies so subsequent label arrivals cannot move this intercept or center.
        center = self.mean.copy()

        def score(x):
            result = center[-1] + math.fsum(
                b * ((v - m) / s) for v, m, s, b in zip(x, center, scale, beta)
            )
            if not math.isfinite(result):
                raise ValueError("Nonfinite Ridge prediction")
            return result

        return score


def _size(score, low, high):
    if low is None:
        return 1.0, "insufficient_history"
    if math.isclose(low, high, rel_tol=1e-12, abs_tol=1e-12):
        return 1.0, "collapsed_cutoffs"
    if any(math.isclose(score, edge, rel_tol=1e-12, abs_tol=1e-12) for edge in (low, high)):
        return 1.0, "boundary_tie"
    return (0.5 if score < low else 1.5 if score > high else 1.0), ""


def _calibrate(scores):
    """Match requested training risk, never deployed or realized holdout risk."""
    if len(scores) < 3:
        return None, None, 1.0
    low, high = quantiles(scores, n=3, method="inclusive")
    if not math.isfinite(low) or not math.isfinite(high):
        raise ValueError("Nonfinite calibration cutoffs")
    matched = math.fsum(_size(s, low, high)[0] for s in scores) / len(scores)
    return low, high, matched


def _decision(row, x, config, fold, model, low, high, matched):
    score = None
    multiplier = rule = 1.0
    value = row["features"].get(config["rule_feature"])
    if not row["blocked"] and value is not None and math.isfinite(value):
        rule, _ = _size(value, config["rule_low"], config["rule_high"])
    if row["blocked"]:
        reason = "blocked"
    elif x is None:
        reason = "missing_predictor"
    elif not fold:
        reason = "warmup"
    elif model is None:
        reason = "insufficient_history"
    else:
        score = model(x)
        multiplier, reason = _size(score, low, high)
    return {
        "fold": fold,
        "score": score,
        "low": low,
        "high": high,
        "multiplier": multiplier,
        "reason": reason,
        "rule": rule,
        "matched": matched,
    }


def predict(signals, config):
    """Return every decision, including warmup. Final refit freezes the holdout.

    Each prior decision session supplies inner out-of-fold (OOF) predictions.
    Admit each prediction to calibration only after its label has matured.
    At each outer cutoff use the same historical pool to train the model.
    """
    features, folds = config["features"], config["folds"]
    alpha = config["ridge_alpha"]
    if not math.isfinite(alpha) or alpha <= 0:
        raise ValueError("ridge_alpha must be finite and positive")
    if not folds or folds != sorted(set(folds)) or config["min_train"] < 1:
        raise ValueError("Expected increasing folds and positive min_train")
    sessions = defaultdict(list)
    eligible = []
    vectors = {}
    for row in signals:
        key = row["signal_id"]
        if key in vectors:
            raise ValueError("Duplicate signal_id")
        if row["label_at"] < row["decision_at"]:
            raise ValueError("Training label predates the decision")
        sessions[row["decision_at"][:10]].append(row)
        x = tuple(row["features"].get(name) for name in features)
        valid = all(v is not None and math.isfinite(v) for v in x)
        vectors[key] = x if valid else None
        if valid and not row["blocked"] and row["label_at"][:10] < folds[-1]:
            eligible.append(row)

    pending = deque(sorted(eligible, key=lambda r: (r["label_at"], r["signal_id"])))
    moments = _Moments(len(features))
    oof = {}
    matured = []
    fold = ""
    frozen = low = high = None
    matched = 1.0
    output = {}
    cutoffs = set(folds)
    for day in sorted(set(sessions) | cutoffs):
        if day <= folds[-1]:
            while pending and pending[0]["label_at"][:10] < day:
                row = pending.popleft()
                key = row["signal_id"]
                moments.add(vectors[key], row["net_r"])
                if key in oof:
                    matured.append(oof.pop(key))
            current = moments.fit(alpha) if moments.n >= config["min_train"] else None
            if day in cutoffs:
                fold, frozen = day, current
                low, high, matched = _calibrate(matured)
        for row in sessions[day]:
            key = row["signal_id"]
            x = vectors[key]
            if day < folds[-1] and current and x is not None and not row["blocked"]:
                oof[key] = current(x)
            output[key] = _decision(row, x, config, fold, frozen, low, high, matched)
    return output
