"""Compare the recorded video cases and cycle allowance with the simulator in this checkout."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from simulate import CLOCK, Spec, run


def check():
    baseline = json.loads((HERE / "reference.json").read_text())
    assert CLOCK == baseline["clock_assumption_hz"]
    for case in baseline["cases"]:
        actual, _ = run(Spec(case["mix"], case["board"], case["context"],
                             reserve_gib=case["reserve_gib"]))
        for field, expected in case.items():
            assert actual[field] == expected, (case, field, actual[field])

    event = baseline["repeated_event"]
    _, trace = run(Spec(), keep_trace=True)
    events = [e for e in trace if e["name"] == event["name"]]
    assert events[0] == event, "first recurrent event changed"
    assert len(events) == baseline["gdp_layers"]
    assert len({e["args"]["layer"] for e in events}) == len(events)
    cycles = event["args"]["cycles"]
    assert all(e["args"]["cycles"] == cycles for e in events)
    print(f"PASS {len(baseline['cases'])} video cases and {len(events)} recurrent events "
          f"at {cycles:,} cycles in the Python simulator.")


if __name__ == "__main__":
    check()
