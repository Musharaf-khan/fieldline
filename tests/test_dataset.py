import random
from datetime import date

import pytest

from fieldline import dataset as d
from fieldline.ingest import CleanReport

WORDS = [a + b + c for a in "bdfglmnprt" for b in ("a", "e", "i", "o") for c in ("ck", "nd", "rst", "lm", "sp")]


def report(i, text, year=2015, maker="BAXTER HEALTHCARE CORP.", codes=("Crack",), brand="PUMP"):
    return CleanReport(
        id=str(i), report_number=f"R-{i}", date_received=date(year, 1, 1 + i % 28), manufacturer=maker,
        brand=brand, event_type="malfunction", narrative=text, fda_codes=list(codes),
    )


def unique_text(i):
    return " ".join(random.Random(i).choices(WORDS, k=40))


SERIAL = "IT WAS REPORTED THAT PUMP SERIAL {} STOPPED DURING AN INFUSION AND THE NURSE REPLACED IT WITHOUT HARM."


@pytest.mark.parametrize("name,expected", [
    ("BAXTER HEALTHCARE CORP.", "Baxter"),
    ("BAXTER HEALTHCARE - SINGAPORE", "Baxter"),
    ("SIGMA LLC", "Baxter"),
    ("CAREFUSION 303, INC.", "CareFusion"),
    ("CARE FUSION", "CareFusion"),
    ("BECTON DICKINSON AND COMPANY", "CareFusion"),
    ("SMITH¿S MEDICAL ASD, INC.", "Smiths Medical"),
    ("ST PAUL", "Smiths Medical"),
    ("SMITHS MEDICAL / ICU MEDICAL, INC.", "Smiths Medical"),
    ("ICU MEDICAL, INC./SMITHS MEDICAL", "Smiths Medical"),
    ("HOSPIRACOSTA RICA LTD.", "ICU Medical"),
    ("BBRAUN OF CANADA (SUBSIDIARY OF BBRAUN MEDICAL)", "B. Braun"),
    ("B-BRAUN", "B. Braun"),
    ("MOOG / ZEVEX, INC.", "Moog"),
    ("UNK", "Unknown"),
    ("UNKNOWN MANUFACTURING FACILITY", "Unknown"),
    ("Summit Medical Products, LLC.", "Summit Medical Products"),
    ("DIFFICULT PUMPS INC", "Difficult Pumps"),
])
def test_canonical_manufacturer(name, expected):
    assert d.canonical_manufacturer(name) == expected


def test_copies_differing_only_in_numbers_share_a_group():
    g = d.group_copies([report(1, SERIAL.format(123)), report(2, SERIAL.format(98765)), report(3, unique_text(3))])
    assert g["1"] == g["2"] != g["3"]


def test_copies_with_a_small_edit_in_a_long_text_share_a_group():
    base = unique_text(1) + " " + unique_text(2)
    g = d.group_copies([report(1, base), report(2, base + " additional details none")])
    assert g["1"] == g["2"]


def test_unrelated_and_very_short_texts():
    g = d.group_copies([report(i, unique_text(i)) for i in range(50)] + [report(98, "BROKEN PUMP"), report(99, "BROKEN PUMP")])
    assert len({g[str(i)] for i in range(50)}) == 50
    assert g["98"] == g["99"]


def corpus():
    rows = []
    for i in range(1200):
        year = 2014 + i % 12
        maker = ["BAXTER", "CAREFUSION", "SMITHS MEDICAL", "HOSPIRA", "MOOG"][i % 5]
        rows.append(report(i, unique_text(i), year, maker, [["Crack"], ["Other"], [], ["False Alarm", "Break"]][i % 4]))
    rows += [report(5000 + i, SERIAL.format(i), 2012 + i % 14) for i in range(40)]
    rows += [report(6000 + i, unique_text(9000 + i), 2023, "NEWCO PUMPS INC") for i in range(30)]
    rows += [report(7000 + i, unique_text(9500 + i), 2024, "UNKNOWN") for i in range(5)]
    return rows


@pytest.fixture(scope="module")
def built():
    return d.build(corpus())


def test_one_report_per_group_and_groups_stay_in_one_split(built):
    assert len({r.copy_group for r in built}) == len(built)


def test_group_spanning_the_cutoff_goes_to_train_only(built):
    rows = [r for r in built if r.id.startswith("50") and len(r.id) == 4]
    assert len(rows) == 1
    assert rows[0].split == "train" and rows[0].copy_count == 40


