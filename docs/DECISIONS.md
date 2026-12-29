# Decisions

Why this project works the way it does, what else was considered, and where each choice is weak. Numbers are as of December 23, 2026.

## The short version

Penny stocks spike and then often crash. This project flags the spikes, records each alert before the outcome is known, and measures what happens over the next ten trading sessions.

- On the watchlist, 70% of alerts fell sharply, against 51% of ordinary days.
- Across the whole market the effect is smaller but still there: 37% against 21% for equally volatile stocks.
- A trained model picks better than the hand-written score: 63% against 38%.
- None of this has been shown to make money after costs.
- The model is now in a live test, with the pass rule fixed in advance.

## Study design

### 1. Record alerts before the outcome is known

**Choice.** The scoring rules, the alert threshold and the outcome rule were frozen on September 11, 2026. Alerts are timestamped when they are made.

**Why.** A backtest can be adjusted, even by accident, until it looks good. An alert logged before the next market open cannot be. All 110 alerts in the main result were logged in time.

**Weak spot.** The comparison with ordinary days was added later. The alerts were made in advance, but that comparison was not registered in advance.

### 2. One fixed rule for "fell sharply"

**Choice.** A stock fell sharply if, measured from the alert day's close, it was down more than 10% after one session, 15% after five or 20% after ten, closed more than 25% down at any point, or turned a gain above 5% at session five into a loss above 5% by session ten.

**Why.** One rule for alerts, ordinary days, the backtest and the model means every number can be compared.

**Weak spot.** Jumpy stocks trip this rule more often whatever the reason. That is why decisions 4 and 13 exist.

### 3. Say "price pattern", not "pump and dump"

**Choice.** Results describe price behaviour. Nothing here is called fraud or manipulation.

**Why.** Daily prices cannot show intent. A stock can spike on news and fall on a share offering without anyone manipulating it.

### 4. Compare against equally volatile stocks

**Choice.** Each market-wide alert is compared with ordinary days from the same month and the same tenth of prior volatility.

**Why.** A 37% rate means nothing without knowing what normal is. Matching on volatility removes the easiest explanation. Alerts still add 16 points, with a 95% interval of 14 to 17.

**Weak spot.** Matching covers month and volatility only. News, share offerings and company size could still explain part of the gap.

### 5. Do not treat repeat alerts as independent

**Choice.** Confidence intervals resample whole tickers or whole 20-session blocks. The market comparison and backtest use whichever is wider. The watchlist result resamples tickers, and the model results use blocks.

**Why.** Five alerts on one stock in two weeks are close to one event. Counting them as five makes a result look more certain than it is.

### 6. Recover missed days, but count them separately

**Choice.** The daily job goes back for sessions it missed, using the watchlist as it stood that day. Anything recorded after the next open is marked late and kept out of the main result.

**Why.** 14 of 72 sessions had no usable scan at the time. Nine were Fridays the computer was off, so the gaps were not random. Recovering them fills the record, and separating them keeps the "logged in advance" claim true.

## Data

### 7. Yahoo prices through yfinance

**Choice.** Free daily prices, with heavy checking.

**Why.** It costs nothing and covers thousands of small stocks.

**Weak spot.** It is unofficial and has real faults. It sometimes publishes a day with volume but no price, and it mishandles some stock splits. It also has little on companies that were delisted, so the market test covers only stocks still listed in late 2026. That probably understates how often prices collapse. A paid database that keeps delisted companies would fix this.

### 8. Repair broken splits, or cut the history

**Choice.** A price that triples or more overnight while volume *falls* is treated as a missed reverse split. If a recorded split explains the jump, earlier prices are corrected. If not, the history is cut there, so no return is measured across it.

**Why.** An unadjusted 1-for-50 split looks like a 4,900% gain. Real spikes come with a surge in volume, which is what separates the two. This found 65 breaks: 30 corrected and 35 cut. Ten-session gains above 900% dropped from 162 rows to 23.

**Weak spot.** Splits smaller than about 1-for-3 would slip through.

### 9. Judge price limits by what the stock traded at that day

**Choice.** The $5 limit uses the price on the day, not today's split-adjusted history.

**Why.** After a 1-for-20 reverse split, adjusted history shows a $0.40 stock as $8. Filtering on that would quietly remove the companies in the worst shape.

### 10. Missing is not zero

**Choice.** A failed download is stored as missing, never as "no activity".

**Why.** Zeros would make quiet days look real and the next normal day look unusual.

### 11. Use only sources that allow it

**Choice.** Bluesky, ApeWisdom's Reddit counts and Nasdaq's trading-halt feed, the last at its limit of one request a minute.

**Why.** StockTwits answers without a key, but its terms prohibit automated collection without written approval. Reddit requires approval, and FINRA's site terms restrict automated collection. Working code is not permission.

**Weak spot.** Bluesky is a small part of the conversation about these stocks. The social result does not cover Reddit threads, Discord or Telegram.

## Social tracker

### 12. Count accounts, and compare each stock with itself

**Choice.** Attention is the number of different accounts posting in a session, scored against that ticker's own last 20 sessions with a Gamma-Poisson model. Results are shown with and without automated accounts.

**Why.** One bot posting fifty times is not fifty people. Most of these stocks have zero posts on most days, where averages and z-scores break down. Seven automated accounts wrote 29% of the posts.

**Result.** Talk rises on the alert day (+0.71 accounts, interval +0.35 to +1.07), not in the five sessions before (−0.03, interval −0.14 to +0.09).

**Privacy.** Account names and post IDs are stored only as salted hashes, and the results page shows totals only.

## Model and backtest

### 13. Make the model beat a one-line rule

**Choice.** Every method gets the same number of picks each day. "Pick the most volatile stocks" is included as a competitor.

**Why.** Beating a weak baseline proves little. This comparison also exposed a problem with the original score:

| Method | Picks that fell sharply |
|---|---|
| Alert score | 38% |
| Most volatile stocks | 53% |
| Logistic regression | 62% |
| Gradient-boosted trees | 63% |

The hand-written score loses to plain volatility. The best model beats volatility by 10 points, with an interval of 9 to 12.

