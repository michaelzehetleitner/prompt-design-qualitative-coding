# Cohen's kappa between the model's answers and the human codes, as a description (preregistration: "Cohen's
# kappa between the model's answers and the human codes is reported as a description.").
# The text fixes no further details; this code uses the main human reference only, the judgments of
# answer quality, unweighted kappa per code and prompt setting on the observed sample (no bootstrap), and per
# prompt setting the mean over the codes that have a value. Uses the constants of R/study_outcomes.R and the
# rules of R/study_scoring_rules.R; source those first.

.kappa_factors <- c("examples", "reasoning", "quote", "bundle")

# Unweighted Cohen's kappa from paired codes: (observed - chance agreement) / (1 - chance agreement), chance
# agreement from the two margins. NA without a judgment or when chance agreement is 1.
cohen_kappa <- function(human, model) {
  stopifnot(length(human) == length(model))
  n <- length(human)
  if (!n) return(NA_real_)
  categories <- sort(unique(c(human, model)))
  counts <- table(factor(human, categories), factor(model, categories))
  observed <- sum(diag(counts)) / n
  chance <- sum(rowSums(counts) * colSums(counts)) / n^2
  if (abs(1 - chance) < sqrt(.Machine$double.eps)) return(NA_real_)
  (observed - chance) / (1 - chance)
}

# The judgments kappa uses from one score file (rows of .read_score_file()): the main human reference ("A" in
# Quali-Trends, "reference" elsewhere) and the judgments of answer quality. Returns the main-reference rows before the judgment
# selection, with a logical column `kappa_judgment`. In the Yes/No datasets a judgment with a human abstention
# enters with any valid model answer, as in answer quality; its human code counts as the category No, and a
# model abstention on it counts as No too (.kappa_yes_no_codes).
.kappa_judgments <- function(x) {
  quali <- x$dataset[1L] == "quali-trends"
  x <- x[x$rater == if (quali) "A" else "reference", , drop = FALSE]
  if (!nrow(x)) stop("No judgments of the main human reference")
  not_run <- x$verdict == .study_not_run
  human_abst <- x$reference == .study_abstention
  failed <- x$verdict == .study_failure
  human_answered <- .human_answered(x$reference == "", human_abst)
  model_answered <- .model_answered(failed, x$verdict == .study_abstention)
  x$kappa_judgment <- !not_run & (.scorable(human_answered, model_answered) |
                                    .human_abstained_scorable(human_abst, failed))
  if (!quali) x <- .kappa_yes_no_codes(x)
  x
}

# Yes/No datasets: a human abstention counts as the category No, and a model abstention on a judgment with a
# human abstention counts as No too, so that kappa compares Yes with No as answer quality scores them.
.kappa_yes_no_codes <- function(x) {
  human_abst <- x$reference == .study_abstention
  x$verdict[human_abst & x$verdict == .study_abstention] <- "No"
  x$reference[human_abst] <- "No"
  x
}

# Kappa per code and prompt setting for one score file. Every code and prompt setting of the main view has a row,
# also one without a judgment (then kappa is NA).
kappa_per_code <- function(score_file) {
  x <- .kappa_judgments(.read_score_file(score_file))
  grid <- unique(x[c("condition_id", .kappa_factors)])
  if (anyDuplicated(grid$condition_id)) stop("A prompt setting with two factor combinations")
  cells <- merge(grid, data.frame(question_id = sort(unique(x$question_id))), by = NULL)
  cells <- cells[order(cells$condition_id, cells$question_id), ]
  used <- x[x$kappa_judgment, , drop = FALSE]
  by_cell <- split(seq_len(nrow(used)), paste(used$condition_id, used$question_id, sep = "\r"))
  values <- t(vapply(paste(cells$condition_id, cells$question_id, sep = "\r"), function(key) {
    i <- by_cell[[key]]
    if (is.null(i)) return(c(0, NA_real_))
    c(length(i), cohen_kappa(used$reference[i], used$verdict[i]))
  }, numeric(2L), USE.NAMES = FALSE))
  data.frame(data_origin = x$data_origin[1L], dataset = x$dataset[1L], cells,
             n_judgments = as.integer(values[, 1L]), kappa = values[, 2L], row.names = NULL)
}

# Per prompt setting: the mean of the codes' kappas that have a value, and the counts of codes with and without.
kappa_per_condition <- function(per_code) {
  keys <- c("data_origin", "dataset", "condition_id", .kappa_factors)
  groups <- split(per_code, per_code[c("dataset", "condition_id")], drop = TRUE)
  rows <- lapply(groups, function(g) {
    has <- !is.na(g$kappa)
    data.frame(g[1L, keys], n_judgments = sum(g$n_judgments),
               mean_kappa = if (any(has)) mean(g$kappa[has]) else NA_real_,
               codes_with_kappa = sum(has), codes_without_kappa = sum(!has), row.names = NULL)
  })
  out <- do.call(rbind, rows)
  out <- out[order(match(out$dataset, unique(per_code$dataset)), out$condition_id), ]
  rownames(out) <- NULL
  out
}

# The two kappa tables over the score files of all datasets, named as the CSV files study_tables() writes.
study_kappa <- function(score_files) {
  per_code <- do.call(rbind, lapply(unname(score_files), kappa_per_code))
  list(kappa_per_code = per_code, kappa_per_condition = kappa_per_condition(per_code))
}
