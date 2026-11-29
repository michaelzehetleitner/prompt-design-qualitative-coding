# Run with Rscript tests/r/test_study_kappa.R from the package directory.
source("R/study_outcomes.R")
source("R/study_kappa.R")

near <- function(a, b) isTRUE(all.equal(a, b, tolerance = 1e-12))

# Kappa from pairs: full agreement, a 2x2 table computed by hand, independent margins, undefined cases.
stopifnot(near(cohen_kappa(c("Yes", "No", "No"), c("Yes", "No", "No")), 1))
# Human Yes/model Yes 20, Yes/No 5, No/Yes 10, No/No 15: observed .7, chance (25*30 + 25*20)/50^2 = .5, kappa .4.
human <- rep(c("Yes", "Yes", "No", "No"), c(20, 5, 10, 15))
model <- rep(c("Yes", "No", "Yes", "No"), c(20, 5, 10, 15))
stopifnot(near(cohen_kappa(human, model), 0.4))
stopifnot(near(cohen_kappa(c("Yes", "Yes", "No", "No"), c("Yes", "No", "Yes", "No")), 0))
stopifnot(is.na(cohen_kappa(character(), character())), is.na(cohen_kappa(c("Yes", "Yes"), c("Yes", "Yes"))))

# Score files with the columns .read_score_file() reads. Two prompt settings.
settings <- data.frame(condition_id = c("c1", "c2"), examples = c("0", "1"), reasoning = "0", quote = "0",
                       bundle = "single")
judgments <- function(dataset, question_id, reference, verdict, rater, condition_id = "c1", is_derived = "0",
                      n_options = "2") {
  n <- length(reference)
  x <- data.frame(data_origin = "synthetic", dataset = dataset, cluster_id = paste0("u", seq_len(n)),
                  target_id = paste0("t", seq_len(n)), role = "text", question_id = question_id,
                  condition_id = condition_id, rater = rater, reference = reference, verdict = verdict,
                  n_options = n_options, is_derived = is_derived, quote_status = "", reasoning_words = "")
  merge(x, settings, by = "condition_id")
}
write_scores <- function(x) {
  file <- tempfile(fileext = ".csv.gz")
  out <- gzfile(file, "wt")
  on.exit(close(out))
  write.csv(x, out, row.names = FALSE, na = "")
  file
}
# A Yes/No dataset. Setting c1: q1 full agreement, q2 the 2x2 table above, q3 all Yes (undefined).
# Each code also has judgments that are left out: model abstained, invalid answer, not run, missing human code,
# human abstained with an invalid answer. Rows of a further rater carry other codes and must be ignored.
left_out <- function(q, condition_id = "c1") judgments("civic", q,
  c("Yes", "No", "Yes", "", "not enough information"),
  c("not enough information", "response failure", "not run by the provider", "Yes", "response failure"),
  "reference", condition_id)
civic <- rbind(
  judgments("civic", "q1", c("Yes", "No", "No"), c("Yes", "No", "No"), "reference"),
  judgments("civic", "q2", human, model, "reference"),
  judgments("civic", "q3", c("Yes", "Yes"), c("Yes", "Yes"), "reference"),
  left_out("q1"), left_out("q2"), left_out("q3"),
  judgments("civic", "q1", c("No", "Yes", "Yes"), c("Yes", "No", "No"), "second coder"),
  # Setting c2: q1 independent margins; q2 only left-out judgments; q3 full agreement.
  judgments("civic", "q1", c("Yes", "Yes", "No", "No"), c("Yes", "No", "Yes", "No"), "reference", "c2"),
  left_out("q2", "c2"),
  judgments("civic", "q3", c("Yes", "No"), c("Yes", "No"), "reference", "c2")
)
file <- write_scores(civic)
per_code <- kappa_per_code(file)
k <- function(t, condition, q) t$kappa[t$condition_id == condition & t$question_id == q]
n <- function(t, condition, q) t$n_judgments[t$condition_id == condition & t$question_id == q]
stopifnot(nrow(per_code) == 6L, all(per_code$dataset == "civic"), all(per_code$data_origin == "synthetic"),
          all(c("condition_id", .kappa_factors, "question_id", "n_judgments", "kappa") %in% names(per_code)),
          near(k(per_code, "c1", "q1"), 1), n(per_code, "c1", "q1") == 3L,
          near(k(per_code, "c1", "q2"), 0.4), n(per_code, "c1", "q2") == 50L,
          is.na(k(per_code, "c1", "q3")), n(per_code, "c1", "q3") == 2L,
          near(k(per_code, "c2", "q1"), 0), is.na(k(per_code, "c2", "q2")), n(per_code, "c2", "q2") == 0L,
          near(k(per_code, "c2", "q3"), 1))