### 14. Train on the past, test on the future

**Choice.** Each quarter is predicted by a model trained only on earlier days. Training stops ten sessions before the test quarter starts.

**Why.** A random split would put neighbouring days, with overlapping outcomes, on both sides. The gap removes that overlap.

**Checks.** Deleting all later data changed none of the inputs for 642 stocks on a test day. Models trained on shuffled answers ranked no better than chance, with an average AUC near 0.49.

**Weak spot.** The same tickers appear in training and testing, at different times.

### 15. Simple models, never tuned

**Choice.** Logistic regression and gradient-boosted trees, with settings picked once before the first run.

**Why.** Tuning against test results is a common way to fool yourself. The two models score almost the same, which suggests the signal is in the inputs and not in a clever algorithm. A neural network would be harder to explain, with no sign that it is needed.

### 16. A small purpose-built backtest

**Choice.** About 100 lines, instead of vectorbt, backtesting.py or zipline.

**Why.** Those tools suit strategies that trade bar by bar. This question is simpler: enter after an alert, leave ten sessions later. Entry is at the next open, because the alert does not exist until after the close. Only one position per ticker is held at a time.

### 17. Report that it does not clearly make money

**Choice.** Show a range of trading costs and borrow fees, including the ones that lose.

**Why.** Most alerts fall, but the biggest 1% rose 218% on average. Shorting every alert averages +2.1% before costs, with an interval that includes zero, and +0.2% after 1% costs each way. The model's picks average +6.9% if shares are free to borrow and −5.0% at a 300% yearly fee.

**Weak spot.** There is no data on whether the shares could be borrowed, or at what price. The fees are examples.

### 18. Freeze the model and test it live

**Choice.** The model was frozen on December 23, 2026. It logs picks after each close and refuses to log once the next session opens. One verdict comes after 60 finished sessions. It passes only if its lead over the alert score has a 95% interval above zero.

**Why 60.** In past results, every 60-session stretch was long enough to show the lead. At 20 sessions, only 37% were.

**Why it can be checked.** Each entry contains a hash of the one before it, so an edited or deleted day is detected. The rules and the model's fingerprint are in [forward_test_registration.json](forward_test_registration.json), published before the first outcome was known.

**Proof of time.** Hashes stored on one computer only prove something to a person who already has an earlier one. So each entry's hash is also stamped in the Bitcoin blockchain (decision 47).

## Engineering

### 19. Keep one definition of each rule

**Choice.** The market-wide code is a fast rewrite of the study's scoring and outcome rules. Tests require both versions to give identical answers.

**Why.** Scoring millions of rows one ticker at a time is slow, but two versions of a rule can drift apart. In a check on real data, scores matched on all 34,668 ticker-days compared, and outcomes on all 432.

### 20. Protect the live study from new code

**Choice.** New steps run only after the day's alerts are saved, and a failure in them cannot stop the job. Successful records are never overwritten.

**Why.** The study's data was collected as it happened and cannot be collected again.

### 21. Plain files and one static page

**Choice.** SQLite, Parquet, CSV and JSON on disk, plus a results page that is a single HTML file. The discovery history is one compressed file per day, checked by hash.

**Why.** One person runs this. A server or cloud database would add upkeep without improving any result. The history used to be a single 181 MB file, rewritten on every change. Split by day it is 18 MB, and finished days are never written again.

### 22. Lock the software in Docker

**Choice.** Every package is pinned by version and hash, and a Docker image rebuilds the same setup anywhere. The full test suite also runs inside it.

**Why.** A frozen model is only frozen if the code around it is. The project used to borrow pandas and numpy from the computer's shared Python, so updating them for another project could have changed or stopped the live test. The model gives the same answers in the image as on the computer it was trained on.

### 23. Back up prices, not picks

**Choice.** After each close, a scheduled GitHub job encrypts and saves that session's prices. If the main computer was off, the next daily run logs the session from them.

**Why.** The original study missed 14 of 72 sessions this way. Saving prices is enough: the model is frozen, so the same prices always give the same picks. Only the first upload counts, so there is never a choice between copies. GitHub records the upload time, which is better evidence than this computer's clock.

**Why encrypted.** The repository is public and the prices may not be republished. The job only holds the public key, so there is no secret to leak.

**Its own limit is 85%.** The backup asks for every listed stock, and about 5% of the cheap ones have no price or too short a history on a good day. Before a saved copy is used, it is checked again against the live test's own list, at 90%.

**Weak spot.** GitHub can run scheduled jobs late, and pauses them after 60 days without repository activity. The backup uses the same Yahoo prices, so it does not help if Yahoo itself is down. It covers the live test only, not the original study.

### 24. Skip a session when an earlier day is missing

**Choice.** A session is logged only if at least 90% of the requested stocks have a price on every one of the last 22 sessions. On a normal day 99% do.

**Why.** On December 23, 2026, Yahoo had no prices for the day before, even for Apple. The first version checked only the newest day, so it would have ranked 4 stocks instead of about 770 and sealed that into the record. Testing the backup on real data exposed this minutes before the first live run.

**A second gap.** The next version compared each day with the other days, so it could not see stocks that never arrived. With only 10 of 100 stocks delivered every day, it reported 100%. An outside review found this before anything was logged. Coverage is now measured against the list that was asked for. This is a data check: the model, its features and the registered rules did not change.

**Weak spot.** Such a session is lost. It happened on 1 of the 55 evenings the original study had saved, and again on December 23, 2026, the live test's first evening. Yahoo had gaps all evening, GitHub started the two morning tries more than six hours late, and by then the next session had opened. The full prices were there, but logging them would have broken the rule.

### 25. Let any run finish the job

**Choice.** The cloud job does not assume it runs once a day, on time. Each run looks at what the last session still needs, does only that, and saves the result to a private repository.

**Why.** Free schedulers run late, run twice or skip a day. If running again is always safe, several cheap attempts a day replace one fragile one. Data stays private because the prices may not be republished; the code stays public.

**Why tries start before the close.** On the first evening, GitHub started both scheduled runs about four hours late, after the time when Yahoo often blanks the newest prices. Tries now begin at 17:33 UTC, so a late one still lands in time. A try that arrives while the market is open, or after the work is done, stops within seconds.

