# Automated Test Writer

Generate and score unit tests for three shop functions: shipping, discounts,
and refunds. The experiment asks whether giving the model written business
rules changes how many deliberately faulty implementations its tests catch.

## Replay the experiment

Use Python 3.9 or later. No Python packages are required.

```sh
python3 writer.py --replay model-runs.json
python3 writer.py --replay model-runs.json --export test_generated.py
python3 -m unittest -v test_generated
```

The export contains the passing cases from the code-and-rules condition.
Use `--export-mode code` for the code-only condition. The export path must
be a new file.

## Generate a new set of tests

Start a local model server that provides the chat completions API. The
recorded experiment used Gemma 4 26B A4B IT QAT, quantized to Q4_0, via
`llama-server` on port 5194.

```sh
llama-server -m /path/to/model.gguf --host 127.0.0.1 --port 5194 -c 4096 -np 1
python3 writer.py --record new-runs.json
```

Use `--endpoint` to change the server URL, `--model` if the server requires
a model ID, and `--seed` to run a specific repeat. Exact outputs can vary
with the server and model build.

## Test your own function

With the model server running, try the included parking fee example:

```sh
python3 writer.py --file parking.py --function parking_fee_cents \
  --rules 'First hour free, then 150 cents on weekends or 250 on weekdays, capped at 1200.' \
  --export test_parking_generated.py
python3 -m unittest -v test_parking_generated
```

Replace `parking.py` and the function name with your own. The function must be
synchronous, accept positional inputs annotated as `int` or `bool`, and
return an `int` for the supplied inputs. The model can propose integers from
0 to 1,000,000. Use a file you trust because Python runs its module code
when loading it. If exporting, write the tests next to that file and run
unittest from the same directory.

The tool prints whether each proposed assertion agrees with the current
implementation. Review the assertions against your business rules before
keeping them. The mutation scores in this README come from the shop benchmark.

## How scoring works

1. The model receives the function source, either by itself or with a
   plain-language description of its business rules.
2. The model returns input arguments and expected values as JSON. The writer
   validates the format and runs the inputs on the reference function.
3. Only assertions that pass on the reference function are tried against the
   deliberately faulty variants. A fault counts as caught if at least one of
   those assertions fails on it.

For example, shipping on a standard order of exactly 5000 cents must cost
zero. A test at that value catches a variant that starts free shipping above
5000 cents. Tests below and above the threshold can miss this error.

The two conditions use the same three functions, three seeds, temperature,
and limit of eight cases per response. The faults are small examples chosen
for this study. Results apply to this set of functions, faults, and model.

## Recorded results

| What the model received | Suites accepted | Correct expected values | Faults caught across runs |
| --- | ---: | ---: | ---: |
| Code | 7/9 | 55/56 | 20/27 |
| Code and business rules | 8/9 | 64/64 | 24/27 |

The denominator of 27 counts three variants per function across the three
seeds. A suite with a duplicate input was rejected and scored zero. Among
accepted suites, the conditions caught 20/21 and 24/24 faults respectively.
Three of the four additional catches came from a shipping suite that passed
validation only when the rules were supplied.
