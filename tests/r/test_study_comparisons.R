# Rscript tests/r/test_study_comparisons.R, from the project or package root
file_arg <- grep("^--file=", commandArgs(FALSE), value = TRUE)
if (length(file_arg)) {
  test_path <- normalizePath(sub("^--file=", "", file_arg[1L]))
  source(file.path(dirname(dirname(dirname(test_path))), "R", "study_comparisons.R"))
} else source(file.path("R", "study_comparisons.R"))

grouping_levels <- c("single", "quarters", "halves", "all")
grid <- expand.grid(examples = c(FALSE, TRUE), reasoning = c(FALSE, TRUE),
                    quote = c(FALSE, TRUE), bundle = grouping_levels,
                    KEEP.OUT.ATTRS = FALSE, stringsAsFactors = FALSE)
grid$condition_id <- paste0("condition", seq_len(nrow(grid)))
make_view <- function(slope, varying = FALSE) {
  n <- 50L
  # Constant pair differences test zero spread and exact ties; the second
  # benchmark contains genuine spread to exercise the joint posterior band.
  effect <- if (varying) c(slope, seq(slope - .04, slope + .04, length.out = n)) else rep(slope, n + 1L)
  acc <- .2 + outer(effect, as.numeric(grid$examples)) +
    outer(rep(.04, n + 1L), as.numeric(grid$reasoning & grid$examples))
  abst <- .2 - outer(effect, as.numeric(grid$examples))
  colnames(acc) <- colnames(abst) <- grid$condition_id
  list(grid = grid, accuracy = acc, abstention = abst, data_origin = "synthetic")
}
views <- list(first = list(A = make_view(.1), B = make_view(0)),
              second = list(main = make_view(.3, TRUE), further = make_view(.2)))
result <- compare_study(views, grouping_levels, accuracy_margin = .01, abstention_margin = .01)
main <- subset(result$main_effects, dataset == "first" & view == "A" & outcome == "accuracy")
# The supplied order of grouping levels fixes the direction of each grouping contrast.
turned <- subset(compare_study(views, rev(grouping_levels))$main_effects,
                 dataset == "first" & view == "A" & outcome == "accuracy" & factor1 == "bundle")
stopifnot(identical(turned$low1[1L], "all"), identical(main$low1[main$factor1 == "bundle"][1L], "single"))
# A registered level without data, or data for an unregistered level, stops the comparison.
stopifnot(inherits(try(compare_study(views, c(grouping_levels, "thirds")), silent = TRUE), "try-error"),
          inherits(try(compare_study(views, grouping_levels[-1L]), silent = TRUE), "try-error"))
stopifnot(nrow(main) == 9L, isTRUE(all.equal(main$estimate[main$factor1 == "examples"], .12)))
# The label of a difference: one interval for each of the eight labels, with a tolerance of .02.
cases <- data.frame(
  lower = c(.03, -.09, .005, -.015, -.01, .01, -.05, -.01),
  upper = c(.09, -.03, .015, -.005, .01, .05, -.01, .05),
  label = c("credibly relevant positive", "credibly relevant negative",
            "credibly positive, practically equivalent", "credibly negative, practically equivalent",
            "practically equivalent", "credibly positive", "credibly negative", "inconclusive"))
labelled <- .contrast_labels(cases$lower, cases$upper, rep(.02, 8L), rep("estimated", 8L))
stopifnot(identical(labelled$label, cases$label), setequal(labelled$label, study_contrast_labels$label),
          identical(labelled$direction, study_contrast_labels$direction),
          identical(labelled$size, study_contrast_labels$size))
# Without a tolerance, or without an estimate, there is no label of the eight.
stopifnot(identical(.contrast_labels(.03, .09, NA_real_, "estimated")$label, "margin pending"),
          identical(.contrast_labels(NA_real_, NA_real_, .02, "required setting unscored")$label,
                    "required setting unscored"))