# Per prompt setting: the mean of the codes with a value, and the two counts.
per_condition <- kappa_per_condition(per_code)
stopifnot(nrow(per_condition) == 2L, identical(per_condition$condition_id, c("c1", "c2")),
          identical(per_condition$examples, c(FALSE, TRUE)),
          near(per_condition$mean_kappa, c(0.7, 0.5)), per_condition$codes_with_kappa == c(2L, 2L),
          per_condition$codes_without_kappa == c(1L, 1L), per_condition$n_judgments == c(55L, 6L))
unlink(file)

# Yes/No datasets: a judgment with a human abstention enters with any valid model answer, as in answer quality.
# Its human code counts as No, and a model abstention on it as No. Pairs (Yes, Yes), (No, No), and for the three
# human abstentions (No, No), (No, No from the model abstention), (No, Yes); the invalid answer is left out.
# Observed 4/5; margins human 1 Yes, 4 No, model 2 Yes, 3 No: chance (1*2 + 4*3)/25 = 14/25; kappa 6/11.
nei <- "not enough information"
emotions <- judgments("goemotions", "joy", c("Yes", "No", nei, nei, nei, nei),
                      c("Yes", "No", "No", nei, "Yes", "response failure"), "reference")
file <- write_scores(emotions)
per_code <- kappa_per_code(file)
stopifnot(n(per_code, "c1", "joy") == 5L, near(k(per_code, "c1", "joy"), 6 / 11))
unlink(file)

# Quali-Trends, rater A: the five kinds of judgment. Human code + same code (twice), human code + other code,
# human code + model abstained (left out), human abstained + model abstained, human abstained + model code.
# Used pairs (1,1), (1,1), (1,2), (NEI,NEI), (NEI,2): observed 3/5, chance (3*2 + 0*2 + 2*1)/25 = 8/25.
nei <- "not enough information"
quali <- rbind(
  judgments("quali-trends", "durchschnitt-a", c("1", "1", "1", "1", nei, nei), c("1", "1", "2", nei, nei, "2"),
            "A", n_options = "9"),
  # Rater B judges the same texts with other codes: ignored.
  judgments("quali-trends", "durchschnitt-a", c("2", "2", "2", "2", "2", "2"), c("1", "1", "2", nei, nei, "2"),
            "B", n_options = "9")
)
file <- write_scores(quali)
per_code <- kappa_per_code(file)
stopifnot(nrow(per_code) == 1L, n(per_code, "c1", "durchschnitt-a") == 5L,
          near(k(per_code, "c1", "durchschnitt-a"), (3 / 5 - 8 / 25) / (1 - 8 / 25)))
unlink(file)

# Two datasets: one table over both.
persuasion <- judgments("persuasion", "p1", c("Yes", "No"), c("Yes", "No"), "reference")
files <- c(civic = write_scores(civic), persuasion = write_scores(persuasion))
tables <- study_kappa(files)
stopifnot(identical(names(tables), c("kappa_per_code", "kappa_per_condition")),
          identical(unique(tables$kappa_per_condition$dataset), c("civic", "persuasion")),
          near(tables$kappa_per_condition$mean_kappa[tables$kappa_per_condition$dataset == "persuasion"], 1))
unlink(files)
cat("test_study_kappa.R: all checks passed\n")
