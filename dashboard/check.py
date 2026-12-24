"""Check a penny stock before you buy it. Run: streamlit run dashboard/check.py"""
from pathlib import Path
import sys

import altair as alt
import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))
from pennystock import check

BOXES = {"Very high risk": st.error, "High risk": st.error, "Raised risk": st.warning, "Some warning signs": st.warning,
         "No warning signs found": st.info}

st.set_page_config(page_title="Check a penny stock", page_icon="⚠️", layout="centered")


@st.cache_resource(ttl=3600, show_spinner=False)
def tools():
    """The frozen model and the exchange listings, when this computer has them."""
    return check.tools()


@st.cache_data(ttl=600, show_spinner=False)
def look_up(ticker):
    model, listed = tools()
    return check.check(ticker, model, listed)


def day(text):
    return f"{pd.Timestamp(text):%A, %B} {pd.Timestamp(text).day}"


def show_signs(result):
    rated = result["state"] == "checked"
    st.subheader("What stands out")
    if not result["signs"]:
        st.write("No single sign stands out." + (" The rating comes from the mix of price and volume." if result["level"] == "Raised risk" else "")
                 if rated else "No single sign stands out.")
    for sign in result["signs"]:
        with st.container(border=True):
            st.markdown(f"**{sign['text']}**".replace("$", r"\$"))
            if not rated:
                continue
            others = sign.get("others_fell", result["usual"])
            against = "for other stocks in the same months" if "others_fell" in sign else "for penny stocks overall"
            st.write(f"After this, {sign['fell']:.0%} fell sharply, against {others:.0%} {against}.")


def show(result):
    st.header(result["ticker"], divider="gray")
    if result["company"]:
        st.caption(result["company"])
    line = check.message(result).replace("$", r"\$")
    if result["state"] != "checked":
        st.warning(line)
    else:
        BOXES[result["level"]](f"**{result['level']}**\n\n{line}")
        if result["similar"]:
            st.write(f"Ten trading days later, {result['similar']['higher']:.0%} of those stocks were higher than when they started.")
        if result["level"] == "No warning signs found":
            st.write("This does not mean the stock is safe. It only means its recent price and volume look ordinary.")
    if result.get("missing"):
        st.caption(f"Uses prices through {day(result['session'])}. Yahoo has no complete prices yet for: {', '.join(map(day, result['missing']))}.")
    elif result.get("session"):
        st.caption(f"Uses prices through {day(result['session'])}. If it is moving today, that is not included.")
    if result["state"] in ("checked", "not_covered"):
        show_signs(result)
    if "closes" in result:
        st.subheader("Price over the last three months")
        # Not zoomable, so scrolling down the page never gets stuck on the chart.
        st.altair_chart(alt.Chart(result["closes"]).mark_line(strokeWidth=2).encode(
            x=alt.X("date:T", title=None), y=alt.Y("Close:Q", title=None, axis=alt.Axis(format="$,.2f")),
            tooltip=[alt.Tooltip("date:T", title="Day"), alt.Tooltip("Close:Q", title="Closing price", format="$,.2f")]).properties(height=240))


st.title("Check a penny stock before you buy")
st.write("See what stands out about it, and how often stocks like it fell sharply soon after.")
with st.form("look", border=False):
    typed = st.text_input("Ticker symbol", value=st.query_params.get("ticker", ""), max_chars=12, placeholder="For example ABCD")
    asked = st.form_submit_button("Check it", type="primary")
if typed.strip() and (asked or "ticker" in st.query_params):
    try:
        with st.spinner("Getting prices..."):
            found = look_up(typed)
    except ValueError:
        st.warning("That does not look like a ticker symbol. It is usually one to five letters.")
    except Exception as exc:  # noqa: BLE001 - shown to the person, never a blank page
        st.error(f"The check could not be finished ({type(exc).__name__}). Please try again in a minute.")
    else:
        show(found)

st.subheader("Before you buy, ask yourself")
facts = check.reference()
st.markdown(f"""
- **Who told me about this?** Be careful with strangers, group chats, and posts that promise a big move.
- **Why is it going up?** Look for a real company filing, not a post about one.
- **Am I late?** Of penny stocks that had just doubled in six days, {facts['signs']['run_up'][-1]['fell']:.0%} soon fell sharply.
- **Would I still want it if it had not already gone up?**
""")
st.markdown("Official help: [how these scams work](https://www.investor.gov/protect-your-investments/fraud/types-fraud/microcap-fraud) · "
            "[company filings](https://www.sec.gov/edgar/search/) · [report a scam to the SEC](https://www.sec.gov/tcr)")
with st.expander("How this works, and what it cannot tell you"):
    st.markdown(f"""
**"Fell sharply"** means a big drop within 10 trading days: more than 10% the next day, 15% after five days, 20% after ten,
or 25% at any close. A jump that fully reversed counts too.

**The percentages** are counts from {facts['all']['days']:,} past days on {facts['all']['stocks']:,} stocks, {facts['first']} to {facts['last']}.
A machine learning model groups stocks that looked alike, and those days were ones it had not been trained on.
The model is still being tested on new days, so this may change.

**It cannot tell you** whether a stock is being manipulated, why it moved, or what will happen to this one.
It leaves out companies that were delisted before late 2026, so real results were probably worse.

This is not financial advice.
""")
