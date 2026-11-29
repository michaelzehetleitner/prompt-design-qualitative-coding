# Language models in qualitative research: How prompt design affects agreement with humans (QUALM)

Code and materials of the study QUALM: the preregistration, the prompts and codebooks, the pipeline that
builds the prompts, scores the language model's answers and computes the agreement with human coders,
and the reports.

The preregistration and the report of synthetic results can be read as web pages at
<https://michaelzehetleitner.github.io/prompt-design-qualitative-coding/>.

This repository runs without the original data and without access to the language model: by default the
pipeline uses invented data. Results computed from invented data are not findings of the study.

## Install

[uv](https://docs.astral.sh/uv/) with Python in the version recorded in `.python-version` (uv fetches it if
needed), R and Quarto in the versions recorded in `renv.lock` and `_quarto.yml`. Where a recorded R package has
no ready-built version for your system, R compiles it; on macOS that needs Apple's command-line developer tools.

```sh
uv sync
Rscript -e 'renv::restore(prompt = FALSE)'
```

Both commands download the recorded package versions and need the network. Run them in this folder: the first
start of R here downloads `renv` itself and then installs the R packages into this project, not into your
personal R library.

## Tests

```sh
uv run python -m pytest -q
for t in tests/r/*.R; do Rscript "$t"; done
```

## Run

```sh
Rscript -e 'targets::tar_make()'
```

This runs the pipeline and renders the reports. The setting `Data-Origin` in `R/collection_policy.dcf`
chooses the data: `synthetic` (invented data, the default) or the original data, which are not part of
this repository.

## Run on the original data

Only after the preregistration is published, with the original data in `data/datasets/` and the fields
`Preregistration-Published` and `Data-Origin: real` set in `R/collection_policy.dcf`. In this order:

```sh
# 1. request files and upload layouts
Rscript -e 'targets::tar_make(names = tidyselect::starts_with("batch_plan_"))'
# 2. dry run of the sending command: counts and the highest possible cost; then send
uv run python -m quali_coding.preregistration.send_batches main
uv run python -m quali_coding.preregistration.send_batches main --send --limit-usd <limit>
# 3. from the answers to the reports
Rscript -e 'targets::tar_make()'
```

A plain `targets::tar_make()` before the answers exist stops at the missing answers files. Do not write
request files by hand into `data/preregistration/real/`, and finish the sending before step 3.

## Licence

Code: MIT (see `LICENSE`). Text, reports and invented data: CC BY 4.0.

Parts from others keep their own licences:

- `_extensions/michaelzehetleitner/apaquarto/`: the Quarto extension apaquarto by W. Joel Schneider
  (<https://github.com/wjschne/apaquarto>), version 5.0.16 with changes. Licence: CC0 1.0 Universal.
  It brings a citation style (see below) and the ORCID iD icon; ORCID and the iD icon are trademarks of
  ORCID, Inc.
- `styles/fonts/`: four fonts of the Latin Modern collection by B. Jackowski and J. M. Nowacki. Licence:
  GUST Font License; see `styles/fonts/README-lm.txt`.
- `preregistration/apa.csl` and `_extensions/michaelzehetleitner/apaquarto/apa.csl`: the APA citation style of the
  Citation Style Language project (<https://citationstyles.org/>). Licence: CC BY-SA 3.0; each file names its
  authors and its licence in its header.

## Registration

The preregistration of this study is archived at Zenodo: <https://doi.org/10.5281/zenodo.24651434>.
The registered state of this repository carries the tag `v1.0`; its record at Zenodo: <https://doi.org/10.5281/zenodo.24657847>.
