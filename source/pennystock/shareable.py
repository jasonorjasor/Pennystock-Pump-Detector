"""What the public page may say. Everything not listed here is refused, so a price has no way in.

Looking for prices is not enough: "43 cents", a bare 0.4312 or a new field would all be missed. So
every field must be known, every sentence must match one the check is known to write, every rate must be
in `check_reference.json`, and company names are taken from the exchanges' own lists.
"""
import re

from . import check, page
from .lab import higher, sudden
from .tracker import halts

MONTH = "(January|February|March|April|May|June|July|August|September|October|November|December)"
PART, DAY, YEAR = r"\d{1,3}%", rf"{MONTH} \d{{1,2}}", rf"{MONTH} 20\d\d"
LOST = f"({PART}|more than 99%)"
CHEAP = "Costs 50 cents a share or less"
SIGNS = [re.compile(shape) for shape in (
    r"Already up \d{1,3}(,?\d{3})*% in six trading days",
    r"Jumped \d{1,3}(,?\d{3})*% in one day",
    r"Trading volume is \d{1,3}(,\d{3})* times normal",
    r"Wild price swings, around \d{1,4}% a day",
    f"Lost {LOST} of its value in about a month",
    r"Merged its shares recently \(a reverse split\), which lifts the price on paper only",
    CHEAP,
    "The exchange lists it as not meeting its rules",
    rf"Filed to put more shares up for sale \({DAY}\)",
    rf"Told the SEC a financial report would be late \({DAY}\)",
    f"Lost {LOST} of its value in a year",
    f"Only started trading in {YEAR}",
    f"Already doubled within days once, in {YEAR}(, and is down {LOST} since)?",
    rf"Had cash for (less than a month|about a month|about \d months) at the pace it was spending \({YEAR}\)",
    rf"Had (more than 10|\d\.\d|10\.0) times as many shares as a year before \({YEAR}\)",
)]
# The one sign that quotes a price. The price is dropped, and only from this exact sentence.
QUOTED = re.compile(re.escape(CHEAP) + r" \(\$\d+\.\d\d\)")
OVERALL = rf"For (penny stocks|stocks from \$5 to \$20|quiet (penny stocks|stocks from \$5 to \$20) that suddenly got busy) overall it is {PART}\."
MESSAGES = [
    r"No prices found for {}\. Check the spelling\. It may also be delisted, or trade where Yahoo has no data\.",
    r"{} has too few complete trading days to judge\. Very new or rarely traded stocks deserve extra care\.",
    r"The last complete prices for {} are from 20\d\d-\d\d-\d\d\. It may be halted or delisted\.",
    *(f"{{}} {re.escape(why)}\\. This check was not tested on stocks like that, so it gives no rating\\." for why in check.OUTSIDE.values()),
    rf"Stocks that looked like {{}}( and had (a warning|two or more warnings) in their past( or filings)?| and had just jumped)? fell sharply {PART} of the time\. {OVERALL}",
    rf"Its strongest sign was followed by a sharp fall {PART} of the time\. {OVERALL}",
    rf"(Penny stocks|Stocks from \$5 to \$20|Quiet (penny stocks|stocks from \$5 to \$20) that suddenly got busy) overall still fell sharply {PART} of the time\.",
]
DATE = re.compile(r"20\d\d-\d\d-\d\d")
LEVELS = {words for _, words in check.LEVELS} | {"Some warning signs"}
STATES = {"checked", "no_prices", "too_little_history", "old_prices", "not_covered"}


def _numbers(part):
    if isinstance(part, dict):
        return set().union(*map(_numbers, part.values()))
    if isinstance(part, list):
        return set().union(*map(_numbers, part))
    return {part} if isinstance(part, float) else set()


def _date(value):
    return isinstance(value, str) and bool(DATE.fullmatch(value))


def _whole(value):
    return type(value) is int and value >= 0


def _yes(value):
    return value is True


