# Run with Rscript tests/r/test_study_outcomes.R from the package directory.
source("R/study_outcomes.R")

grouping_levels <- c("single", "quarters", "halves", "all")
grid <- expand.grid(
  examples = 0:1, reasoning = 0:1, quote = 0:1, bundle = grouping_levels,
  stringsAsFactors = FALSE
)
grid$condition_id <- sprintf("setting-%02d", seq_len(nrow(grid)))
with_conditions <- function(x) merge(x, grid, by = NULL)
write_scores <- function(x) {
  file <- tempfile(fileext = ".csv.gz")
  out <- gzfile(file, "wt")
  on.exit(close(out))
  write.csv(x, out, row.names = FALSE, na = "")
  pairs <- unique(x[c("target_id", "cluster_id")])
  attr(file, "selection") <- list(dataset = x$dataset[1L], origin = x$data_origin[1L], unit = "test source",
                                 by_target = setNames(pairs$cluster_id, pairs$target_id))
  file
}
# Every run takes the study's 20,000 bootstrap draws, in both pipelines (study_draws with these settings).
stopifnot(identical(study_bootstrap$final_draws, 20000L), identical(study_bootstrap$rehearsal, FALSE),
          identical(study_draws(study_bootstrap$rehearsal, study_bootstrap$final_draws), 20000L))
test_draws <- function(file, seed, draws) outcome_draws(file, seed, draws, attr(file, "selection"), grouping_levels)
expect_invalid <- function(x) {
  file <- write_scores(x)
  on.exit(unlink(file))
  stopifnot(inherits(try(test_draws(file, 9, 8), silent = TRUE), "try-error"))
}
raw <- data.frame(
  data_origin = "synthetic", dataset = "civic", cluster_id = c("p1", "p1", "p2", "p3"),
  target_id = paste0("t", 1:4), role = "", question_id = "code1", rater = "reference",
  reference = c("Yes", "No", "Yes", "No"), verdict = c("Yes", "Yes", "No", "No"),
  n_options = 2, is_derived = 0, quote_status = "", reasoning_words = ""
)
scores <- with_conditions(raw)
scores$verdict[scores$examples == 1] <- scores$reference[scores$examples == 1]
scores$verdict[scores$reasoning == 1 & scores$target_id == "t2"] <- .study_abstention
p <- write_scores(scores)
set.seed(734)
prior_rng <- .Random.seed
a <- test_draws(p, 9, 8)$main
stopifnot(identical(.Random.seed, prior_rng))
stopifnot(identical(a, test_draws(p, 9, 8)$main))
stopifnot(identical(dim(a$accuracy), c(9L, 32L)), identical(colnames(a$accuracy), a$grid$condition_id))
# The scores must cover exactly the supplied grouping levels.
for (other in list(grouping_levels[-1L], c(grouping_levels, "thirds"))) {
  error <- tryCatch(outcome_draws(p, 9, 8, attr(p, "selection"), other), error = conditionMessage)
  stopifnot(is.character(error), grepl(sprintf("Require all %d distinct", 8L * length(other)), error))
}
i <- which(!a$grid$examples & !a$grid$reasoning & !a$grid$quote & a$grid$bundle == "all")
j <- which(!a$grid$examples & a$grid$reasoning & !a$grid$quote & a$grid$bundle == "all")
k <- which(!a$grid$examples & !a$grid$reasoning & a$grid$quote & a$grid$bundle == "all")
# With one true positive, one false negative, one true negative and one false
# positive, score = 1/2 + 1/2 - 1. Abstaining on the false positive makes it 1/2.
stopifnot(a$accuracy[1, i] == 0, a$accuracy[1, j] == 0.5, a$abstention[1, j] == 0.25)
stopifnot(identical(unname(a$accuracy[, i]), unname(a$accuracy[, k])))
stopifnot(length(unique(a$accuracy[-1L, i])) > 1L)
d <- subset(a$diagnostics, condition_id == a$grid$condition_id[j])
stopifnot(d$answered_positive == 2, d$answered_negative == 1,
          d$reference_positive_clusters == 2, d$reference_negative_clusters == 2)
unlink(p)

# Score rows must carry the original target-to-person assignments, even if
# a mix-up leaves exactly the same number of people in every condition.
p <- write_scores(scores)
registered <- attr(p, "selection")
bad <- registered
bad$by_target[c("t2", "t4")] <- rev(bad$by_target[c("t2", "t4")])
stopifnot(identical(sort(unname(registered$by_target)), sort(unname(bad$by_target))))
error <- tryCatch(outcome_draws(p, 9, 8, bad, grouping_levels), error = conditionMessage)
stopifnot(is.character(error), grepl("Scored targets do not match", error))
unlink(p)

