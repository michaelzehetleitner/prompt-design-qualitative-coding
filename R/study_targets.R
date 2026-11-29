# R owns the dependency graph. Only inputs to a given stage belong in its target.
stage_files <- function(...) file.path("src/quali_coding/preregistration", c(...))

# The shared helpers live in the study_common package, this repository's own code under src/study_common.
# The configured interpreter says where it is installed; its files join the lists below.
shared_folder <- function(runtime) {
  answer <- processx::run(runtime$path, c("-c", "import pathlib, study_common; print(pathlib.Path(study_common.__file__).parent)"))
  trimws(answer$stdout)
}
shared_files <- function(folder, ...) file.path(folder, c(...))

collection_integer <- function(file, field) {
  value <- read.dcf(file, fields = field)[, 1L]
  if (length(value) != 1L || is.na(value) || !grepl("^(0|[1-9][0-9]*)$", value))
    stop("Expected one nonnegative integer in collection policy field ", field)
  as.integer(value)
}

collection_logical <- function(file, field) {
  value <- read.dcf(file, fields = field)[, 1L]
  if (length(value) != 1L || is.na(value) || !value %in% c("TRUE", "FALSE"))
    stop("Expected one TRUE/FALSE value in collection policy field ", field)
  unname(value == "TRUE")
}

collection_words <- function(file, field) {
  value <- read.dcf(file, fields = field)[, 1L]
  words <- if (length(value) == 1L && !is.na(value)) trimws(strsplit(value, ",", fixed = TRUE)[[1L]])
  if (!length(words) || anyDuplicated(words) || !all(grepl("^[a-z][a-z-]*$", words)))
    stop("Expected distinct comma-separated names in collection policy field ", field)
  words
}

collection_text <- function(file, field) {
  value <- read.dcf(file, fields = field)[, 1L]
  if (length(value) != 1L || is.na(value) || !nzchar(trimws(value)))
    stop("Expected one nonempty value in collection policy field ", field)
  trimws(unname(value))
}

# The field's one entry, which may be empty. read.dcf keeps only the last of repeated fields, so the
# field lines are counted first. The Python reader in collection_policy.py applies the same rules.
.policy_entry <- function(file, field) {
  fields <- sub(":.*", "", grep("^[^[:space:]][^:]*:", readLines(file, warn = FALSE), value = TRUE))
  value <- read.dcf(file, fields = field)[, 1L]
  if (!identical(fields[tolower(fields) == tolower(field)], field) || length(value) != 1L || is.na(value))
    stop("Expected exactly one ", field, " entry in the collection policy")
  trimws(unname(value))
}

# Empty while the preregistration is unpublished: then NULL. Once published, the entry holds its address
# (https://doi.org/10.… or https://osf.io/…), one space and the publication date (YYYY-MM-DD, not in the
# future); then a list with address and date. Anything else stops.
study_release_gate <- function(policy) {
  field <- "Preregistration-Published"
  value <- .policy_entry(policy, field)
  if (!nzchar(value)) return(NULL)
  pattern <- "^(https://doi\\.org/10\\.[!-~]+|https://osf\\.io/[!-~]+) ([1-9][0-9]{3}-[0-9]{2}-[0-9]{2})$"
  if (!grepl(pattern, value, perl = TRUE))
    stop(field, " must be empty or 'https://doi.org/10.… YYYY-MM-DD' or 'https://osf.io/… YYYY-MM-DD': ", value)
  address <- sub(pattern, "\\1", value, perl = TRUE)
  day <- sub(pattern, "\\2", value, perl = TRUE)
  published <- as.Date(day, format = "%Y-%m-%d", optional = TRUE)
  if (is.na(published) || !identical(format(published, "%Y-%m-%d"), day))
    stop(field, " has no calendar date: ", day)
  if (published > Sys.Date()) stop(field, " has a date in the future: ", day)
  list(address = address, date = day)
}

# The formats the pipeline renders the preregistration in: html, pdf or both (first HTML, then PDF).
preregistration_output <- function(policy) {
  value <- .policy_entry(policy, "Preregistration-Output")
  switch(value, html = "html", pdf = "pdf", both = c("html", "pdf"),
         stop("Preregistration-Output must be html, pdf or both: ", value, call. = FALSE))
}

