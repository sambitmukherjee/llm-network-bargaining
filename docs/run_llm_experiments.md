# Run a new LLM experiment

Start with the offline example below to check configuration, prompts, logging and analysis. Then select a model for a live experiment. New runs are saved separately from the paper's 160 episodes. To recalculate the paper, use [Reproduce the paper](reproduce_paper.md).

## Install

From the repository root, using Python 3.14:

```sh
python3.14 -m venv .venv
.venv/bin/python -m pip install -e .
```

An existing [paper reproduction environment](reproduce_paper.md#1-install-the-environment) also works. Run all commands below from the repository root.

## Try four episodes offline

```sh
.venv/bin/python -m llm_network_bargaining.experiments plan --config configs/examples/llm_small.yaml
.venv/bin/python -m llm_network_bargaining.experiments run --config configs/examples/llm_small.yaml --output outputs/experiments/llm_demo
.venv/bin/python -m llm_network_bargaining.experiments validate --output outputs/experiments/llm_demo
.venv/bin/python -m llm_network_bargaining.experiments analyze --output outputs/experiments/llm_demo
```

The [example](../configs/examples/llm_small.yaml) runs two four-round episodes in each information setting on the three-node line. A deterministic equal-split agent supplies the replies through a fake model client. This tests the request, quiz and game workflow without an API key or network access. The results are labelled `offline_fixture` and are a software demonstration, not LLM observations.

`plan` shows the episode count, settings and seeds before running anything. `validate` checks saved records and replays the game. `analyze` writes a readable report to `outputs/experiments/llm_demo/analysis/summary/README.md`, with CSV and JSON results beside it.

Use a fresh output directory for each batch. If `llm_demo` already exists, choose another name in every command for that batch.

## Configure a live model

Make a local copy of the example:

```sh
mkdir -p outputs/configs
cp configs/examples/llm_small.yaml outputs/configs/my_llm.yaml
```

Edit `outputs/configs/my_llm.yaml` in your text editor. Replace `models.participant.model_id` with a model available to your account. The placeholder model ID is rejected in live mode.

| Setting | What to choose |
| --- | --- |
| `name` | A lowercase experiment name |
| `networks` | One or more of `pair`, `line3`, `line4`, `line5`, `star3`, `star4`, `stem`, `triangle` |
| `knowledge` | `full_map` for the whole network, `own_links` for each agent's neighbors, or both |
| `episodes` | Episodes per network, information setting and model assignment |
| `rounds` | Rounds per episode; each round has three phases and each deal divides 24 points |
| `seed` | Controls experiment environments, displayed names and turn orders |
| `models` | Model aliases, provider, model ID, response settings and optional prices |
| `assignments` | Which model alias acts at each network position |

The implemented provider is `openai`. Choose completion and reasoning settings supported by your model. The example sets `max_completion_tokens: 300`, `reasoning_effort: "none"` and `prompt_cache: implicit`. Optional settings include `temperature` and `timeout_s`; the [configuration definitions](../src/llm_network_bargaining/config.py) list the fields.

To compare different models within one network, declare another alias under `models`. An assignment can then use `default: participant` with `per_network: {line3: {B: other_model}}`. Replace `other_model` with that declared alias. Overrides can also name a node class, such as `A|C`.

Set the three price fields in the model configuration if you want a cost estimate. The example's zero prices mean “not priced,” so its estimate is unavailable. Estimates are planning aids, not spending limits.

## Run live episodes

Live collection sends paid requests. Keep the API key in the shell environment. To enter it without echoing it, type the first command, paste the key and press Enter:

```sh
read -s OPENAI_API_KEY
export OPENAI_API_KEY
```

Check the plan, then start collection:

```sh
.venv/bin/python -m llm_network_bargaining.experiments plan --config outputs/configs/my_llm.yaml --live
.venv/bin/python -m llm_network_bargaining.experiments run --config outputs/configs/my_llm.yaml --output outputs/experiments/my_live_run --live --workers 2
```

`plan` makes no model calls, including with `--live`. Only the live `run` command starts collection. The experiment seed is not an API sampling seed, and new model responses need not match the historical study. Live collection has been checked with offline clients; no paid requests were used to validate these examples.

## Resume and inspect results

```sh
.venv/bin/python -m llm_network_bargaining.experiments status --output outputs/experiments/llm_demo
.venv/bin/python -m llm_network_bargaining.experiments run --output outputs/experiments/llm_demo --resume
```

Resume uses the saved configuration and keeps completed episode files unchanged. An interrupted episode restarts from its beginning; failed and partial attempts are retained. LLM episodes are retried up to three attempts. `status` reports any work still pending. A live resume also needs `--live` and an API key. Changing the experiment settings, collection mode, code or recorded runtime requires a new batch; changing `--workers` alone is allowed.

| Output inside the batch directory | Contents |
| --- | --- |
| `experiment.json`, `input.yaml` | Saved settings, planned jobs, seeds and software identity |
| `logs/` | Episode records, replies, quizzes and attempt history |
| `execution.json`, `artifacts.json`, `checks/` | Collection status, completed-file checksums and validation results |
| `analysis/summary/` | Readable summary, episode outcomes, class means, efficiency and uncertainty intervals |

Analysis uses the second half of each episode: rounds 3–4 in this example. To keep another analysis using all rounds:

```sh
.venv/bin/python -m llm_network_bargaining.experiments analyze --output outputs/experiments/llm_demo --window all --bootstrap 2000 --analysis-seed 1 --analysis-name all_rounds
```

Use a new `--analysis-name` when recalculating an analysis. An inclusive range such as `--window 2:4` is also accepted. The [methods reference](data_and_methods.md#analysis-of-new-experiments) defines the averages, bootstrap intervals and treatment of no-trade outcomes.

Within the repository, batch outputs must be under `outputs/experiments/<name>/`. An external output directory is also accepted if it is fresh or belongs to the same saved batch. The collector protects the saved paper data and uses an execution lock to prevent concurrent writers.