# An unrepresented reference class in any directly asked question suppresses
# chance-corrected means without discarding that question or the abstention rate.
rare <- transform(scores, question_id = "rare", reference = "No")
p <- write_scores(rbind(scores, rare))
r <- test_draws(p, 9, 8)$main
stopifnot(all(is.na(r$accuracy)), !anyNA(r$abstention))
unlink(p)

# A code scores 0 in every draw when the model gave no scorable answer to all human-Yes or to all
# human-No texts, by abstention or by invalid answers; total abstention scores zero.
expect_zero_code <- function(verdict_yes, verdict_no) {
  code <- transform(scores, verdict = ifelse(reference == "Yes", verdict_yes, verdict_no))
  p <- write_scores(code)
  on.exit(unlink(p))
  z <- test_draws(p, 9, 8)$main
  stopifnot(all(z$accuracy == 0), all(z$diagnostics$zero_by_abstention_rule))
}
expect_zero_code(.study_abstention, "No")   # (a) Yes side: abstentions only
expect_zero_code(.study_failure, "No")      # (b) Yes side: invalid answers only
expect_zero_code("Yes", .study_abstention)  # (c) No side: abstentions only
expect_zero_code("Yes", .study_failure)     # (c) No side: invalid answers only
expect_zero_code(.study_failure, .study_failure)  # every answer of the code invalid: 0 as well
# (d) A code without any human-Yes text keeps no value, whatever the model answered.
p <- write_scores(transform(scores, reference = "No", verdict = .study_abstention))
z <- test_draws(p, 9, 8)$main
stopifnot(all(is.na(z$accuracy)), !any(z$diagnostics$zero_by_abstention_rule))
unlink(p)
# (e) One such code next to a perfect code: the mean of 0 and 1.
withheld <- transform(scores, question_id = "withheld", verdict = ifelse(reference == "Yes", .study_abstention, "No"))
perfect <- transform(scores, verdict = reference)
p <- write_scores(rbind(withheld, perfect))
z <- test_draws(p, 9, 8)$main
stopifnot(all(z$accuracy == 0.5),
          identical(z$diagnostics$zero_by_abstention_rule, z$diagnostics$question_id == "withheld"))
unlink(p)
p <- write_scores(rbind(transform(withheld, verdict = .study_abstention), perfect))
z <- test_draws(p, 9, 8)$main
stopifnot(all(z$accuracy == 0.5))
unlink(p)
p <- write_scores(transform(scores, verdict = .study_abstention))
z <- test_draws(p, 9, 8)$main
stopifnot(all(z$accuracy == 0), all(z$abstention == 1))
unlink(p)

# Failed responses stay in the planned grid, outside every outcome denominator.
failed_scores <- scores
all_failed <- "setting-05"
missing_class <- "setting-06"
mixed <- "setting-07"
valid_abstentions <- "setting-08"
failed_scores$verdict[failed_scores$condition_id == all_failed] <- .study_failure
failed_scores$verdict[failed_scores$condition_id %in% c(missing_class, valid_abstentions)] <- .study_abstention
failed_scores$verdict[failed_scores$condition_id == missing_class & failed_scores$reference == "Yes"] <- .study_failure
one_failure <- failed_scores$condition_id %in% c(mixed, valid_abstentions) & failed_scores$target_id == "t1"
failed_scores$verdict[one_failure] <- .study_failure
failed_scores$quote_status[failed_scores$quote == 1] <- "verbatim"
failed_scores$quote_word_similarity <- ""
unmatched <- failed_scores$condition_id == mixed
failed_scores$quote_status[unmatched] <- c("unmatched", "unmatched", "unmatched", "no passage")
failed_scores$quote_word_similarity[unmatched] <- c("", "0.2", "0.8", "")
failed_scores$reasoning_words <- ifelse(failed_scores$reasoning == 1, "6", "")
p <- write_scores(failed_scores)
z <- test_draws(p, 9, 8)$main
# With every answer invalid, or no scorable answer to the human-Yes texts, the code scores 0.
stopifnot(nrow(z$grid) == 32L, all(z$accuracy[, all_failed] == 0),
          all(is.na(z$abstention[, all_failed])),
          all(z$accuracy[, missing_class] == 0), all(z$abstention[, missing_class] == 1),
          z$accuracy[1L, mixed] == 0, z$abstention[1L, mixed] == 1/3,
          all(z$accuracy[, valid_abstentions] == 0), all(z$abstention[, valid_abstentions] == 1))
failed_q <- subset(z$diagnostics, condition_id == missing_class)
stopifnot(failed_q$zero_by_abstention_rule, failed_q$response_failures == 2, failed_q$reference_positive == 2,
          failed_q$answered_positive == 0, failed_q$model_abstained == 2)