# Invented ("synthetic") or real data. Real data require a published preregistration.
study_data_origin <- function(policy) {
  origin <- .policy_entry(policy, "Data-Origin")
  if (!origin %in% c("synthetic", "real")) stop("Data-Origin must be synthetic or real: ", origin)
  if (is.null(study_release_gate(policy)) && identical(origin, "real"))
    stop("Data-Origin is real, but Preregistration-Published is empty: ",
         "real data are used only after the preregistration is published")
  origin
}

# The settings file R and Python share. It is looked for from the working folder upwards: the pipeline
# runs in the repository, the preregistration in preregistration/.
study_policy_file <- function(start = getwd()) {
  folder <- normalizePath(start, mustWork = TRUE)
  repeat {
    candidate <- file.path(folder, "R", "collection_policy.dcf")
    if (file.exists(candidate)) return(candidate)
    parent <- dirname(folder)
    if (identical(parent, folder)) stop("No R/collection_policy.dcf in ", start, " or a folder above it")
    folder <- parent
  }
}

# The model and how it is called, the same in every prompt setting. The preregistration reads these too.
# The cap on answer tokens per request: generous for the pilot; for the main run, a fixed cap, and a fixed
# number of requests per upload file (no pilot is sent). The factor on the longest
# pilot answer belongs to the pilot's sizing, which the main run does not read.
study_settings_from <- function(policy) {
  list(model = collection_text(policy, "Study-Model"),
       reasoning_effort = collection_text(policy, "Study-Reasoning-Effort"),
       runs_per_prompt = collection_integer(policy, "Runs-Per-Prompt"),
       pilot_answer_token_cap = collection_integer(policy, "Pilot-Answer-Token-Cap"),
       main_answer_token_cap_factor = collection_integer(policy, "Main-Answer-Token-Cap-Factor"),
       main_answer_token_cap = collection_integer(policy, "Main-Answer-Token-Cap"),
       main_requests_per_upload_file = collection_integer(policy, "Main-Requests-Per-Upload-File"))
}

study_settings <- study_settings_from(study_policy_file())

study_sources <- function(shared) {
  dependencies <- function(task, book, ...) {
    c(stage_files(paste0(task, ".py"), "../paths.py", ...),
      file.path("codebook/rehearsal", paste0(book, ".json")))
  }
  list(
    goemotions = dependencies("goemotions", "goemotions", "collection_policy.py", "../dataset_adapters/goemotions.py"),
    civic = dependencies("civic", "civic-identity", "civic_eligibility.py", "collection_policy.py", "../dataset_adapters/_xlsx.py", "../human.py", "synthetic_xlsx.py"),
    persuasion = c(dependencies("persuasion", "persuasion-for-good", "../dataset_adapters/persuasion_for_good.py",
                                "../dataset_adapters/_xlsx.py", "../human.py", "synthetic_xlsx.py", "collection_policy.py"),
                   shared_files(shared, "coder_common.py")),
    quali_trends = c(dependencies("quali_trends", "quali-trends", "../dataset_adapters/quali_trends.py",
                                  "../extract.py", "../human.py", "../codebook.py",
                                  "synthetic_xlsx.py", "synthetic_interview.py",
                                  "synthetic_interview_evidence.py", "synthetic_interview_scenes.py"),
                     "codebook/rating_contract.json", shared_files(shared, "coder_common.py"))
  )
}

checked_interview_plan <- function(path) {
  plan <- utils::read.csv(path)
  lengths <- plan$spoken_words
  stopifnot(identical(plan$subset, rep(c("main", "training"), c(24L, 10L))),
            is.integer(lengths), !anyNA(lengths), all(lengths > 0L))
  path
}

# The run's output folder, one per data origin (study_data_origin()), so invented and real data never
# share a file. The pipeline passes its expected_data_origin target, so switching the origin reruns
# every target that writes here.
study_folder <- function(origin) {
  stopifnot(is.character(origin), length(origin) == 1L, origin %in% c("synthetic", "real"))
  file.path("data", "preregistration", origin)
}

