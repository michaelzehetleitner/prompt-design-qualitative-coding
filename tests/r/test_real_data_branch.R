# The pipeline on real data, read from its definition without running a target. Copies of the pipeline get
# a settings file with the release gate on and Data-Origin real, or synthetic for comparison; the study's
# own settings file stays as it is, and no data are read. Run from the project root.
source("R/study_targets.R")
repo <- normalizePath(".")
pipeline_copy <- function(origin) {
  copy <- tempfile(paste0(origin, "-branch-"))
  dir.create(file.path(copy, "R"), recursive = TRUE)
  stopifnot(all(file.copy(c("_targets.R", "renv.lock", "_quarto.yml"), copy)),
            all(file.copy(list.files("R", full.names = TRUE), file.path(copy, "R"))),
            all(file.symlink(file.path(repo, intersect(c("src", ".venv"), list.files(repo, all.files = TRUE))),
                             copy)))
  policy <- file.path(copy, "R", "collection_policy.dcf")
  settings <- readLines(policy)
  settings <- sub("^Preregistration-Published:.*$", "Preregistration-Published: https://osf.io/abcde 2026-01-15",
                  settings)
  writeLines(sub("^Data-Origin:.*$", paste("Data-Origin:", origin), settings), policy)
  stopifnot(identical(study_data_origin(policy), origin))
  copy
}
copy <- pipeline_copy("real")
invented_copy <- pipeline_copy("synthetic")
policy <- file.path(copy, "R", "collection_policy.dcf")

graph_in <- function(folder) {
  old <- setwd(folder)
  on.exit(setwd(old))
  targets <- targets::tar_manifest(fields = c("name", "command", "format", "cue_mode"))
  targets$flat <- gsub("\\s+", " ", targets$command)  # one line each to search, as deparse wraps long commands
  list(targets = targets, edges = targets::tar_network(targets_only = TRUE, outdated = FALSE)$edges)
}
real <- graph_in(copy)
synthetic <- graph_in(invented_copy)
command <- function(graph, name) graph$targets$command[graph$targets$name == name]
flat <- function(graph, name) graph$targets$flat[graph$targets$name == name]
field <- function(graph, name, what) graph$targets[[what]][graph$targets$name == name]
upstream <- function(graph, name) graph$edges$from[graph$edges$to == name]
options_in <- function(text) regmatches(text, gregexpr('"--[a-z-]+"', text))[[1L]]
datasets <- c("goemotions", "civic", "persuasion", "quali_trends")

# The import reads the original files from the dataset folder, with the seed and the selection options of
# the invented run. The files are hashed and listed anew on every run, so a change reruns the import.
for (task in datasets) {
  import <- flat(real, paste0("import_", task))
  stopifnot(grepl('"original"', import, fixed = TRUE),
            grepl(paste0('"--root", original_source_', task, "$root"), import, fixed = TRUE),
            grepl('"--seed", sample_seed', import, fixed = TRUE),
            !grepl("--archive", import, fixed = TRUE), !grepl("native_", import, fixed = TRUE),
            identical(setdiff(options_in(import), '"--root"'),
                      setdiff(options_in(flat(synthetic, paste0("import_", task))), '"--archive"')),
            identical(flat(real, paste0("original_source_", task)),
                      sprintf('original_inputs(python_runtime, "%s")', task)),
            identical(field(real, paste0("original_source_", task), "cue_mode"), "always"),
            identical(field(real, paste0("original_files_", task), "format"), "file"),
            all(paste0(c("original_source_", "original_files_"), task) %in% upstream(real, paste0("import_", task))))
}
sources <- eval(parse(text = command(real, "development_sources")),
                list(expected_data_origin = "real", dataset_ids = datasets))
stopifnot(all(vapply(sources, `[[`, "", "native_operation") == "original"))
# The listing (check_sources.py --inputs) stops with its reason when the files are not there; an empty
# folder stands in for Quali-Trends. Its answer is read as the folder and the file paths.
empty <- tempfile("no-originals-")
dir.create(empty)
Sys.setenv(QUALI_DATASET_DIR = empty)
refusal <- tryCatch({ original_inputs(study_python(), "quali_trends"); "" }, error = conditionMessage)
Sys.unsetenv("QUALI_DATASET_DIR")
stopifnot(grepl("not ready for the import: quali_trends: missing", refusal, fixed = TRUE),
          grepl(normalizePath(empty), refusal, fixed = TRUE))
listed <- file.path(empty, "listed.txt")
writeLines("invented", listed)
listing <- file.path(empty, "listing")
writeLines(c("#!/bin/sh", sprintf("echo '{\"root\": \"%s\", \"files\": [\"%s\"]}'", empty, listed)), listing)
Sys.chmod(listing, "755")
stopifnot(identical(original_inputs(list(path = listing), "civic"), list(root = empty, files = listed)))

