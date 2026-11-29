# Confirm the R graph uses the selected participants, interviews, dialogues
# and discussion threads for its score/selection cross-check.
source("R/study_outcomes.R")
graph <- targets::tar_manifest(fields = c(name, command))
units <- eval(parse(text = graph$command[graph$name == "bootstrap_units"]))
expected_units <- c(civic = "participant", quali_trends = "interview",
                    persuasion = "dialogue", goemotions = "discussion thread")
stopifnot(identical(vapply(units, `[[`, "", "unit"), expected_units))
edges <- targets::tar_network(targets_only = TRUE)$edges
for (task in names(units)) {
  group_target <- paste0("bootstrap_groups_", task)
  stopifnot(paste0("outcomes_", task) %in% edges$to[edges$from == group_target],
            paste0("import_", task) %in% edges$from[edges$to == group_target],
            "bootstrap_units" %in% edges$from[edges$to == group_target])
  ids <- c("t1", "t2", "t3")
  sources <- if (task == "quali_trends") ids else c("source1", "source1", "source2")
  dataset <- gsub("_", "-", task, fixed = TRUE)
  make_target <- function(id, source) list(target_id = id, cluster_id = source, dataset = dataset)
  count_key <- units[[task]][["count"]]
  audit <- list(selected_targets = length(ids))
  audit[[count_key]] <- length(unique(sources))
  selection <- list(dataset = task, data_origin = "synthetic", audit = audit,
                    targets = unname(Map(make_target, ids, sources)))
  path <- tempfile(fileext = ".json")
  jsonlite::write_json(selection, path, auto_unbox = TRUE)
  groups <- selected_bootstrap_groups(path, task, units[[task]])
  stopifnot(identical(groups$by_target, setNames(sources, ids)), identical(groups$unit, expected_units[[task]]))
  selection$audit[[count_key]] <- audit[[count_key]] + 1L
  jsonlite::write_json(selection, path, auto_unbox = TRUE)
  stopifnot(inherits(try(selected_bootstrap_groups(path, task, units[[task]]), silent = TRUE), "try-error"))
  unlink(path)
}
cat("Four registered Bayesian bootstrap units and their import dependencies passed.\n")