# Where each dataset's texts come from: the invented fixture, or the original files for real data.
study_development_sources <- function(datasets, origin) {
  operation <- switch(origin, synthetic = "fixture", real = "original",
                      stop("Data-Origin must be synthetic or real: ", origin))
  setNames(lapply(datasets, function(dataset)
    list(native_operation = operation, released_real_groups = character(0))), datasets)
}

# The dataset folder and the files the original import opens, as check_sources.py lists them: by path,
# without opening one. The pipeline hashes the files, so the import reruns when one of them changes.
original_inputs <- function(runtime, task) {
  answer <- processx::run(runtime$path, c("-B", "-m", "quali_coding.preregistration.check_sources",
                                          "--inputs", task),
                          env = c("current", PYTHONPATH = normalizePath("src")), error_on_status = FALSE)
  if (answer$status != 0L)
    stop("The original files of ", task, " are not ready for the import: ", trimws(answer$stderr), call. = FALSE)
  inputs <- jsonlite::fromJSON(answer$stdout)
  stopifnot(is.character(inputs$root), length(inputs$root) == 1L, dir.exists(inputs$root),
            is.character(inputs$files), length(inputs$files) > 0L, all(file.exists(inputs$files)))
  list(root = inputs$root, files = inputs$files)
}

# On real data, the answers come from the sending command (send_batches.py main): its results file of the
# dataset, which the pipeline converts into the records the scoring reads (stage_sent_answers.py).
sent_results <- function(origin, task) {
  path <- file.path(study_folder(origin), "main", paste0(task, "-results.jsonl"))
  if (!file.exists(path))
    stop("No answers for ", task, " yet: ", path, " is written by the sending command (send_batches.py main)",
         call. = FALSE)
  path
}

python_version <- function(path) {
  # A file that exists is no proof: cloud sync can replace interpreter links by text files.
  if (!nzchar(path)) return(NA_character_)
  answer <- tryCatch(suppressWarnings(system2(path, "--version", stdout = TRUE, stderr = TRUE,
                                              stdin = nullfile(), timeout = 10)),
                     error = function(e) character())
  answer <- grep("^Python [0-9]+\\.[0-9]+", answer, value = TRUE)
  if (length(answer) != 1L) return(NA_character_)
  number <- numeric_version(regmatches(answer, regexpr("[0-9]+(\\.[0-9]+)+", answer)))
  if (number >= "3.12") answer else NA_character_
}

study_python <- function() {
  # Project environment first, then a uv-managed Python 3.12, then python3 on the search path.
  uv <- Sys.which("uv")
  managed <- if (nzchar(uv)) tryCatch(suppressWarnings(
    system2(uv, c("python", "find", "--no-project", "--system", "3.12"),
            stdout = TRUE, stderr = FALSE, timeout = 10)), error = function(e) character())
  candidates <- unname(c(file.path(".venv", "bin", "python"), managed, Sys.which("python3")))
  for (path in candidates) {
    version <- python_version(path)
    # Keep a virtual environment's executable path: resolving its link selects the base Python
    # without the environment's packages, among them this project's own study_common.
    if (!is.na(version)) return(list(path = file.path(normalizePath(dirname(path)), basename(path)), version = version))
  }
  stop("Python 3.12 or newer is required; no working interpreter among: ",
       paste(candidates[nzchar(candidates)], collapse = ", "))
}

# R must be the version recorded in renv.lock, Quarto the version required in _quarto.yml.
# The pipeline and the preregistration call this before anything else runs.
check_study_versions <- function(repo = ".") {
  check_r_version(file.path(repo, "renv.lock"))
  check_quarto_version(file.path(repo, "_quarto.yml"))
}

check_r_version <- function(lockfile, running = as.character(getRversion())) {
  recorded <- jsonlite::read_json(lockfile)$R$Version
  if (!is.character(recorded) || length(recorded) != 1L) stop("No R version recorded in ", lockfile)
  if (!identical(running, recorded))
    stop("This study is set up for R ", recorded, " (recorded in ", basename(lockfile), "), but this is R ",
         running, ". Run it with R ", recorded, ".", call. = FALSE)
  invisible(recorded)
}