# compare_study() labels every contrast of main effects and interactions.
for (name in c("main_effects", "interactions")) {
  rows <- result[[name]]
  stopifnot(all(c("direction", "size", "label") %in% names(rows)),
            all(rows$label %in% c(study_contrast_labels$label, "margin pending", "required setting unscored")))
}
stopifnot(identical(main$label[main$factor1 == "examples"], "credibly relevant positive"))
# The maximum absolute pairwise interaction contrast: the effect of examples is .06, .05, .03 and .01 at the four
# numbers of codes per prompt, so the largest effect minus the smallest is .05; the other two-level factors have
# no effect at any number.
by_level <- c(single = .06, quarters = .05, halves = .03, all = .01)
planted <- .5 + grid$examples * by_level[grid$bundle]
as_rows <- function(scale) {
  x <- outer(scale, planted - .5) + .5
  colnames(x) <- grid$condition_id
  x
}
study_levels <- .prompt_levels(grouping_levels)
largest <- .max_interaction_contrasts(as_rows(c(1, 1, 1)), grid, study_levels, margin = .02)
stopifnot(identical(largest$factor1, c("examples", "reasoning", "quote")), all(largest$factor2 == "bundle"),
          isTRUE(all.equal(largest$estimate, c(.05, 0, 0))), isTRUE(all.equal(largest$lower, c(.05, 0, 0))),
          identical(largest$label, c("credibly relevant", "practically equivalent", "practically equivalent")))
# Draws in which it is .01 or .05: the interval reaches across a tolerance of .02.
mixed <- .max_interaction_contrasts(as_rows(c(1, rep(c(.2, 1), 50L))), grid, study_levels, margin = .02)
stopifnot(isTRUE(all.equal(c(mixed$lower[1L], mixed$upper[1L]), c(.01, .05))),
          identical(mixed$label[1L], "inconclusive"))
stopifnot(all(.max_interaction_contrasts(as_rows(c(1, 1, 1)), grid, study_levels, NA_real_)$label == "margin pending"))
# compare_study() returns it for the three pairs with the number of codes per prompt, per dataset, view and outcome.
stopifnot(nrow(subset(result$interaction_max_contrasts, dataset == "first" & view == "A" & outcome == "accuracy")) == 3L,
          all(result$interaction_max_contrasts$estimate >= 0))
# Comparison across datasets: per contrast the number of datasets with each label, from the main human reference
# of each dataset (first: A, second: main). The counts of one contrast add up to the two datasets.
counts <- result$dataset_label_counts
contrast_key <- with(counts, paste(table, outcome, factor1, low1, high1, factor2, low2, high2))
stopifnot(all(counts$of == 2L), all(tapply(counts$datasets, contrast_key, sum) == 2L),
          setequal(counts$table, c("main_effects", "interactions", "interaction_max_contrasts")),
          # nine main-effect contrasts, three interactions of two-level factors, three maximum contrasts
          length(unique(contrast_key[counts$outcome == "accuracy"])) == 15L)
own_examples <- subset(result$main_effects, outcome == "accuracy" & factor1 == "examples" &
                         ((dataset == "first" & view == "A") | (dataset == "second" & view == "main")))
counted <- subset(counts, table == "main_effects" & outcome == "accuracy" & factor1 == "examples")
stopifnot(nrow(own_examples) == 2L,
          identical(as.integer(table(factor(own_examples$label, counted$label))), counted$datasets))
# Per candidate of a best set the number of datasets whose best set holds it.
set_counts <- result$dataset_best_set_counts
own_sets <- subset(result$best_sets, (dataset == "first" & view == "A") | (dataset == "second" & view == "main"))
stopifnot(all(set_counts$of == 2L), all(set_counts$datasets >= 0L & set_counts$datasets <= 2L),
          sum(set_counts$datasets) == sum(own_sets$in_winner_set),
          nrow(subset(set_counts, outcome == "accuracy" & family == "bundle")) == 4L,
          nrow(subset(set_counts, outcome == "accuracy" & family == "all four factors")) == 32L)