**Why one runs at 04:37 UTC.** The next night, the 08:37 and 11:37 tries started more than six hours late, after the market had opened, and that session was lost (decision 24). A try at 04:37 can be more than eight hours late and still finish before the open. It cannot help if Yahoo's prices are still incomplete when it runs.

**Why not a server.** A free server would need an account with a card, updates and monitoring. This job works for a few minutes a day.

**Weak spot.** The cloud and the main computer download prices separately, so small differences are possible. Both run side by side and are compared before the cloud takes over. Until then, the main computer's log is the official one.

### 26. A finished result must not disappear

**Choice.** The results page rebuilds outcomes from the newest saved prices, and fills any session that file lacks from older ones, put on the same price scale.

**Why.** It used to read only the newest file. When Yahoo dropped December 22, two finished alerts vanished and the reversal rate rose from 70% to 71% with no new information. Each file also covers only 100 days, so the study's first days had begun to drop out. The rebuilt numbers now match all 107 finished alerts in the study's own record.

**Weak spot.** A session that no saved file contains stays missing. It is never estimated.

### 27. A stock check that never says "safe"

**Choice.** Anyone can type in a ticker and see its warning signs, each with how often it was followed by a sharp fall. The best result is "no warning signs found".

**Why.** The project is meant to warn people, and a warning only helps before they buy. A count like "68% of similar stocks fell sharply, against 21% overall" is easier to judge than a score. Calling a stock safe would be a promise the data cannot keep: even in the lowest group, 7% fell sharply.

**How the signs were chosen.** Each one had to raise the rate of sharp falls in all five half-years tested. Light trading and a recent alert are often mentioned, but made little difference, so they are not shown. Being listed as not meeting exchange rules did matter: 50% fell sharply, against 29% of other stocks in the same months. That rests on 23 sessions, and the frozen model does not use it.

**Weak spot.** Prices arrive after the close, so a stock jumping today is not caught until tomorrow. Most stocks sold over the counter are not covered, and that is where many schemes happen.

### 28. A React page with no server behind it

**Choice.** The stock check is a React and TypeScript page. Python rates every stock once a day and saves the results as files, which the page reads.

**Why not Streamlit.** The first version used it, and it worked. But it took about 8 seconds to open and 2 to 3 for each lookup, and it allowed little control over the design. It is a good tool for a private dashboard, which is where it is still used. This page is for people who have never heard of the project.

**Why no server.** The rating uses finished trading days only, so it does not change until the next close. A server such as FastAPI would work out the same answer again for every visitor, and depend on Yahoo each time. Saved files are instant, and cannot fail when Yahoo does.

**Why counts.** "68 of 100" says how likely something is without asking anyone to interpret a score. A rating is never green, because finding no warning signs is not good news.

**Weak spot.** It is a second language to maintain. A stock missing from the daily list gets an explanation instead of a rating.

### 29. Remove what nobody uses

**Choice.** In December 2026 the whole project was reviewed for parts that no longer earn their place. Five old wrapper scripts and the first stock check page were removed.

**What it found.** Tests had been passing on features nobody used. The older social-evidence importer had never held a post, and the review forms and notes had never been filled in. The dashboard still said machine learning was "gated" while a model was in its live test. The new page crashed on a fresh copy of the project.

**Why it took so long.** Tests and code reviews ask whether code works, not whether anyone needs it. Most of the unused parts were on a cleanup list from December 22, but new features kept going first.

**What changed.** Before adding a feature, four questions: who will use it, what does it replace, does it work on a fresh copy, and does any page now say something untrue?

**Still to do.** The older importer and its dashboard tab stay until the watchlist study reaches 60 sessions, because the daily run that records the study still reads their files.

### 30. Test SEC filings before trusting them

**Choice.** Six filing signs were tested on 428,119 past days. The signs and the pass mark were committed before any filing was downloaded. Two passed and four did not.

The test uses only days when the price shows no warning sign, because that is where a filing could add something. Each filing counts from the session after its date. "Extra" compares similar days in the same month that the price-only model ranked about the same.

| Filing | Fell sharply | Other calm days | Extra, in points (99.2% interval) | Passed |
|---|---|---|---|---|
| Registered shares for sale (S-1, F-1), last 30 sessions | 28% | 12% | +12 (6 to 18) | Yes |
| Late financial report, last 30 sessions | 20% | 12% | +7 (3 to 12) | Yes |
| Three or more share sales in a year | 18% | 12% | +3 (0 to 5) | No, just missed |
| Resale by existing holders, last 10 sessions | 18% | 12% | +3 (-2 to 8) | No |
| New shares sold, last 10 sessions | 15% | 12% | 0 (-3 to 3) | No |
| Shelf registration, last 60 sessions | 15% | 12% | +1 (-1 to 4) | No |

**The surprise.** The expected answer was that a share sale warns of a fall. It adds nothing: on 67% of the days after a sale was filed, the price already showed a warning sign. The useful filing is the earlier one, where a company registers shares that may be sold later.

**What it does not mean.** The filing does not say a fall is about to happen. The extra risk is 12 points for the newest registrations and still 10 points when they are 90 to 150 sessions old, so the filing marks a risky kind of company, not a moment. That check was added after seeing the results.

**The model.** Adding all six signs did not help it. It picked exactly as many sharp falls as before, so filings are worth showing to a person but are not a reason to replace the model.

**Weak spot.** The signs rarely add something new, because the price usually warns too. In the December 23 ratings they applied to 4 of the 372 stocks rated "No warning signs found". Companies delisted before late 2026 are missing, and the result has not been confirmed on new days yet.

**A flaw found in time.** The first version compared days within tenths. A made-up sign that only marked jumpy stocks passed it, so the comparison was tightened before any filing was downloaded.

### 31. Give stocks with a filing their own numbers

**Choice.** The two filings that passed are on the stock check. A stock with one is compared only with past days that also had one, and its rating can go up because of it, never down. Decision 34 later added three signs from a stock's past, which are counted the same way.

