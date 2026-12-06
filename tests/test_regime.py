import numpy as np
import pandas as pd
import pytest

from ii.regime import features as regime_features
from ii.regime import hmm as regime_hmm


def test_known_on_carries_last_observation_across_nan_days() -> None:
    weekly = pd.date_range("2024-01-05", periods=6, freq="W-FRI")
    daily = pd.Series(
        [1.0, np.nan, np.nan, 2.0, np.nan],
        index=pd.to_datetime(
            ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]
        ),
    )
    aligned = regime_features._known_on(daily, 0, weekly)
    assert aligned.loc["2024-01-05"] == 2.0
    assert not aligned.isna().any()


def test_forward_labels_use_only_the_future_window() -> None:
    prices = pd.Series(
        [100.0, 90.0, 80.0, 85.0, 95.0, 100.0],
        index=pd.date_range("2024-01-05", periods=6, freq="W-FRI"),
    )
    labels = regime_features.forward_labels(
        prices,
        horizon=2,
        drawdown_threshold=0.15,
        peak_to_trough_threshold=0.20,
    )
    # Only week 0 sees a 15% fall from its own starting price.
    assert labels["fwd_drawdown"].iloc[0] == pytest.approx(80.0 / 100.0 - 1.0)
    assert labels["fwd_drawdown"].iloc[1] == pytest.approx(80.0 / 90.0 - 1.0)
    assert labels["fwd_crash"].iloc[0] == 1.0
    assert labels["fwd_crash"].iloc[1] == 0.0
    assert labels["fwd_crash"].iloc[2] == 0.0
    assert np.isnan(labels["fwd_crash"].iloc[-1])


def test_forward_filter_is_causal() -> None:
    startprob = np.array([0.5, 0.5])
    transmat = np.array([[0.9, 0.1], [0.1, 0.9]])
    means = np.array([[0.0], [3.0]])
    covars = np.array([[1.0], [1.0]])
    x = np.array([[0.0], [0.1], [0.2], [3.0], [3.1]])

    first = regime_hmm.forward_filter(x, startprob, transmat, means, covars)
    changed = x.copy()
    changed[4] = [0.0]
    second = regime_hmm.forward_filter(changed, startprob, transmat, means, covars)

    assert np.allclose(first.sum(axis=1), 1.0)
    assert np.allclose(first[:4], second[:4])


def test_risk_order_puts_the_highest_crash_rate_last() -> None:
    alpha = np.eye(3)
    x = np.zeros((3, 2))
    order = regime_hmm._risk_order(
        alpha,
        x,
        ["credit_spread", "vix"],
        crash_rate=np.array([0.10, 0.30, 0.01]),
    )
    assert order.tolist() == [1, 2, 0]


def test_diag_covars_extracts_the_diagonal() -> None:
    covars = np.array(
        [
            [[1.0, 0.0], [0.0, 2.0]],
            [[3.0, 0.0], [0.0, 4.0]],
        ]
    )
    assert regime_hmm._diag_covars(covars).tolist() == [[1.0, 2.0], [3.0, 4.0]]


def test_state_names_are_ordered_by_risk() -> None:
    assert regime_hmm.STATE_NAMES == ("growing", "flat", "crashing")
