import argparse
import importlib.util
import inspect
import json
import keyword
import re
import sys
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

from scenarios import SCENARIOS, Scenario

MODES = ("code", "rules")
CASE_LIMIT = 8
DEFAULT_SEEDS = (11, 23, 37)


def make_prompt(scenario, mode):
    prompt = (
        "Design unit tests for the Python function below. All integer inputs "
        "must be non-negative and no greater than 1000000. Return only a JSON "
        'object {"cases":[{"args":[...],"expected":0}]} with up to '
        f"{CASE_LIMIT} distinct cases. Supply the actual expected integer "
        "return value for each input. Prefer cases that distinguish plausible "
        "implementations.\n\n"
        + inspect.getsource(scenario.function)
    )
    if mode == "rules":
        prompt += "\nBusiness rules:\n" + scenario.rules
    return prompt


def ask_model(endpoint, model, prompt, seed):
    payload = {
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 850,
        "temperature": 0.6,
        "seed": seed,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    if model:
        payload["model"] = model
    request = Request(
        endpoint.rstrip("/") + "/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=90) as response:
        result = json.load(response)
    content = result["choices"][0]["message"]["content"]
    if not isinstance(content, str):
        raise ValueError("The model returned no text.")
    return content


def parse_cases(text, argument_types, *, deduplicate=False):
    fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text.strip(), re.DOTALL)
    data = json.loads(fenced[1] if fenced else text)
    if not isinstance(data, dict) or set(data) != {"cases"}:
        raise ValueError("Expected an object with a cases array.")
    raw_cases = data["cases"]
    if not isinstance(raw_cases, list) or not 1 <= len(raw_cases) <= CASE_LIMIT:
        raise ValueError(f"Expected 1 to {CASE_LIMIT} cases.")
    cases = []
    seen = {}
    for case in raw_cases:
        if not isinstance(case, dict) or set(case) != {"args", "expected"}:
            raise ValueError("Each case needs args and expected.")
        values = case["args"]
        if (
            not isinstance(values, list)
            or len(values) != len(argument_types)
            or any(type(value) is not kind for value, kind in zip(values, argument_types))
            or any(type(value) is int and not 0 <= value <= 1000000 for value in values)
            or type(case["expected"]) is not int
        ):
            raise ValueError("A case has an invalid argument or expected value.")
        key = tuple(values)
        if key in seen:
            if not deduplicate:
                raise ValueError("Duplicate input case.")
            if seen[key] != case["expected"]:
                raise ValueError("Duplicate input has conflicting expected values.")
            continue
        seen[key] = case["expected"]
        cases.append(case)
    return cases


def evaluate(scenario, raw, *, deduplicate=False):
    try:
        cases = parse_cases(raw, scenario.argument_types, deduplicate=deduplicate)
    except ValueError as error:
        return {"error": str(error), "cases": [], "killed": []}

    checks = [
        {**case, "actual": scenario.function(*case["args"])}
        for case in cases
    ]
    valid = [case for case in checks if case["actual"] == case["expected"]]
    killed = [
        name for name, run in scenario.variants.items()
        if any(run(*case["args"]) != case["expected"] for case in valid)
    ]
    return {"cases": checks, "killed": killed}


def run_experiment(endpoint, model, seeds):
    runs = []
    for seed in seeds:
        for name, scenario in SCENARIOS.items():
            for mode in MODES:
                raw = ask_model(endpoint, model, make_prompt(scenario, mode), seed)
                runs.append({"seed": seed, "function": name, "mode": mode, "raw": raw})
    return {"model": model, "runs": runs}


def scored_runs(record, *, deduplicate=False):
    rows = []
    for run in record["runs"]:
        scenario = SCENARIOS[run["function"]]
        outcome = evaluate(scenario, run["raw"], deduplicate=deduplicate)
        rows.append({
            "mode": run["mode"], "function": run["function"], "seed": run["seed"],
            "variant_count": len(scenario.variants), **outcome,
        })
    return rows


def print_results(rows):
    print("Prompt   Parsed suites   Passing cases   Bugs caught")
    for mode in MODES:
        group = [row for row in rows if row["mode"] == mode]
        suites = sum("error" not in row for row in group)
        cases = [case for row in group for case in row["cases"]]
        passing = sum(case["actual"] == case["expected"] for case in cases)
        killed = sum(len(row["killed"]) for row in group)
        total = sum(row["variant_count"] for row in group)
        print(f"{mode:<9}{f'{suites}/{len(group)}':<16}"
              f"{f'{passing}/{len(cases)}':<16}{killed}/{total}")

    for row in rows:
        print(f"\n{row['function']} / {row['mode']} / seed {row['seed']}")
        if "error" in row:
            print(f"  Invalid suite: {row['error']}")
        for case in row["cases"]:
            if case["actual"] != case["expected"]:
                print(f"  {case['args']}: expected {case['expected']}, got {case['actual']}")
        print("  Caught: " + (", ".join(row["killed"]) or "none"))


def export_tests(rows, mode, path, module="shop"):
    lines = [
        "import unittest", "", f"import {module} as target", "", "",
        "class GeneratedTests(unittest.TestCase):",
    ]
    cases = {}
    for row in rows:
        if row["mode"] != mode:
            continue
        for case in row["cases"]:
            if case["actual"] == case["expected"]:
                cases[row["function"], tuple(case["args"])] = case["expected"]
    if not cases:
        raise ValueError("There are no passing cases to export for this mode.")
    for index, ((name, args), expected) in enumerate(cases.items(), 1):
        arguments = ", ".join(map(repr, args))
        lines += [
            f"    def test_{name}_{index}(self):",
            f"        self.assertEqual(target.{name}({arguments}), {expected})",
            "",
        ]
    with path.open("x", encoding="utf-8") as file:
        file.write("\n".join(lines))


def load_custom_scenario(path, name, rules):
    module_name = path.stem
    if path.suffix != ".py" or not module_name.isidentifier() or keyword.iskeyword(module_name):
        raise ValueError("Use a .py file with a valid Python module name.")
    if not name.isidentifier():
        raise ValueError("Use a valid Python function name.")
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ValueError(f"Could not load {path}.")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    function = getattr(module, name, None)
    if not inspect.isfunction(function) or function.__module__ != module_name:
        raise ValueError("Select a function defined in the supplied file.")
    if (
        inspect.iscoroutinefunction(function)
        or inspect.isgeneratorfunction(function)
        or inspect.isasyncgenfunction(function)
    ):
        raise ValueError("Select a regular synchronous function.")
    signature = inspect.signature(function)
    parameters = tuple(signature.parameters.values())
    if signature.return_annotation not in (int, "int") or not parameters or any(
        p.kind not in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)
        or p.annotation not in (int, bool, "int", "bool")
        for p in parameters
    ):
        raise ValueError("Annotate positional inputs with int or bool and the return with int.")
    types = tuple(bool if p.annotation in (bool, "bool") else int for p in parameters)
    return Scenario(function, types, rules, {})