mixed_q <- subset(z$coverage, condition_id == mixed)
mixed_checks <- subset(z$prompt_diagnostics, condition_id == mixed)
stopifnot(mixed_q$planned == 4, mixed_q$valid_responses == 3, mixed_q$response_failures == 1,
          mixed_q$human_substantive_model_answered == 2, mixed_q$human_substantive_model_abstained == 1,
          mixed_q$human_substantive_response_failure == 1, mixed_checks$quote_requested == 3,
          mixed_checks$quote_matched == 0, mixed_checks$quote_no_passage_share == 1/3,
          mixed_checks$quote_unmatched_share == 2/3, mixed_checks$quote_similarity_n == 2,
          isTRUE(all.equal(unname(unlist(mixed_checks[c("quote_similarity_q25", "quote_similarity_median",
                                                        "quote_similarity_q75")])), c(.35, .5, .65))),
          mixed_checks$reasoning_n == 3,
          all(z$coverage$planned == z$coverage$valid_responses + z$coverage$response_failures))
unlink(p)

# Judgments of a request the provider never ran stay in the grid but are left out of every count, the planned
# ones included, and are reported per setting. Outcomes equal those of the same judgments failed.
lost <- "setting-07"
gone <- scores$condition_id == lost & scores$target_id == "t1"
not_run_scores <- failed_like <- scores
not_run_scores$verdict[gone] <- .study_not_run
failed_like$verdict[gone] <- .study_failure
p <- write_scores(not_run_scores)
q <- write_scores(failed_like)
n <- test_draws(p, 9, 8)$main
f <- test_draws(q, 9, 8)$main
lost_cov <- subset(n$coverage, condition_id == lost)
stopifnot(lost_cov$provider_not_run == 1, lost_cov$planned == 3, lost_cov$response_failures == 0,
          lost_cov$valid_responses == 3, sum(n$coverage$provider_not_run) == 1,
          subset(f$coverage, condition_id == lost)$planned == 4, all(f$coverage$provider_not_run == 0),
          identical(n$accuracy, f$accuracy),
          identical(n$abstention, f$abstention))
unlink(c(p, q))

# Two substantive model answers with a four-option reference: one right and
# one wrong. The other two references respectively abstain and have no record.
# The human abstention with a model code enters answer quality as wrong at k = 4 + 1 (cost 1/4) and
# leaves the abstention rate; the missing reference leaves the abstention rate too.
qt <- transform(raw, dataset = "quali-trends", rater = "A", question_id = "topic/trend", n_options = 4,
                reference = c("Increase", "Constant", .study_abstention, ""),
                verdict = c("Increase", "Decrease", "Decrease", .study_abstention))
qt <- with_conditions(qt)
second <- transform(qt, rater = "B", reference = ifelse(target_id == "t1", "Decrease", reference))
p <- write_scores(rbind(qt, second))
q <- test_draws(p, 9, 8)
stopifnot(setequal(names(q), c("A", "B")), all(abs(q$A$accuracy[1, ] - (1 - 1/3 - 1/4) / 3) < 1e-12),
          all(abs(q$B$accuracy[1, ] - (-2/3 - 1/4) / 3) < 1e-12), identical(q$A$abstention, q$B$abstention),
          all(q$A$abstention[1, ] == 0))
stopifnot(all(q$A$coverage$human_abstained_model_answered == 1),
          all(q$A$coverage$unknown_reference_model_abstained == 1))
unlink(p)

# Rater B for part of the interviews only: its view resamples those clusters
# with the weights rater A uses for them. A partial rater B for one interview is invalid.
partial <- second[second$target_id %in% c("t1", "t3"), ]
p <- write_scores(rbind(qt, partial))
q <- test_draws(p, 9, 8)
full <- test_draws(write_scores(rbind(qt, second)), 9, 8)
stopifnot(q$A$n_clusters == 3L, q$B$n_clusters == 2L, all(abs(q$B$accuracy[1, ] - (-1/3 - 1/4) / 2) < 1e-12),
          isTRUE(all.equal(q$A$accuracy, full$A$accuracy)))
unlink(p)
expect_invalid(rbind(qt, partial[!(partial$target_id == "t3" & partial$condition_id == grid$condition_id[1L]), ]))

p <- write_scores(transform(rbind(qt, second), verdict = .study_abstention))
z <- test_draws(p, 9, 8)
stopifnot(all(z$A$accuracy == 0), all(z$B$accuracy == 0))
unlink(p)

