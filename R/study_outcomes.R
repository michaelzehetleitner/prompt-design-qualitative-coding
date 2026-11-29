source("R/study_scoring_rules.R")
# The bootstrap settings of the study. The study pipeline (_targets.R) and the pipeline of the generated
# scores (_targets_generated.R) read them here. Every run takes the study's 20,000 draws;
# the trial mode with 256 draws (rehearsal = TRUE) is off.
study_bootstrap <- list(seed = 20261121L, rehearsal = FALSE, final_draws = 20000L,
                        seed_offsets = c(second_seed = 50000L, third_seed = 100000L))
study_draws <- function(rehearsal, final_draws) if (rehearsal) 256L else final_draws

# One score file contains the validated, repeated judgments for a single dataset.
# The first matrix row is the observed sample. Remaining rows reuse the same
# random weights for each source cluster across questions, conditions and raters.

.study_abstention <- "not enough information"
.study_failure <- "response failure"
# A request the provider never ran: left out of scoring and reported (preregistration).
.study_not_run <- "not run by the provider"

.binary_flag <- function(x, name) {
  if (!all(x %in% c("0", "1"))) stop("Expected 0/1 in ", name)
  x == "1"
}

.read_score_file <- function(path) {
  x <- utils::read.csv(path, colClasses = "character", na.strings = NULL,
                       check.names = FALSE, stringsAsFactors = FALSE)
  keys <- c("data_origin", "dataset", "cluster_id", "target_id", "role", "question_id",
            "condition_id", "examples", "reasoning", "quote", "bundle", "rater", "reference",
            "verdict", "n_options", "is_derived", "quote_status", "reasoning_words")
  if (!all(keys %in% names(x)) || !nrow(x)) stop("Empty or incomplete study score file")
  # A score file without word similarity gets an empty column for it.
  if (!"quote_word_similarity" %in% names(x)) x$quote_word_similarity <- ""
  x <- x[, c(keys, "quote_word_similarity")]
  has_similarity <- !is.na(x$quote_word_similarity) & nzchar(x$quote_word_similarity)
  similarity <- suppressWarnings(as.numeric(x$quote_word_similarity))
  if (any(has_similarity & (!is.finite(similarity) | similarity < 0 | similarity > 1 |
                            x$quote_status != "unmatched")))
    stop("Invalid word similarity for a quotation")
  x$quote_word_similarity <- similarity
  if (length(unique(x$data_origin)) != 1L || !all(x$data_origin %in% c("synthetic", "real")))
    stop("Score file must contain exactly one identified data origin")
  if (length(unique(x$dataset)) != 1L ||
      !all(x$dataset %in% c("quali-trends", "civic", "persuasion", "goemotions")))
    stop("Score file must contain exactly one known dataset")
  identifiers <- c("cluster_id", "target_id", "question_id", "condition_id", "rater", "verdict")
  if (any(vapply(x[identifiers], function(v) any(!nzchar(v)), logical(1))))
    stop("Missing source identifier, rater or model verdict")
  for (name in c("examples", "reasoning", "quote", "is_derived")) {
    x[[name]] <- .binary_flag(x[[name]], name)
  }
  if (any(!grepl("^[2-9][0-9]*$|^1[0-9]+$", x$n_options))) stop("Invalid number of options")
  x$n_options <- as.integer(x$n_options)
  if (anyNA(x$n_options)) stop("Invalid number of options")
  if (any(nzchar(x$reasoning_words) & !grepl("^[0-9]+$", x$reasoning_words)))
    stop("Invalid length of written reasoning")
  x$reasoning_words <- as.numeric(x$reasoning_words)
  x
}