# One answer per prompt factor (RQ1) from the labels of its contrasts.
answer_of <- function(labels) .factor_answers(data.frame(dataset = "d", view = "main", outcome = "accuracy",
                                                         factor1 = "bundle", label = labels))$answer
stopifnot(identical(answer_of(c("practically equivalent", "credibly relevant negative", "inconclusive")),
                    "credibly relevant"),
          identical(answer_of(c("practically equivalent", "credibly positive, practically equivalent",
                                "credibly negative, practically equivalent")), "practically equivalent"),
          identical(answer_of(c("practically equivalent", "credibly positive")), "inconclusive"),
          identical(answer_of(c("practically equivalent", "inconclusive")), "inconclusive"),
          # A contrast without one of the eight labels: credibly relevant still wins, otherwise its status.
          identical(answer_of(c("required setting unscored", "credibly relevant positive")), "credibly relevant"),
          identical(answer_of(c("practically equivalent", "required setting unscored")), "required setting unscored"),
          identical(answer_of(c("margin pending", "margin pending")), "margin pending"),
          identical(answer_of(c("inconclusive", "margin pending")), "margin pending"))
# compare_study() gives one answer per factor, dataset, view and outcome; examples are credibly relevant for
# accuracy in the first dataset (estimate .12, tolerance .01).
answers <- result$factor_answers
stopifnot(nrow(answers) == 4L * 4L * 2L, !anyDuplicated(answers[c("dataset", "view", "outcome", "factor")]),
          identical(subset(answers, dataset == "first" & view == "A" & outcome == "accuracy")$factor,
                    c("examples", "reasoning", "quote", "bundle")),
          identical(subset(answers, dataset == "first" & view == "A" & outcome == "accuracy")$contrasts,
                    c(1L, 1L, 1L, 6L)),
          identical(subset(answers, dataset == "first" & view == "A" & outcome == "accuracy" &
                             factor == "examples")$answer, "credibly relevant"),
          all(answers$answer %in% c("credibly relevant", "practically equivalent", "inconclusive")))
# Per factor and outcome the number of datasets with each answer, from the main human reference of each dataset.
answer_counts <- result$dataset_factor_answer_counts
own_answers <- subset(answers, (dataset == "first" & view == "A") | (dataset == "second" & view == "main"))
stopifnot(all(answer_counts$of == 2L),
          all(tapply(answer_counts$datasets, paste(answer_counts$outcome, answer_counts$factor), sum) == 2L),
          nrow(merge(answer_counts, aggregate(list(datasets = own_answers$dataset),
                                              own_answers[c("outcome", "factor", "answer")], length))) ==
            nrow(answer_counts))
# Interaction contrasts only for the three pairs of two-level factors.
pairs <- subset(result$interactions, dataset == "first" & view == "A" & outcome == "accuracy")
stopifnot(nrow(pairs) == 3L, identical(paste(pairs$factor1, pairs$factor2),
                                       c("examples reasoning", "examples quote", "reasoning quote")))
stopifnot(isTRUE(all.equal(subset(pairs, factor1 == "examples" & factor2 == "reasoning")$estimate, .04)))
second <- subset(result$main_effects, dataset == "second" & view == "main" & outcome == "accuracy" & factor1 == "examples")
stopifnot(isTRUE(all.equal(second$estimate, .32)))
# Two groups of candidates per dataset, view and outcome: the numbers of codes per prompt and all settings.
stopifnot(setequal(result$best_sets$family, c("bundle", "all four factors")),
          nrow(subset(result$best_sets, dataset == "first" & view == "A" & outcome == "accuracy")) == 4L + 32L)
