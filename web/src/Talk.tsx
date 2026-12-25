/** From a backtest that is finished, so the numbers are fixed. See decision 42 in docs/DECISIONS.md. */
export function Talk() {
  return (
    <section className="heard" aria-labelledby="talk">
      <h2 id="talk">Reddit mostly shows up with the jump.</h2>
      <p>
        We looked at 831 times a penny stock jumped 20% or more in a day. On each of the ten trading days
        before, people on Reddit named about 9 of 100 of those stocks.{" "}
        <strong>On the day of the jump, it was 22.</strong> The day after, 24.
      </p>
      <p className="quiet">
        July 2022 to December 2024, in r/wallstreetbets and five other stock forums. r/pennystocks is not
        included. Mentions collected by <a href="https://doi.org/10.5281/zenodo.22262036">Kevin Quiring</a> (
        <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>).
      </p>
    </section>
  );
}