.verified_layout <- function(x, groups, grouping_levels) {
  factors <- c("examples", "reasoning", "quote", "bundle")
  grid <- unique(x[c("condition_id", factors)])
  if (nrow(grid) != 8L * length(grouping_levels) || anyDuplicated(grid$condition_id) ||
      anyDuplicated(grid[factors]) || !setequal(grid$bundle, grouping_levels))
    stop("Require all ", 8L * length(grouping_levels), " distinct, uniquely identified conditions")
  grid <- grid[order(grid$condition_id), ]
  rownames(grid) <- NULL
  quali <- x$dataset[1L] == "quali-trends"
  persuasion <- x$dataset[1L] == "persuasion"
  raters <- if (quali) c("A", "B") else "reference"
  # Civic: the two single coders are further references, each present when it coded a selected report.
  further <- if (quali) "B" else if (x$dataset[1L] == "civic") intersect(.civic_single_coders, unique(x$rater))
             else character()
  if (!setequal(unique(x$rater), union(raters, further))) stop("Wrong or missing reference rater")
  if (!quali && (any(x$n_options != 2L) ||
                 any(!x$reference %in% c("Yes", "No", "", .study_abstention)) ||
                 any(!x$verdict %in% c("Yes", "No", .study_abstention, .study_failure, .study_not_run))))
    stop("Invalid binary reference, verdict or number of options")
  if (persuasion && !setequal(unique(x$role), c("persuader", "persuadee")))
    stop("Require targets of both Persuasion speaker roles")
  targets <- unique(x[c("target_id", "cluster_id", "role")])
  questions <- unique(x[c("role", "question_id", "n_options", "is_derived")])
  if (anyDuplicated(targets$target_id) || anyDuplicated(questions$question_id))
    stop("Inconsistent source group, role or code specification")
  expected_sources <- groups$by_target[targets$target_id]
  if (!identical(groups$dataset, x$dataset[1L]) || !identical(groups$origin, x$data_origin[1L]) ||
      nrow(targets) != length(groups$by_target) || !identical(unname(expected_sources), targets$cluster_id))
    stop("Scored targets do not match the selected ", groups$unit, " identifiers")
  # The column is_derived stays in the score file for a stable layout; no code is derived.
  if (any(x$is_derived)) stop("Unexpected derived question")
  if (anyDuplicated(x[c("rater", "target_id", "question_id", "condition_id")]))
    stop("Duplicate judgment for rater, target, question and condition")
  # Rater-specific reference must be identical over conditions. Every target
  # must have every question for its role and the first reference rater; a
  # Quali-Trends interview has rater B, and a Civic report each single coder,
  # for all of its questions or not at all.
  expected <- sum(table(targets$role) * table(factor(questions$role, levels = names(table(targets$role)))))
  with_further <- sum(vapply(further, function(r) length(unique(x$target_id[x$rater == r])), integer(1)))
  refs <- unique(x[c("target_id", "question_id", "rater", "reference")])
  if (anyDuplicated(refs[c("target_id", "question_id", "rater")]) ||
      sum(refs$rater == raters[1L]) != expected || nrow(refs) != expected + with_further * nrow(questions) ||
      nrow(x) != nrow(grid) * nrow(refs))
    stop("Incomplete grid or reference changed across conditions")
  if (length(further)) {
    paired <- unique(x[c("target_id", "question_id", "condition_id", "verdict")])
    if (nrow(paired) != sum(x$rater == raters[1L]))
      stop("Model verdict must be identical for every reference rater")
  }
  grid
}

# Civic single coders, named after the codebook's numbering (rater_1: columns "i", rater_2: columns "e").
.civic_single_coders <- c("rater_1", "rater_2")

# A further reference covers only some units. Its view resamples those, with the same weights as the main
# view; exponential weights on a subset are a bootstrap of the subset.
.subset_weights <- function(weights, view) {
  subset <- weights[, sort(unique(view$cluster_id)), drop = FALSE]
  attributes(subset)[c("seed", "unit")] <- attributes(weights)[c("seed", "unit")]
  subset
}

