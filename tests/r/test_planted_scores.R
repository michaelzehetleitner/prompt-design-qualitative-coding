# The generated scores with planted effects (R/planted_scores.R) and their plan. Run from the project root.
source("R/study_targets.R")
source("R/study_outcomes.R")
source("R/study_comparisons.R")
source("R/study_tables.R")
source("R/planted_scores.R")
plan <- planted_plan()
levels <- c("single", "quarters", "halves", "all")
grid <- planted_grid(levels)
# Exact up to floating-point rounding.
close <- function(a, b) all(abs(unname(a) - unname(b)) < 1e-12)
level_means <- function(x, f) tapply(x, .planted_level(grid, f), mean)
effect_at <- function(x, f, by, level) {
  rows <- .planted_level(grid, by) == level
  mean(x[rows & .planted_level(grid, f) == "with"]) - mean(x[rows & .planted_level(grid, f) == "without"])
}

# The ids are the study's (study_contract.Condition.id).
stopifnot(nrow(grid) == 32L, "examples-1_reasoning-0_quote-0_single" %in% grid$condition_id, !anyDuplicated(grid$condition_id))

reference <- plan
for (dataset in names(plan$datasets)) for (outcome in planted_outcomes)
  reference$datasets[[dataset]][[outcome]]$near_zero <- NULL
specs <- .contrast_specs(.prompt_levels(levels))
# The plan also shifts the interactions with the number of codes per prompt, which the analysis summarises by the
# maximum interaction contrast; here every pair contrast of every two factors is checked.
main <- specs$main_effects
specs$interactions <- do.call(rbind, lapply(combn(names(.prompt_levels(levels)), 2L, simplify = FALSE), function(f)
  do.call(rbind, lapply(which(main$factor1 == f[1L]), function(a) do.call(rbind, lapply(which(main$factor1 == f[2L]),
    function(b) cbind(main[a, c("factor1", "low1", "high1")],
                      setNames(main[b, c("factor1", "low1", "high1")], c("factor2", "low2", "high2")))))))))
stopifnot(nrow(specs$interactions) == 21L)
shifted_counts <- vapply(specs, function(x) 0L, integer(1L))

for (dataset in names(plan$datasets)) for (outcome in planted_outcomes) {
  entry <- plan$datasets[[dataset]][[outcome]]
  rel <- planted_relative(plan, dataset, outcome, grid)
  original <- planted_relative(reference, dataset, outcome, grid)
  # The original level differences and interactions match the plan above the small shifts.
  for (f in c(.planted_switches, "bundle")) {
    written <- unlist(entry[[f]])
    found <- level_means(original, f)[names(written)]
    stopifnot(close(found - found[1L], written - written[1L]))
  }
  # Interactions: the effect of the factor at each level of `by` is the average effect plus the centred change.
  if (!is.null(entry$interaction) && entry$interaction != "none") {
    spec <- plan$interactions[[entry$interaction]]
    effect <- entry[[spec$factor]]$with - entry[[spec$factor]]$without
    change <- if (!is.null(spec$change_of_effect)) unlist(spec$change_of_effect) else
      c(with = 1, without = -1) * spec$difference_of_differences / 2
    for (level in names(change))
      stopifnot(close(effect_at(original, spec$factor, spec$by, level), effect + change[[level]] - mean(change)))
  }
  # In each contrast family the formerly zero entries are all shifted, bounded, and balanced.
  stopifnot(close(mean(rel), mean(original)))
  for (family in names(specs)) {
    before <- .contrast_draws(matrix(original, nrow = 1L), grid, specs[[family]])
    after <- .contrast_draws(matrix(rel, nrow = 1L), grid, specs[[family]])
    shifts <- after[abs(before) < 1e-12]
    stopifnot(all(abs(shifts) > 1e-12), all(abs(shifts) <= 1 / 3 + 1e-12), close(sum(shifts), 0))
    shifted_counts[[family]] <- shifted_counts[[family]] + length(shifts)
  }
  # The bonus moves no level mean and no mean of a pair of factors.
  bonus <- rel - planted_relative(plan, dataset, outcome, grid, bonus = FALSE)
  for (f in c(.planted_switches, "bundle")) for (g in c(.planted_switches, "bundle"))
    stopifnot(close(tapply(bonus, paste(.planted_level(grid, f), .planted_level(grid, g)), mean), 0))
  means <- planted_means(plan, dataset, outcome, grid)
  # Abstention down to 0.02: with the abstention margin at 0.04 (planted effects in margin units) the lowest
  # planted means are 0.025 (Quali-Trends) and 0.028 (Persuasion for Good); the Beta draws keep them exact.
  stopifnot(close(means, entry$base + plan$margins[[outcome]] * rel),
            all(means > if (outcome == "accuracy") 0.15 else 0.02), all(means < if (outcome == "accuracy") 0.85 else 0.5))
}
stopifnot(shifted_counts[["main_effects"]] == 23L, shifted_counts[["interactions"]] == 137L)