check_quarto_version <- function(config, running = quarto_version()) {
  line <- grep("^quarto-required:", readLines(config), value = TRUE)
  required <- gsub("^quarto-required:|[\"'[:space:]]", "", line)
  if (length(required) != 1L || !grepl("^[0-9]+(\\.[0-9]+)+$", required))
    stop("Expected one exact version in quarto-required in ", config)
  if (!identical(running, required))
    stop("This study is set up for Quarto ", required, " (quarto-required in ", basename(config),
         "), but the quarto command is ", if (is.na(running)) "missing" else paste("version", running),
         ". Run it with Quarto ", required, ".", call. = FALSE)
  invisible(required)
}

quarto_version <- function() {
  answer <- tryCatch(processx::run("quarto", "--version")$stdout, error = function(e) NA_character_)
  trimws(answer)
}

# origin is the expected_data_origin target: it chooses the output folder (study_folder()).
python_stage <- function(runtime, origin, dependencies, module, task, file, args) {
  if (!all(file.exists(dependencies))) stop("Missing code dependency for ", module)
  output <- file.path(study_folder(origin), task, file)
  processx::run(runtime$path, c("-B", "-m", paste0("quali_coding.preregistration.", module),
                  vapply(args, function(x) if (identical(x, "{output}")) output else as.character(x), "")),
                env = c("current", PYTHONPATH = normalizePath("src")), echo = FALSE)
  output
}