qt_failed <- rbind(qt, second)
qt_failed$verdict[qt_failed$condition_id == all_failed] <- .study_failure
# For the mixed setting the only valid outputs have a missing or abstaining
# human reference. The abstaining reference with a model code is the only judgment in answer quality
# (wrong at k = 5: -1/4, without the rule for 0, since the model did not abstain on a human code);
# no judgment with a human code has a valid answer, so the abstention rate has no value.
qt_failed$verdict[qt_failed$condition_id == mixed & qt_failed$target_id %in% c("t1", "t2")] <- .study_failure
p <- write_scores(qt_failed)
z <- test_draws(p, 9, 8)
for (view in z) {
  excluded <- subset(view$coverage, condition_id == all_failed)
  stopifnot(all(is.na(view$accuracy[, all_failed])),
            all(is.na(view$abstention[, all_failed])), excluded$response_failures == 4,
            excluded$human_substantive_response_failure == 2, excluded$human_abstained_response_failure == 1,
            excluded$unknown_reference_response_failure == 1, excluded$human_abstained_model_answered == 0,
            excluded$unknown_reference_model_answered == 0, all(is.na(view$abstention[, mixed])),
            all(view$accuracy[, mixed] == -1/4))
}
unlink(p)

# Quali-Trends abstentions. Each of two source clusters holds the whole set of
# judgments, so every bootstrap draw gives the same value. n_options = 2: the codes "a" and "b".
quali_case <- function(reference, verdict, n_options = 2) {
  n <- length(reference)
  x <- data.frame(data_origin = "synthetic", dataset = "quali-trends",
                  cluster_id = rep(c("c1", "c2"), each = n), target_id = paste0("i", seq_len(2L * n)),
                  role = "", question_id = "topic/trend", rater = "A", reference = rep(reference, 2L),
                  verdict = rep(verdict, 2L), n_options = n_options, is_derived = 0, quote_status = "",
                  reasoning_words = "")
  p <- write_scores(with_conditions(rbind(x, transform(x, rater = "B"))))
  on.exit(unlink(p))
  views <- test_draws(p, 9, 8)
  stopifnot(identical(views$A$accuracy, views$B$accuracy), identical(views$A$abstention, views$B$abstention))
  views$A
}
same_everywhere <- function(m, value) isTRUE(all.equal(as.vector(m), rep(value, length(m))))
na <- .study_abstention
# Row 1: human code, model the same code: correct; counts as not abstained.
v <- quali_case("a", "a")
stopifnot(same_everywhere(v$accuracy, 1), same_everywhere(v$abstention, 0))
# Row 2: human code, model another code: wrong at k = 2; counts as not abstained.
v <- quali_case("a", "b")
stopifnot(same_everywhere(v$accuracy, -1), same_everywhere(v$abstention, 0))
# Row 3: human code, model abstained: not in answer quality (the other, correct answer gives 1); counts as abstained.
v <- quali_case(c("a", "a"), c("a", na))
stopifnot(same_everywhere(v$accuracy, 1), same_everywhere(v$abstention, 0.5))
# Row 4: human abstained, model abstained: correct; not in the abstention rate.
v <- quali_case(c(na, "a"), c(na, "a"))
stopifnot(same_everywhere(v$accuracy, 1), same_everywhere(v$abstention, 0),
          all(v$diagnostics$human_abstained_scored == 2), all(v$diagnostics$human_abstained_correct == 2))
# Row 5: human abstained, model a code: wrong at k = n_options + 1 = 3, cost 1/2; not in the abstention rate.
v <- quali_case(c(na, "a"), c("a", "a"))
stopifnot(same_everywhere(v$accuracy, (1 - 1/2) / 2), same_everywhere(v$abstention, 0))
v <- quali_case(na, "b")
stopifnot(same_everywhere(v$accuracy, -1/2), all(is.na(v$abstention)))
# Random guessing among n_options + 1 answers where the human abstained gives 0 on those judgments.
v <- quali_case(c(na, na, na), c(na, "a", "b"))
stopifnot(same_everywhere(v$accuracy, 0))
v <- quali_case(rep(na, 4L), c(na, "a", "b", "c"), n_options = 3)
stopifnot(same_everywhere(v$accuracy, 0))
# Set to 0: the model abstains everywhere. The human abstentions alone would give 1; the code gets 0, and
# as the only code, so does the setting.
v <- quali_case(c("a", "b", na), c(na, na, na))
stopifnot(same_everywhere(v$accuracy, 0), same_everywhere(v$abstention, 1),
          all(v$diagnostics$zero_by_abstention_rule), all(v$diagnostics$answered_accuracy == 0))