**Why not just list the filing.** The model sees prices only. Among the stocks it rated calmest, 7% fell sharply, but 18% did when they had one of these filings. In the next group it was 16% and 25%. A headline of "7 of 100" above a filing warning would have been wrong.

**What it changed.** On December 21 prices, 43 of 771 rated stocks had such a filing, and 24 of them got a higher rating. No other stock changed. The live test is separate and still uses prices only.

**One request a day.** The SEC asks automated tools for a contact address. It is kept in one local file next to the workspace, so tests, which use temporary workspaces, cannot send anything. The day is marked as used before asking, so an error or a second run never asks again.

**A bug found by simulation.** Four months of pretend daily runs showed that filings from the last day of a quarter could go missing for a day while the page claimed to be up to date. The order was fixed, and the date shown now stops at any gap.

**Weak spot.** The counts come from the same days that were used to choose the two signs, so new days may look less clear.

### 32. Make the numbers look like pennies

*Replaced the next day by decision 33.*

**Choice.** The page showed 100 similar stocks as 100 pennies in a collector's folder. Every stock that fell sharply leaves an empty slot. The background is pink because penny stock prices were once printed on pink paper, known as the "pink sheets".

**Why.** The page used to show plain dots. Pennies carry the same count but also say what is at stake, and an empty slot reads as a loss without any explanation. The first screen now opens with the finding that matters most to someone chasing a jump: 71 of 100 stocks that had just doubled soon fell sharply.

**What was kept calm.** Only the folder is bold. "No warning signs found" is set much smaller than a warning and is never green, so it cannot pass for good news. Pennies fall once and then stay still, and not at all for people who ask their device for less motion. Text contrast was calculated for light and dark mode.

**Where the advice came from.** Public design guides on GitHub, mainly `taste-skill` and Anthropic's `frontend-design`. They were read, not installed: one of them runs its own script after every step. No code was copied from them.

**A bug this found.** Looking at real stocks showed chart labels cut off above $1,000. Prices that high are usually not real: a reverse split, when shares are merged, raises every older price on the chart. Labels now fit any price, and the chart says when its older prices were adjusted.

### 33. Say one thing, and mean it

**Choice.** The page now opens with "You are not early." across one thick line: the usual path of 222 penny stocks that doubled in six days. Handwritten notes mark where people hear about a stock and what came next. Below it is a game with pretend money. You buy real past doublings for $500 each, see what each did in two weeks, and are offered a chance to win it back.

**Why the pennies went.** They were a theme, not a point of view. The page was decorated to look like penny stocks, but it could have been about anything. The thing worth saying is that a stock you hear about because it doubled has already made its move. Everything on the page now serves that sentence.

**Why a game.** Reading that 75 of 100 were lower does not feel like anything. Losing pretend money, then seeing a button that says "Win it back", is closer to how the trap works. Walking away is always offered. Sometimes a buy wins, and the page shows that too, because those wins are what people tell their friends about.

**Why it looks like a road sign.** Black on yellow already means "careful" to everyone. The lettering is Overpass, which is based on the letters on U.S. highway signs. The page stays yellow whatever the rating, so a calm result cannot pass for a green light. Only the game is green.

**What is measured and what is our view.** The line, the counts and the trades are measured. That you hear about a stock at the top is our view, and the page says so. Lining up every stock on the day it had doubled also makes the peak look sharper than any one stock's. The fall after it is the finding.

**What the game assumes.** It buys at the close on the day a stock had doubled and sells ten trading days later, with no fees. Nobody can be sure of that price. Buying at the next morning's open instead gave nearly the same answer: 72 of 100 were lower.

**Two mistakes caught on the way.** An early sketch took prices from a table that skips days when a stock is above $5, which bent some of the lines. The code now uses full price histories, and stops if they disagree with the tested results. The same sketch also began with a flat line that was made up to look tidy. It now shows the 30 real days before.

**Weak spot.** The game needs single stocks' prices from Yahoo, which may not be shared. The public demo uses made-up trades, and without the file the page has no game.

### 34. Test what other tools show before adding it

**Choice.** Paid tools and regulators point at several things this page did not show: recent foreign listings, repeated reverse splits, long collapses, insider sales. Seven of them were turned into signs and tested on the same 428,119 past days as the filings. The signs and the pass mark were committed first. Three passed and are now on the page.

A calm day here has no warning sign of any kind on the page, because a new sign should add to what is already there. "Extra" compares similar days in the same month that the price-only model ranked about the same.

| Sign | Fell sharply | Other calm days | Extra, in points (99.3% interval) | Passed |
|---|---|---|---|---|
| Lost 90% or more in a year | 28% | 12% | +12 (6 to 19) | Yes |
| Started trading less than a year ago | 24% | 12% | +8 (4 to 13) | Yes |
| Doubled within days earlier in the past year | 19% | 11% | +5 (2 to 8) | Yes |
| Two or more reverse splits in two years | 24% | 12% | +10 (4 to 17) | No, too few stocks |
| New, and files as a foreign company | 24% | 12% | +8 (2 to 14) | No, too few stocks |
| Under $1 for a month | 18% | 12% | +1 (-3 to 4) | No, the model already sees it |
| An insider planned a sale (Form 144) | 12% | 12% | -1 (-3 to 1) | No |

**The two near misses.** The pass mark needs 30 stocks with the sign in every half-year. Repeated reverse splits had 24 in one of them, and foreign listings had 20. Both look bad, but the rule was written first and stays. New foreign companies did no worse than new companies in general.

**How they change a rating.** Each past day now counts how many warnings its stock had from its past or its filings: none, one, or two and more. Among the stocks the model rated calmest, 7% fell sharply overall, 14% with one such warning and 19% with two. In the next group it was 16%, 20% and 29%. Among the riskiest stocks the past adds nothing, so there the page keeps the overall count. A rating can go up because of these signs, never down.

**What it changed.** On December 24 prices, 62 of 763 rated stocks got a higher rating. Of the 406 that had shown no warning at all, 32 now show one. Four stocks with a filing went down a step, and that is a correction: their old count mixed in stocks that also had other warnings. Stocks with only a filing fell sharply 19.5% of the time in that group, the old count said 24.8%, and the new one says 19.7%.

