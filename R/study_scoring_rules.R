# Units the study weights and their counts in the dataset selection audits.
study_bootstrap_units <- function() list(
  civic = c(unit = "participant", count = "selected_people"),
  quali_trends = c(unit = "interview", count = "selected_clusters"),
  persuasion = c(unit = "dialogue", count = "selected_dialogues"),
  goemotions = c(unit = "discussion thread", count = "selected_threads")
)

# Keep the selection's target-to-source mapping independent of the repeated
# score rows. Count validation ties the IDs to the unit recorded by each reader.
selected_bootstrap_groups <- function(file, task, policy) {
  selection <- jsonlite::read_json(file, simplifyVector = FALSE)
  dataset <- gsub("_", "-", task, fixed = TRUE)
  if (!identical(dataset, gsub("_", "-", selection$dataset, fixed = TRUE)) ||
      length(policy) != 2L || !identical(names(policy), c("unit", "count")) ||
      !length(selection$targets) || !selection$data_origin %in% c("synthetic", "real"))
    stop("Missing or inconsistent bootstrap registration for ", task)
  ids <- function(field) vapply(selection$targets, `[[`, character(1L), field)
  target <- ids("target_id")
  source <- ids("cluster_id")
  if (anyNA(target) || anyNA(source) || any(!nzchar(target)) || any(!nzchar(source)) ||
      anyDuplicated(target) || !all(ids("dataset") == dataset) ||
      !identical(length(target), selection$audit$selected_targets) ||
      !identical(length(unique(source)), selection$audit[[policy[["count"]]]]))
    stop("Invalid selected target or ", policy[["unit"]], " identifiers for ", task)
  if (task == "quali_trends" && !identical(target, source))
    stop("Each Quali-Trends interview must be its own bootstrap unit")
  list(dataset = dataset, origin = selection$data_origin, unit = policy[["unit"]],
       by_target = setNames(source, target))
}

.cluster_weights <- function(cluster_ids, seed, draws, dataset) {
  if (length(seed) != 1L || !is.finite(seed) || seed != trunc(seed) ||
      length(draws) != 1L || !is.finite(draws) || draws < 2L || draws != trunc(draws))
    stop("Require an integer seed and at least two bootstrap draws")
  # Independently reproducible streams by dataset, including inside targets workers.
  local_seed <- as.double(seed) %% 2147483647
  for (ch in utf8ToInt(dataset)) local_seed <- (local_seed * 131 + ch) %% 2147483647
  had_rng <- exists(".Random.seed", envir = globalenv(), inherits = FALSE)
  if (had_rng) old_rng <- get(".Random.seed", envir = globalenv())
  on.exit(if (had_rng) assign(".Random.seed", old_rng, envir = globalenv())
          else if (exists(".Random.seed", globalenv(), inherits = FALSE)) rm(".Random.seed", envir = globalenv()))
  set.seed(as.integer(local_seed), kind = "Mersenne-Twister")
  weights <- matrix(stats::rexp(length(cluster_ids) * draws), nrow = draws, byrow = TRUE)
  # Zero has probability zero theoretically. Redraw an exact zero from the RNG.
  while (any(weights == 0)) weights[weights == 0] <- stats::rexp(sum(weights == 0))
  weights <- rbind(1, weights)
  dimnames(weights) <- list(c("observed", paste0("draw", seq_len(draws))), cluster_ids)
  attr(weights, "seed") <- as.integer(local_seed)
  weights
}

.ratio <- function(numerator, denominator) {
  result <- numerator / denominator
  result[denominator == 0] <- NA_real_
  result
}

# The rules below are stated as formulas in the preregistration (Q4), which checks on each render
# that they have not changed.

# The human reference is a substantive code: present and not an abstention.
.human_answered <- function(missing, human_abstained) !missing & !human_abstained

# The model gave a substantive answer: valid and not an abstention.
.model_answered <- function(failed, model_abstained) !failed & !model_abstained

# A judgment enters answer quality when both sides gave a substantive answer.
.scorable <- function(human_answered, model_answered) human_answered & model_answered

.valid_responses <- function(planned, failures) planned - failures

# A judgment enters the abstention rate when it has a human code that is not an abstention; among those, the model's
# valid answers form the base. This holds in all datasets.
.abstention_base <- function(missing, human_abstained) !missing & !human_abstained

.abstention_rate <- function(model_abstentions, valid) .ratio(model_abstentions, valid)

.binary_accuracy <- function(correct_yes, answered_yes, correct_no, answered_no) {
  .ratio(correct_yes, answered_yes) + .ratio(correct_no, answered_no) - 1
}

# Yes/No codes: the second share of answer quality covers the human-No texts and the human abstentions.
.binary_second_side <- function(human_no, human_abstained) human_no | human_abstained

# Yes/No codes: a human-No text enters the second share with a substantive model answer, a human abstention
# with any valid model answer (Yes, No or a model abstention).
.binary_second_side_scored <- function(human_no, human_abstained, model_answered, failed) {
  (human_no & model_answered) | (human_abstained & !failed)
}

# Yes/No codes: in the second share the model is correct with No, and on a human abstention also with a
# model abstention.
.binary_second_side_correct <- function(human_no, human_abstained, model_no, model_abstained) {
  ((human_no | human_abstained) & model_no) | (human_abstained & model_abstained)
}

# A Yes/No code scores 0 in a setting when it has both sides (a human-Yes text, and a human-No text or a
# human abstention) but a denominator of its formula is 0: the model gave no scorable answer to all human-Yes
# texts, or none to all texts of the second side.
.binary_zero_by_rule <- function(reference_yes, reference_no, answered_yes, answered_no) {
  reference_yes > 0 & reference_no > 0 & (answered_yes == 0 | answered_no == 0)
}

.interview_score_sum <- function(correct, answered, options) {
  correct - (answered - correct) / (options - 1)
}

# Quali-Trends: a judgment where the human abstained enters answer quality when the model's answer
# is valid; it is correct when the model abstained too and incorrect when it gave a code.
.human_abstained_scorable <- function(human_abstained, failed) human_abstained & !failed

# Where the human abstained, "not enough information" counts as one more possible answer.
.options_with_abstention <- function(options) options + 1L

# Quali-Trends: answer quality is 0 when no judgment with a human code entered it and the model
# abstained on at least one judgment with a human code.
.quali_zero_by_rule <- function(scored_coded, abstained_coded) scored_coded == 0 & abstained_coded > 0
