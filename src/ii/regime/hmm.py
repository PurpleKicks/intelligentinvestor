"""Three-state Gaussian HMM with causal (filtered) inference.

The model is deliberately small and explainable:

* states are ordered by risk after fitting (growing < flat < crashing);
* inference uses the **forward filter only** — smoothed probabilities use future
  observations and are never published;
* a logistic calibrator maps filtered state probabilities plus stress features onto the
  forward-crash label, so ``crash_prob`` is a probability, not a state index;
* walk-forward validation refits on a rolling window and only ever predicts weeks that
  come after the fit window.
"""

from __future__ import annotations

import itertools
import logging
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd
from hmmlearn.hmm import GaussianHMM
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score

log = logging.getLogger(__name__)

STATE_NAMES = ("growing", "flat", "crashing")


# ---------------------------------------------------------------- numerics


def _emission_logprob(
    x: np.ndarray, means: np.ndarray, covars: np.ndarray
) -> np.ndarray:
    """Log N(x_t | mu_k, diag(var_k)) for every time step and state."""
    n = x.shape[0]
    states = means.shape[0]
    out = np.empty((n, states))
    log_norm = np.log(2.0 * np.pi)
    for k in range(states):
        var = np.maximum(covars[k], 1e-9)
        diff = x - means[k]
        out[:, k] = -0.5 * (np.sum(log_norm + np.log(var)) + np.sum(diff**2 / var, axis=1))
    return out


def forward_filter(
    x: np.ndarray,
    startprob: np.ndarray,
    transmat: np.ndarray,
    means: np.ndarray,
    covars: np.ndarray,
) -> np.ndarray:
    """P(state_t | x_1..t) — no backward pass, therefore no look-ahead."""
    log_b = _emission_logprob(x, means, covars)
    n, states = x.shape[0], means.shape[0]
    alpha = np.zeros((n, states))

    a = startprob * np.exp(log_b[0] - log_b[0].max())
    a = np.clip(a, 1e-300, None)
    alpha[0] = a / a.sum()

    for t in range(1, n):
        a = (alpha[t - 1] @ transmat) * np.exp(log_b[t] - log_b[t].max())
        total = a.sum()
        alpha[t] = np.ones(states) / states if total <= 0 or not np.isfinite(total) else a / total
    return alpha


def _diag_covars(covars: np.ndarray) -> np.ndarray:
    """hmmlearn exposes diagonal covariances as (states, dim, dim); keep the diagonal."""
    covars = np.asarray(covars)
    if covars.ndim == 2:
        return covars
    if covars.shape[1] == covars.shape[2]:
        return np.array([np.diag(matrix) for matrix in covars])
    return covars


