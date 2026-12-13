# Levaintron — YouTube Part 1 Narration Script

**Working title:** "I taught a neural net to order bread. Part 1: the problem, and the plan."
**Target length:** 11–13 minutes spoken (~1,700 words at a relaxed pace).
**Format:** talking-head + screen capture. `[SCREEN]` = what's on screen, `[B-ROLL]` = cutaway.
Everything shown is the `Levaintron-V4-Decision-Engine` demo build: fictional chain, fictional store, fictional SKU.

---

## 0. Cold open (0:00–0:40)

`[SCREEN: the mock ordering hub grid, headless-Chrome cursor typing "36" into an ADJ cell, then the green submit FAB, then the confirm dialog closing on its own]`

That's not me. Nobody's touching the keyboard.

That's a neural network deciding how much rye bread a grocery store needs next Tuesday, and then a robot browser logging into an ordering portal and typing the number in for me. It does this every single day at three in the morning while I'm asleep.

This series is how I built it. Not a toy. The actual code that runs unattended in production, with the names filed off. And in Part 1, we're going to talk about the problem, because the problem is the whole reason the architecture looks the way it does.

`[TITLE CARD: Levaintron — Part 1]`

---

## 1. The job (0:40–2:30)

`[B-ROLL: bread trays, a delivery van, a store back room at dawn]`

Quick background. I run a bread route. Direct store delivery. I bring bread to grocery stores, I stock the shelf, and here's the part people don't know: I'm the one who decides how much to order for each store. Every product, every delivery day.

And bread is a brutal product to order. It has a shelf life of about sixteen days from the bakery. Order too much, it expires on the shelf and comes back as a return, and returns come out of my pocket. Order too little, the shelf is empty on Saturday morning and I've lost the sale, and the store manager is not happy.

So every day, for something like seventeen products, I'm doing this mental math. How much is on the shelf? How much is already in the pipeline from orders I placed earlier this week? What day is it, because Saturday sells different from Tuesday? Is it summer, because rye sells slower when it's barbecue season? What's my return rate been lately?

`[SCREEN: the mock hub, scrolled through a multi-product grid]`

And then I open the vendor's ordering portal, which looks something like this, and I type numbers into a grid. This is a mock-up I built, we'll get to why. The real one is an Angular web app run by the bakery. And here's the thing about it:

**There is no API.**

No REST endpoint. No CSV export. No EDI feed at my account tier. If I want to read what's on order, I read it off the screen. If I want to place an order, I type it into a form field like a human.

That one fact is going to explain about half the code you're going to see in this series.

---

## 2. Why a neural net and not a spreadsheet (2:30–4:30)

`[SCREEN: a whiteboard or slide with the eight inputs listed]`

So the obvious first question. Why machine learning? Why not a formula in a spreadsheet?

I tried the formula. The problem is that the inputs interact. Stock level matters, but it matters differently on a Friday than a Monday. Pipeline matters, but it matters differently when returns have been high. The rule kept growing if-statements until I couldn't reason about it anymore.

So instead I built a small multilayer perceptron. An MLP. It is deliberately tiny. Eight inputs, three hidden layers of 128, 64, and 32 neurons, and a softmax over five output classes.

The eight inputs, for the rye product we'll be using through this series:

1. Current inventory on the shelf.
2. Day of the week.
3. Expected daily sales from the forecast.
4. Actual recent sales rate, so it can tell when reality is drifting from the forecast.
5. The seasonal multiplier for the month.
6. Whether it's a holiday.
7. Pipeline incoming. Bread that's already ordered but hasn't landed yet.
8. The recent return rate.

And the output isn't "order 23 loaves." Bread comes in trays. This product has a tray factor of nine, so the network picks one of five classes: zero, nine, eighteen, twenty-seven, or thirty-six. That's it. A classification problem, not a regression. That choice alone made the whole thing more stable, and I'll show you why when we train it.

`[SCREEN: terminal, dry-run output showing "ORDER 36 (confidence 0.8x)" for a few dates]`

The other wrinkle: this rye has a seven-day lead time. I'm not ordering for tomorrow, I'm ordering for next week. So the model doesn't run once. It runs once per adjustable delivery date, each time projecting what the shelf will look like when that delivery lands.

---

## 3. The architectural law (4:30–6:30)

`[SCREEN: a three-box diagram: BRAIN — WIRE — HANDS]`

Now here's the design decision I'm proudest of, and it's not the neural net.

The system has three parts.

**The brain.** That's the MLP inventory bridge. It talks to the database, builds those eight features, runs the model, and returns a decision. It contains zero browser automation. It doesn't know the ordering portal exists.

**The hands and eyes.** That's the Selenium tool. It's the only code in the whole system that touches the outside world. It reads the grid, it types into cells, it clicks submit. It contains zero database access and zero forecasting. It doesn't know what a neural network is.

**The wire.** That's the pipeline runner. It's the only file that imports both. Everything that crosses between the brain and the hands is a plain Python dictionary.

The law is: *the brain never touches the world, and the suit never makes a decision.*

Why does that matter? Because the portal is a moving target owned by someone else. They rename a CSS class, they restructure a dialog, they change the word "Filter" to "Filter / Search." When that happens, exactly one file breaks, and it's not the one with the model in it. And when I retrain the model, exactly one file changes, and it's not the one with two thousand lines of DOM selectors.

`[SCREEN: the docs page, "2,643 lines. Two classes. One job."]`

And yes, the Selenium tool is 2,643 lines long. That sounds insane for "read a grid and type a number." It isn't, and Part 4 is going to be entirely about why. Short version: it runs at 3 AM with nobody watching, and real bread is on the other end of every write. So nothing in that file is allowed to return `True` because it *tried* something. Every write is read back and verified. Every submit is confirmed through two dialogs. When it breaks, it tells you *which* thing broke, not "timeout."

