import { type ReactNode, useState } from "react";

const FBI = <a href="https://www.ic3.gov/PSA/2025/PSA250703">FBI warning</a>;
const FINRA = <a href="https://www.finra.org/investors/insights/pump-and-dump-scams">FINRA warning</a>;
const POSING = (
  <a href="https://www.finra.org/investors/insights/investment-group-imposter-scams">FINRA warning</a>
);

/** How the tip arrived says more than the chart. The first three are how the scams in the official warnings start. */
const WAYS: { way: string; stop: boolean; says: ReactNode }[] = [
  {
    way: "A group chat",
    stop: true,
    says: (
      <>
        This is how the scam usually runs. An ad or a stray text leads to a private chat, and the chat pushes
        one cheap stock for weeks. Some of the other members may be fake. Then the people running it sell. (
        {FBI})
      </>
    ),
  },
  {
    way: "A stranger who messaged me",
    stop: true,
    says: (
      <>
        A message sent to you “by accident” is a known way in. They get friendly first, and may let you win a
        little on a famous stock before they bring up this one. ({FINRA})
      </>
    ),
  },
  {
    way: "An ad or a video",
    stop: true,
    says: (
      <>
        The person in it may not be real. Scammers copy the names of actual advisers and use deepfake videos
        of them. ({POSING}) Look the name up on <a href="https://brokercheck.finra.org/">BrokerCheck</a> and
        call the number listed there, not the one they gave you.
      </>
    ),
  },
  {
    way: "A friend",
    stop: false,
    says: "Your friend probably means it. Ask where they heard it. If the answer is a chat, a stranger or an ad, that is where you heard it too.",
  },
  {
    way: "I found it myself",
    stop: false,
    says: "Ask why you saw it today. Lists of the day's biggest movers show a stock after it has jumped, not before.",
  },
];

export function Heard() {
  const [picked, setPicked] = useState<string>();
  const answer = WAYS.find(({ way }) => way === picked);
  return (
    <section className="heard" aria-labelledby="heard">
      <h2 id="heard">How did you hear about it?</h2>
      <div className="ways">
        {WAYS.map(({ way }) => (
          <button key={way} type="button" aria-pressed={way === picked} onClick={() => setPicked(way)}>
            {way}
          </button>
        ))}
      </div>
      <div role="status">
        {answer && <p>{answer.says}</p>}
        {answer?.stop && (
          <p>
            <strong>Stop if they</strong> tell you exactly when and at what price to buy, want a screenshot of
            your trade, suggest borrowing money, or promise to win back a loss if you send more. You can
            report them to the <a href="https://www.ic3.gov/">FBI</a>.
          </p>
        )}
      </div>
      <p className="quiet">
        Your answer stays on this page. It is not saved or sent, and it does not change the rating.
      </p>
    </section>
  );
}
