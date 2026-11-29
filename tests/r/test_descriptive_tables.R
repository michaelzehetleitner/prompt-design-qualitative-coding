# Rscript tests/r/test_descriptive_tables.R, from the project root
# The tables for the report's figures (level and cell means, effects within a level, setting values) agree with
# the setting values and with the contrasts.
source(file.path("R", "study_comparisons.R"))

grouping_levels <- c("single", "quarters", "halves", "all")
grid <- expand.grid(examples = c(FALSE, TRUE), reasoning = c(FALSE, TRUE), quote = c(FALSE, TRUE),
                    bundle = grouping_levels, KEEP.OUT.ATTRS = FALSE, stringsAsFactors = FALSE)
grid$condition_id <- sprintf("setting%02d", seq_len(nrow(grid)))
set.seed(1)
random_view <- function() {
  draw <- function() matrix(stats::runif(201L * nrow(grid), .1, .9), 201L, dimnames = list(NULL, grid$condition_id))
  list(grid = grid, accuracy = draw(), abstention = draw(), data_origin = "synthetic")
}
views <- list(one = list(main = random_view()), two = list(A = random_view(), B = random_view()))
result <- compare_study(views, grouping_levels, accuracy_margin = .02, abstention_margin = .02)
close <- function(a, b) isTRUE(all.equal(unname(a), unname(b), tolerance = 1e-12))
pick <- function(table, ...) {
  keep <- Reduce(`&`, Map(function(column, value) table[[column]] == value, names(list(...)), list(...)))
  table[keep, , drop = FALSE]
}

for (o in c("accuracy", "abstention")) for (key in list(c("one", "main"), c("two", "B"))) {
  x <- views[[key[1L]]][[key[2L]]][[o]]
  values <- pick(result$setting_values, dataset = key[1L], view = key[2L], outcome = o)
  stopifnot(nrow(values) == 32L, close(values$estimate[match(grid$condition_id, values$condition_id)], x[1L, ]),
            close(values$lower, apply(x[-1L, ], 2L, quantile, .025, names = FALSE)))
  # A level mean is the mean of its settings' values.
  means <- pick(result$level_means, dataset = key[1L], view = key[2L], outcome = o)
  stopifnot(nrow(means) == 10L)
  for (i in seq_len(nrow(means)))
    stopifnot(close(means$estimate[i], mean(values$estimate[as.character(values[[means$factor[i]]]) == means$level[i]])))
  # Cell means: 4 + 4 + 4 + 8 + 8 + 8 combinations; a cell mean is the mean of its settings' values.
  cells <- pick(result$cell_means, dataset = key[1L], view = key[2L], outcome = o)
  stopifnot(nrow(cells) == 36L)
  for (i in seq_len(nrow(cells))) {
    rows <- as.character(values[[cells$factor1[i]]]) == cells$level1[i] & as.character(values[[cells$factor2[i]]]) == cells$level2[i]
    stopifnot(close(cells$estimate[i], mean(values$estimate[rows])))
  }
  effects <- pick(result$main_effects, dataset = key[1L], view = key[2L], outcome = o)
  pairs <- pick(result$interactions, dataset = key[1L], view = key[2L], outcome = o)
  within <- pick(result$simple_effects, dataset = key[1L], view = key[2L], outcome = o)
  stopifnot(nrow(within) == 3L * 2L + 3L * 4L)
  for (f1 in c("examples", "reasoning", "quote")) for (f2 in setdiff(c("examples", "reasoning", "quote", "bundle"), f1)) {
    z <- within[within$factor1 == f1 & within$factor2 == f2, ]
    if (!nrow(z)) next
    # Averaged over the levels of the second factor, the effects within a level are the factor contrast.
    stopifnot(close(mean(z$estimate), effects$estimate[effects$factor1 == f1]))
    # The difference between the effects at two levels of the second factor is their interaction.
    for (i in which(pairs$factor1 == f1 & pairs$factor2 == f2))
      stopifnot(close(pairs$estimate[i], z$estimate[z$level2 == pairs$high2[i]] - z$estimate[z$level2 == pairs$low2[i]]))
  }
}
stopifnot(all(vapply(result[c("level_means", "cell_means", "simple_effects", "setting_values")],
                     function(t) nrow(t) > 0L && all(t$data_origin == "synthetic"), logical(1L))))

# A setting without a score leaves the means that need it without an interval, and its contrasts without an estimate.
broken <- views
broken$one$main$accuracy[, 1L] <- NA_real_
gap <- compare_study(broken, grouping_levels)
m <- pick(gap$level_means, dataset = "one", view = "main", outcome = "accuracy")
stopifnot(all(m$status[m$factor == "bundle" & m$level == "single"] == "required setting unscored"),
          all(m$status[m$factor == "bundle" & m$level == "all"] == "estimated"),
          all(pick(gap$main_effects, dataset = "one", view = "main", outcome = "accuracy", factor1 = "examples")$status ==
              "required setting unscored"))

cat("test_descriptive_tables.R: all checks passed\n")