**One definition.** The page and the test run the same code. On 4,148 real stocks across two dates, the page's method, which has only a year of prices, gave the same three signs as the full four-year history every time.

**Where the year comes from.** The live test downloads 140 days of prices, and changing that would change the test. So a year is kept in one local file that each daily run extends. When a reverse split changes a stock's whole history, the older prices are rescaled to match. A stock whose year is missing is shown as not checked, never as new.

**What was left out.** Short interest and borrow fees help people bet on a fall, which is not what this page is for, and the free data may not be reused. Over-the-counter promotion flags cover stocks this page does not rate.

**Weak spots.** As in decision 31, the counts come from the same days that chose the signs. Warnings are counted, not weighed: losing 90% in a year is the strongest, and a stock with only that one is understated by up to 8 points. The sign's own record is shown next to it. Cash running out and growing share counts, which the paid tools lead with, are still not covered.

### 35. Say when a stock cannot be sold

**Choice.** If trading in a stock is stopped, the page says so before anything else: who stopped it, since when, and that nobody can sell it on an exchange until it starts again.

**Why.** On December 24, 2026 the page described one stock as already up 791% while Nasdaq had stopped trading in it six days earlier. For someone who owns it, or is being told to buy it, nothing else matters as much. No test was needed, because this is a fact and not a prediction.

**What counts.** Only stops that can last, such as an SEC suspension or Nasdaq asking a company for more information, and only while no end is listed. Five-minute pauses are left out, because the price swing that caused them is already a sign.

**When it cannot be read.** The list is asked for once in each daily run and the page shows the time. If the request fails, the page says it was not checked. It never reuses an old list, because a stock may have started trading again.

**A bug real stocks showed.** Yahoo repeats the last price on days without a trade, so the chart claimed a closing price for a stock that had not traded for days. Days without a trade are now left off the chart.

**Weak spot.** A stop that begins after the daily run is missing until the next one.

### 36. Test what companies report about themselves

**Choice.** Four signs from company reports were tested on 391,406 past days, using the free files the SEC publishes each quarter. The signs, their limits and the pass mark were committed before the first download. Two passed.

A calm day here has no warning sign of any kind on the page, including the three from decision 34. "Extra" compares similar days in the same month that the price-only model ranked about the same.

| Sign in the latest report | Fell sharply | Other calm days | Extra, in points (98.75% interval) | Passed |
|---|---|---|---|---|
| At least half again as many shares as a year before | 15% | 10% | +3 (1 to 6) | Yes |
| Under six months of cash at the pace it was spending | 15% | 10% | +3 (0.5 to 5) | Yes |
| Owed more than it owned | 13% | 10% | +2 (-0.1 to 4) | No |
| No sales | 12% | 10% | 0 (-2 to 3) | No |

**Would it work in real life?** The first test assumed each number was known the day after it was filed. The SEC publishes the files once a quarter, so the page would learn them up to three months late. The whole test was repeated with that delay, and the same two signs passed by about the same margin.

**How strong they are.** Weaker than the signs from a stock's past. On calm days 10% fell sharply with neither sign, 13% with only the cash sign, 14% with only the share sign, and 22% with both. This split was looked at after the results, so it is a hint and not a finding.

**On the page.** Each sign is named with its own record and the date of the report. One of them alone barely changed how often stocks with the same estimate fell, so it does not raise the rating. Both together count as one more warning, as in decision 34. The counts there are now 14 of 100 with one warning and 22 with two among the calmest stocks, and 20 and 27 in the next group.

On December 24, 2026 this gave 69 of 758 rated stocks their first sign and raised 7 others by a level. It also moved 18 from "very high" to "high". Nothing about those stocks changed: the count for stocks like them went from 50.0% to 49.8% once days with both report signs were counted apart, and "very high" starts at 50%.

**One file a quarter.** The page asks the SEC for one file of about 100 MB, a week after each quarter ends, and keeps only the numbers it needs. If that fails it waits a week. This is on top of the one small request a day.

**What changed after the rules were written.** Banks, lenders and funds were left out of the cash sign, because their cash moves for other reasons. That came after the first results but before its own, and the sign passed both ways. Before any result, one source changed too: the files hold no share counts from the cover page. Growth now uses the average share count that each report states for its own period and for the year before. The limit stayed the same, and the change was committed before any result.

**Weak spots.** A tenth to a fifth of days have no recent number, and the page says so instead of counting them as fine. Companies delisted before late 2026 are missing, as in every test here.

### 37. Test with a real browser and with odd data

**Choice.** GitHub opens the built page in a real browser on every change, at computer and phone size and in both color versions. Playwright drives it, and axe-core checks that people with poor eyesight or screen readers can use it. Hypothesis tries four rules on made-up price histories with halts, missing days and splits that were recorded wrongly or not at all.

**Why.** The earlier page tests ran in an imitation browser that draws nothing, so cut-off or unreadable text could pass. The price tests used clean examples, but most real bugs here came from messy data.

**Testing the tests.** Faults were planted on purpose, and the first version missed three. The page clips what is too wide, so text ran off the edge unnoticed. Only one of the two color versions was checked. And a sign that peeked at later prices passed, because most made-up histories had too many gaps to reach that rule. All three are caught now, and a test fails if it hardly ever reaches its rule.

**Not a dependency.** Hypothesis is only needed for testing, so it stays out of the locked packages that the live study runs on.

### 38. Shorten long lists without hiding a warning

**Choice.** A stock can have nine signs. The three strongest stay large and the rest become one compact line each, always visible, with their own record. A "show more" button would have been shorter, but it would hide warnings from anyone who does not press it.

### 39. Ask who told you, instead of scoring social media

**Choice.** There is no social score. The page asks how the reader heard about the stock and answers with what the FBI and FINRA describe. It does not touch the rating.

**Why no score.** One sign was written down and then tested once: a day when unusually many different accounts posted about a stock, automated ones removed. Over 1,715 days on 33 stocks there were 28 such days, and only 4 on days the price looked calm. The extra risk beyond the model was +2 points, with an interval of -15 to +21. That is no answer either way, so a number on the page would be invented. Many tools count mentions, but a count alone does not say what follows.

