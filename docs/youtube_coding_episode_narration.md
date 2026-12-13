# "ML + Selenium: teaching a neural net to drive a web portal" — Coding-channel narration script

**Persona:** a developer on a coding channel. Not a route operator. The bread is just the example domain.
**Premise:** "I have a third-party ordering portal with no API. Can I use machine learning to decide *what* to order, and Selenium to actually *do* it?"
**Target length:** 18–22 minutes. Code-on-screen tutorial with live runs.
**Cues:** `[SCREEN]` = what's on screen. `[CODE]` = the snippet shown, typed or revealed. `[RUN]` = execute live.
Everything shown is the `Levaintron-V4-Decision-Engine` demo repo: a fictional chain, a fictional store 70012004, a fictional SKU 500107, and a local mock portal on port 8099.

---

## 0. Cold open (0:00–0:45)

`[SCREEN: split. Left: terminal streaming pipeline log lines. Right: the mock portal; cells filling with numbers on their own, then a submit dialog closing itself.]`

Nobody is touching that browser. A neural network is deciding what to order, and Selenium is typing it into a web portal, clicking submit, and confirming the dialog.

Here's the setup. Say you've got a vendor portal you have to fill in every day. It's an Angular app. There's no API. No CSV export. The DOM is the API. And the decision about *what* to type isn't a simple rule, it depends on a dozen interacting inputs.

So the question for this video is: can I put a small ML model in front of a browser automation tool and let the pair run unattended? Spoiler, yes. And by the end you'll have seen every piece: the model, the training data, the Selenium tool, and the ten lines of glue between them.

`[TITLE CARD]`

---

## 1. The problem, as a developer sees it (0:45–2:30)

`[SCREEN: the mock portal grid, scrolled to show several products and 14 date columns]`

Let me show you the target. This is a mock I built. The real one is a third-party portal and I'm not going to film it, but this reproduces its DOM one for one, and you'll see why that matters in a minute.

Each row is a product. Each column is a delivery date. Every cell has four numbers: standing order, adjustment, final order, and a projected figure. The only cell I'm allowed to edit is the adjustment, and only on dates that haven't locked yet. When I change one, a counter lights up at the bottom, and I go through a review popup and a confirm dialog before anything is saved.

So there are two problems here, and they're completely different kinds of problem.

**Problem one is a decision problem.** Given current stock, what's on order, what day it is, what season it is, how much is coming back as returns: how many should I put in this cell? That's the ML part.

**Problem two is an interaction problem.** Given a number, get it into that cell in a browser, reliably, with nobody watching. That's the Selenium part.

The whole architecture of this project comes from refusing to let those two problems touch each other. Hold that thought.

---

## 2. Setting up (2:30–3:30)

`[SCREEN: terminal]`

Python 3.11, a venv, and three dependencies that matter: torch, selenium, and psycopg for Postgres. Chrome and chromedriver installed. Selenium 4 manages the driver binary for you, so that part's easy.

`[CODE]`
```bash
python -m venv levaintron && source levaintron/bin/activate
pip install torch selenium psycopg2-binary
python demo/mock-ordering-hub/serve.py     # the fake portal, http://127.0.0.1:8099
```

`[RUN: serve.py starts, prints its URL]`

That last line is the mock portal. It's a static page plus a tiny Python server that holds cell state in a Postgres table. We'll come back to it when we're testing Selenium.

---

## 3. The model: why a classifier, not a regressor (3:30–6:00)

`[SCREEN: editor, mlp_model.py]`

Let's start with the brain, because it's smaller than you think.

I'm not predicting "order 23 units." The product ships in trays of nine, so the only legal answers are zero, nine, eighteen, twenty-seven, or thirty-six. Five classes. That turns a regression problem into a classification problem, and classification is dramatically more stable to train on noisy simulated data. The network can't output "21.7" and leave me to round it.

Here's the entire model.

`[CODE]`
```python
class BreadMLP(nn.Module):
    def __init__(self, input_size=8, hidden_sizes=None, num_classes=5, dropout=0.2):
        super().__init__()
        hidden_sizes = hidden_sizes or [128, 64, 32]
        layers, prev = [], input_size
        for i, h in enumerate(hidden_sizes):
            layers += [nn.Linear(prev, h), nn.ReLU()]
            if i < len(hidden_sizes) - 1:
                layers.append(nn.Dropout(dropout))
            prev = h
        self.hidden = nn.Sequential(*layers)
        self.output = nn.Linear(prev, num_classes)

    def forward(self, x):
        return self.output(self.hidden(x))
```

Eight inputs. Three hidden layers, 128, 64, 32, ReLU between them, dropout on the first two. One linear layer out to five logits. Softmax happens in the loss function during training and explicitly at inference. About twelve thousand parameters. It runs on a CPU in under a millisecond.