def _only(where, part, rules):
    """Refuse a field without a rule, and a value its rule does not accept. The value itself is never repeated."""
    for name, value in part.items():
        if name not in rules or not rules[name](value):
            raise ValueError(f"{where}: {name!r} is not something the public page may show, so nothing was published")


def shareable(ratings, issuers):
    """The ratings, once every part is known to be fit to publish. `issuers` is {ticker: name in the exchanges' lists}."""
    past = check.reference()

    def among(counts):
        rates = _numbers(counts)
        return lambda value: isinstance(value, float) and value in rates
    # Each price range may quote its own counts only.
    usual, dear = among({k: v for k, v in past.items() if k != "doubling"}), among(check.reference(higher.REFERENCE))
    busy = {kind: among(check.reference(sudden.REFERENCE)[kind]) for kind in sudden.RANGES}
    stocks = {}

    def message(ticker):
        return lambda v: any(re.fullmatch(shape.replace("{}", re.escape(ticker), 1), v) for shape in MESSAGES)
    for ticker, stock in ratings["stocks"].items():
        if ticker not in issuers:
            raise ValueError(f"{ticker} is not in the exchanges' lists, so nothing was published")
        rate = busy["dear" if stock.get("dear") else "low"] if stock.get("sudden") else dear if stock.get("dear") else usual
        sign_rules = {"text": lambda v: any(shape.fullmatch(v) for shape in SIGNS), "fell": rate, "usual": rate, "pitch": _yes,
                      "against": lambda v: v in check.AGAINST.values(), "note": lambda v: v == check.NOTE}
        signs = [sign | {"text": CHEAP if QUOTED.fullmatch(sign["text"]) else sign["text"]} for sign in stock["signs"]]
        for sign in signs:
            _only(f"{ticker}, a sign", sign, sign_rules)
        stocks[ticker] = stock | {"signs": signs, "company": issuers[ticker]}
        _only(ticker, stocks[ticker], {
            "company": lambda v: True, "signs": lambda v: True,
            "state": lambda v: v in STATES, "level": lambda v: v in LEVELS,
            "message": message(ticker),
            "session": _date, "missing": lambda v: all(map(_date, v)), "fell": rate, "higher": rate, "similar_past": lambda v: v in (1, 2),
            "cik": _whole, "year": _yes, "reported": _yes, "merged": _yes,
            "dear": _yes, "sudden": _yes, "jumped": _yes, "caution": lambda v: v == check.CAUTION})
    if unknown := set(ratings.get("others", {})) - set(issuers):
        raise ValueError(f"{min(unknown)} is not in the exchanges' lists, so nothing was published")
    public = ratings | {"online": True, "stocks": stocks}
    if "others" in ratings:
        public["others"] = {ticker: [issuers[ticker], why] for ticker, (_, why) in ratings["others"].items()}
    _only("The ratings", public, {
        "online": _yes, "stocks": lambda v: True, "session": _date, "usual": usual, "dear": lambda v: v == page.above_five(), "sudden": lambda v: v == page.suddenly(), "rated": _whole,
        "past": lambda v: v == {k: past["all"][k] for k in ("days", "stocks")} | {k: past[k] for k in ("first", "last")},
        "doubling": lambda v: v == past["doubling"], "riskiest": lambda v: set(v) <= set(stocks),
        "filings_through": lambda v: v is None or _date(v), "reports_through": lambda v: v is None or _date(v),
        "halts": lambda v: v is None or _stops(v), "others": lambda v: all(why in page.REASONS for _, why in v.values()),
        "reasons": lambda v: v == page.REASONS})
    return public


def _stops(read):
    return (set(read) == {"checked", "stopped"} and bool(re.fullmatch(r"20\d\d-\d\d-\d\dT\d\d:\d\d\+00:00", read["checked"]))
            and all(re.fullmatch(r"[A-Z0-9.$=+^#*-]{1,14}", ticker) and set(halt) == {"since", "why"} and _date(halt["since"]) and halt["why"] in halts.WHY.values()
                    for ticker, halt in read["stopped"].items()))
