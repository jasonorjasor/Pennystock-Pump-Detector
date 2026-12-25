import { useEffect, useRef, useState } from "react";

const SCRIPT = "https://s3.tradingview.com/external-embedding/embed-widget-symbol-overview.js";

/** TradingView's own chart, exactly as it offers it to websites. Its logo has to stay. */
function Embed({ symbol }: { symbol: string }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const holder = box.current;
    if (!holder) return;
    const dark = window.matchMedia?.("(prefers-color-scheme: dark)").matches ?? false;
    const ink = dark ? "#ffc700" : "#111111";
    const script = document.createElement("script");
    script.src = SCRIPT;
    script.async = true;
    script.text = JSON.stringify({
      symbols: [[`${symbol}|3M`]],
      dateRanges: ["3m|1D", "12m|1D"],
      chartOnly: true,
      chartType: "line",
      width: "100%",
      height: holder.clientHeight,
      locale: "en",
      colorTheme: dark ? "dark" : "light",
      isTransparent: true,
      fontColor: ink,
      gridLineColor: "rgba(0, 0, 0, 0)",
      lineWidth: 3,
      color: ink,
      colorUp: ink,
      colorDown: ink,
    });
    const inside = document.createElement("div");
    inside.className = "tradingview-widget-container__widget";
    holder.replaceChildren(inside, script);
    return () => holder.replaceChildren();
  }, [symbol]);
  return <div ref={box} className="tradingview-widget-container" />;
}

/** The published page may not show our prices, so the reader can ask TradingView for its chart. */
export function Outside({ ticker, exchange, merged }: { ticker: string; exchange: string; merged: boolean }) {
  // Kept while the reader looks up other stocks, so they are asked once.
  const [shown, setShown] = useState(false);
  return (
    <div className="outside">
      {shown ? (
        <>
          <Embed symbol={`${exchange}:${ticker}`} />
          <p>
            Chart by <a href={`https://www.tradingview.com/symbols/${exchange}-${ticker}/`}>TradingView</a>.
            It can be newer than the rating.
            {merged &&
              " Older prices are adjusted for a reverse split, when shares were merged together. People paid less than this at the time."}
          </p>
        </>
      ) : (
        <>
          <button type="button" onClick={() => setShown(true)}>
            Show the price chart
          </button>
          <p>It comes from TradingView, which will see your IP address and which stock you looked up.</p>
        </>
      )}
    </div>
  );
}