The eight inputs, all normalised to roughly zero-to-one:

`[SCREEN: list]`
1. current inventory
2. day of the week
3. expected daily sales from a forecast
4. actual recent sales rate
5. seasonal multiplier for the month
6. holiday flag
7. pipeline incoming: already ordered, not yet delivered
8. recent return rate

Notice what's *not* in there. No raw dates. No product IDs. No portal state. The model sees a normalised feature vector and nothing else. That's deliberate, and it's what lets us swap the portal or the product without retraining.

---

## 4. Where does training data come from? (6:00–9:00)

`[SCREEN: editor, data_generator_500107.py]`

Here's the question everyone asks: you don't have a million labelled examples of "correct order quantities." So what do you train on?

The answer is a simulator plus a rulebook. I write down the decision policy I *wish* I could follow perfectly, as a big pile of if-statements, and I let a simulator generate hundreds of thousands of random-but-realistic situations and label each one with what the rulebook says.

`[CODE]`
```python
def decide(current_inventory, pipeline_incoming, monthly_multiplier,
           effective_demand, returns_rate, days_eff, ...):
    # ORDER 0 — you're heavy, or returns are out of control
    if effective_stock > 90 or days_eff > 7:
        return 0
    if returns_rate > 12.0 and days_eff > 5.5:
        return 0
    # ORDER 36 — emergency
    if current_inventory == 0 and pipeline_incoming < 18:
        return 36
    if current_inventory < 5 and pipeline_incoming < 9:
        return 36
    # ... peak-season and normal-season bands for 9 / 18 / 27 ...
```

"So why not just ship the if-statements?" Fair question. Three reasons.

One, the rulebook has hard edges. Stock of 4 gets a 36, stock of 5 gets an 18. The network smooths that boundary into a probability, and I get a confidence score for free.

Two, the rulebook is written in terms of derived quantities like `days_eff`, days of effective stock, that I compute inside the simulator. At runtime I feed the network raw features and it has learned the derivation.

Three, and this is the real one: the rulebook is where I encode *policy*, and the network is what I *deploy*. When I want to change behaviour, I edit rules and retrain. I never hand-tune weights.

`[SCREEN: terminal]`

Training is standard PyTorch. Cross-entropy loss, Adam, a plateau scheduler, early stopping.

`[CODE]`
```python
criterion = nn.CrossEntropyLoss()
optimizer = optim.Adam(model.parameters(), lr=1e-3)
scheduler = optim.lr_scheduler.ReduceLROnPlateau(optimizer, mode='min', patience=10, factor=0.5)

for epoch in range(epochs):
    model.train()
    for xb, yb in train_loader:
        optimizer.zero_grad()
        loss = criterion(model(xb), yb)
        loss.backward()
        optimizer.step()
    val_loss = evaluate(model, val_loader)
    scheduler.step(val_loss)
    if no_improvement_for(150): break
```

`[RUN: training on 30k samples, a couple of minutes, val accuracy climbing into the high 90s]`

Thirty thousand samples to iterate. A hundred thousand for the final pass. On a CPU this is coffee-break territory, not overnight.

---

## 5. Selenium, from zero (9:00–13:00)

`[SCREEN: editor, a fresh file]`

Now the hands. If you've never used Selenium: it's a library that drives a real browser through a driver process. You get a `driver` object, you navigate, you find elements by CSS selector, you read their text, you type into them, you click. That's ninety percent of it.

Let's do the minimum against the mock portal.

`[CODE]`
```python
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

opts = webdriver.ChromeOptions()
opts.add_argument("--window-size=1920,1080")
driver = webdriver.Chrome(options=opts)
driver.get("http://127.0.0.1:8099/index.html")

# wait until the grid exists, don't sleep()
WebDriverWait(driver, 15).until(
    EC.presence_of_element_located((By.CSS_SELECTOR, ".div-content.day"))
)
```

`[RUN: a Chrome window opens on the mock portal]`

Two things already. First, `WebDriverWait` with an expected condition, never `time.sleep`. Angular apps render asynchronously, and a fixed sleep is either too short on a slow day or wasting time on a fast one.

Second, that selector. `.div-content.day` is the class the portal puts on every column header and every product cell. I found it by opening DevTools on the real thing and inspecting. This is the honest truth of Selenium work: half the job is reading someone else's DOM.

**Filter to a product.**

`[CODE]`
```python
box = driver.find_element(By.CSS_SELECTOR, "input.filter-input")
box.clear()
box.send_keys("500107")
box.send_keys(Keys.RETURN)
```

**Read the grid.** Every column is a `.div-content.day`. The header ones contain a date like `Sep-29` stacked over a weekday. The product ones contain cells with classes like `.cell.fo` for the final order and `.cell.adj.adjustable` when the adjustment is editable.