def run_custom(args):
    if args.export and args.export.resolve().parent != args.file.resolve().parent:
        raise ValueError("Write the exported test file next to the function's .py file.")
    scenario = load_custom_scenario(args.file.resolve(), args.function, args.rules or "")
    mode = "rules" if args.rules else "code"
    seed = args.seed[0] if args.seed else DEFAULT_SEEDS[0]
    raw = ask_model(args.endpoint, args.model, make_prompt(scenario, mode), seed)
    try:
        outcome = evaluate(scenario, raw, deduplicate=args.deduplicate)
    except Exception as error:
        raise ValueError(f"Could not evaluate the proposed inputs: {error}") from error
    if "error" in outcome:
        raise ValueError(outcome["error"])
    for case in outcome["cases"]:
        status = "PASS" if case["actual"] == case["expected"] else "FAIL"
        print(f"{status} {args.function}{tuple(case['args'])}: "
              f"expected {case['expected']}, got {case['actual']}")
    if args.export:
        row = {"function": args.function, "mode": mode, **outcome}
        export_tests([row], mode, args.export, module=args.file.stem)
        print(f"Tests written to {args.export}")


def main():
    parser = argparse.ArgumentParser(description="Generate and evaluate unit test cases.")
    parser.add_argument("--replay", type=Path, help="Score recorded model responses")
    parser.add_argument("--record", type=Path, help="Save new responses to a JSON file")
    parser.add_argument(
        "--deduplicate", action="store_true",
        help="Keep one copy of each identical test case",
    )
    parser.add_argument("--endpoint", default="http://127.0.0.1:5194/v1")
    parser.add_argument("--model", default=None, help="Model name for the server")
    parser.add_argument("--seed", action="append", type=int)
    parser.add_argument("--export", type=Path, help="Write passing cases as unittest tests")
    parser.add_argument("--export-mode", choices=MODES, default="rules")
    parser.add_argument("--file", type=Path, help="Trusted local Python file to test")
    parser.add_argument("--function", help="Function to test in --file")
    parser.add_argument("--rules", help="Optional business rules for the custom function")
    args = parser.parse_args()
    if args.replay and args.record:
        parser.error("--replay and --record cannot be used together")
    if bool(args.file) != bool(args.function) or (args.rules is not None and not args.file):
        parser.error("--file and --function are required together for a custom test")
    if args.file and (args.replay or args.record or len(args.seed or []) > 1):
        parser.error("Custom mode accepts one seed and generates a new suite")
    try:
        if args.file:
            run_custom(args)
            return 0
        if args.replay:
            record = json.loads(args.replay.read_text(encoding="utf-8"))
        else:
            record = run_experiment(args.endpoint, args.model, args.seed or DEFAULT_SEEDS)
            if args.record:
                with args.record.open("x", encoding="utf-8") as file:
                    json.dump(record, file, indent=2)
                    file.write("\n")
        rows = scored_runs(record, deduplicate=args.deduplicate)
        if args.export:
            export_tests(rows, args.export_mode, args.export)
        print_results(rows)
    except (OSError, URLError, ValueError, KeyError) as error:
        print(f"Could not run experiment: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