**Why the question.** In the official warnings the scam starts with an ad or a stray message, moves to a private chat, and only then names a stock. No public data shows a private chat. The reader knows, so the page asks.

**What happens next.** The daily run now saves ApeWisdom's Reddit mention counts, because they cannot be fetched later. They cover far more stocks, so a real test becomes possible after some months. The counts are not shown, because the site states no terms for republishing them.

### 40. Publish the ratings, not the prices

**Choice.** The public version is a folder of plain files on GitHub Pages. It has the ratings, signs and past rates. It quotes no price, and the game uses made-up stocks. The chart is TradingView's own, which it lets websites embed with its logo.

**Why.** Yahoo's prices may not be republished. The first version looked for dollar amounts, and a review found that "43 cents", a bare number or a new field would slip past. So it now works the other way around. Every field and sentence must be on a list, every rate must be in the reference file, and company names come from the exchanges. Anything else stops the export. The one sign that quotes a price loses the price.

**Why a button for the chart.** Loading it tells TradingView the reader's IP address and the stock. The page says so and loads nothing from there until asked.

**How.** After the daily run, one computer replaces a branch that holds a single commit, so old ratings do not pile up and the main history stays clean. It is off until a switch file exists.

**Weak spot.** A new wording stops the daily update until it is added to the list, and the page keeps its last ratings meanwhile. A test covers every sentence the check can write, and the daily briefing says what happened. The page is only as fresh as that computer's last run. Ratings more than five days old carry a warning.

### 41. Buy no Reddit history, and save five feeds a day for free

**Choice.** Once a day a separate task saves ApeWisdom's counts for r/pennystocks, r/shortsqueeze, r/wallstreetbets, r/Daytrading and all of Reddit. No Reddit history was bought.

**Why.** Reddit's own data needs its approval. A paid source, AltIndex, sells daily Reddit counts back to 2021, so a test was written and committed first, and then five randomly picked stocks were tried for under a cent. One was not found. One had no counts for the summer of 2025, and one had only zeros. One had no counts before May 2026. The fifth had mostly zeros and ones. Nine days were missing from both of the longer histories. It names r/wallstreetbets, r/stocks and r/investing as sources, but not r/pennystocks. Buying the other 95 would not have given a fair answer, so the test was stopped before any count was compared with a price.

**When people post.** `lab talk` compares the exact times of the saved Bluesky posts with one-day jumps of 20% or more. Across 39 jumps on 23 stocks, someone had posted in the evening or night before 18% of them, and in the evening or night after 54% of them. Counting the session and night before against the night and session after, 0.67 more accounts posted afterwards for each jump (95% interval 0.18 to 1.25). So a first post about a jumping stock often shows up when the jump is already over.

That comparison leaves out posts made on the jump day itself, because daily prices cannot say whether those came before or after the move. Early-morning posts were split out after a first look showed they were mixed in with the night before. If they are all counted as before the jump, the difference is 0.36 and could be zero (-0.11 to 0.90). This describes Bluesky, on 23 stocks, and is not a warning sign.

**Weak spot.** ApeWisdom gives a count for the last 24 hours, not the time of each post, so Reddit can be compared with prices by day only. Most penny stocks get no mention there on a given day. A real test needs months of these counts.

### 42. Backtest Reddit talk on old data, and add no Reddit sign

**Choice.** Reddit talk stays off the rating. The finding about timing can be told, as history.

**Data.** A public table of stock mentions in six finance subreddits, with exact times and no post text ("Antikythera data release v1" by Kevin Quiring, CC BY 4.0, doi.org/10.5281/zenodo.22262036). It was built from an unofficial Reddit archive and does not include r/pennystocks. Matched with daily prices from July 2022 to December 2024, it covers 996 penny stocks. The rules were committed before any mention was compared with a price.

**When people talk.** There were 831 jumps of 20% or more in a day. For 41% of them, nobody named the stock in the ten sessions before or after. In the ten sessions before a jump, about 9% of the stocks were named on a given day. On the jump day it was 22%, and the day after 24%. So most of the talk starts with the jump, not before it.

**What follows.** After a day with unusually many people talking, 22% of stocks fell sharply, against 13% on other days and 16% after similar moves. That passed the rule written beforehand. A stricter comparison was then added. Against days with a similar estimate from a price model, the difference shrinks to 3.4 points (95% interval 0.7 to 6.3), and rises of 20% or more were also 3.7 points more common. On days when the price looked calm, talk added nothing: 0.3 points (-1.9 to 2.8).

**After a busy day, by the day and the hour.** These numbers were looked at after the test and only describe. For 586 first busy days, the middle stock was 0.5% lower the next day and 2.9% lower after ten sessions, against 0.9% lower on ordinary days. In that time 13% fell by 20% or more and 12% rose by as much. For 267 of them in 2024, hourly prices were matched to the moment a third account named the stock. Four hours later the middle change was zero. There was no quick crash.

**On the page.** The front page gives the timing in one short paragraph, with its source and what it leaves out.

**Why no sign.** Loud talk marks a stock that is about to move a lot, up or down, and the price already shows most of that. The other signs on the page had to add something on calm days, and this one does not.

**Weak spot.** Companies delisted before 2026 are missing, and those are often the worst cases. Large subreddits are not r/pennystocks. The stricter comparison was chosen after seeing the first result.

### 43. Put the delisted companies back, and check whether anything changes

**The problem.** Yahoo drops a company when it leaves the exchange. So every backtest here had only seen companies that survived until late 2026. This is called survivorship bias, and it usually makes results look better than they were.

**What was done.** The SEC's delisting notices since June 2024 name 1,464 companies that had filed reports, leaving out shell companies. The cover pages of their reports gave a stock symbol for 1,405 of them. Alpaca's free data has prices for 99% of the ones asked for. After removing companies Yahoo still has under another symbol, 353 were penny stocks at some point. 140 of them were last seen under $1. The rules were committed before any result was seen, and the same tests were run again, unchanged.