`[CODE]`
```python
cols = driver.find_elements(By.CSS_SELECTOR, ".div-content.day")
for i, col in enumerate(cols):
    adj = col.find_elements(By.CSS_SELECTOR, ".cell.adj.adjustable")
    fo  = col.find_elements(By.CSS_SELECTOR, ".cell.fo")
    if adj and fo:
        print(i, "adjustable", "F.O.=", fo[0].text)
```

`[RUN: prints the column indexes that are still open, with their current final-order values]`

That gives me a map: column index, is it editable, what's in it now. Notice I use `find_elements`, plural, and check for an empty list, instead of `find_element` which throws. In unattended code, exceptions for "not there" are control flow, not errors.

**Write a value.** Here's where beginners get burned. Typing into an input is not the same as the app accepting the value.

`[CODE]`
```python
def write_adj(driver, col_index, value, attempts=3):
    for attempt in range(1, attempts + 1):
        col = driver.find_elements(By.CSS_SELECTOR, ".div-content.day")[col_index]
        field = col.find_element(By.CSS_SELECTOR, "input[inputmode='numeric']")
        field.clear()
        field.send_keys(str(value))
        field.send_keys(Keys.RETURN)
        # re-locate and read back — never trust the write
        col = driver.find_elements(By.CSS_SELECTOR, ".div-content.day")[col_index]
        read_back = col.find_element(By.CSS_SELECTOR, "input[inputmode='numeric']").get_attribute("value")
        if read_back == str(value):
            return {"success": True, "attempts": attempt}
    return {"success": False, "error": f"read back {read_back!r}, wanted {value}"}
```

`[RUN: writes 18 into an open column; the cell turns yellow on the mock]`

Three things in that function that came from production pain.

I re-find the element after every action instead of holding a reference. Angular re-renders, and a held reference goes stale and throws.

I read the value back and compare. The real portal silently drops the first write into a cold grid about one time in ten. If you don't read back, you don't know.

And the function returns a dict with `success` and a reason, never a bare `True`. At 3 AM, "it returned True" and "it worked" have to mean the same thing.

**Submit.** The portal has a counter button, then a review popup, then a confirm dialog. Each one is a wait-then-click.

`[CODE]`
```python
driver.find_element(By.CSS_SELECTOR, "button.green.counter").click()
WebDriverWait(driver, 10).until(EC.presence_of_element_located((By.CSS_SELECTOR, "app-changed-orders")))
driver.find_element(By.CSS_SELECTOR, "app-changed-orders button.mat-primary").click()
WebDriverWait(driver, 10).until(EC.presence_of_element_located((By.CSS_SELECTOR, "mat-dialog-container")))
driver.find_element(By.CSS_SELECTOR, "mat-dialog-container .actions button.mat-primary").click()
```

`[RUN: counter → review popup → confirm → toast says saved]`

That's Selenium. Navigate, wait, find, read, type, verify, click. The production version of this file is 2,600 lines, and every extra line is one of these four things: a fallback selector for when the vendor renames something, a wait for a state the app reaches asynchronously, a read-back, or an error message that says *which* step failed.

---

## 6. Why the mock portal exists (13:00–14:30)

`[SCREEN: mock hub README, the selector table]`

Quick aside, because it's the most useful engineering trick in this project.

You cannot develop Selenium code against a live third-party system. Every test run places a real order or risks getting your account flagged. So I built a stand-in. It's a static page and a 300-line server, and it reproduces the exact selectors the real portal uses: the same form control names, the same cell classes, the same three-step submit, the same "tear the grid down, show a spinner, rebuild it" behaviour when you switch stores.

The proof that it's faithful is simple. The Selenium tool that drives this mock is byte-for-byte the one that drives the real portal. Only the URL changes. If the mock drifted, the tool would break against it.

If you're automating anything you don't own, build the mock first. You'll iterate a hundred times faster, and you'll be able to put it on YouTube.

---

## 7. The glue (14:30–17:00)

`[SCREEN: editor, the runner]`

So we have a model that turns eight numbers into a class, and a tool that turns a number into a cell. Now the ten lines that connect them, and the rule that governs them.

The rule: **the brain never touches the world, the hands never make a decision.** The bridge module has zero Selenium imports. The Selenium module has zero database and zero torch imports. They never import each other. One file, the runner, imports both, and what crosses between them is a plain dict.