# Only invalid answers on human codes and no abstention there: no rule for 0, the value comes from the
# judgments where the human abstained (here one correct abstention).
v <- quali_case(c("a", na), c(.study_failure, na))
stopifnot(same_everywhere(v$accuracy, 1), all(is.na(v$abstention)), !any(v$diagnostics$zero_by_abstention_rule))
# Abstention-rate base: human abstentions and missing human codes leave it.
v <- quali_case(c("a", "b", na, ""), c("a", "b", na, na))
stopifnot(same_everywhere(v$abstention, 0), same_everywhere(v$accuracy, 1))
v <- quali_case(c("a", "b", na, ""), c("a", na, na, na))
stopifnot(same_everywhere(v$abstention, 1/2), same_everywhere(v$accuracy, 1))

# Several Quali-Trends codes: one value per code, then the plain mean over the codes. Each code gives the
# same judgments to each of two source clusters, so every bootstrap draw gives the same value. codes_b is
# rater B's view of the same interviews.
quali_codes <- function(codes, codes_b = codes) {
  rows <- function(codes, rater) do.call(rbind, lapply(names(codes), function(q) {
    n <- length(codes[[q]]$reference)
    data.frame(data_origin = "synthetic", dataset = "quali-trends",
               cluster_id = rep(c("c1", "c2"), each = n), target_id = paste0("i", seq_len(2L * n)),
               role = "", question_id = q, rater = rater, reference = rep(codes[[q]]$reference, 2L),
               verdict = rep(codes[[q]]$verdict, 2L), n_options = 2, is_derived = 0, quote_status = "",
               reasoning_words = "")
  }))
  p <- write_scores(with_conditions(rbind(rows(codes, "A"), rows(codes_b, "B"))))
  on.exit(unlink(p))
  views <- test_draws(p, 9, 8)
  # The value of a setting is the mean of the values of its codes in the per-code table.
  for (view in views) {
    by_code <- tapply(view$diagnostics$answered_accuracy, view$diagnostics$condition_id, mean)
    stopifnot(isTRUE(all.equal(as.vector(by_code[view$grid$condition_id]), as.vector(view$accuracy[1L, ]))))
  }
  views
}
# Two codes with different numbers of scored judgments. q1: three scored, all correct: 1. q2: one scored
# (the two missing human codes are not scored), wrong at k = 2: -1. Mean (1 - 1) / 2 = 0; one ratio over all
# judgments would give (3 - 1) / 4 = 1/2.
uneven <- list(q1 = list(reference = c("a", "a", "a"), verdict = c("a", "a", "a")),
               q2 = list(reference = c("a", "", ""), verdict = c("b", "a", "a")))
# Rater B: q1 two correct and one wrong, (2 - 1) / 3 = 1/3; q2 as rater A, -1. Mean (1/3 - 1) / 2 = -1/3;
# one ratio would give (1 - 1) / 4 = 0.
uneven_b <- list(q1 = list(reference = c("a", "a", "b"), verdict = c("a", "a", "a")), q2 = uneven$q2)
v <- quali_codes(uneven, uneven_b)
stopifnot(same_everywhere(v$A$accuracy, 0), same_everywhere(v$B$accuracy, -1/3),
          !any(v$A$diagnostics$zero_by_abstention_rule), !any(v$B$diagnostics$zero_by_abstention_rule))
# Rule for 0 per code: on q2 the model abstains on every judgment with a human code, so q2 counts 0 next to
# the perfect q1: mean 1/2 (one ratio would give 2/2 = 1).
withheld_q <- list(q1 = list(reference = c("a", "b"), verdict = c("a", "b")),
                   q2 = list(reference = c("a", "b"), verdict = c(na, na)))
v <- quali_codes(withheld_q)
stopifnot(same_everywhere(v$A$accuracy, 1/2), same_everywhere(v$A$abstention, 1/2),
          identical(v$A$diagnostics$zero_by_abstention_rule, v$A$diagnostics$question_id == "q2"))
# A code that counts 0 because the human abstained on one of its texts too: the model abstains on both;
# the correct abstention on the human abstention does not lift the code above 0.
v <- quali_codes(list(q1 = withheld_q$q1, q2 = list(reference = c("a", na), verdict = c(na, na))))
stopifnot(same_everywhere(v$A$accuracy, 1/2),
          identical(v$A$diagnostics$zero_by_abstention_rule, v$A$diagnostics$question_id == "q2"))
# The rule looks at each code, not at the setting as a whole: the model abstains on every judgment with a
# human code (all of them in q1), but q2 has human abstentions only, which the model matches: q1 counts 0,
# q2 counts 1, mean 1/2.
v <- quali_codes(list(q1 = list(reference = c("a", "b"), verdict = c(na, na)),
                      q2 = list(reference = c(na, na), verdict = c(na, na))))
