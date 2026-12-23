"""Can a model rank ticker-days by reversal risk better than the hand-written score?

Walk-forward: each quarter is predicted by models trained only on earlier days whose ten-session
outcomes had already finished. Settings were fixed before the first run and never tuned, so
every prediction is out of sample. Each ranking gets the same daily budget: as many picks as
there were alerts that day. Prior volatility alone is included as the bar to beat, because a
"fell 25%" outcome is easier to hit in a jumpy stock.
"""
import numpy as np
import pandas as pd

from .events import HOLD
from .replicate import BLOCK, interval

LOGGED = ["price", "dollar_volume", "vol_ratio", "vol_trend", "prior_volatility", "volatility"]
FEATURES = [*LOGGED, "score", "vol_z", "return", "price_z", "gap_up", "return_5d", "return_20d",
            "close_location", "recent_alerts", "recent_reverse_split"]
FIRST_TEST, MIN_SESSIONS = "2025-07-01", 200
RANKINGS = ("score", "volatility_only", "logistic", "boosted")


def inputs(panel):
    x = panel[FEATURES].astype(float).copy()
    x[LOGGED] = np.log(x[LOGGED].clip(lower=1e-6))
    return x.replace([np.inf, -np.inf], np.nan)


def splits(sessions, first_test=FIRST_TEST):
    """(quarter, train mask, test mask). Training stops where outcomes would reach the test quarter."""
    order = pd.DatetimeIndex(np.sort(pd.unique(sessions)))
    position = order.get_indexer(sessions)
    quarters = sessions.dt.to_period("Q")
    for quarter in sorted(quarters[sessions >= first_test].unique()):
        test = (quarters == quarter).to_numpy()
        start = position[test].min()
        train = position + HOLD < start
        if start - HOLD >= MIN_SESSIONS:
            yield str(quarter), train, test


def models():
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import RobustScaler
    return {
        "logistic": make_pipeline(SimpleImputer(strategy="median"), RobustScaler(quantile_range=(5, 95)),
                                  LogisticRegression(alpha=10, max_iter=300)),
        "boosted": HistGradientBoostingClassifier(max_iter=150, learning_rate=.05, max_leaf_nodes=15, min_samples_leaf=500,
                                                  l2_regularization=10, early_stopping=False, random_state=7)}


def walk_forward(panel, first_test=FIRST_TEST, make=models):
    """Out-of-sample predictions for every finished ticker-day in the test quarters."""
    days = panel[panel.known].reset_index(drop=True)
    x, y, parts = inputs(days), days.reversal.astype(int), []
    for quarter, train, test in splits(days.session, first_test):
        part = days.loc[test, ["session", "ticker", "score", "alert", "reversal", "return_10d"]].copy()
        part["quarter"], part["volatility_only"] = quarter, x.prior_volatility[test]
        # Limits for extreme values come from the training days only.
        low, high = x[train].quantile(.001), x[train].quantile(.999)
        seen, unseen = x[train].clip(low, high, axis=1), x[test].clip(low, high, axis=1)
        for name, model in make().items():
            part[name] = model.fit(seen, y[train]).predict_proba(unseen)[:, 1]
        parts.append(part)
    return pd.concat(parts, ignore_index=True)


def daily_auc(frame, column):
    """AUC inside each session, so a model gets no credit for knowing which months were bad."""
    ranks = frame.groupby("session")[column].rank()
    hit = frame.reversal.astype(float)
    g = pd.DataFrame({"session": frame.session, "r": ranks * hit, "h": hit}).groupby("session").agg(r=("r", "sum"), h=("h", "sum"), n=("h", "size"))
    g = g[(g.h > 0) & (g.h < g.n)]
    return (g.r - g.h * (g.h + 1) / 2) / (g.h * (g.n - g.h))


def picks(frame, column):
    """Each session's highest-ranked rows, as many as there were alerts. Ties break by ticker."""
    ordered = frame.sort_values(["session", column, "ticker"], ascending=[True, False, True])
    budget = ordered.groupby("session").alert.transform("sum")
    return ordered[ordered.groupby("session").cumcount() < budget]


def evaluate(predictions):
    blocks = pd.Series(pd.factorize(predictions.session, sort=True)[0] // BLOCK, index=predictions.session).groupby(level=0).first()
    rows, per_day = [], {}
    for name in RANKINGS:
        chosen, auc = picks(predictions, name), daily_auc(predictions, name)
        per_day[name] = chosen.groupby("session").reversal.agg(["sum", "size"])
        a = auc.rename("auc").reset_index().assign(block=lambda d: d.session.map(blocks))
        c = chosen.assign(hit=chosen.reversal.astype(float), block=chosen.session.map(blocks))
        rows.append({"ranking": name, "auc": float(auc.mean()), "auc_ci": interval(a, "auc", "block"), "picks": len(chosen),
                     "reversal": float(c.hit.mean()), "reversal_ci": interval(c, "hit", "block"),
                     "median_return": float(chosen.return_10d.median()), "mean_return": float(chosen.return_10d.mean()),
                     "overlap_with_alerts": float(chosen.alert.mean())})
    versus = {}
    for name in RANKINGS[1:]:
        for other in ("score", "volatility_only"):
            if name == other:
                continue
            gap = (per_day[name]["sum"] - per_day[other]["sum"]).to_numpy(float)
            size, block = per_day[name]["size"].to_numpy(float), per_day[name].index.map(blocks).to_numpy()
            sums = pd.DataFrame({"b": block, "g": gap, "n": size}).groupby("b").sum().to_numpy()
            draw = np.random.default_rng(11).multinomial(len(sums), np.full(len(sums), 1 / len(sums)), size=2000) @ sums
            low, high = np.quantile(draw[:, 0] / draw[:, 1], [.025, .975])
            versus[f"{name}_minus_{other}"] = {"gap": float(gap.sum() / size.sum()), "ci": [float(low), float(high)]}
    calibration = {}
    for name in ("logistic", "boosted"):
        cut = pd.qcut(predictions[name], 10, duplicates="drop")
        table = predictions.groupby(cut, observed=True).agg(said=(name, "mean"), happened=("reversal", "mean"), days=("reversal", "size"))
        calibration[name] = [{"said": float(r.said), "happened": float(r.happened), "days": int(r.days)} for r in table.itertuples()]
    by_quarter = {q: {n: float(picks(d, n).reversal.mean()) for n in RANKINGS} for q, d in predictions.groupby("quarter")}
    return {"first": str(predictions.session.min().date()), "last": str(predictions.session.max().date()), "days": len(predictions),
            "sessions": int(predictions.session.nunique()), "base_rate": float(predictions.reversal.mean()),
            "rankings": rows, "versus": versus, "by_quarter": by_quarter, "calibration": calibration}