**Two checks came first.** For 117 stocks that both sources have, Yahoo and Alpaca gave the same answer to "did it fall sharply" on 99.85% of days. After the run, 300 random outcomes were worked out again from the raw files, and all matched.

| | Before | With delisted companies |
|---|---|---|
| Stocks | 2,133 | 2,469 |
| Fell sharply, all days | 19.7% | 20.0% |
| Fell sharply after an alert | 36.6% | 37.5% |
| Alert against similar days | +15.6 points | +16.0 points |
| The model's picks that fell sharply | 63.4% | 64.7% |
| Lower ten sessions after doubling | 75 of 100 | 75 of 100 |

**What it means.** The results did not depend on the missing companies. All seven signs from filings, past and reports that the page shows still pass. The delisted companies did fall more often (23.4% of days, against 19.7%), and the model gave them higher estimates without knowing they would be delisted. But they are 8% of the days, so the average moves little.

**What did not change.** Two signs that failed before now pass: repeated share sales, and owing more than the company owns. They stay off the page, because the rule written beforehand says this is a check and not a second chance. The frozen live model was not touched.

**Two mistakes in the data, found before the results.** The first way of spotting renamed companies missed many, because dividends and splits change old prices. And after trading stops, Alpaca repeats the last price with no volume, which would have looked like a calm stock.

**Weak spot.** The last ten sessions before trading stopped have no outcome, and these are often the worst. Depending on how they went, the overall rate is between 19.9% and 20.1%. 59 companies had no usable symbol. Prices after a stock leaves the exchange are not included.

### 44. Make the video feel like the trap

**Choice.** A 51-second video that starts as a loud ad for a hot stock. A road sign stops it just before "Buy", and a pen-drawn person then walks the real line of 222 stocks that doubled. The README opens with a short silent loop of that walk.

**Why.** People tune out warnings about scams. Seeing the offer first, and then where you were standing when you heard it, makes the same point as the game on the page. A tour of the features would not.

**How it is made.** Code in `video/` draws every frame and makes every sound, so nothing needs a license. The line and the counts are read from the same file as the demo page. The screens are captures of that page.

**What is made up.** The stock, the five trades and the people in the chat. The video labels the stock and the trades. The trades were picked to show four losses and one win. The count that follows, 83 of 100 runs, is from real stocks.

**Weak spot.** Nobody outside the project has watched it yet. The page's screens have to be captured again when the page changes. Finished frames and sound were checked by measuring them, not by ear.

### 45. Test the warnings on stocks from $5 to $20

**The problem.** In December 2026 the SEC accused 17 people of pushing ten small stocks in WhatsApp groups. The complaint gives dates. Most of the stocks collapsed from more than $5, where the stock check gives no rating.

**What was done.** The same signs and the same model recipe were tested on 673,885 days of 3,168 stocks that cost $5 to $20, with delisted companies included. The rules were committed before any result was seen. The ten stocks were left out of every count.

| | Result | Passed |
|---|---|---|
| Fell sharply, all days | 8.8% | |
| Up 30 to 50% in six days | 28.1% | yes |
| Doubled in six days | 65.5% | yes |
| All other price signs | 2.1 to 5.5 times as often as usual | yes |
| The model's picks that fell sharply | 51.3%, against 43.8% for the jumpiest stocks | yes |
| First traded less than a year ago, calm price | 12.7% against 6.4% | yes |
| Doubled in the past year, calm price | 19.6% against 6.2% | yes |
| Lost 90% in a year, calm price | 31.5% against 6.7%, but too few stocks | no |
| New and up by half, made from the ten stocks | 4.2% lost half, against 0.2%, but too few stocks and none in one half-year | no |

**What it means.** The price signs and the model work above $5 too. Sharp falls are less than half as common there, so those stocks need their own model and their own rates. The rates for stocks at $5 or less must not be shown for them.

**What it does not do.** It does not catch the pumps the SEC described. The day before the collapse, the model gave CUPR 10% and VNTG 23%. Only UFG was high, at 48%, and it had already begun to fall. On their last day, four of the six that cost more than $5 showed no price sign at all. What the page could have said about all six is that the stock is new. A low number must never be worded as safe.

**Checks.** 400 random outcomes were worked out again from the raw prices, and none disagreed (one could not be compared). With outcomes shuffled within each day, days with an estimate of 50% or more fell 9.6% of the time, about the usual rate, instead of 63%.

**Weak spot.** SEC filings and company reports were not tested above $5. The SEC's list is ten stocks, seven collapses or trading stops fall inside the saved prices, and these are allegations. The $20 limit was a choice. Two of the ten collapsed from more than that.

### 46. Rate stocks from $5 to $20, with their own model and counts

**Choice.** The page now rates stocks up to $20. Those above $5 use a second model, trained only on them, and rates counted only on them. The frozen live model still rates stocks at $5 or less and nothing about its test changed. Its picks are saved first. The extra prices are downloaded after that, and if the download fails, the other ratings still go out.

**Why not one model.** Sharp falls follow 9% of days above $5, against 21% at $5 or less. One set of numbers would be wrong for one of the two groups. The safety filter for the public page refuses a stock that quotes the other group's rates.

**What is left out above $5.** Filings, company reports, the exchange's list of rule breakers and "lost 90% in a year" are not used there, because they were not tested or did not pass. Stocks that normally move less than 1% a day get no rating, because they were not part of the test.

**A low number is not good news.** The model gave CUPR 10% the day before it collapsed. So every new stock above $5 comes with a caution about the SEC's case. Unless the rating is high, the headline warns about the stock being new and does not lead with the count.

**Weak spot.** The second model has no live test. Its numbers come from past days it had not seen. The caution is a judgment based on six stocks, not a measured rate.

### 47. Stamp the live test's picks in public, every day

**Choice.** After each session is logged, its fingerprint goes to two OpenTimestamps calendars. They put it in a Bitcoin block within hours. The first one, for December 24, 2026, is in blocks 981628 and 981632, more than two days before the next open.

**Why.** The log already showed if an entry was changed later. It could not show when an entry was made, because that rested on this computer's clock. Now anyone given the log and the proofs can check both without trusting the author.

