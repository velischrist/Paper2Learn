"""Recompute the final report's descriptive tables from stored observations."""
import csv
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
DATA = json.loads((HERE / "final-eight.json").read_text())


def artifact_tables():
    trials = DATA["trials"]
    keys = {(t["task"], t["case"], t["system"]) for t in trials}
    assert len(keys) == len(trials) == DATA["design"]["planned_artifacts"]
    assert all(t["rewards"]["comparison_eligible"] for t in trials)
    for task in ("quiz", "visual"):
        groups = defaultdict(dict)
        for trial in trials:
            if trial["task"] == task:
                groups[trial["case"]][trial["system"]] = trial
        assert len(groups) == 16 and all(set(g) == {"baseline", "paper2learn"} for g in groups.values())
        for cohort in ("all", "original_three", "new_five", "computer_science", "biology"):
            pairs = [g for g in groups.values() if cohort in
                     ("all", g["baseline"]["cohort"], g["baseline"]["domain"])]
            print(f"\n{task} / {cohort} / {len(pairs)} case pairs")
            rows = [g["baseline"]["rewards"] for g in pairs]
            metrics = ["valid"] + sorted(k for k in rows[0] if k.startswith("score_"))
            if task == "visual":
                metrics += ["render_pass", "render_controls_evaluated", "render_controls_pass"]
            metrics += ["generation_seconds", "generation_calls", "generation_confirmed_cost_usd"]
            print("metric                            Paper2Learn   baseline   higher/equal/lower")
            for metric in metrics:
                a = [g["paper2learn"]["rewards"][metric] for g in pairs]
                b = [g["baseline"]["rewards"][metric] for g in pairs]
                agg = mean if metric.startswith("score_") or metric == "generation_seconds" else sum
                diff = [x-y for x, y in zip(a, b)]
                counts = (sum(d > 0 for d in diff), diff.count(0), sum(d < 0 for d in diff))
                print(f"{metric:32s} {agg(a):10.4f} {agg(b):10.4f}   {counts}")
            criteria = [key for key in metrics if key.startswith("score_")]
            for system in ("paper2learn", "baseline"):
                overall = mean(g[system]["rewards"][key] for g in pairs for key in criteria)
                print(f"{system} overall judge score: {overall:.2f}")
    print("Benchmark ledger totals:", DATA["actual_call_count"], "calls, USD", DATA["confirmed_cost_usd"])


def human_table():
    with (HERE / "human-pilot.csv").open(newline="") as file:
        conditions = {row["condition"]: row for row in csv.DictReader(file)}
    print("\nHuman pilot: condition means for Tables 5 and 6")
    print("metric                  Paper2Learn    chatbot")
    for metric in ("pre_score", "post_score", "gain_points", "application_score",
                   "confidence", "clarity", "ease", "enjoyment", "reuse", "background_fit"):
        means = []
        for system in ("paper2learn", "baseline"):
            row = conditions[system]
            means.append(int(row[metric]) / int(row["sessions"]))
        print(f"{metric:22s} {means[0]:10.2f} {means[1]:10.2f}")
    for system, row in conditions.items():
        print(f"{system}: {row['first_preferences']} of {row['sessions']} readers preferred this system")


if __name__ == "__main__":
    artifact_tables()
    human_table()
