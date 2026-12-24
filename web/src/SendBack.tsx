import { useState } from "react";

const QUESTIONS =
  "When did you buy it, and for how much? Are you selling while I'm buying? Is anyone paying you to talk about it? What does the company actually sell?";

/** Four questions to put to whoever sent the tip. They are worth more than another chart. */
export function SendBack() {
  const [copied, setCopied] = useState(false);
  const copy = () =>
    navigator.clipboard.writeText(QUESTIONS).then(
      () => setCopied(true),
      () => setCopied(false),
    );
  return (
    <section className="send">
      <h2>Send this back to whoever told you</h2>
      <p className="ask">{QUESTIONS}</p>
      <button type="button" onClick={copy}>
        {copied ? "Copied" : "Copy the questions"}
      </button>
      <p>
        In 2014 the SEC charged three newsletter writers who told readers they “may” sell the penny stocks
        they were praising. It said they had always planned to, and that some of the time they already were.{" "}
        <a href="https://www.sec.gov/newsroom/press-releases/2014-256">Read about the case</a>
      </p>
      <ul>
        <li>
          <a href="https://www.sec.gov/tcr">Report a scam to the SEC</a>
        </li>
        <li>
          <a href="https://www.sec.gov/edgar/search/">Look up what a company has filed</a>
        </li>
        <li>
          <a href="https://www.investor.gov/protect-your-investments/fraud/types-fraud/microcap-fraud">
            How these scams work
          </a>
        </li>
      </ul>
    </section>
  );
}
