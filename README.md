# contact-alerts-digest

**Find out the morning a problem starts, not the week someone complains. A volume alarm, a "something new is being said" alarm, and a weekly Slack digest that shows the data behind each alert.**

> Anonymized and modified contact data based on real operations: 17 weeks, 12 contact reasons and about 64,000 tickets with text in Portuguese. Company, customer and employee identifiers have been removed, and some details have been changed to protect confidential information.

## In one minute

| | |
|---|---|
| **Question** | Contact volume by reason moves all the time. How do you know when a change is a real problem, and how do you notice a new problem that is hiding inside an old category? |
| **What I built** | A spike detector with a same-weekday baseline, a detector for new wording in ticket text, a rule that sets aside company-wide days (holidays, campaigns), and a weekly Slack digest: the alert, the numbers behind it, new topics with example tickets, and a log of earlier alerts that paid off. |
| **Result** | In ten random draws of the same events, the payment spike was caught in every one, on the day it started. A new problem filed under an existing reason (the app crashing after an update) was found by wording in 10 of 10, a median of 4 days after it began. Counting the reason alone found it in 5 of 10, a median of 7 days late. Controls with nothing planted produced no false topic alerts and about one false spike alert every two weeks. |
| **The honest part** | Choosing a threshold is a trade. Asking for two days in a row removes almost every false alarm and costs a day on real incidents, but it also misses the small promo spike (found in 8 of 10 draws with one day, 3 of 10 with two). |
| **The summary** | A language model rewrote the weekly summary for 11 weeks; the guard that rejects any invented number let 10 through and stopped one rounding (R$ 2,594 written as R$ 2.6k). |
| **The catch** | The data is anonymized and modified from real operations, so the results shown here are not exact figures from any original operation. Real contact data also has campaigns, outages and seasonality that this dataset may not fully capture. The "earlier alerts that paid off" rows are labelled examples, not results. |

![A payment incident, caught on day one](results/payment_spike.png)

## The two alarms

**Volume.** For each reason and day, the expected count is the median of the same weekday over the previous six weeks, so a busy Saturday is not an incident. An alert needs a high z-score and a minimum number of extra contacts, because six extra tickets on a small reason is noise. If a quarter of all reasons alert on the same day, it is reported once as a company-wide day instead of twelve times (in the data, a holiday).

**Wording.** Problems are filed under the reason an agent picks, and a new problem usually arrives under an old one. This detector looks for word pairs that were rare before and are suddenly frequent, whatever the reason label says. Three ways of saying "the app closes after the update" become one topic, with example tickets to read.

![A new problem hiding in an old category](results/emerging_topic.png)

The dashboard line barely moves; the shaded part is the new problem.

## How the detectors compare

Ten random draws of the same planted events. "Days late" is the median days after the event started.

| Detector | Payment spike | Promo spike (smaller) | App crash topic | False alarms per 77 days |
|---|---|---|---|---|
| Fixed threshold, mean + 3 sd over the whole history | 10/10, 1 d late | 5/10 | 7/10, 12 d late | 4.9 |
| Rolling 28 days, mean + 2 sd, ignores weekday | 10/10, 0 d late | 7/10 | 10/10, 5 d late | **37.3** |
| Same-weekday baseline (this repo) | 10/10, 0 d late | 8/10 | 5/10, 7 d late | 6.3 |
| Same, two days in a row, z 3 | 10/10, 1 d late | 3/10 | 5/10, 11 d late | 0.5 |
| Word pairs | | | **10/10, 4 d late** | 0 |

What I take from it:

- Ignoring the weekday is the expensive mistake. The rolling rule catches everything and also fires about once every two days.
- A fixed threshold is not bad on a big incident. It is bad on small ones and on a growing topic, because the incident itself raises the threshold.
- Counting contacts finds a growing problem late, because it starts small inside a busy reason. The wording detector is the only one that finds it early and reliably.
- None of this is free. A 1.7x rise on a small reason is within normal variation on its first days. I would rather miss it than page someone every week.

The trade-off for the spike detector, measured on control months with nothing planted:

| z threshold | Days in a row | False alarms per 30 days | Payment spike | Promo spike |
|---|---|---|---|---|
| 3.0 | 1 | 3.7 | on day 0 | missed in this draw |
| 4.0 (default) | 1 | 1.9 | on day 0 | missed in this draw |
| 5.0 | 1 | 0.4 | 1 day late | missed in this draw |
| 4.0 | 2 | 0.0 | 1 day late | missed in this draw |

