import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import pandas as pd  # noqa: E402

from detect import add_bigrams, emerging_topics, naive_rolling_alerts, novel_terms, spike_alerts, spike_scores, split_company_wide  # noqa: E402
from digest import build_summary, collect_facts, numbers_in, plain_summary, slack_blocks, verify_numbers  # noqa: E402
from generate_data import REASONS, START, generate  # noqa: E402
from slack_sender import post  # noqa: E402


import pytest  # noqa: E402


@pytest.fixture(scope="session")
def world():
    daily, tickets = generate()
    wins = pd.read_csv(Path(__file__).parent.parent / "data" / "proactive_wins_EXAMPLE.csv")
    return daily, tickets, collect_facts(daily, tickets, wins=wins)


def day(d):
    return START + pd.Timedelta(days=d)


def test_generator_is_deterministic():
    a, t1 = generate(5)
    b, t2 = generate(5)
    pd.testing.assert_frame_equal(a, b)
    assert t1["text"].tolist() == t2["text"].tolist()


def test_payment_spike_is_alerted_during_the_incident(world):
    daily = world[0]
    al, _ = split_company_wide(spike_alerts(spike_scores(daily)), len(REASONS))
    hits = al[al["reason"] == "card_declined"]["date"].map(lambda d: (d - START).days)
    assert set(range(115, 118)) <= set(hits)


def test_holiday_is_company_wide_not_a_reason_alert(world):
    daily = world[0]
    raw = spike_alerts(spike_scores(daily))
    al, wide = split_company_wide(raw, len(REASONS))
    assert day(60) in set(wide["date"])
    assert day(60) not in set(al["date"])


def test_quiet_month_stays_quiet_with_two_days_in_a_row():
    for seed in (31, 32, 33):
        daily, _ = generate(seed, events=False)
        al = spike_alerts(spike_scores(daily), persist=2, z_min=3.0, excess_min=20)
        assert len(al) <= 1


def test_rolling_rule_that_ignores_the_weekday_fires_far_more():
    daily, _ = generate(31, events=False)
    ours = split_company_wide(spike_alerts(spike_scores(daily)), len(REASONS))[0]
    naive = naive_rolling_alerts(daily)
    assert len(naive) > 5 * max(len(ours), 1)


def test_new_wording_is_found_under_an_old_reason_and_a_quiet_month_rarely_cries_wolf(world):
    tickets = world[1]
    topics = emerging_topics(tickets, day(42), day(118))
    app = [t for t in topics if t["reason"] == "app_problem"]
    assert len(app) == 1 and 105 <= (app[0]["first_seen"] - START).days <= 112
    _, quiet = generate(21, events=False)
    assert len(emerging_topics(quiet, day(42), day(118))) <= 1


def test_everyday_phrase_getting_busier_is_not_new(world):
    tickets = world[1]
    t = add_bigrams(tickets)
    found = novel_terms(t, day(116))  # card spike: ~3x volume of an existing phrase
    assert not any("nao passa" in x for x in found["term"])


def test_summary_rewrite_that_invents_a_number_is_rejected(world):
    f = world[2]
    good = lambda s, f: "A payment problem cost about R$ 2,594 and added 370 extra contacts."  # noqa: E731
    bad = lambda s, f: "A payment problem cost about R$ 2,594 and hit 47% of customers."  # noqa: E731
    text, how = build_summary(f, good)
    assert how.startswith("rewritten") and "2,594" in text
    text, how = build_summary(f, bad)
    assert how.startswith("template") and text == plain_summary(f) and "47" in how


def test_a_failing_rewrite_never_blocks_the_digest(world):
    f = world[2]

    def boom(s, f):
        raise RuntimeError("no key")

    text, how = build_summary(f, boom)
    assert text == plain_summary(f) and "failed" in how


def test_number_check_ignores_separators():
    assert numbers_in("R$ 2,590 and 2.590 and 12%") == {"2590", "12"}
    assert verify_numbers("2.594", "cost 2,594")[0]


def test_digest_message_has_the_spike_the_topic_and_the_watch_line_and_dry_run_sends_nothing(world):
    f = world[2]
    assert [s["reason"] for s in f["spikes"]] == ["card_declined"]
    assert [w["reason"] for w in f["watching"]] == ["late_delivery"]
    assert f["topics"] and f["topics"][0]["reason"] == "app_problem"
    msg = slack_blocks(f, plain_summary(f), "template")
    assert "example rows" in json_text(msg)
    assert post(msg).startswith("dry run")


def json_text(m):
    import json
    return json.dumps(m)


def test_digest_only_uses_tickets_up_to_the_end_of_its_week(world):
    daily, tickets, _ = world
    early = collect_facts(daily, tickets, day(110))
    late = collect_facts(daily, tickets, day(118))
    assert early["topics"] and late["topics"]
    assert early["topics"][0]["tickets"] < late["topics"][0]["tickets"]


def test_a_fair_rounding_is_rejected_by_the_strict_guard(world):
    f = world[2]
    ok, bad = verify_numbers("The incident cost roughly R$ 2.6k.", facts_text(f))
    assert not ok and "26" in bad


from digest import facts_text  # noqa: E402
