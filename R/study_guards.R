# The run expects either invented ("synthetic") or real data; anything else stops. Real data pass only
# when the release gate is on: release_gate is study_release_gate()'s answer, NULL while
# Preregistration-Published is empty.
.check_expected_origin <- function(expected_origin, release_gate) {
  stopifnot(is.character(expected_origin), length(expected_origin) == 1L,
            expected_origin %in% c("synthetic", "real"),
            is.null(release_gate) || (is.list(release_gate) && setequal(names(release_gate), c("address", "date"))))
  if (identical(expected_origin, "real") && is.null(release_gate))
    stop("Real data are refused while Preregistration-Published in R/collection_policy.dcf is empty")
  expected_origin
}

# Every sample carries the expected origin. Synthetic runs use invented fixtures with no
# released real text group; real runs use no fixture.
.check_sample_origin <- function(samples, development_sources, expected_origin, release_gate) {
  .check_expected_origin(expected_origin, release_gate)
  stopifnot(setequal(names(samples), names(development_sources)),
            all(vapply(samples, function(x) identical(x$data_origin, expected_origin), logical(1))))
  if (identical(expected_origin, "synthetic")) {
    stopifnot(all(vapply(development_sources, function(source)
      identical(source$native_operation, "fixture") && !length(source$released_real_groups), logical(1))))
  } else {
    stopifnot(all(vapply(development_sources, function(source)
      !identical(source$native_operation, "fixture"), logical(1))))
  }
  TRUE
}

check_study_run <- function(inputs, usage, views, comparisons, development_sources, grouping_levels,
                            expected_origin, release_gate) {
  read_record <- function(path) jsonlite::read_json(path, simplifyVector = FALSE)
  samples <- lapply(inputs, read_record)
  volumes <- lapply(usage, read_record)
  .check_sample_origin(samples, development_sources, expected_origin, release_gate)
  # All datasets share one system instruction.
  introduction <- unique(vapply(volumes, "[[", "", "system_instruction"))
  stopifnot(length(introduction) == 1L)
  # All datasets have the same prompt settings, and the grid uses the configured grouping levels.
  primary <- lapply(views, function(v) if ("A" %in% names(v)) v$A else v$main)
  grid <- primary[[1L]]$grid
  stopifnot(all(vapply(primary, function(v) setequal(v$grid$condition_id, grid$condition_id), logical(1))))
  stopifnot(setequal(grid$bundle, grouping_levels))
  # The GoEmotions caps are numbers.
  caps <- samples$goemotions$audit$production_targets
  stopifnot(is.numeric(caps$per_emotion), is.numeric(caps$neutral))
  civic <- samples$civic$audit
  candidate_counts <- unlist(civic$positive_counts, use.names = TRUE)
  below_threshold <- candidate_counts < civic$minimum_yes_reports
  retained_ids <- vapply(samples$civic$questions, `[[`, "", "id")
  stopifnot(length(civic$minimum_yes_reports) == 1L,
            setequal(names(candidate_counts)[!below_threshold], retained_ids),
            setequal(names(candidate_counts)[below_threshold], names(civic$excluded_low_support)))
  .cohort_workload(volumes, samples$civic, samples$quali_trends)
  # One quotation effect on abstention per dataset in its main human reference, and exactly one margin per outcome.
  effects <- comparisons$main_effects
  for (dataset in names(primary)) {
    view <- if ("A" %in% names(views[[dataset]])) "A" else "main"
    quote_effect <- effects$estimate[effects$dataset == dataset & effects$view == view &
                                    effects$outcome == "abstention" & effects$factor1 == "quote"]
    stopifnot(length(quote_effect) == 1L)
  }
  for (outcome in study_main_outcomes) {
    rows <- unique(effects[effects$outcome == outcome, c("margin", "margin_provisional")])
    stopifnot(nrow(rows) == 1L)
  }
  TRUE
}