stopifnot(same_everywhere(v$A$accuracy, 1/2), same_everywhere(v$A$abstention, 1),
          identical(v$A$diagnostics$zero_by_abstention_rule, v$A$diagnostics$question_id == "q1"))
# A code whose answers are all invalid keeps no value, and so does the setting, next to a perfect code.
v <- quali_codes(list(q1 = withheld_q$q1, q2 = list(reference = c("a", "b"), verdict = rep(.study_failure, 2L))))
stopifnot(all(is.na(v$A$accuracy)), all(is.na(v$B$accuracy)), same_everywhere(v$A$abstention, 0),
          !any(v$A$diagnostics$zero_by_abstention_rule),
          all(is.na(v$A$diagnostics$answered_accuracy[v$A$diagnostics$question_id == "q2"])))
# Yes/No: a judgment with a missing human code leaves the abstention rate, even when the model abstained on
# it. Without reasoning no other judgment is abstained on (0 of 3); with reasoning t2 is (1 of 3).
yn <- scores
yn$reference[yn$target_id == "t4"] <- ""
yn$verdict[yn$target_id == "t4"] <- .study_abstention
p <- write_scores(yn)
z <- test_draws(p, 9, 8)$main
stopifnot(all(z$abstention[1, i] == 0), isTRUE(all.equal(z$abstention[1, j], 1/3)))
unlink(p)

# Human abstentions in the Yes/No datasets (GoEmotions "neutral", Persuasion for Good "other"). Each of two
# source clusters holds the whole set of judgments, so every bootstrap draw gives the same value.
yn_case <- function(reference, verdict, dataset = "goemotions") {
  n <- length(reference)
  x <- data.frame(data_origin = "synthetic", dataset = dataset,
                  cluster_id = rep(c("c1", "c2"), each = n), target_id = paste0("g", seq_len(2L * n)),
                  role = "", question_id = "emotion", rater = "reference", reference = rep(reference, 2L),
                  verdict = rep(verdict, 2L), n_options = 2, is_derived = 0, quote_status = "",
                  reasoning_words = "")
  p <- write_scores(with_conditions(x))
  on.exit(unlink(p))
  test_draws(p, 9, 8)$main
}
# Row "human abstention, model abstention": correct; left out of the abstention rate.
v <- yn_case(c("Yes", "No", na), c("Yes", "No", na))
stopifnot(same_everywhere(v$accuracy, 1), same_everywhere(v$abstention, 0),
          all(v$diagnostics$human_abstained_scored == 2), all(v$diagnostics$human_abstained_correct == 2))
# Row "human abstention, model No": correct; left out of the abstention rate.
v <- yn_case(c("Yes", "No", na), c("Yes", "No", "No"))
stopifnot(same_everywhere(v$accuracy, 1), same_everywhere(v$abstention, 0),
          all(v$diagnostics$human_abstained_correct == 2))
# Row "human abstention, model Yes": incorrect, 1/1 + 1/2 - 1; left out of the abstention rate.
v <- yn_case(c("Yes", "No", na), c("Yes", "No", "Yes"))
stopifnot(same_everywhere(v$accuracy, 1/2), same_everywhere(v$abstention, 0),
          all(v$diagnostics$human_abstained_scored == 2), all(v$diagnostics$human_abstained_correct == 0))
# The formula by hand. Human Yes: model Yes, No, abstention (not scored): 1/2. Human No: model No, Yes. Human
# abstention: model No, abstention, Yes, invalid (left out). Second share (1 + 1 + 1) / (1 + 1 + 3) = 3/5.
# Answer quality 1/2 + 3/5 - 1 = 1/10. Abstention rate: one model abstention among the five valid answers to
# texts with a human code.
v <- yn_case(c("Yes", "Yes", "Yes", "No", "No", na, na, na, na),
             c("Yes", "No", na, "No", "Yes", "No", na, "Yes", .study_failure))
stopifnot(same_everywhere(v$accuracy, 1/10), same_everywhere(v$abstention, 1/5),
          all(v$diagnostics$human_abstained_scored == 6), all(v$diagnostics$human_abstained_correct == 4))
# The rule does not depend on the Yes/No dataset.
w <- yn_case(c("Yes", "Yes", "Yes", "No", "No", na, na, na, na),
             c("Yes", "No", na, "No", "Yes", "No", na, "Yes", .study_failure), dataset = "civic")
