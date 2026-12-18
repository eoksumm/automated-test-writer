# Automated Test Writer

Generate Python unit tests and compare how many faults they catch with and
without written business rules. The benchmark covers shipping, discounts,
and refunds.

## Replay the experiment

Use Python 3.9 or later. No Python packages are required.

```sh
python3 writer.py --replay model-runs.json
python3 writer.py --replay model-runs.json --deduplicate
```

Both commands score the same saved responses without running a model.

| Replay policy | Code only | Code and business rules |
| --- | ---: | ---: |
| Reject the whole test set when an input repeats | 20/27 | 24/27 |
| Keep one copy of each identical test with `--deduplicate` | 26/27 | 27/27 |

With `--deduplicate`, conflicting expected values for the same inputs still
cause the whole test set to be rejected.

To export the tests from the strict replay:

```sh
python3 writer.py --replay model-runs.json --export test_generated.py
python3 -m unittest -v test_generated
```

Use a new export filename. The default export uses the code-and-rules
condition. Add `--export-mode code` for the code-only condition.

## Generate a new set of tests

Start a local model server that provides the chat completions API. The
recorded experiment used Gemma 4 26B A4B IT QAT, quantized to Q4_0, via
`llama-server` on port 5194.

```sh
llama-server -m /path/to/model.gguf --host 127.0.0.1 --port 5194 -c 4096 -np 1
python3 writer.py --record new-runs.json
```

Run the Python command in a second terminal. See `python3 writer.py --help`
for options.

## Test your own function

With the model server running, try the included parking fee example:

```sh
python3 writer.py --file parking.py --function parking_fee_cents \
  --rules 'First hour free, then 150 cents on weekends or 250 on weekdays, capped at 1200.' \
  --export test_parking_generated.py
python3 -m unittest -v test_parking_generated
```

For your own file, use a synchronous function with positional `int` or `bool`
parameters and an `int` return annotation. Only use trusted files because
Python executes the module when loading it. Export the tests next to that file
and run them from the same directory.