(The table in `results/report.md` is the full version.)

## The weekly digest

`python src/digest.py` writes `sample/digest.json` (a Slack Block Kit message) and `sample/digest.md`. For the last week of the simulated data it says:

> Week 27 Jul to 2 Aug: 4,325 contacts, 17% above the usual 3,689. card_declined spiked from 29 Jul: peak 185 contacts in a day against about 51 expected, 370 extra contacts over 4 days in a row, roughly R$ 2,594. New wording in app_problem since 24 Jul: 214 tickets so far, 79 in the last 3 days. Watching, one day only so far: late_delivery on 29 Jul (104 against about 61).

Below the summary, each spike has a card (peak against expected, extra contacts, cost, how many contacts came after the first alert), each new topic has two example tickets, and a short list of earlier alerts that paid off.

Three choices worth explaining:

- **One-day alerts are "watching", not alerts.** A single high day is often noise (the late_delivery line above is exactly that). Two days in a row becomes an alert.
- **A summary may be rewritten by a language model, but cannot add numbers.** `--rewrite` asks a model to polish the text; the result is only used if every number in it already appears in the data, otherwise the plain version goes out. A failing call never blocks the digest. Both paths are covered by tests with a stub.

  I measured it by writing a rewrite for each of the 11 weeks with an evaluable baseline (a language model working in a chat session, told to use only numbers from the facts and to add no causes or advice; `data/rewrites_in_session.json`) and running each through the guard (`python src/evaluate_rewrites.py`). **Ten of the eleven passed.** The one rejected rounded "R$ 2,594" to "R$ 2.6k": a fair rounding, but a number that is not in the data, so the digest would have sent the plain version. The guard is strict on purpose. It does not check causes ("from customers whose app closes after the update" came from the example tickets, not from a number), spelled-out numbers, or a real number put on the wrong thing, so it narrows the risk and a person still reads the message before it goes out.
- **The "earlier alerts that paid off" are examples.** `data/proactive_wins_EXAMPLE.csv` has two fictional rows, labelled as such in the message. Replace them with your own anonymised wins; the cost of a late alert is the point of the "after the first alert" number on each spike.

## Send it to Slack

```bash
python src/slack_sender.py                    # dry run: prints the message, sends nothing
export SLACK_WEBHOOK_URL=...                  # an incoming webhook for your channel
python src/slack_sender.py --send
```

Run it on a schedule (cron or a scheduled workflow) after loading your own daily counts and tickets in the same shape as `data/daily_counts.csv` and `data/tickets.csv`.

## Limitations

- **Anonymized and modified data.** The dataset is based on real operational experience, but identifiers have been removed and some details have been changed to protect confidential information. The results demonstrate the method on this adapted dataset; they should not be interpreted as exact figures from any original operation.
- The weekday baseline needs about six weeks of history and handles one weekly rhythm. It does not know about paydays, months, campaigns or holidays beyond the company-wide rule.
- The wording detector finds word pairs, not meaning. It would not group a new problem described with entirely different words, and it needs a person to read the examples and name the topic.
- It also raised one false topic in one of the control months I checked outside the main set (a random pair of filler words). That is the cost of looking at text.
- Estimated costs use a cost per contact for each reason that I assumed.

## Run it

```bash
pip install -r requirements.txt
python src/generate_data.py      # data/daily_counts.csv and data/tickets.csv (tickets.csv is not committed)
python src/evaluate.py           # results/report.md and two charts (takes about a minute and a half)
python src/digest.py             # sample/digest.json and sample/digest.md
python src/evaluate_rewrites.py  # runs the stored rewrites through the number guard
python -m pytest -q              # 13 tests
```

```
src/generate_data.py   prepare the anonymized dataset and evaluation scenarios
src/detect.py          spike detector, company-wide rule, word-pair detector, topic grouping
src/evaluate.py        detector comparison, threshold trade-off, control months
src/digest.py          facts, summary (plain or checked rewrite), Slack blocks
src/evaluate_rewrites.py   the stored rewrites against the number guard
src/slack_sender.py    dry run by default
tests/                 spike found, holiday set aside, quiet months, new wording, rewrite guard
```

MIT license.
