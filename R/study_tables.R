# Export the outcome and comparison tables of the statistical analysis as CSV files.
.publish_file <- function(path, write) {
  dir.create(dirname(path), recursive = TRUE, showWarnings = FALSE)
  pending <- tempfile(tmpdir = dirname(path))
  on.exit(unlink(pending))
  write(pending)
  if (!file.rename(pending, path)) stop("Could not publish ", path)
  path
}

.observed_tables <- function(views) {
  collected <- list(per_condition = list(), per_question = list(), coverage = list(), prompt_checks = list())
  for (dataset in names(views)) for (view in names(views[[dataset]])) {
    v <- views[[dataset]][[view]]
    tag <- data.frame(data_origin = v$data_origin, dataset = v$dataset, view = view)
    condition <- cbind(v$grid, answered_accuracy = v$accuracy[1L, ],
                       abstention = v$abstention[1L, ])
    fields <- list(per_condition = condition, per_question = v$diagnostics,
                   coverage = v$coverage, prompt_checks = v$prompt_diagnostics)
    for (name in names(fields)) {
      rows <- fields[[name]]
      collected[[name]][[length(collected[[name]]) + 1L]] <- cbind(tag[rep(1L, nrow(rows)), ], rows)
    }
  }
  lapply(collected, function(pieces) do.call(rbind, pieces))
}

# Every table carries the expected origin in each row.
.check_table_origin <- function(tables, expected_origin, release_gate) {
  .check_expected_origin(expected_origin, release_gate)
  stopifnot(all(vapply(tables, function(table) all(table$data_origin == expected_origin), logical(1))))
  TRUE
}

# folder: the run's output folder; the generated data set with planted effects has its own.
# kappa: the named kappa tables of study_kappa() (R/study_kappa.R), written like the other tables.
study_tables <- function(views, comparisons, bootstrap_check, study_checks, expected_origin, release_gate,
                         folder = study_folder(expected_origin), kappa = list()) {
  stopifnot(isTRUE(study_checks))
  .check_expected_origin(expected_origin, release_gate)
  stability <- bootstrap_check$disagreements
  stability$data_origin <- rep(expected_origin, nrow(stability))
  tables <- c(.observed_tables(views), comparisons, list(bootstrap_disagreements = stability), kappa)
  .check_table_origin(tables, expected_origin, release_gate)
  export <- function(name) .publish_file(file.path(folder, paste0(name, ".csv")),
      function(path) utils::write.csv(tables[[name]], path, row.names = FALSE, na = ""))
  unname(vapply(names(tables), export, ""))
}

# The code files results.qmd sources, and the style file its HTML loads. Both pipelines watch them, so that a change
# to any of them renders the report again; a file the report starts to source or load belongs in this list.
results_code_files <- c("R/study_targets.R", "R/study_comparisons.R", "styles/sage-look.css")

# Renders the preregistration (preregistration/preregistration.qmd) next to its source in the given formats, in
# order (preregistration_output()): HTML as its header sets it, PDF with the settings file (A4 paper). The
# document reads values from this repository's study code through its Python, so that code comes first on the
# Python path, as in python_stage(). Returns the rendered files.
render_preregistration <- function(source, formats, pdf_settings) {
  stopifnot(length(formats) > 0L, all(formats %in% c("html", "pdf")))
  env <- c("current", PYTHONPATH = normalizePath("src"))
  vapply(formats, function(format) {
    options <- if (identical(format, "pdf")) c("--metadata-file", normalizePath(pdf_settings, mustWork = TRUE))
    processx::run("quarto", c("render", source, "--to", format, options), env = env, echo = FALSE)
    rendered <- sub("\\.qmd$", paste0(".", format), source)
    if (!file.exists(rendered)) stop("Quarto wrote no ", rendered)
    rendered
  }, "", USE.NAMES = FALSE)
}

# Renders the results report (results.qmd) or its Supplement (supplement.qmd, which builds the report once more to
# collect its tables and figures). Without tables: the study's document, as HTML next to the source, from the study's
# tables. With tables (a folder) and label: the same document from that folder's tables, written under the source's
# name as HTML into that folder.
# pagetitle, if given, is the browser-tab title; the report's own title stays.
# figures, if given (with tables only): the picture files the report writes into their folder (its parameter
# figures). They are removed first and must exist afterwards; the result lists them after the report.
render_results <- function(source, ..., tables = NULL, label = NULL, output_folder = tables, sensitivity = NULL,
                           pagetitle = NULL, figures = NULL) {
  title <- if (!is.null(pagetitle)) c("-M", paste0("pagetitle:", pagetitle))
  if (is.null(tables)) {
    processx::run("quarto", c("render", source, title), echo = FALSE)
    return(sub("\\.qmd$", ".html", source))
  }
  stopifnot(dir.exists(tables), dir.exists(output_folder), is.character(label), length(label) == 1L)
  name <- paste0(sub("\\.qmd$", "", basename(source)), "-", basename(tables), ".html")
  options <- c("-P", paste0("tables:", normalizePath(tables)), "-P", paste0("label:", label))
  if (!is.null(sensitivity)) options <- c(options, "-P", paste0("sensitivity:", normalizePath(sensitivity, mustWork = TRUE)))
  if (!is.null(figures)) {
    folder <- unique(dirname(figures))
    stopifnot(length(folder) == 1L, !anyDuplicated(figures))
    dir.create(folder, recursive = TRUE, showWarnings = FALSE)
    unlink(figures)
    options <- c(options, "-P", paste0("figures:", normalizePath(folder)))
  }
  processx::run("quarto", c("render", source, "--output", name, options, title), echo = FALSE)
  rendered <- file.path(dirname(source), name)
  report <- file.path(output_folder, sub("\\.qmd$", ".html", basename(source)))
  if (!file.rename(rendered, report)) stop("Could not move the report to ", report)
  missing <- figures[!file.exists(as.character(figures))]
  if (length(missing)) stop("The report wrote no ", paste(missing, collapse = ", "))
  c(report, figures)
}