# leave_out_one_sided: Yes/No codes only. TRUE leaves a code without any human-Yes judgment, or without any
# human-No judgment or human abstention, in the view out of the mean over the codes (marked in the per-code
# table); FALSE, the main analysis, keeps it in, where it gives no value. TRUE is used for the Civic single coders only.
.score_view <- function(x, grid, weights, quali, leave_out_one_sided = FALSE) {
  if (!isFALSE(leave_out_one_sided) && (quali || !isTRUE(leave_out_one_sided)))
    stop("Leaving out one-sided codes applies to Yes/No codes only")
  one_sided <- tapply(x$reference, x$question_id, function(r)
    !(any(r == "Yes") && any(.binary_second_side(r == "No", r == .study_abstention))))
  nc <- nrow(grid)
  # Judgments of requests the provider never ran: counted per setting, then left out of every count below.
  not_run <- x$verdict == .study_not_run
  provider_not_run <- tabulate(match(x$condition_id[not_run], grid$condition_id), nbins = nc)
  x <- x[!not_run, , drop = FALSE]
  nk <- ncol(weights)
  ci <- match(x$condition_id, grid$condition_id)
  ki <- match(x$cluster_id, colnames(weights))
  # A column is one condition; all source texts in one cluster share its row.
  cell <- ki + nk * (ci - 1L)
  split_rows <- split(seq_len(nrow(x)), x$question_id)
  count <- function(index) matrix(tabulate(cell[index], nbins = nk * nc), nrow = nk)
  missing <- x$reference == ""
  human_abst <- x$reference == .study_abstention
  failed <- x$verdict == .study_failure
  model_abst <- x$verdict == .study_abstention
  model_answered <- .model_answered(failed, model_abst)
  human_answered <- .human_answered(missing, human_abst)
  evaluable <- .scorable(human_answered, model_answered)
  # Quali-Trends only: judgments where the human abstained and the model's answer is valid.
  abstained_scorable <- quali & .human_abstained_scorable(human_abst, failed)
  allocations <- count(seq_len(nrow(x)))
  failures <- count(which(failed))
  valid <- .valid_responses(allocations, failures)
  # The abstention rate leaves out judgments without a human code and judgments where the human abstained.
  in_base <- .abstention_base(missing, human_abst)
  abstention <- .abstention_rate(weights %*% count(which(in_base & model_abst)),
                                 weights %*% .valid_responses(count(which(in_base)), count(which(in_base & failed))))
  dimnames(abstention) <- list(rownames(weights), grid$condition_id)
  accuracy <- matrix(0, nrow(abstention), ncol(abstention))
  diagnostics <- vector("list", length(split_rows))
  left_out <- leave_out_one_sided & unname(one_sided[names(split_rows)])
  for (j in seq_along(split_rows)) {
    i <- split_rows[[j]]
    m <- x$n_options[i[1L]]
    pos <- i[x$reference[i] == "Yes"]
    neg <- i[x$reference[i] == "No"]
    human_no <- x$reference[i] == "No"
    # Yes/No codes: the human-No texts and the human abstentions form the second share of answer quality.
    second <- i[.binary_second_side(human_no, human_abst[i])]
    second_scored <- i[.binary_second_side_scored(human_no, human_abst[i], model_answered[i], failed[i])]
    second_correct <- i[.binary_second_side_correct(human_no, human_abst[i], x$verdict[i] == "No", model_abst[i])]
    correct <- count(i[evaluable[i] & x$verdict[i] == x$reference[i]])
    answered_q <- count(i[evaluable[i]])
    positive <- count(pos[model_answered[pos]])
    negative <- count(neg[model_answered[neg]])
    planned_q <- colSums(count(i))
    failures_q <- colSums(count(i[failed[i]]))
    abstained_i <- i[abstained_scorable[i]]
    abstained_answered <- count(abstained_i)
    abstained_correct <- count(abstained_i[model_abst[abstained_i]])
    if (quali) {
      # Judgments with a human code: k = n_options. Judgments where the human abstained:
      # "not enough information" is one more possible answer.
      numerator <- .interview_score_sum(correct, answered_q, m) +
        .interview_score_sum(abstained_correct, abstained_answered, .options_with_abstention(m))
      question_score <- .ratio(colSums(numerator), colSums(answered_q + abstained_answered))
      # Answer quality of the code in every draw: its weighted sum of scores over its weighted number of
      # scored judgments.
      question_draw <- .ratio(weights %*% numerator, weights %*% (answered_q + abstained_answered))
      # Zero in every draw of a setting in which no judgment of the code with a human code was scored and
      # the model abstained on at least one of them. A code without any scored judgment otherwise keeps no
      # value, and so does the setting.
      zero_by_rule <- .quali_zero_by_rule(colSums(answered_q), colSums(count(i[human_answered[i] & model_abst[i]])))
      question_score[zero_by_rule] <- 0
      question_draw[, zero_by_rule] <- 0
    } else {
      true_pos <- count(pos[x$verdict[pos] == "Yes"])
      true_neg <- count(neg[x$verdict[neg] == "No"])
      # Second share: (no,no + abst,no + abst,abst) / (no,yes + no,no + abst,any).
      second_answered <- count(second_scored)
      second_right <- count(second_correct)
      question_draw <- .binary_accuracy(weights %*% true_pos, weights %*% positive,
                                        weights %*% second_right, weights %*% second_answered)
      # Zero in every draw where a denominator of the formula is 0: the model gave no scorable answer to all
      # human-Yes texts, or none to all human-No texts and human abstentions. A code without any human-Yes
      # text, or without any human-No text or human abstention, in the view keeps no value.
      zero_by_rule <- .binary_zero_by_rule(colSums(count(pos)), colSums(count(second)),
                                           colSums(positive), colSums(second_answered))
      question_draw[, zero_by_rule] <- 0
      question_score <- question_draw[1L, ]
    }
    if (!left_out[j]) accuracy <- accuracy + question_draw
    diagnostics[[j]] <- data.frame(
      condition_id = grid$condition_id, question_id = names(split_rows)[j],
      role = x$role[i[1L]], derived = x$is_derived[i[1L]], substantive_options = m,
      planned = planned_q, valid_responses = planned_q - failures_q, response_failures = failures_q,
      correct = colSums(correct),
      answered_scorable = colSums(answered_q), scorable_clusters = colSums(answered_q > 0),
      human_abstained_scored = if (quali) colSums(abstained_answered) else
        colSums(count(i[human_abst[i] & !failed[i]])),
      human_abstained_correct = if (quali) colSums(abstained_correct) else
        colSums(count(i[.binary_second_side_correct(FALSE, human_abst[i], x$verdict[i] == "No", model_abst[i])])),
      reference_unknown = colSums(count(i[missing[i]])),
      human_abstained = colSums(count(i[human_abst[i]])),
      model_abstained = colSums(count(i[model_abst[i]])),
      reference_positive = if (quali) NA else colSums(count(pos)),
      reference_negative = if (quali) NA else colSums(count(neg)),
      reference_positive_clusters = if (quali) NA else colSums(count(pos) > 0),
      reference_negative_clusters = if (quali) NA else colSums(count(neg) > 0),
      answered_positive = if (quali) NA else colSums(positive),
      answered_negative = if (quali) NA else colSums(negative),
      answered_positive_clusters = if (quali) NA else colSums(positive > 0),
      answered_negative_clusters = if (quali) NA else colSums(negative > 0),
      correct_positive = if (quali) NA else colSums(true_pos),
      correct_negative = if (quali) NA else colSums(true_neg),
      zero_by_abstention_rule = zero_by_rule, answered_accuracy = unname(question_score),
      left_out_of_mean = left_out[j], row.names = NULL
    )
  }
  # Answer quality of a setting: the plain mean over the codes, in both kinds of dataset.
  accuracy <- if (all(left_out)) accuracy * NA_real_ else accuracy / sum(!left_out)
  answered_total <- count(which(evaluable))
  dimnames(accuracy) <- dimnames(abstention)
  if (nk < 2L) {
    accuracy[-1L, ] <- NA_real_
    abstention[-1L, ] <- NA_real_
  }
  coverage <- data.frame(
    condition_id = grid$condition_id,
    planned = colSums(allocations), valid_responses = colSums(valid), response_failures = colSums(failures),
    provider_not_run = provider_not_run,
    human_substantive_model_answered = colSums(answered_total),
    human_substantive_model_abstained = colSums(count(which(human_answered & model_abst))),
    human_substantive_response_failure = colSums(count(which(human_answered & failed))),
    human_abstained_model_answered = colSums(count(which(human_abst & model_answered))),
    human_abstained_model_abstained = colSums(count(which(human_abst & model_abst))),
    human_abstained_response_failure = colSums(count(which(human_abst & failed))),
    unknown_reference_model_answered = colSums(count(which(missing & model_answered))),
    unknown_reference_model_abstained = colSums(count(which(missing & model_abst))),
    unknown_reference_response_failure = colSums(count(which(missing & failed)))
  )
  requested <- !failed & !x$is_derived & x$quote
  written <- which(!failed & !x$is_derived & !is.na(x$reasoning_words))
  prompt_diagnostics <- data.frame(
    condition_id = grid$condition_id,
    quote_requested = colSums(count(which(requested))),
    quote_matched = colSums(count(which(requested & x$quote_status == "verbatim"))),
    quote_no_passage = colSums(count(which(requested & x$quote_status == "no passage"))),
    quote_unmatched = colSums(count(which(requested & x$quote_status == "unmatched"))),
    yes_without_passage = colSums(count(which(requested & x$verdict %in% c("Yes", "Ja") & x$quote_status == "no passage"))),
    no_with_verbatim = colSums(count(which(requested & x$verdict %in% c("No", "Nein") & x$quote_status == "verbatim"))),
    reasoning_n = colSums(count(written))
  )
  prompt_diagnostics$quote_match_share <- .ratio(prompt_diagnostics$quote_matched, prompt_diagnostics$quote_requested)
  prompt_diagnostics$quote_no_passage_share <- .ratio(prompt_diagnostics$quote_no_passage,
                                                      prompt_diagnostics$quote_requested)
  prompt_diagnostics$quote_unmatched_share <- .ratio(prompt_diagnostics$quote_unmatched,
                                                     prompt_diagnostics$quote_requested)
  similarity <- which(requested & x$quote_status == "unmatched" & !is.na(x$quote_word_similarity))
  similarity_summary <- vapply(seq_len(nc), function(c) {
    vals <- x$quote_word_similarity[similarity[ci[similarity] == c]]
    quartiles <- if (length(vals)) quantile(vals, c(.25, .5, .75), names = FALSE) else rep(NA_real_, 3L)
    c(length(vals), quartiles)
  }, numeric(4L))
  prompt_diagnostics$quote_similarity_n <- as.integer(similarity_summary[1L, ])
  prompt_diagnostics$quote_similarity_q25 <- similarity_summary[2L, ]
  prompt_diagnostics$quote_similarity_median <- similarity_summary[3L, ]
  prompt_diagnostics$quote_similarity_q75 <- similarity_summary[4L, ]
  prompt_diagnostics$mean_reasoning_words <- vapply(seq_len(nc), function(c) {
    vals <- x$reasoning_words[written[ci[written] == c]]
    if (length(vals)) mean(vals) else NA_real_
  }, numeric(1))
  list(grid = grid, accuracy = accuracy, abstention = abstention, diagnostics = do.call(rbind, diagnostics),
       coverage = coverage, prompt_diagnostics = prompt_diagnostics,
       n_clusters = nk, dataset = x$dataset[1L], data_origin = x$data_origin[1L],
       bootstrap_seed = attr(weights, "seed"), bootstrap_unit = attr(weights, "unit"))
}

outcome_draws <- function(score_file, seed, draws, groups, grouping_levels) {
  x <- .read_score_file(score_file)
  grid <- .verified_layout(x, groups, grouping_levels)
  dataset <- x$dataset[1L]
  weights <- .cluster_weights(sort(unique(unname(groups$by_target))), seed, draws, dataset)
  attr(weights, "unit") <- groups$unit
  if (dataset == "quali-trends") {
    # Rater B covers only some interviews; its view resamples those (.subset_weights).
    b <- x[x$rater == "B", ]
    return(list(A = .score_view(x[x$rater == "A", ], grid, weights, TRUE),
                B = .score_view(b, grid, .subset_weights(weights, b), TRUE)))
  }
  main <- x[x$rater == "reference", ]
  results <- list(main = .score_view(main, grid, weights, FALSE))
  # Civic: one further view per single coder, on the reports that coder coded, with the weights of their
  # participants.
  for (coder in intersect(.civic_single_coders, unique(x$rater))) {
    view <- x[x$rater == coder, ]
    results[[coder]] <- .score_view(view, grid, .subset_weights(weights, view), FALSE, leave_out_one_sided = TRUE)
  }
  results
}