# Outputs go to data/preregistration/real: every Python stage writes into the folder of the expected
# origin, and the expected origin of these settings is real. It must match the origin the graph was
# defined for.
staged <- real$targets$name[grepl("python_stage(", real$targets$flat, fixed = TRUE)]
origin_command <- command(real, "expected_data_origin")
invented_policy <- file.path(invented_copy, "R", "collection_policy.dcf")
stopifnot(setequal(staged, outer(c("import", "prompts", "answers", "score", "usage", "batch_plan"), datasets, paste,
                                  sep = "_")),
          all(startsWith(real$targets$flat[real$targets$name %in% staged],
                         "python_stage(python_runtime, expected_data_origin,")),
          all(vapply(c(staged, "development_sources", "result_tables"),
                     function(name) "expected_data_origin" %in% upstream(real, name), logical(1))),
          identical(eval(parse(text = origin_command), list(collection_policy_file = policy)), "real"),
          inherits(try(eval(parse(text = origin_command), list(collection_policy_file = invented_policy)),
                       silent = TRUE), "try-error"))
stub <- list(path = unname(Sys.which("true")))
stopifnot(nzchar(stub$path),
          identical(python_stage(stub, "real", character(), "stage_import", "civic", "selected.json", "{output}"),
                    file.path("data", "preregistration", "real", "civic", "selected.json")),
          identical(python_stage(stub, "synthetic", character(), "stage_import", "civic", "selected.json", "{output}"),
                    file.path("data", "preregistration", "synthetic", "civic", "selected.json")))

# No fixture is built, no pilot is built from real prompts and no answers are simulated; the invented run
# still has all three. (The lists of their code files stay in the graph; nothing calls them.)
pilot_building <- c("pilot_requests", "pilot_submission_file", "pilot_files")
stopifnot(!any(startsWith(real$targets$name, "native_")), !any(pilot_building %in% real$targets$name),
          !any(grepl('"fixture"|"--archive"|checked_interview_plan|"stage_(pilot_requests|pilot_result|answers)"',
                     real$targets$flat)),
          sum(grepl('"stage_(pilot_requests|pilot_result|answers)"', synthetic$targets$flat)) == 6L,
          all(paste0("native_", datasets) %in% synthetic$targets$name), all(pilot_building %in% synthetic$targets$name))

# The answers targets convert the sending command's results file of their dataset (stage_sent_answers.py),
# with the study's retry and repair rules. The results file is looked for anew on every run; without it the
# target stops and names the sending command.
for (task in datasets) {
  answers <- flat(real, paste0("answers_", task))
  stopifnot(grepl('"stage_sent_answers"', answers, fixed = TRUE),
            grepl(paste0("sent_results_", task), answers, fixed = TRUE),
            grepl('"--max-retries", response_max_retries', answers, fixed = TRUE),
            grepl("repair_before_retry", answers, fixed = TRUE),
            all(c(paste0("sent_results_", task), "sent_answers_worker") %in% upstream(real, paste0("answers_", task))),
            identical(field(real, paste0("sent_results_", task), "cue_mode"), "always"),
            identical(field(real, paste0("sent_results_", task), "format"), "file"),
            !paste0("sent_results_", task) %in% synthetic$targets$name)
}
results_home <- tempfile("results-")
dir.create(results_home)
old <- setwd(results_home)
absent_results <- tryCatch(sent_results("real", "civic"), error = conditionMessage)
dir.create(file.path("data", "preregistration", "real", "main"), recursive = TRUE)
writeLines("{}", file.path("data", "preregistration", "real", "main", "civic-results.jsonl"))
present_results <- sent_results("real", "civic")
setwd(old)
stopifnot(grepl("send_batches.py main", absent_results, fixed = TRUE),
          grepl("civic-results.jsonl", absent_results, fixed = TRUE),
          identical(present_results, file.path("data", "preregistration", "real", "main", "civic-results.jsonl")))
unlink(results_home, recursive = TRUE)

# The main run's sizes are fixed settings (Main-Answer-Token-Cap, Main-Requests-Per-Upload-File),
# not the pilot's sizing file: the batch plans of both origins take them, and nothing on
# real data reads the pilot's file or needs its status "calibrated".
sizes <- c("main_answer_token_cap", "main_requests_per_upload_file")
stopifnot(!"pilot_calibration" %in% real$targets$name, !exists("calibrated_pilot"),
          !any(grepl("batch-calibration|calibrated", real$targets$flat)),
          identical(eval(parse(text = command(real, "main_answer_token_cap")),
                         list(collection_policy_file = policy)), 16384L),
          identical(eval(parse(text = command(real, "main_requests_per_upload_file")),
                         list(collection_policy_file = policy)), 1000L))
for (graph in list(real, synthetic)) {
  for (task in datasets) {
    plan <- flat(graph, paste0("batch_plan_", task))
    stopifnot(grepl('"--answer-token-cap", main_answer_token_cap', plan, fixed = TRUE),
              grepl('"--requests-per-upload-file", main_requests_per_upload_file', plan, fixed = TRUE),
              !grepl("pilot", plan, fixed = TRUE),
              all(sizes %in% upstream(graph, paste0("batch_plan_", task))))
  }
}
unlink(c(copy, invented_copy, empty), recursive = TRUE)
cat("test_real_data_branch.R: all checks passed\n")