# Examples help in both outcomes (higher accuracy, lower abstention), with reasoning also for accuracy: only the
# settings with them are in the best set of all settings, tied in every draw.
for (outcome_name in c("accuracy", "abstention")) {
  b <- subset(result$best_sets, dataset == "first" & view == "A" & outcome == outcome_name &
              family == "all four factors")
  best <- grid$condition_id[grid$examples & (grid$reasoning | outcome_name == "abstention")]
  stopifnot(all(b$status == "ranked"), setequal(b$setting[b$in_winner_set], best),
            all(b$p_best[b$in_winner_set] == 1 / length(best)), all(b$p_best[!b$in_winner_set] == 0))
}
# The number of codes per prompt has no effect: its four levels tie in every draw.
tie <- subset(result$best_sets, dataset == "first" & view == "A" & outcome == "accuracy" & family == "bundle")
stopifnot(nrow(tie) == 4L, all(tie$status == "ranked"), all(tie$p_best == .25), all(tie$in_winner_set))

# Different draws can disagree on the winner: both candidates share the probability of being best and both are
# in the best set.
alternating <- rbind(c(.5, .5), matrix(rep(c(.505, .495, .495, .505), 25), ncol = 2, byrow = TRUE))
b <- .best_selection(alternating, list(first = 1L, second = 2L), TRUE)
stopifnot(all(b$p_best == .5), all(b$in_winner_set), all(b$status == "ranked"))
# A candidate that is never best stays outside the best set.
third <- cbind(alternating, .4)
b <- .best_selection(third, list(first = 1L, second = 2L, third = 3L), TRUE)
stopifnot(identical(b$in_winner_set, c(TRUE, TRUE, FALSE)), b$p_best[3L] == 0)

# The rankings use no margin: without margins they are the same as with them.
pending <- compare_study(views[1], grouping_levels)
same_data <- function(t) { t <- t[t$dataset == "first", ]; rownames(t) <- NULL; t }
stopifnot(all(pending$best_sets$status == "ranked"), identical(same_data(pending$best_sets), same_data(result$best_sets)),
          all(is.finite(pending$best_sets$p_best)))

broken <- views
broken$first$A$accuracy[, 1L] <- NA_real_
unscored <- compare_study(broken, grouping_levels, accuracy_margin = .05)
full <- subset(unscored$best_sets, dataset == "first" & view == "A" & outcome == "accuracy" &
               family == "all four factors")
stopifnot(nrow(full) == 32L, all(is.na(full$p_best)), all(is.na(full$in_winner_set)),
          all(full$status == "required setting unscored"))
unaffected <- subset(unscored$main_effects, dataset == "first" & view == "A" & outcome == "accuracy" &
                     factor1 == "bundle" & low1 == "halves" & high1 == "all")
stopifnot(unaffected$status == "estimated")
stopifnot(inherits(try(compare_study(views, grouping_levels, accuracy_margin = -1), silent = TRUE), "try-error"))
stopifnot(all(vapply(result, function(table) all(table$data_origin == "synthetic"), logical(1))))
mixed <- views
mixed$second$main$data_origin <- "real"
stopifnot(inherits(try(compare_study(mixed, grouping_levels), silent = TRUE), "try-error"))

cat("Joint selection, nine contrasts, three interactions and missing-cell checks passed.\n")

# Rankings cover both outcomes. Corrected accuracy without a margin gets its ranking measures like abstention
# with one; the rankings carry no margin.
margin_views <- list(first = list(A = make_view(.1)))
margin_result <- compare_study(margin_views, grouping_levels, abstention_margin = .02, provisional = TRUE)
b <- margin_result$best_sets
stopifnot(setequal(b$outcome, study_main_outcomes))
stopifnot(!any(c("margin", "provisional", "classification", "p_within_margin", "p_beyond_margin") %in% names(b)),
          all(b$status == "ranked"), all(is.finite(b$p_best)),
          all(!is.na(b$in_winner_set)))
no_margin <- compare_study(margin_views, grouping_levels)
stopifnot(setequal(no_margin$best_sets$outcome, study_main_outcomes),
          setequal(no_margin$main_effects$outcome, study_main_outcomes))