def test_split_dates_and_sizes(built):
    by = {s: [r for r in built if r.split == s] for s in d.SPLITS}
    assert all(r.date_received.year < 2022 for r in by["train"])
    assert all(r.date_received.year >= 2022 for s in d.SPLITS if s != "train" for r in by[s])
    assert (len(by["golden"]), len(by["tune"])) == (200, 50)
    assert by["demo"]


def test_unseen_makers_are_flagged(built):
    assert {r.maker for r in built if r.unseen_maker} == {"Newco Pumps"}


def test_order_is_repeatable_and_matches_the_splits(built):
    again = d.build(list(reversed(corpus())))
    order = d.golden_order(built)
    assert order == d.golden_order(again)
    split = {r.id: r.split for r in built}
    assert [split[i] for i in order] == ["golden"] * 200 + ["tune"] * 50


def test_first_100_are_spread_over_maker_groups(built):
    rows = {r.id: r for r in built}
    first = [rows[i].maker_group for i in d.golden_order(built)[:100]]
    assert set(first) == {"baxter", "carefusion", "smiths", "hospira_icu", "other"}
    assert max(first.count(g) for g in set(first)) <= 35


def test_insulin_reservoirs_with_no_maker_are_left_out():
    rows = d.build([report(1, unique_text(1), maker="UNKNOWN", brand="RESERVOIR 3ML"), report(2, unique_text(2))])
    assert [r.id for r in rows] == ["2"]


def test_later_reports_worded_like_training_ones_are_not_used_for_testing():
    old = "IT WAS REPORTED THAT A SPECTRUM PUMP ALARMED AIR IN LINE. THERE WAS NO PATIENT INJURY AND NO MORE DETAILS."
    new = "IT WAS REPORTED THAT A SPECTRUM INFUSION PUMP ALARMED CONTINUOUS AIR IN LINE. NO MORE DETAILS AND THERE WAS NO PATIENT INJURY."
    rows = {r.id: r for r in d.build([report(1, old, 2015), report(2, new, 2023), report(3, unique_text(3), 2023)])}
    assert rows["2"].near_train and rows["2"].split == "spare"
    assert not rows["3"].near_train and rows["3"].split == "golden"


def test_held_out_makers_never_reach_training():
    rows = d.build(
        [report(i, unique_text(i), 2012 + i % 14, "FRESENIUS VIAL S.A.S.") for i in range(60)]
        + [report(100 + i, unique_text(100 + i), 2012 + i % 14) for i in range(60)]
    )
    held = [r for r in rows if r.maker == "Fresenius Kabi"]
    assert held and all(r.unseen_maker and r.split != "train" and r.date_received.year >= 2022 for r in held)
    assert not any(r.unseen_maker for r in rows if r.maker == "Baxter")


@pytest.mark.parametrize("name,expected", [
    ("INFU TRONIX, LLC", "InfuTronix"), ("CANE'", "Cane"), ("CANÈ S.P.A.", "Cane"),
    ("BELMONT", "Belmont"), ("FRN", "Unknown"), ("PUMP, INFUSION", "Unknown"),
])
def test_messy_names_found_in_the_real_data(name, expected):
    assert d.canonical_manufacturer(name) == expected


def test_injuries_and_deaths_get_a_fifth_of_the_labelling_set():
    rows = corpus()
    for r in rows[::5]:
        r.event_type = "injury"
    picked = [r for r in d.build(rows) if r.label_rank is not None]
    assert sum(r.event_type == "injury" for r in picked) == 50


def test_misspelled_medtronic_is_left_out():
    rows = d.build([report(1, unique_text(1), maker="MEDTORNIC PUERTO RICO OPERATIONS CO."), report(2, unique_text(2))])
    assert [r.id for r in rows] == ["2"]


def test_near_train_matches_a_plain_comparison():
    rng = random.Random(1)
    train = [report(i, unique_text(i)) for i in range(150)]
    later = []
    for i in range(150):
        words = unique_text(i).split()
        for _ in range(rng.randint(0, 8)):
            words[rng.randrange(len(words))] = rng.choice(WORDS)
        later.append(report(1000 + i, " ".join(words), 2023))
    row = lambda r: d.DatasetRow(**r.model_dump(), maker="Baxter", maker_group="baxter", copy_group=0, copy_count=1)
    train, later = [row(r) for r in train], [row(r) for r in later]
    d._mark_near_train(later, train)
    sets = [set(r.narrative.lower().split()) for r in train]
    for r in later:
        x = set(r.narrative.lower().split())
        assert r.near_train == any(len(x & y) >= 0.8 * len(x | y) for y in sets)
    assert 20 < sum(r.near_train for r in later) < 130
