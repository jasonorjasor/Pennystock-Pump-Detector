"""Does the alert rule hold up outside the 39 tickers it was watching?

Volatile stocks hit a "fell 25%" rule more often whatever the score says, so alerts are
also compared with ordinary days from the same month and the same volatility tenth.
"""
import numpy as np
import pandas as pd

BLOCK = 20  # Sessions per time block. Ten-session outcomes overlap, so neighbours are not independent.


def interval(frame, value, by, draws=2000, seed=11, quantiles=(.025, .975)):
    """Interval for a mean, 95% unless told otherwise, resampling whole clusters."""
    sums = frame.groupby(by)[value].agg(["sum", "size"]).to_numpy(float)
    picks = np.random.default_rng(seed).multinomial(len(sums), np.full(len(sums), 1 / len(sums)), size=draws)
    totals = picks @ sums
    return [float(x) for x in np.quantile(totals[:, 0] / totals[:, 1], quantiles)]


def widest(frame, value, **options):
    """The wider of ticker-clustered and time-blocked intervals."""
    return max((interval(frame, value, by, **options) for by in ("ticker", "block")), key=lambda ci: ci[1] - ci[0])


def prepare(panel):
    """Finished ticker-days with their time block, month and volatility tenth."""
    days = panel[panel.known & panel.prior_volatility.notna()].copy()
    days["block"] = pd.factorize(days.session, sort=True)[0] // BLOCK
    days["month"] = days.session.dt.to_period("M").astype(str)
    days["tenth"] = days.groupby("month").prior_volatility.rank(pct=True).mul(10).clip(upper=9.999).astype(int)
    return days


def matched_excess(days):
    """Each alert minus the average ordinary day in its month and volatility tenth."""
    ordinary = days[~days.alert].groupby(["month", "tenth"])
    base = ordinary.agg(base_reversal=("reversal", "mean"), base_return=("return_10d", "median")).reset_index()
    alerts = days[days.alert].merge(base, on=["month", "tenth"], how="inner")
    alerts["excess"] = alerts.reversal - alerts.base_reversal
    alerts["below"] = (alerts.return_10d < alerts.base_return).astype(float)
    return alerts


def replicate(panel):
    days = prepare(panel)
    days["reversal"] = days.reversal.astype(float)
    alerts, ordinary = days[days.alert], days[~days.alert]
    matched = matched_excess(days)
    yearly = matched.groupby(matched.session.dt.year).excess.mean()
    levels = []
    for low, high in ((0, 1), (1, 21), (21, 51), (51, 81), (81, 111), (111, 999)):
        part = days[days.score.between(low, high - 1)]
        if part.empty:
            continue
        levels.append({"from": low, "to": high - 1 if high < 999 else None, "days": len(part),
                       "reversal": float(part.reversal.mean()), "median_return": float(part.return_10d.median())})
    return {
        "first": str(days.session.min().date()), "last": str(days.session.max().date()),
        "tickers": int(days.ticker.nunique()), "ticker_days": len(days), "alerts": len(alerts),
        "alert_reversal": float(alerts.reversal.mean()), "alert_reversal_ci": widest(alerts, "reversal"),
        "ordinary_reversal": float(ordinary.reversal.mean()),
        "alert_median_return": float(alerts.return_10d.median()), "ordinary_median_return": float(ordinary.return_10d.median()),
        "matched_ordinary_reversal": float(matched.base_reversal.mean()),
        "matched_excess": float(matched.excess.mean()), "matched_excess_ci": widest(matched, "excess"),
        "matched_ordinary_median_return": float(matched.base_return.mean()),
        "below_matched_median": float(matched.below.mean()), "below_matched_median_ci": widest(matched, "below"),
        "excess_by_year": {str(k): float(v) for k, v in yearly.items()}, "score_levels": levels}