**Why this service.** It is free, needs no account, and receives only a fingerprint. A commit on GitHub would be simpler, but the date inside a commit can be set by hand.

**If it fails.** The picks are saved first, so nothing is lost. A missing stamp is tried again on the next run. One made after the next open is counted as too late.

**Weak spot.** A stamp shows that the picks existed by a certain time. It does not show that no second log was kept. The rules and the model's fingerprint, published before the first pick, are what rule that out.

### 48. Jobs that start together take turns

**The problem.** On December 25, 2026 the computer woke up late and Windows started the daily run, discovery and the weekly review in the same second. They share a lock, and the daily run stopped at once instead of waiting. It was a holiday, so nothing was missed. On a trading day it could have cost a session.

**Choice.** A job now waits up to a minute for the lock. Every job holds it only while saving. A lock left behind by a crash is still reported.

### 49. Test the warnings on quiet stocks that suddenly take off

**The problem.** The stock check gives no rating to a stock that trades under $250,000 on a typical day. On December 29, 2026 it was tried on 59 stocks that had just lost half their value in one day. 33 had no rating the evening before, 28 of them for this reason. FAMI had risen 492% that day, and the page would have said it can't rate it.

**What was done.** The same model recipe, trained only on days the page already rates, was tried on days when such a stock traded at least $250,000. There were 73,844 at $5 or less and 20,728 from $5 to $20. The rules were committed before any outcome was counted. Days after October 2026 were left out, because the crashes that raised the question had already been seen.

| | $5 or less | $5 to $20 |
|---|---|---|
| Fell sharply, these days | 32.1% | 19.0% |
| Fell sharply, days already rated | 19.1% | 8.5% |
| The model's picks that fell sharply | 56.8% | 58.4% |
| The jumpiest stocks | 50.9% | 52.0% |
| The four levels, lowest to highest | 14, 30, 44, 64% | 9, 30, 42, 72% |
| Passed | yes | yes |

Most price signs passed too. Volume at 5 times normal and a 30% loss in a month did not, in either range. A 50% loss in a month did not above $5, with too few stocks.

**What it means.** These days can be rated, and they are riskier than the days the page rates now. The estimates run a little low here, so the page must show rates counted on these days, not the ones it has.

**Checks.** 400 random outcomes were worked out again from the raw prices and all agreed. With outcomes shuffled within each day, the highest level fell about as often as usual.

**Weak spot.** The model leans on how jumpy a stock was before. A calm stock that jumps can get a low estimate: XHG rose 147% in a day, got 8%, and fell 63% the next day. Among days with a jump of 20% or more, few got an estimate under 20%, but 41% of those at $5 or less and 32% of those above fell sharply. The page must not show a reassuring number after a jump.

**Still missing.** Of the 33 unrated crashes, 15 would now get a rating, and 14 of those would be raised risk or more. Of the other 18, 13 did not trade $250,000 the day before, 2 cost more than $20 and 3 were too new. They stay unrated.

### 50. Rate quiet stocks on the day they get busy

**Choice.** A stock that normally trades under $250,000 a day is now rated on a day it trades more. It uses the models the page already has, but every number it quotes was counted on such days only: 41,169 days at $5 or less and 11,038 above. Those are the days from decision 49 that no model had been trained before, so the first months are not in them.

**After a jump.** If the stock also rose 20% or more, the page uses counts from such jumps, whenever that number is higher. The lowest possible number is then 41 of 100 at $5 or less, and 32 above. In a test with XHG's situation, a calm stock that doubles and an estimate of 5%, the page says "High risk" and 41 of 100. Without this it would have said 7.

**Stocks that were already rated do not need this.** After such a jump, stocks at $5 or less with an estimate of 10 to 20% fell sharply 22% of the time, and above $5 it was 18%. The low number was about right there.

**Signs that were not tested here** are named without a number. That covers its SEC filings, its reports and its past, and the price signs that failed. None of them raises the rating.

**Small repairs from the same review.**
- The front page listed the riskiest stocks, and all had already crashed. It now lists the riskiest of those that went up lately, if at least 50 of 100 like them fell. Someone about to buy is looking at those.
- "Lost 100% of its value" was rounding. It now says "more than 99%".
- On phones, two arrows on the front page crossed. An arrow can no longer cross another one or run through words.

## Hard questions

**Does it still look for pumps?**
Not directly. It predicts sharp drops, and most of the model's picks were not rising: 56% fell on the day they were picked. There is no list of confirmed pumps long enough to train on. The SEC named ten in December 2026, and the model gave low numbers to most of those it could rate (decision 45). As a check, stocks already up 30% in five days fell sharply 46% of the time, against 21% overall, and the model's lead over volatility was the same 2 points there as on all stocks, comparing the top third of each ranking. That check was made after seeing the data, so it is a hint, not a result.

**Isn't 70% just because you picked wild stocks?**
Partly. Ordinary days on the same stocks fall sharply 51% of the time, so the fair number is the 18-point gap, with an interval of 8 to 28. Across the whole market the rate is 37%.

**Why is the alert threshold 50?**
The points and the cutoff are hand-set, not fitted. They were frozen so they could be tested honestly. The test shows they are not very good: stocks scoring 1 to 20 fell sharply 32% of the time, and those scoring 21 to 50 only 28%, so a higher score does not always mean more risk.

**Did the model just learn volatility?**
Much of it, yes. Volatility alone reaches 53%. The model's extra 10 points are what it adds beyond that.

**Could you trade this?**
Not based on this evidence. A few huge spikes erase most of the gain from shorting, and there is no borrow data.

**What happens if your computer is off?**
A second machine has already saved that day's prices, before the next open. The next run turns them into the same picks. If both fail, the session is missed and stays missed.

**What is the biggest flaw?**
It used to be that the market history left out delisted companies. Putting 353 of them back changed the results by about a point (decision 43). What remains is that the past was already known when the project was designed. Only the live test can settle that, and it needs months.

**What would you do differently?**
Register the ordinary-day and volatility comparisons on day one, and run the collector somewhere that is always on.

**What if the live test fails?**
It gets reported. The rule was written down first so that either answer means something.