stopifnot(same_everywhere(w$accuracy, 1/10), same_everywhere(w$abstention, 1/5))
# A code counts 0: human abstentions alone form the second side. With a scorable answer on both sides the
# code has a value (without the rule for human abstentions it would have none, for lack of a human-No text).
v <- yn_case(c("Yes", na), c("Yes", na))
stopifnot(same_everywhere(v$accuracy, 1), !any(v$diagnostics$zero_by_abstention_rule))
# Every answer on the second side invalid: its denominator is 0, the code counts 0.
v <- yn_case(c("Yes", na, na), c("Yes", .study_failure, .study_failure))
stopifnot(same_everywhere(v$accuracy, 0), all(v$diagnostics$zero_by_abstention_rule))
# The model abstains on every human-Yes text: the first denominator is 0, the code counts 0.
v <- yn_case(c("Yes", na), c(na, "No"))
stopifnot(same_everywhere(v$accuracy, 0), all(v$diagnostics$zero_by_abstention_rule),
          same_everywhere(v$abstention, 1))
# Without a human-Yes text the code keeps no value.
v <- yn_case(c("No", na), c("No", na))
stopifnot(all(is.na(v$accuracy)), !any(v$diagnostics$zero_by_abstention_rule))
# Abstention rate: human abstentions and missing human codes leave its base.
v <- yn_case(c("Yes", "No", na, na, ""), c(na, "No", na, "Yes", na))
stopifnot(same_everywhere(v$abstention, 1/2))
# leave_out_one_sided: a human abstention is a second side as a human-No text is.
one <- with_conditions(data.frame(data_origin = "synthetic", dataset = "civic", cluster_id = c("p1", "p2", "p3"),
                                  target_id = c("t1", "t2", "t3"), role = "", rater = "rater_1",
                                  question_id = rep(c("with_abstention", "yes_only"), each = 3L),
                                  reference = c("Yes", na, na, "Yes", "Yes", ""), verdict = "Yes", n_options = 2L,
                                  is_derived = FALSE, quote_status = "", reasoning_words = NA_real_,
                                  quote_word_similarity = NA_real_))
one <- one[order(one$question_id, one$condition_id, one$target_id), ]
grid_one <- unique(one[c("condition_id", "examples", "reasoning", "quote", "bundle")])
grid_one <- grid_one[order(grid_one$condition_id), ]
cw <- .cluster_weights(c("p1", "p2", "p3"), 9, 8, "civic")
s1 <- .score_view(one, grid_one, cw, FALSE, leave_out_one_sided = TRUE)
stopifnot(identical(s1$diagnostics$left_out_of_mean, s1$diagnostics$question_id == "yes_only"),
          all(s1$accuracy[1, ] == 0))
# A view without human abstentions gives the results of the formula with human-No texts only.
p <- write_scores(scores)
z <- test_draws(p, 9, 8)$main
obs <- .read_score_file(p)
by_condition <- split(obs, obs$condition_id)[z$grid$condition_id]
expected <- vapply(by_condition, function(d) {
  yes <- d$reference == "Yes"
  no <- d$reference == "No"
  answered <- d$verdict %in% c("Yes", "No")
  value <- sum(yes & d$verdict == "Yes") / sum(yes & answered) + sum(no & d$verdict == "No") / sum(no & answered) - 1
  if (!sum(yes & answered) || !sum(no & answered)) 0 else value
}, numeric(1L))
stopifnot(isTRUE(all.equal(unname(z$accuracy[1L, ]), unname(expected))),
          all(z$diagnostics$human_abstained_scored == 0))
unlink(p)

# Persuasion for Good: one view, the main one; a derived question is invalid.
pers <- do.call(rbind, lapply(c("persuader", "persuadee"), function(speaker) {
  x <- transform(raw, dataset = "persuasion", role = speaker, target_id = paste(speaker, target_id))
  transform(x, question_id = paste0(speaker, ":direct"))
}))
p <- write_scores(with_conditions(pers))
one_view <- test_draws(p, 9, 8)
stopifnot(identical(names(one_view), "main"), all(one_view$main$accuracy[1, ] == 0), one_view$main$n_clusters == 3L)
unlink(p)
pers_failed <- with_conditions(pers)
pers_failed$verdict[pers_failed$target_id == "persuader t1"] <- .study_failure
p <- write_scores(pers_failed)
one_view <- test_draws(p, 9, 8)
stopifnot(all(one_view$main$coverage$response_failures == 1), all(one_view$main$coverage$valid_responses == 7))
unlink(p)
expect_invalid(rbind(pers, transform(pers[pers$role == "persuader", ], question_id = "persuader:other",
                                     is_derived = 1)) |> with_conditions())
expect_invalid(scores[-1L, ])
expect_invalid(rbind(scores, scores[1L, ]))
expect_invalid(transform(scores, data_origin = ifelse(examples == 1, "real", data_origin)))
changed <- scores
changed$reference[1] <- "No"
expect_invalid(changed)