# Opposing orderings must survive the comparison as separate findings.
v <- views$first$A
v$accuracy <- .5 + outer(rep(.1, nrow(v$accuracy)), as.numeric(grid$examples))
colnames(v$accuracy) <- grid$condition_id
v$abstention <- v$accuracy
opposed <- compare_study(list(first = list(A = v)), grouping_levels, accuracy_margin = .02, abstention_margin = .02)
accepted <- subset(opposed$best_sets, dataset == "first" & family == "all four factors" & in_winner_set)
with_examples <- grid$condition_id[grid$examples]
stopifnot(setequal(accepted$setting[accepted$outcome == "accuracy"], with_examples),
          setequal(accepted$setting[accepted$outcome == "abstention"], setdiff(grid$condition_id, with_examples)))

direct <- margin_result$main_effects
stopifnot(all(direct$label[direct$outcome == "accuracy"] == "margin pending"),
          all(direct$margin_provisional[direct$outcome == "abstention"]))
# Example contrast has zero point effect, but an interval crossing both margins.
wide <- make_view(0, TRUE)
wide_result <- compare_study(list(first = list(A = wide)), grouping_levels, abstention_margin = .02)
crossing <- subset(wide_result$main_effects, outcome == "abstention" & factor1 == "examples")
stopifnot(all(abs(crossing$estimate) < .02), all(crossing$lower < -.02),
          all(crossing$upper > .02), all(crossing$label == "inconclusive"))

# The same outcome-specific region covers every contrast family; the best-set rankings carry none.
paired <- compare_study(list(first = list(A = wide), second = list(main = wide)), grouping_levels,
                        abstention_margin = .02, provisional = TRUE)
for (name in c("main_effects", "interactions")) {
  t <- paired[[name]]
  keep <- t$outcome == "abstention"
  stopifnot(all(study_main_outcomes %in% t$outcome), all(t$margin[keep] == .02),
            all(t$margin_provisional[keep]), all(is.na(t$margin[!keep])),
            all((t$size[keep] == "equivalent") == (t$lower[keep] > -.02 & t$upper[keep] < .02)))
}
stopifnot(!"margin" %in% names(paired$best_sets))

# The first two halves pick different winners. The doubled run and both
# independent seeds use a consistent planted effect.
initial <- list(first = list(A = make_view(0, TRUE)))
calls <- list()
additional <- function(draws, offset) {
  calls[[length(calls) + 1L]] <<- c(draws, offset)
  view <- make_view(.1)
  for (x in study_main_outcomes)
    view[[x]] <- view[[x]][c(1L, rep(2L, draws)), , drop = FALSE]
  list(first = list(A = view))
}
checked <- check_study_bootstrap(initial, additional, 50L, c(second = 50000L, third = 100000L),
                                 .02, .02, grouping_levels)
stopifnot(checked$initial_disagreements > 0L, checked$draws == 100L,
          checked$final_disagreements == 0L, all(checked$seed_disagreements == 0L),
          identical(calls, list(c(100L, 0L), c(100L, 50000L), c(100L, 100000L))))

# The stability check compares the label of every contrast (main effects, interactions, maximum interaction
# contrasts) and the membership of every candidate in its best set.
changed <- result
changed$interaction_max_contrasts$label[1L] <- "changed"
changed$best_sets$in_winner_set[1L] <- !changed$best_sets$in_winner_set[1L]
changes <- .bootstrap_changes(result, changed)
stopifnot(nrow(.bootstrap_changes(result, result)) == 0L, nrow(changes) == 2L,
          identical(changes$table, c("interaction_max_contrasts", "best_sets")),
          all(checked$disagreements$table %in% c("main_effects", "interactions", "interaction_max_contrasts", "best_sets")))

# Each 95% interval runs from the 2.5% to the 97.5% quantile of the draws (preregistration, "Inference Criteria").
stopifnot(identical(study_interval_probs, c(.025, .975)))
spread <- cbind(c(0, seq(-1, 1, length.out = 201L)))
summary <- .summarise_contrasts(spread, data.frame(factor1 = "examples"))
stopifnot(isTRUE(all.equal(c(summary$lower, summary$upper), quantile(spread[-1L, 1L], c(.025, .975), names = FALSE))))