# The best settings of the plan (in multiples of the margin).
ordered <- function(dataset, outcome) sort(planted_relative(plan, dataset, outcome, grid), decreasing = TRUE)
best <- "examples-1_reasoning-0_quote-0_single"
for (dataset in c("quali_trends", "goemotions")) {
  top <- ordered(dataset, "accuracy")
  stopifnot(names(top)[1L] == best, close(top[[1L]] - top[[2L]], 3))
}
top <- ordered("civic", "accuracy")
stopifnot(setequal(names(top)[1:2], c(best, "examples-1_reasoning-0_quote-0_quarters")), close(top[[1L]], top[[2L]]),
          close(top[[2L]] - top[[3L]], 3))
top <- ordered("persuasion", "accuracy")
stopifnot(names(top)[1L] != best, close(top[[1L]] - top[[2L]], 3))
stopifnot(match(best, names(ordered("quali_trends", "abstention"))) == 3L)

# Scores: one row per unit and setting, in [0, 1], deterministic for the seed.
scores <- planted_scores(plan, "civic", levels)
stopifnot(nrow(scores) == plan$units$civic * 32L, !anyDuplicated(scores[c("unit_id", "condition_id")]),
          all(scores$accuracy >= 0 & scores$accuracy <= 1), all(scores$abstention >= 0 & scores$abstention <= 1),
          identical(scores, planted_scores(plan, "civic", levels)))
other <- plan
other$scatter$seed <- plan$scatter$seed + 1L
stopifnot(!identical(scores$accuracy, planted_scores(other, "civic", levels)$accuracy))
# The unit part is shared by all settings: a unit's scores in two settings are correlated.
wide <- matrix(scores$accuracy, ncol = 32L)
stopifnot(cor(wide[, 1L], wide[, 2L]) > 0.4)

# Means recovered within sampling error for many units, including means near 0 (abstention) where the Beta
# shape is skewed: the bounding to [0, 1] does not move the mean.
many <- plan
many$units$goemotions <- 40000L
big <- planted_scores(many, "goemotions", levels)
for (outcome in planted_outcomes) {
  y <- matrix(big[[outcome]], ncol = 32L)
  planted <- planted_means(plan, "goemotions", outcome, grid)  # columns in grid order
  z <- (colMeans(y) - planted) / (apply(y, 2L, sd) / sqrt(nrow(y)))
  stopifnot(all(abs(z) < 4.5), abs(mean(z)) < 4.5 / sqrt(32), all(y >= 0 & y <= 1))
  # The scatter is the dataset's: the Beta standard deviation at the planted mean, from the spread at 0.5.
  spread <- plan$scatter$spread$goemotions[[outcome]]
  expected <- sqrt(planted * (1 - planted) / (0.25 / spread^2))
  stopifnot(all(abs(apply(y, 2L, sd) / expected - 1) < 0.03))
}
# One spread per dataset and outcome; GoEmotions (about one comment per unit) scatters more than the others.
for (outcome in planted_outcomes) {
  spreads <- vapply(plan$scatter$spread, `[[`, numeric(1L), outcome)
  stopifnot(setequal(names(spreads), names(plan$datasets)),
            all(spreads[["goemotions"]] > spreads[names(spreads) != "goemotions"]))
}

# The entry at the bootstrap: the observed row is the mean of the unit scores; each draw weights the units with
# the study's weights, the same in all settings.
view <- planted_view(scores, "civic", 7L, 20L)$main
weights <- .cluster_weights(sort(unique(scores$unit_id)), 7L, 20L, "civic")
y <- matrix(scores$accuracy, ncol = 32L, dimnames = list(unique(scores$unit_id), unique(scores$condition_id)))
y <- y[sort(rownames(y)), view$grid$condition_id]
stopifnot(close(view$accuracy[1L, ], colMeans(y)), close(view$accuracy[5L, ], drop(weights[5L, ] %*% y) / sum(weights[5L, ])),
          identical(colnames(view$abstention), view$grid$condition_id))
views <- list(civic = list(main = view), persuasion = planted_view(planted_scores(plan, "persuasion", levels), "persuasion", 8L, 20L))
compared <- compare_study(views, levels, 0.04, 0.02, provisional = TRUE)
stopifnot(setequal(compared$main_effects$outcome, planted_outcomes), all(compared$main_effects$margin_provisional),
          all(compared$best_sets$status == "ranked"))
cat("test_planted_scores.R: all checks passed\n")