# Civic single coders: one further view per coder, on the reports that coder coded, with
# the weights of their participants. code2 is answered perfectly against the main reference.
code2 <- transform(scores, question_id = "code2",
                   reference = c(t1 = "No", t2 = "Yes", t3 = "Yes", t4 = "No")[target_id])
code2$verdict <- code2$reference
civic_main <- rbind(scores, code2)
coder <- function(name, targets, code1, code2) {
  x <- civic_main[civic_main$target_id %in% targets, ]
  x$rater <- name
  x$reference <- ifelse(x$question_id == "code1", code1[x$target_id], code2[x$target_id])
  x
}
# Rater 1 codes the reports of p1 and p2; rater 2 those of p1 (t2 only), p2 and p3, and never gives code2.
rater_1 <- coder("rater_1", c("t1", "t2", "t3"), c(t1 = "Yes", t2 = "No", t3 = "Yes"),
                 c(t1 = "No", t2 = "Yes", t3 = "No"))
rater_2 <- coder("rater_2", c("t2", "t3", "t4"), c(t2 = "No", t3 = "Yes", t4 = "No"),
                 c(t2 = "No", t3 = "No", t4 = "No"))
p <- write_scores(civic_main)
q <- write_scores(rbind(civic_main, rater_1, rater_2))
alone <- test_draws(p, 9, 8)
v <- test_draws(q, 9, 8)
# The main view is the same with and without the further raters.
stopifnot(identical(names(v), c("main", "rater_1", "rater_2")), identical(v$main, alone$main),
          v$main$n_clusters == 3L, v$rater_1$n_clusters == 2L, v$rater_2$n_clusters == 3L)
# Setting i: model code1 = Yes, Yes, No, No for t1 to t4. Rater 1: code1 1/2 + 0/1 - 1 = -1/2,
# code2 1/1 + 1/2 - 1 = 1/2, mean 0. Rater 2: code1 0/1 + 1/2 - 1 = -1/2; code2 has no human-Yes report and
# is left out of the mean (leave_out_one_sided = TRUE), so the mean is -1/2 instead of no value.
r2 <- subset(v$rater_2$diagnostics, condition_id == v$rater_2$grid$condition_id[i])
stopifnot(abs(v$rater_1$accuracy[1, i]) < 1e-12, abs(v$rater_2$accuracy[1, i] + 1/2) < 1e-12,
          !anyNA(v$rater_2$accuracy[1, ]), length(unique(v$rater_1$accuracy[-1L, i])) > 1L,
          identical(r2$left_out_of_mean, r2$question_id == "code2"), is.na(r2$answered_accuracy[r2$question_id == "code2"]),
          !any(v$rater_1$diagnostics$left_out_of_mean), !any(v$main$diagnostics$left_out_of_mean))
# Without the option the same code gives no value, as in the main view; the option is for Yes/No codes only.
r2_rows <- .read_score_file(q)
r2_rows <- r2_rows[r2_rows$rater == "rater_2", ]
plain <- .score_view(r2_rows, v$rater_2$grid, .subset_weights(.cluster_weights(c("p1", "p2", "p3"), 9, 8, "civic"),
                                                                 r2_rows), FALSE)
stopifnot(all(is.na(plain$accuracy)),
          inherits(try(.score_view(r2_rows, v$rater_2$grid, .cluster_weights(c("p1", "p2", "p3"), 9, 8, "civic"),
                                   TRUE, leave_out_one_sided = TRUE), silent = TRUE), "try-error"))
# Each coder's view resamples its participants with the weights the main view gives them.
weights <- .cluster_weights(c("p1", "p2", "p3"), 9, 8, "civic")
attr(weights, "unit") <- "test source"
again <- .score_view(r2_rows, v$rater_2$grid, .subset_weights(weights, r2_rows),
                     FALSE, leave_out_one_sided = TRUE)
stopifnot(identical(again$accuracy, v$rater_2$accuracy))
unlink(c(p, q))
# Invalid: a coder without one of the codes for a report, a different model answer for a coder, an unknown rater.
expect_invalid(rbind(civic_main, rater_1[!(rater_1$target_id == "t1" & rater_1$question_id == "code2"), ]))
expect_invalid(rbind(civic_main, transform(rater_1, verdict = ifelse(target_id == "t1", "No", verdict))))
expect_invalid(rbind(civic_main, transform(rater_1, rater = "rater_3")))
cat("Outcome tests passed for binary judgments, rater A/B, the mean over Quali-Trends codes, human abstentions in Yes/No codes, Persuasion for Good, response failures, requests the provider never ran, shared cluster weights, Civic single coders and invalid grids.\n")