def _standardize(train: pd.DataFrame, other: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    mu = train.mean()
    sd = train.std().replace(0.0, 1.0).fillna(1.0)
    return ((train - mu) / sd).to_numpy(), ((other - mu) / sd).to_numpy()


def _fit_restarts(
    x: np.ndarray,
    *,
    states: int,
    covariance_type: str,
    n_iter: int,
    restarts: int,
    random_state: int,
) -> GaussianHMM:
    best: GaussianHMM | None = None
    best_score = -np.inf
    for seed in range(restarts):
        model = GaussianHMM(
            n_components=states,
            covariance_type=covariance_type,
            n_iter=n_iter,
            random_state=random_state + seed,
            tol=1e-4,
            init_params="stmc",
            params="stmc",
        )
        try:
            model.fit(x)
        except Exception as exc:  # pragma: no cover - numerical edge case
            log.debug("hmm restart %d failed: %s", seed, exc)
            continue
        if model.monitor_.converged or np.isfinite(model.monitor_.history[-1]):
            score = float(model.score(x))
            if score > best_score:
                best, best_score = model, score
    if best is None:
        raise RuntimeError("all HMM restarts failed")
    return best


def _risk_order(
    alpha: np.ndarray,
    x: np.ndarray,
    feature_names: list[str],
    crash_rate: np.ndarray | None = None,
) -> np.ndarray:
    """Rank raw states by risk (lowest first). Returns order[raw_state] -> risk rank.

    When training labels exist, states are ordered by their observed forward-crash rate;
    otherwise by a stress composite of credit, volatility and trend.
    """
    states = alpha.shape[1]
    if crash_rate is not None and np.all(np.isfinite(crash_rate)):
        ranking = np.argsort(crash_rate)
    else:
        lookup = {name: i for i, name in enumerate(feature_names)}
        stress: list[float] = []
        for k in range(states):
            weight = alpha[:, k]
            weight = (
                weight / weight.sum()
                if weight.sum()
                else np.full_like(weight, 1.0 / len(weight))
            )
            score = 0.0
            for feature, sign in (
                ("credit_spread", 1.0),
                ("vix", 1.0),
                ("spy_mom_13w", -1.0),
                ("spy_drawdown_52w", -1.0),
            ):
                if feature in lookup:
                    score += sign * float(np.dot(weight, x[:, lookup[feature]]))
            stress.append(score)
        ranking = np.argsort(stress)
    order = np.empty(states, dtype=int)
    for rank, raw_state in enumerate(ranking):
        order[raw_state] = rank
    return order


# ---------------------------------------------------------------- fitted model


@dataclass
class RegimeFit:
    features: list[str]
    model: GaussianHMM
    mu: pd.Series
    sd: pd.Series
    order: np.ndarray
    covars: np.ndarray
    calibrator: LogisticRegression | None
    calibration_features: list[str]
    crash_model: HistGradientBoostingClassifier | None = None
    crash_features: list[str] | None = None
    crash_importance: dict[str, float] = field(default_factory=dict)
    smooth_weeks: int = 1

    # -- inference -------------------------------------------------

    def filtered(self, frame: pd.DataFrame) -> pd.DataFrame:
        x = ((frame[self.features] - self.mu) / self.sd).to_numpy()
        alpha = forward_filter(
            x, self.model.startprob_, self.model.transmat_, self.model.means_, self.covars
        )
        named = np.zeros_like(alpha)
        for raw_state, rank in enumerate(self.order):
            named[:, rank] = alpha[:, raw_state]
        return pd.DataFrame(named, index=frame.index, columns=list(STATE_NAMES))

    def predict(self, frame: pd.DataFrame, *, smooth: bool = True) -> pd.DataFrame:
        probs = self.filtered(frame)
        out = probs.copy()
        out["state"] = np.asarray(STATE_NAMES)[probs.to_numpy().argmax(axis=1)]
        out["prob_crashing"] = probs["crashing"]
        if self.crash_model is not None:
            raw = self.crash_model.predict_proba(self._crash_design(frame, probs))[:, 1]
        elif self.calibrator is not None:
            raw = self.calibrator.predict_proba(self._calibration_design(frame, probs))[:, 1]
        else:
            raw = np.asarray(out["prob_crashing"], dtype=float)
        out["crash_prob_raw"] = raw
        if smooth and self.smooth_weeks > 1:
            out["crash_prob"] = _smooth(pd.Series(raw, index=frame.index), self.smooth_weeks)
        else:
            out["crash_prob"] = raw
        out["drivers"] = [_drivers(frame.iloc[i], self, probs.iloc[i]) for i in range(len(frame))]
        return out

    def _calibration_design(self, frame: pd.DataFrame, probs: pd.DataFrame) -> np.ndarray:
        # Platt-style calibration of the filtered crash probability. Keeping the design
        # one-dimensional preserves the state ranking and avoids overfitting ~50 positives.
        return probs[["crashing"]].to_numpy()

    def _crash_design(self, frame: pd.DataFrame, probs: pd.DataFrame) -> np.ndarray:
        return frame[[*(self.crash_features or self.features)]].to_numpy()


def _smooth(series: pd.Series, weeks: int) -> np.ndarray:
    return series.rolling(weeks, min_periods=1).mean().to_numpy()


def _drivers(row: pd.Series, fit: RegimeFit, probs: pd.Series) -> list[dict[str, Any]]:
    """Which observations pushed the model toward the chosen state vs the runner-up."""
    values = probs[list(STATE_NAMES)].to_numpy(dtype=float)
    chosen_idx = int(values.argmax())
    runner_up = int(np.argsort(values)[-2])
    chosen = STATE_NAMES[chosen_idx]
    raw_chosen = int(np.where(fit.order == chosen_idx)[0][0])
    raw_runner = int(np.where(fit.order == runner_up)[0][0])

    x = ((row[fit.features] - fit.mu) / fit.sd).to_numpy(dtype=float)
    mu_c, mu_r = fit.model.means_[raw_chosen], fit.model.means_[raw_runner]
    var_c = np.maximum(fit.covars[raw_chosen], 1e-9)
    var_r = np.maximum(fit.covars[raw_runner], 1e-9)
    contribution = -0.5 * ((x - mu_c) ** 2 / var_c) + 0.5 * ((x - mu_r) ** 2 / var_r)
    order = np.argsort(np.abs(contribution))[::-1][:5]
    return [
        {
            "feature": fit.features[i],
            "z": round(float(x[i]), 2),
            "contribution": round(float(contribution[i]), 3),
            "favours": chosen,
        }
        for i in order
    ]


# ---------------------------------------------------------------- fitting


def fit_regime(
    train: pd.DataFrame,
    features: list[str],
    config: dict[str, Any],
    *,
    calibration_features: list[str] | None = None,
    crash_features: list[str] | None = None,
    calibration_horizon: int = 0,
) -> RegimeFit:
    """Fit the HMM and calibrator on ``train`` (which must be fully observed)."""
    x_raw = train[features]
    mu = x_raw.mean()
    sd = x_raw.std().replace(0.0, 1.0).fillna(1.0)
    x = ((x_raw - mu) / sd).to_numpy()

    model = _fit_restarts(
        x,
        states=int(config["n_states"]),
        covariance_type=str(config.get("covariance_type", "diag")),
        n_iter=int(config.get("n_iter", 300)),
        restarts=int(config.get("n_restarts", 3)),
        random_state=int(config.get("random_state", 42)),
    )
    covars = _diag_covars(model.covars_)
    alpha = forward_filter(x, model.startprob_, model.transmat_, model.means_, covars)

    labelled = train["label_crash"].notna().to_numpy().copy()
    if calibration_horizon > 0:
        # A label at row t uses t+1..t+horizon; only rows whose window closes inside the
        # training slice may be used to fit the calibrator.
        labelled[len(train) - calibration_horizon :] = False

    crash_rate = None
    if labelled.sum() >= 40:
        target_values = train["label_crash"].to_numpy(dtype=float)
        rates = []
        for k in range(alpha.shape[1]):
            weight = alpha[labelled, k]
            total = float(weight.sum())
            rates.append(float(np.dot(weight, target_values[labelled]) / total) if total else np.nan)
        crash_rate = np.array(rates)

    order = _risk_order(alpha, x, features, crash_rate)

    calibration_features = calibration_features or []
    fit = RegimeFit(features, model, mu, sd, order, covars, None, calibration_features)

    target = train["label_crash"].to_numpy()
    if labelled.sum() >= 40 and train.loc[labelled, "label_crash"].nunique() == 2:
        # Baseline calibration: Platt scaling of the filtered crash probability.
        probs = fit.filtered(train)
        calibrator = LogisticRegression(max_iter=1000)
        calibrator.fit(fit._calibration_design(train, probs)[labelled], target[labelled])
        fit.calibrator = calibrator

        # The validated forward-crash probability comes from a small gradient-boosted model
        # on the stress features below. The HMM state alone does not rank out-of-sample
        # crashes, so this overlay — not the state probability — is what the walk-forward
        # measures and what the portfolio consumes.
        crash_cfg = dict(config.get("crash_model") or {})
        requested = crash_features or crash_cfg.get("features") or features
        fit.crash_features = [feature for feature in requested if feature in train.columns] or [*features]

        window = int(crash_cfg.get("train_weeks", 0) or 0)
        mask = labelled.copy()
        if window and len(mask) > window:
            mask[: len(mask) - window] = False
        if mask.sum() >= 80 and train.loc[mask, "label_crash"].nunique() == 2:
            monotonic_map = crash_cfg.get("monotonic_by_feature") or {}
            monotonic = (
                [int(monotonic_map.get(feature, 0)) for feature in fit.crash_features]
                if monotonic_map
                else None
            )
            crash_model = HistGradientBoostingClassifier(
                max_depth=int(crash_cfg.get("max_depth", 2)),
                max_iter=int(crash_cfg.get("max_iter", 150)),
                learning_rate=float(crash_cfg.get("learning_rate", 0.05)),
                min_samples_leaf=int(crash_cfg.get("min_samples_leaf", 20)),
                l2_regularization=float(crash_cfg.get("l2_regularization", 1.0)),
                monotonic_cst=monotonic,
                random_state=int(config.get("random_state", 42)),
            )
            crash_model.fit(fit._crash_design(train, probs)[mask], target[mask])
            fit.crash_model = crash_model
            fit.smooth_weeks = int(crash_cfg.get("smooth_weeks", 1))
    return fit


# ---------------------------------------------------------------- evaluation


def _binary_metrics(truth: np.ndarray, prob: np.ndarray) -> dict[str, Any]:
    mask = np.isfinite(truth) & np.isfinite(prob)
    truth, prob = truth[mask].astype(int), prob[mask]
    out: dict[str, Any] = {"n": int(mask.sum())}
    if len(truth) == 0:
        return out
    out["base_rate"] = round(float(truth.mean()), 4)
    out["brier"] = round(float(brier_score_loss(truth, prob)), 4)
    if len(np.unique(truth)) == 2:
        out["auc"] = round(float(roc_auc_score(truth, prob)), 4)
    for threshold in (0.2, 0.3, 0.4, 0.5):
        predicted = prob >= threshold
        tp = int(np.sum(predicted & (truth == 1)))
        fp = int(np.sum(predicted & (truth == 0)))
        fn = int(np.sum(~predicted & (truth == 1)))
        precision = tp / (tp + fp) if tp + fp else None
        recall = tp / (tp + fn) if tp + fn else None
        out[f"t{int(threshold * 100)}"] = {
            "precision": None if precision is None else round(precision, 3),
            "recall": None if recall is None else round(recall, 3),
            "alerts": int(predicted.sum()),
        }
    return out


def walk_forward(
    frame: pd.DataFrame,
    features: list[str],
    config: dict[str, Any],
    *,
    calibration_features: list[str] | None = None,
    crash_features: list[str] | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Refit periodically; predict only weeks after each fit window."""
    calibration_features = calibration_features or []
    needed = [*features, *(crash_features or [])]
    usable = frame.dropna(subset=list(dict.fromkeys(needed))).copy()
    if usable.empty:
        raise RuntimeError("no rows with complete features")

    start = pd.Timestamp(f"{int(config['walk_forward_start'])}-01-01")
    min_train = int(config["min_train_weeks"])
    step = int(config.get("refit_weeks", 26))
    horizon = int(config["crash"]["horizon_weeks"])

    if len(usable) <= min_train:
        raise RuntimeError(
            f"only {len(usable)} usable weeks; need more than min_train={min_train}"
        )
    # Short-history symbols (e.g. XLC from 2018) cannot satisfy a fixed
    # calendar start: begin walk-forward once min_train weeks exist.
    earliest_valid = usable.index[min_train]
    if start < earliest_valid:
        start = earliest_valid

    block_starts = [i for i, moment in enumerate(usable.index) if moment >= start]
    if not block_starts:
        raise RuntimeError("walk_forward_start is after the last observation")
    first = block_starts[0]

    collected: list[pd.DataFrame] = []
    for block_start in range(first, len(usable), step):
        train_end = block_start
        prefix = usable.iloc[: block_start + step]
        train = usable.iloc[:train_end]
        fit = fit_regime(
            train,
            features,
            config,
            calibration_features=calibration_features,
            crash_features=crash_features,
            calibration_horizon=horizon,
        )
        predicted = fit.predict(prefix, smooth=False)
        block = predicted.iloc[block_start : block_start + step].copy()
        block["label_crash"] = usable["label_crash"].iloc[block_start : block_start + step].to_numpy()
        collected.append(block)

    result = pd.concat(collected).sort_index()
    result = result[~result.index.duplicated(keep="first")]
    smooth_weeks = int((config.get("crash_model") or {}).get("smooth_weeks", 1))
    result["crash_prob"] = _smooth(result["crash_prob_raw"], smooth_weeks)

    truth = result["label_crash"].to_numpy(dtype=float)
    metrics = {
        "model": _binary_metrics(truth, result["crash_prob"].to_numpy(dtype=float)),
        "state_only": _binary_metrics(truth, result["prob_crashing"].to_numpy(dtype=float)),
        "naive_base_rate": _binary_metrics(
            truth, np.full(len(result), float(np.nanmean(truth)))
        ),
        "weeks": len(result),
        "first": result.index.min().date().isoformat(),
        "last": result.index.max().date().isoformat(),
        "state_share": {
            name: round(float((result["state"] == name).mean()), 4) for name in STATE_NAMES
        },
        "stress": {},
    }
    for label, (begin, end) in {
        "gfc": ("2007-10-01", "2009-06-30"),
        "covid": ("2020-02-01", "2020-06-30"),
        "bear_2022": ("2022-01-01", "2022-12-31"),
    }.items():
        window = result.loc[begin:end]
        if window.empty:
            continue
        metrics["stress"][label] = {
            "weeks": len(window),
            "mean_crash_prob": round(float(window["crash_prob"].mean()), 4),
            "max_crash_prob": round(float(window["crash_prob"].max()), 4),
            "share_crashing": round(float((window["state"] == "crashing").mean()), 4),
        }
    return result, metrics


def latest_snapshot(
    frame: pd.DataFrame,
    features: list[str],
    config: dict[str, Any],
    *,
    calibration_features: list[str] | None = None,
    crash_features: list[str] | None = None,
) -> tuple[RegimeFit, pd.DataFrame]:
    needed = [*features, *(crash_features or [])]
    usable = frame.dropna(subset=list(dict.fromkeys(needed)))
    if usable.empty:
        raise RuntimeError("no rows with complete features")
    fit = fit_regime(
        usable,
        features,
        config,
        calibration_features=calibration_features,
        crash_features=crash_features,
    )
    if fit.crash_model is not None:
        labelled = usable["label_crash"].notna().to_numpy()
        if labelled.sum() >= 80:
            design = fit._crash_design(usable, fit.filtered(usable))[labelled]
            importance = permutation_importance(
                fit.crash_model,
                design,
                usable["label_crash"].to_numpy()[labelled],
                n_repeats=5,
                random_state=42,
                scoring="roc_auc",
            )
            fit.crash_importance = {
                name: round(float(value), 4)
                for name, value in zip(fit.crash_features or [], importance.importances_mean, strict=True)
            }
    predictions = fit.predict(usable)
    return fit, predictions


# ---------------------------------------------------------------- explanations


def named_transition(fit: RegimeFit) -> dict[str, dict[str, float]]:
    """Map the fitted transition matrix from raw states to risk-ordered names.

    ``fit.order[raw_state] = named_index``, so row/column reordering preserves the
    probability mass. Rows are the current state; columns are next week's state.
    """
    raw = np.asarray(fit.model.transmat_, dtype=float)
    named = np.zeros_like(raw)
    for i in range(raw.shape[0]):
        for j in range(raw.shape[1]):
            named[int(fit.order[i]), int(fit.order[j])] = raw[i, j]
    return {
        state: {
            target: round(float(named[i, j]), 4) for j, target in enumerate(STATE_NAMES)
        }
        for i, state in enumerate(STATE_NAMES)
    }


def empirical_transitions(result: pd.DataFrame) -> dict[str, Any]:
    """Observed state-to-state counts from the walk-forward history.

    This is the honest answer to "where do the transition probabilities come
    from": the HMM matrix is the fitted model, this table is what actually happened
    out of sample. The UI shows both and labels them.
    """
    states = result["state"].astype(str).tolist()
    counts = {state: {target: 0 for target in STATE_NAMES} for state in STATE_NAMES}
    for current, following in itertools.pairwise(states):
        if current in counts and following in counts[current]:
            counts[current][following] += 1
    rows: dict[str, dict[str, float]] = {}
    for state in STATE_NAMES:
        total = sum(counts[state].values())
        rows[state] = {
            target: round(counts[state][target] / total, 4) if total else 0.0
            for target in STATE_NAMES
        }
    return {"counts": counts, "probabilities": rows}


def expected_durations(matrix: dict[str, dict[str, float]]) -> dict[str, float | None]:
    """Expected weeks in a state before leaving, from the diagonal of P."""
    out: dict[str, float | None] = {}
    for state in STATE_NAMES:
        stay = float(matrix.get(state, {}).get(state, 0.0))
        out[state] = round(1.0 / (1.0 - stay), 1) if stay < 1.0 else None
    return out