# One dataset's targets. The data origin (study_data_origin(), read once in _targets.R) decides how the
# texts come in: invented data from a fixture archive; real data from the original files, which are
# hashed so that the import reruns when one of them changes. On real data, the answers come from the
# sending command, not from this pipeline.
targets_for_task <- function(task, files, stream, origin) {
  stopifnot(length(origin) == 1L, origin %in% c("synthetic", "real"))
  real <- identical(origin, "real")
  ref <- function(stage) as.name(paste(stage, task, sep = "_"))
  bind <- function(stage, command, mapped = list(), file = TRUE, cue = targets::tar_option_get("cue")) {
    targets::tar_target_raw(as.character(ref(stage)), do.call(substitute, list(command, mapped)),
                            format = if (file) "file" else "rds", cue = cue)
  }
  fixture_args <- if (identical(task, "quali_trends"))
    quote(c("--interview-plan", checked_interview_plan(quali_trends_interview_plan))) else NULL
  selection_args <- switch(task,
    civic = quote(c("--minimum-yes-reports", civic_minimum_yes_reports, "--civic-context", civic_context)),
    goemotions = quote(c("--reference-votes", goemotions_votes_for_an_emotion,
                         "--emotion-target", goemotions_comments_per_emotion,
                         "--neutral-target", goemotions_neutral_comments)),
    persuasion = quote(c("--stratum-cap", persuasion_sentences_per_label)))
  intake <- if (real) list(
    # Listed anew on every run, so a file added to the folder is noticed. The listing opens no file.
    bind("original_source", quote(original_inputs(python_runtime, TASK)), list(TASK = task), file = FALSE,
         cue = targets::tar_cue(mode = "always")),
    bind("original_files", quote(SOURCE$files), list(SOURCE = ref("original_source"))),
    bind("import", quote(python_stage(python_runtime, expected_data_origin, c(import_worker, READER, FILES),
                       "stage_import", TASK, "selected.json",
                       c(TASK, "original", "{output}", "--root", SOURCE$root, "--seed", sample_seed, SELECTION_ARGS))),
         list(READER = ref("reader"), FILES = ref("original_files"), SOURCE = ref("original_source"), TASK = task,
              SELECTION_ARGS = selection_args))
  ) else list(
    bind("native", quote(python_stage(python_runtime, expected_data_origin, c(import_worker, READER),
                       "stage_import", TASK, "native.zip",
                       c(TASK, development_sources[[TASK]]$native_operation, "{output}", FIXTURE_ARGS))),
         list(READER = ref("reader"), TASK = task, FIXTURE_ARGS = fixture_args)),
    bind("import", quote(python_stage(python_runtime, expected_data_origin, c(import_worker, READER),
                       "stage_import", TASK, "selected.json",
                       c(TASK, "import", "{output}", "--archive", NATIVE, "--seed", sample_seed, SELECTION_ARGS))),
         list(READER = ref("reader"), NATIVE = ref("native"), TASK = task, SELECTION_ARGS = selection_args))
  )
  answers <- if (real) quote(python_stage(python_runtime, expected_data_origin, sent_answers_worker,
                                          "stage_sent_answers", TASK, "responses.jsonl.gz",
                                          c(RESULTS, "{output}", "--max-retries", response_max_retries,
                                            if (repair_before_retry) "--repair-before-retry" else "--no-repair-before-retry")))
  else quote({
    # One archived outcome per scheduled request. Formatting retries belong to that outcome.
    stopifnot("The main study allows exactly one independent run per prompt." =
                identical(independent_runs_per_prompt, 1L))
    python_stage(python_runtime, expected_data_origin, answer_worker, "stage_answers", TASK, "responses.jsonl.gz",
                 c(PROMPTS, "{output}", answer_seed, synthetic_scenario, "--max-retries", response_max_retries,
                   if (repair_before_retry) "--repair-before-retry" else "--no-repair-before-retry"))
  })
  # The sending command's results file, checked anew on every run: it is written outside the pipeline.
  sent <- if (real) list(bind("sent_results", quote(sent_results(expected_data_origin, TASK)), list(TASK = task),
                              cue = targets::tar_cue(mode = "always")))
  # Real data: the prompts must match the registered freeze value of the dataset, else the stage stops.
  # On invented data the command stays as it was, so finished targets are not rebuilt.
  prompt_args <- if (real)
    quote(c(INPUT, "{output}", order_seed, "--grouping-levels", grouping_levels,
            "--frozen", prompt_freeze_file, "--dataset", TASK))
  else quote(c(INPUT, "{output}", order_seed, "--grouping-levels", grouping_levels))
  c(list(bind("reader", as.call(c(quote(c), as.list(files))))), intake, sent, list(
    bind("prompts", bquote(python_stage(python_runtime, expected_data_origin, prompt_worker, "stage_prompts", TASK,
                       "requests.jsonl.gz", .(prompt_args))),
         list(INPUT = ref("import"), TASK = task)),
    bind("answers", answers, list(PROMPTS = ref("prompts"), TASK = task, RESULTS = ref("sent_results"))),
    bind("score", quote(python_stage(python_runtime, expected_data_origin, score_worker, "stage_score", TASK,
                       "judgments.csv.gz",
                       c(INPUT, PROMPTS, ANSWERS, "{output}", "--max-retries", response_max_retries,
                         if (repair_before_retry) "--repair-before-retry" else "--no-repair-before-retry",
                         "--grouping-levels", grouping_levels))),
         list(INPUT = ref("import"), PROMPTS = ref("prompts"), ANSWERS = ref("answers"), TASK = task)),
    bind("usage", quote(python_stage(python_runtime, expected_data_origin, usage_worker, "stage_usage", TASK,
                       "usage.json", c(PROMPTS, "{output}"))), list(PROMPTS = ref("prompts"), TASK = task)),
    bind("batch_plan", quote(python_stage(python_runtime, expected_data_origin, batch_plan_worker,
         "stage_batch_plan", TASK, "batch-layout.json",
         c(PROMPTS, "{output}", study_model, study_reasoning_effort, batch_upload_limit_bytes,
           "--answer-token-cap", main_answer_token_cap,
           "--requests-per-upload-file", main_requests_per_upload_file))),
         list(PROMPTS = ref("prompts"), TASK = task)),
    bind("bootstrap_groups", quote(selected_bootstrap_groups(INPUT, TASK, bootstrap_units[[TASK]])),
         list(INPUT = ref("import"), TASK = task), file = FALSE),
    bind("outcomes", quote(outcome_draws(SCORES, bootstrap_seed + STREAM, bootstrap_draws, GROUPS, grouping_levels)),
         list(SCORES = ref("score"), STREAM = stream, GROUPS = ref("bootstrap_groups")), file = FALSE)
  ))
}