`[CODE]`
```python
# 1. HANDS: read the portal
pipeline = scraper.read_pipeline(product_id="500107")
open_dates = pipeline["adjustable_dates"]          # [{'date': ..., 'col_index': 42}, ...]
incoming   = pipeline["pipeline_incoming"]         # units on order, not yet landed

# 2. BRAIN: one decision per open delivery date
decisions = bridge.make_multi_date_decisions(
    product_id="500107",
    adjustable_dates=open_dates,
    pipeline_incoming=incoming,
)
# -> [{'delivery_date': '2026-09-29', 'final_decision': 18, 'confidence': 0.87, ...}, ...]

# 3. HANDS: write each one, verified
for d in decisions:
    result = scraper.write_adj_cell_by_index(
        product_id="500107",
        column_index=d["col_index"],
        adj_value=d["final_decision"],
    )
    log.info(f"{d['delivery_date']}: ADJ={d['final_decision']} "
             f"conf={d['confidence']:.0%} -> {'ok' if result['success'] else result['error']}")

# 4. HANDS: submit + confirm, then re-read to prove it stuck
scraper.confirm_popup_submit()
verify = scraper.read_pipeline(product_id="500107")
```

Inside the bridge, the actual inference is this:

`[CODE]`
```python
with torch.no_grad():
    x = torch.tensor([features], dtype=torch.float32)
    probs = torch.softmax(model(x), dim=1)
    cls = torch.argmax(probs, dim=1).item()
return {
    "decision": order_classes[cls],             # 0 / 9 / 18 / 27 / 36
    "confidence": probs[0][cls].item(),
    "probabilities": {str(c): probs[0][i].item() for i, c in enumerate(order_classes)},
}
```

Note the runner runs the model **once per open date**, not once per run. This product has a seven-day lead time. For each date it projects what stock will look like when that delivery lands, given everything already in the pipeline, and asks the model about *that* state.

And the read-back at the end isn't paranoia. The runner does a second `read_pipeline` after submit and compares what's in the portal to what it thinks it wrote. If they disagree, that's the alert, not the model's confidence score.

---

## 8. Live run (17:00–19:30)

`[SCREEN: terminal left, mock portal right]`

Let's run the whole thing.

`[RUN]`
```bash
python -m tests.run_pipeline_autonomous --mode dry_run --product 500107
```

Dry run first. It reads the grid, syncs inventory, runs the model per date, and prints decisions without writing.

`[SCREEN: log lines — "Grid layers: 16 headers, 16 product data", "4 dates available for MLP adjustment", "2026-09-29: ORDER 18 (stock=12) [mlp 87%]"]`

Now live.

`[RUN]`
```bash
python -m tests.run_pipeline_autonomous --mode live --product 500107
```

`[SCREEN: "Wrote ADJ=18 to column 42 (verified, attempt 1/3)", cells turning yellow on the right, the counter button, both dialogs, "Submit confirmed", then the verify pass]`

Read, decide, write, verify, submit, verify again. Two minutes end to end. Every decision logged to a table with its inputs and its confidence, so when it does something surprising I can pull the exact feature vector and ask why.

---

## 9. What I'd tell you to take away (19:30–21:00)

`[SCREEN: talking head, or the three-box diagram]`

Three things, none of them about bread.

**Classify, don't regress**, whenever the real-world output is discrete anyway. You get stability and a free confidence score.

**Simulate your labels from a rulebook.** You almost never have ground-truth labels for a decision problem. You do have opinions about what the right decision is. Write them down as code, generate data from them, train on that, and keep the rulebook as the thing you edit.

**Keep the model and the automation in separate files that never import each other.** The portal will change. The model will change. They will never change for the same reason, so they should never break for the same reason.

Repo's in the description. Everything in it is fictional data and a real pipeline. If you want the deep-dive on the 2,600-line Selenium tool, that's the next video. See you there.

`[END CARD]`

---

## Production notes (not narrated)

- **Don't show the fingerprint flags.** The production Chrome bootstrap includes options that mask automation from bot-detection. Leave them out of the on-screen code (the snippets above already do) and don't discuss defeating bot checks. The mock has no check, so plain `ChromeOptions` works for every demo in this script.
- **Snippets are simplified from the real files**, not verbatim: `mlp_model.py` (class), `training.py` (loop), `custom_selenium_order_hub_tools.py` (`search_product` ~L335, `read_pipeline` ~L954, `write_adj_cell_by_index` ~L1848, `confirm_popup_submit` ~L2180), `mlp_inventory_bridge.py` (`_predict_mlp` ~L906), `tests/run_pipeline_autonomous.py` (decision loop ~L478, write loop ~L576). Show the real file for any "it's 2,600 lines" beat.
- **For the §8 live run**, refresh demo tokens first so decisions land on 9/18/27 with split confidence rather than every slot at 36. A stale inventory makes the model look like a constant.
- **§5 `[RUN]` cues** work verbatim against the mock in a plain Python REPL with the mock server up. Filmed in a visible Chrome window, not headless.
- The eight-input list omits the optional ninth weather feature the production bridge can append. Mention it only if you cover feature engineering in a later episode.