---

## 4. The inventory trick: every loaf is a token (6:30–8:00)

`[SCREEN: a Postgres table, product_tokens, rows with arrival_date, expiration_date, status]`

Here's a problem I didn't expect. The model needs to know how much bread is on the shelf. But the portal doesn't tell me that. It tells me what's on order. Nobody counts the shelf every day.

So the database doesn't store "inventory: 30." It stores thirty rows. One per loaf. Each token has an arrival date, an expiry date sixteen days later, and a status. When a delivery lands, the runner mints tokens. When a return gets processed, tokens get marked returned.

And sales? Sales get estimated at runtime, first-in-first-out. Oldest bread sells first, at the forecast rate for each day. The bridge walks the tokens and figures out what should still be there. That estimate is never written back to the database, because the sales log and returns log are ground truth and I don't want estimates contaminating them.

This is the part where the whole thing went from "cute" to "actually correct." In production the FIFO estimate came in at 59 loaves against a physical count of 57.

`[SCREEN: the dashboard, token summary card: in_stock, sold, returned, expired, cancelled]`

---

## 5. Why I built a fake ordering portal (8:00–9:30)

`[SCREEN: the mock hub's index.html, side-by-side with its README selector table]`

So you're watching this and you've noticed the portal on screen says "Bread Store Demo" and the store is a fictional market. Let me be straight about why.

I can't film the real portal. It's got real store numbers, real order volumes that belong to real businesses, and a bot-check that I'm not going to demonstrate bypassing on YouTube. That's not the point of this series.

So I built a prop. It's a local web app that reproduces the *exact* DOM the real scraper depends on. Same form control names, same CSS classes on the cells, same "tear the grid down, show a spinner, rebuild it" behaviour when you switch stores. Same sticky week selector. Same submit button, same review popup, same confirm dialog.

The important word is *unmodified*. The Selenium tool that drives this prop is byte-for-byte the production tool. The only thing that changes is one URL pointing at localhost. If the prop didn't match the real thing, the tool wouldn't work against it, and that's the proof it's faithful.

It even has a noon capture. At twelve o'clock, uncommitted cells lock, just like the real one, because the real vendor's own bot sweeps the orders at noon. Which, by the way, is why my daemon runs at 11:30.

---

## 6. The build plan for this series (9:30–11:00)

`[SCREEN: numbered list, one line per episode]`

Here's the order we're going to build it in, and it's roughly the order I actually built it, minus the mistakes.

**Part 2 — The mock portal.** We'll build the fake ordering hub first, because you can't test hands without something to touch. Static HTML, a tiny Python server, a Postgres table for cell state.

**Part 3 — The database and the token model.** Postgres, the products table, the token table, minting tokens on delivery, expiring them, the FIFO sales estimate.

**Part 4 — The hands.** The Selenium tool. Bootstrapping Chrome, reading the grid, week navigation, verified writes, the triple-confirmed submit. This is the long one.

**Part 5 — Teaching the brain.** The data generator, which is a simulator that plays out thousands of weeks of fake shelf life and labels the right decision. Then training the MLP in PyTorch, and why five classes beat a regression.

**Part 6 — The bridge.** Building the eight features from live data, the seasonal and day-of-week multipliers, running the model once per delivery date, and the guardrails that override it when it's about to do something dumb.

**Part 7 — The wire and the daemon.** The pipeline runner that connects everything, the systemd service that fires at 3 AM, and the email it sends me with every decision it made.

**Part 8 — The dashboard.** A React front end to watch all of it, with a big red button that runs the pipeline on demand.

---

## 7. The payoff (11:00–12:00)

`[SCREEN: dashboard on the left, mock hub on the right. Click "Run Pipeline". Live output streams. The mock hub's terminal logs POST /api/draft, POST /api/submit. The grid cells fill with 36s.]`

So that you know where this ends up, here's the finished thing.

I click Run. The dashboard spawns the runner. The runner starts a headless browser, navigates to the portal, switches to the store, filters to the product. It reads fourteen date columns and figures out which ones are still adjustable. It syncs the token inventory. Then, for each open date, it builds the eight features, runs the model, and gets a class.

Then it types the number in. Reads it back. Retries if the portal dropped it. Clicks submit, confirms twice, re-reads the grid to make sure what it wrote is what stuck. Logs the decision. Emails me a summary.

Total wall time: about two minutes. And I was asleep.

---

## 8. Outro (12:00–12:30)

`[SCREEN: talking head]`

That's Part 1. The problem is: perishable product, no API, a portal that changes without warning, and real money on every wrong number. The answer is: a small classifier that only decides, a big careful tool that only acts, and one thin wire between them.

Next episode we build the fake portal, because it turns out the best way to build a robot is to first build the thing it's going to poke.

The repo's linked below. Everything in it is fictional data and a real pipeline. See you in Part 2.

`[END CARD]`

---

## Production notes (not narrated)

- All on-screen identities are demo: chain "Bread Store Demo", stores 70012004 / 70012002, SKU 500107 "Demo 500g Rye Bread", database `levaintron_demo`, mock hub on port 8099, dashboard on port 5001.
- For the §7 payoff shot, refresh the demo tokens first (`demo_data/` refresh script) so the run doesn't max every slot at 36 from stale inventory. Or keep it and narrate "it's restocking from empty," which is also true.
- Use `run_demo.py` with a visible window (not headless) for the cold open so the cursor is on screen.
- The "59 vs 57" number in §4 is a real production measurement; keep it, it's the credibility beat.
- Keep the noon-capture / 11:30 remark; it's a nice reveal that the schedule was reverse-engineered from the vendor's own bot.
