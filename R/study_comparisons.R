# Compare all registered prompt settings on paired bootstrap draws. The first
# matrix row is the observed estimate. Later rows are joint draws within a
# benchmark and independent draws across benchmarks. Missing cells propagate.

# The study's outcomes, ranked and contrasted. Accuracy is answer quality corrected for guessing.
study_main_outcomes <- c("accuracy", "abstention")

# The ends of each 95% interval: the 2.5% and the 97.5% quantile of the bootstrap draws.
study_interval_probs <- c(.025, .975)

# The grouping levels are the registered R setting, in its order.
.prompt_levels <- function(grouping_levels) {
  if (!is.character(grouping_levels) || length(grouping_levels) < 2L || anyNA(grouping_levels) ||
      anyDuplicated(grouping_levels)) stop("Supply at least two distinct grouping levels.")
  list(examples = c(FALSE, TRUE), reasoning = c(FALSE, TRUE), quote = c(FALSE, TRUE), bundle = grouping_levels)
}

.check_comparison_input <- function(view, template, levels) {
  grid <- view$grid
  factors <- names(levels)
  if (!is.data.frame(grid) || !all(c("condition_id", factors) %in% names(grid)) ||
      nrow(grid) != prod(lengths(levels)) || anyNA(grid[, c("condition_id", factors)]) ||
      anyDuplicated(grid$condition_id) || anyDuplicated(grid[, factors])) {
    stop("A comparison needs the complete, unique ", prod(lengths(levels)), "-condition grid.")
  }
  for (factor in factors) {
    if (!setequal(grid[[factor]], levels[[factor]]))
      stop("Unexpected levels for ", factor)
  }
  order <- match(template$condition_id, grid$condition_id)
  if (anyNA(order) || any(vapply(factors, function(f) {
    !all(as.character(grid[[f]][order]) == as.character(template[[f]]))
  }, logical(1)))) stop("Condition ids must identify the same settings in all benchmarks.")
  result <- list()
  for (outcome in study_main_outcomes) {
    x <- view[[outcome]]
    if (!is.matrix(x) || !is.numeric(x) || nrow(x) < 3L || ncol(x) != nrow(grid) ||
        any(is.infinite(x)) || !identical(colnames(x), as.character(grid$condition_id)))
      stop("Expected numeric ", outcome, " point and draws with columns in grid order.")
    result[[outcome]] <- x[, order, drop = FALSE]
  }
  if (length(unique(vapply(result, nrow, integer(1L)))) != 1L) stop("Unpaired outcome draws.")
  result
}

.contrast_specs <- function(levels) {
  # A main contrast is higher minus lower in the displayed level order. Pair
  # contrasts take that first-factor difference at high minus low of factor 2,
  # only for pairs of two two-level factors: a pair with a factor of more levels
  # has the maximum interaction contrast instead (.max_interaction_contrasts).
  main <- list()
  for (f in names(levels)) {
    pairs <- combn(as.character(levels[[f]]), 2L, simplify = FALSE)
    for (p in pairs) {
      main[[length(main) + 1L]] <- data.frame(
        factor1 = f, low1 = p[1], high1 = p[2], factor2 = "", low2 = "", high2 = ""
      )
    }
  }
  main <- do.call(rbind, main)
  interaction <- list()
  for (f in combn(names(levels)[lengths(levels) == 2L], 2L, simplify = FALSE)) {
    for (a in which(main$factor1 == f[1])) for (b in which(main$factor1 == f[2])) {
      s <- main[a, ]
      s[, c("factor2", "low2", "high2")] <- main[b, c("factor1", "low1", "high1")]
      interaction[[length(interaction) + 1L]] <- s
    }
  }
  list(main_effects = main, interactions = do.call(rbind, interaction))
}

.contrast_draws <- function(x, grid, specs) {
  one <- function(s) {
    f1 <- as.character(grid[[s$factor1]])
    difference <- function(take) {
      rowMeans(x[, take & f1 == s$high1, drop = FALSE]) -
        rowMeans(x[, take & f1 == s$low1, drop = FALSE])
    }
    if (s$factor2 == "") return(difference(rep(TRUE, nrow(grid))))
    f2 <- as.character(grid[[s$factor2]])
    difference(f2 == s$high2) - difference(f2 == s$low2)
  }
  vapply(seq_len(nrow(specs)), function(i) one(specs[i, ]), numeric(nrow(x)))
}

.rope_class <- function(lower, upper, margin) {
  ifelse(is.finite(lower) & is.finite(upper) & is.finite(margin),
         ifelse(lower > margin, "above", ifelse(upper < -margin, "below",
                ifelse(lower > -margin & upper < margin, "within", "undecided"))),
         NA_character_)
}

# The label of a difference (preregistration, "Inference Criteria"): its direction, from where the 95% interval
# lies relative to zero; its size, from where the interval lies relative to the tolerance; and the label the two
# give together. The table lists the eight possible labels.
study_contrast_labels <- data.frame(
  direction = c("positive", "negative", "positive", "negative", "open", "positive", "negative", "open"),
  size = c("relevant", "relevant", "equivalent", "equivalent", "equivalent", "open", "open", "open"),
  label = c("credibly relevant positive", "credibly relevant negative",
            "credibly positive, practically equivalent", "credibly negative, practically equivalent",
            "practically equivalent", "credibly positive", "credibly negative", "inconclusive"))

# Without a tolerance the label is "margin pending"; a contrast that could not be estimated keeps its status.
.contrast_labels <- function(lower, upper, margin, status) {
  direction <- ifelse(lower > 0, "positive", ifelse(upper < 0, "negative", "open"))
  rope <- .rope_class(lower, upper, margin)
  size <- ifelse(rope %in% c("above", "below"), "relevant", ifelse(rope == "within", "equivalent", "open"))
  known <- study_contrast_labels
  label <- known$label[match(paste(direction, size), paste(known$direction, known$size))]
  label <- ifelse(status != "estimated", status, ifelse(is.finite(margin), label, "margin pending"))
  data.frame(direction = direction, size = size, label = label)
}

.summarise_contrasts <- function(draws, specs) {
  available <- colSums(!is.finite(draws)) == 0L
  intervals <- matrix(NA_real_, nrow = 2L, ncol = ncol(draws))
  if (any(available)) {
    intervals[, available] <- apply(draws[-1L, available, drop = FALSE], 2L, quantile,
                                     probs = study_interval_probs, names = FALSE)
  }
  data.frame(specs, estimate = draws[1L, ], lower = intervals[1L, ], upper = intervals[2L, ],
             status = ifelse(available, "estimated", "required setting unscored"), row.names = NULL)
}

# Descriptive tables for the report's figures, from the same draws as the contrasts (first row observed,
# percentile intervals): the mean of each factor level, of each level combination of two factors, the effect of
# the first factor at each level of the second (every pair in design order whose first factor has two levels), and
# the value of each setting.
.descriptive_tables <- function(x, grid, levels) {
  factors <- names(levels)
  level_rows <- list(); level_draws <- list()
  for (f in factors) for (l in as.character(levels[[f]])) {
    level_rows[[length(level_rows) + 1L]] <- data.frame(factor = f, level = l)
    level_draws[[length(level_draws) + 1L]] <- rowMeans(x[, as.character(grid[[f]]) == l, drop = FALSE])
  }
  cell_rows <- list(); cell_draws <- list(); simple_rows <- list(); simple_draws <- list()
  for (pair in combn(factors, 2L, simplify = FALSE)) {
    f1 <- as.character(grid[[pair[1L]]]); f2 <- as.character(grid[[pair[2L]]])
    l1 <- as.character(levels[[pair[1L]]]); l2 <- as.character(levels[[pair[2L]]])
    for (b in l2) {
      for (a in l1) {
        cell_rows[[length(cell_rows) + 1L]] <- data.frame(factor1 = pair[1L], level1 = a, factor2 = pair[2L], level2 = b)
        cell_draws[[length(cell_draws) + 1L]] <- rowMeans(x[, f1 == a & f2 == b, drop = FALSE])
      }
      if (length(l1) == 2L) {
        simple_rows[[length(simple_rows) + 1L]] <- data.frame(factor1 = pair[1L], low1 = l1[1L], high1 = l1[2L],
                                                              factor2 = pair[2L], level2 = b)
        simple_draws[[length(simple_draws) + 1L]] <- rowMeans(x[, f1 == l1[2L] & f2 == b, drop = FALSE]) -
          rowMeans(x[, f1 == l1[1L] & f2 == b, drop = FALSE])
      }
    }
  }
  summarise <- function(rows, draws) .summarise_contrasts(do.call(cbind, draws), do.call(rbind, rows))
  settings <- data.frame(grid[, c("condition_id", factors)], row.names = NULL)
  list(level_means = summarise(level_rows, level_draws), cell_means = summarise(cell_rows, cell_draws),
       simple_effects = summarise(simple_rows, simple_draws),
       setting_values = .summarise_contrasts(x, settings))
}

# The maximum absolute pairwise interaction contrast (preregistration, RQ2), for each pair of a two-level factor
# with a factor of more than two levels: in every draw the effect of the two-level factor (second level minus
# first) at each level of the other factor, cell means averaged over the remaining factors; then the largest of
# these effects minus the smallest. Estimate from the observed row, 95% percentile interval from the other rows.
# It cannot be negative and has no direction. Label: "credibly relevant" when the whole interval lies above the
# tolerance, "practically equivalent" when it lies below it, "inconclusive" otherwise; "margin pending" without
# a tolerance.
.max_interaction_contrasts <- function(x, grid, levels, margin) {
  rows <- list(); draws <- list()
  for (pair in combn(names(levels), 2L, simplify = FALSE)) {
    n <- lengths(levels[pair])
    if (sum(n == 2L) != 1L) next
    two <- pair[n == 2L]; many <- pair[n > 2L]
    f2 <- as.character(grid[[two]]); fk <- as.character(grid[[many]])
    l2 <- as.character(levels[[two]])
    effects <- vapply(as.character(levels[[many]]), function(l)
      rowMeans(x[, f2 == l2[2L] & fk == l, drop = FALSE]) - rowMeans(x[, f2 == l2[1L] & fk == l, drop = FALSE]),
      numeric(nrow(x)))
    rows[[length(rows) + 1L]] <- data.frame(factor1 = two, factor2 = many)
    draws[[length(draws) + 1L]] <- apply(effects, 1L, max) - apply(effects, 1L, min)
  }
  if (!length(rows)) return(data.frame())
  result <- .summarise_contrasts(do.call(cbind, draws), do.call(rbind, rows))
  result$margin <- margin
  class <- if (!is.finite(margin)) "margin pending" else ifelse(result$lower > margin, "credibly relevant",
    ifelse(result$upper < margin, "practically equivalent", "inconclusive"))
  result$label <- ifelse(result$status != "estimated", result$status, class)
  result
}

# The groups of candidates ranked for a best set (family): the levels of the number of codes per prompt
# ("bundle") and all settings ("all four factors").
.selection_families <- function(grid) {
  list(bundle = split(seq_len(nrow(grid)), paste0("bundle=", grid$bundle)),
       `all four factors` = as.list(setNames(seq_len(nrow(grid)), grid$condition_id)))
}

# A ranking of the candidates of one family: each candidate's probability of being best (p_best) and the best set
# (in_winner_set: the smallest set of candidates whose summed probability of being best reaches the probability).
# The ranking uses no margin. status: "ranked", or "required setting unscored" when the study could
# not score a candidate (then every measure stays NA).
.best_selection <- function(x, groups, higher_is_better, probability = .95) {
  means <- vapply(groups, function(cols) rowMeans(x[, cols, drop = FALSE]), numeric(nrow(x)))
  result <- data.frame(setting = names(groups), estimate = means[1L, ], p_best = NA_real_, in_winner_set = NA,
                       status = "required setting unscored", row.names = NULL)
  if (any(!is.finite(means))) return(result)

  # The best candidate in each draw. Exact ties split winner credit equally.
  oriented <- if (higher_is_better) means else -means
  sampled <- oriented[-1L, , drop = FALSE]
  winners <- apply(sampled, 1L, max) - sampled == 0
  result$p_best <- colMeans(winners / rowSums(winners))
  ordered <- order(-result$p_best, seq_len(nrow(result)))
  cutoff <- which(cumsum(result$p_best[ordered]) >= probability - 1e-12)[1L]
  result$in_winner_set <- seq_len(nrow(result)) %in% ordered[seq_len(cutoff)]
  result$status <- "ranked"
  result
}

.stack_result <- function(rows) {
  if (!length(rows)) return(data.frame())
  result <- do.call(rbind, rows)
  rownames(result) <- NULL
  result
}

# One answer per prompt factor, dataset, view and outcome (preregistration, RQ1), from the labels of the factor's
# main-effect contrasts (contrasts: their number): "credibly relevant" if at least one contrast is credibly relevant
# (positive or negative); "practically equivalent" if every contrast is practically equivalent in size (the three
# labels of size "equivalent" in study_contrast_labels); "inconclusive" otherwise.
# A contrast without one of the eight labels (no estimate, or no tolerance) makes the answer open: the answer is
# still "credibly relevant" if another contrast of the factor is credibly relevant, and otherwise it is the status
# or label of that contrast ("required setting unscored", "margin pending"), of the first such contrast in table
# order.
.factor_answers <- function(main_effects) {
  if (!nrow(main_effects)) return(data.frame())
  key <- do.call(paste, c(main_effects[c("dataset", "view", "outcome", "factor1")], sep = "\r"))
  relevant <- study_contrast_labels$label[study_contrast_labels$size == "relevant"]
  equivalent <- study_contrast_labels$label[study_contrast_labels$size == "equivalent"]
  .stack_result(lapply(split(seq_len(nrow(main_effects)), factor(key, unique(key))), function(i) {
    labels <- main_effects$label[i]
    open <- labels[!labels %in% study_contrast_labels$label]
    answer <- if (any(labels %in% relevant)) "credibly relevant" else if (length(open)) open[1L] else
      if (all(labels %in% equivalent)) "practically equivalent" else "inconclusive"
    data.frame(main_effects[i[1L], c("dataset", "view", "outcome")], factor = main_effects$factor1[i[1L]],
               contrasts = length(i), answer = answer)
  }))
}

# Comparison across datasets (preregistration, RQ4), from the tables of compare_study(). Each dataset enters
# with its main human reference (view "main" or "A").
# dataset_label_counts: for every main-effect contrast, every interaction contrast of two two-level factors and
#   every maximum interaction contrast, the number of datasets (datasets, of the of datasets) with each label.
# dataset_best_set_counts: for every candidate of a best set, the number of datasets whose best set holds it
#   (datasets), of the datasets in which the candidates were ranked (of).
# dataset_factor_answer_counts: for every prompt factor and outcome, the number of datasets (datasets, of the of
#   datasets) with each answer of factor_answers (.factor_answers()).
.dataset_counts <- function(table, dataset_names, primary) {
  own <- function(t) t[t$view == unlist(primary)[t$dataset], , drop = FALSE]
  groups <- function(t, by) {
    key <- do.call(paste, c(t[by], sep = "\r"))
    list(rows = t[!duplicated(key), by, drop = FALSE], of = factor(key, unique(key)))
  }
  parts <- list(main_effects = own(table$main_effects), interactions = own(table$interactions),
                interaction_max_contrasts = own(table$interaction_max_contrasts))
  keys <- c("factor1", "low1", "high1", "factor2", "low2", "high2")
  labels <- lapply(names(parts), function(name) {
    t <- parts[[name]]
    if (!nrow(t)) return(NULL)
    for (k in setdiff(keys, names(t))) t[[k]] <- rep("", nrow(t))
    g <- groups(t, c("outcome", keys, "label"))
    data.frame(table = name, g$rows, datasets = as.integer(table(g$of)), of = length(dataset_names),
               row.names = NULL)
  })
  best <- own(table$best_sets)
  sets <- if (nrow(best)) {
    g <- groups(best, c("outcome", "family", "setting"))
    data.frame(g$rows, datasets = as.integer(tapply(best$in_winner_set %in% TRUE, g$of, sum)),
               of = as.integer(tapply(best$status == "ranked", g$of, sum)), row.names = NULL)
  }
  answers <- own(table$factor_answers)
  answer_counts <- if (nrow(answers)) {
    g <- groups(answers, c("outcome", "factor", "answer"))
    data.frame(g$rows, datasets = as.integer(table(g$of)), of = length(dataset_names), row.names = NULL)
  }
  list(dataset_label_counts = .stack_result(labels), dataset_best_set_counts = .stack_result(list(sets)),
       dataset_factor_answer_counts = .stack_result(list(answer_counts)))
}

compare_study <- function(benchmarks, grouping_levels, accuracy_margin = NA_real_, abstention_margin = NA_real_,
                          provisional = FALSE) {
  levels <- .prompt_levels(grouping_levels)
  # Inputs: a named dataset -> view list. Main binary view is "main"; for
  # Quali-Trends "A" is primary. Other views are reported as sensitivity checks.
  # Margins are absolute units of each measure. NA leaves classification open.
  for (margin in list(accuracy_margin, abstention_margin)) {
    if (length(margin) != 1L || !(is.numeric(margin) || identical(margin, NA)) ||
        is.nan(margin) || (!is.na(margin) && (!is.finite(margin) || margin < 0)))
      stop("Each statistical margin must be a nonnegative finite number or NA.")
  }
  dataset_names <- names(benchmarks)
  if (!length(dataset_names) || anyNA(dataset_names) || any(!nzchar(dataset_names)) ||
      anyDuplicated(dataset_names))
    stop("Supply uniquely named benchmarks.")
  origins <- unique(unlist(lapply(benchmarks, function(v) {
    vapply(v, function(item) item$data_origin, character(1L))
  }), use.names = FALSE))
  if (length(origins) != 1L || !origins %in% c("synthetic", "real"))
    stop("A comparison requires a single data origin, synthetic or real.")
  grid <- benchmarks[[1L]][[1L]]$grid
  primary <- lapply(benchmarks, function(views) {
    n <- intersect(c("main", "A"), names(views))
    if (length(n) != 1L) stop("Each dataset must have one primary view: main or A.")
    n
  })
  validated <- lapply(benchmarks, function(views) {
    if (anyDuplicated(names(views))) stop("Duplicate benchmark view.")
    lapply(views, .check_comparison_input, template = grid, levels = levels)
  })
  primary_data <- Map(function(views, key) views[[key]], validated, primary)
  outcomes <- study_main_outcomes
  dimensions <- vapply(primary_data, function(v) nrow(v$accuracy), integer(1))
  if (length(unique(dimensions)) != 1L) stop("Independent benchmark draws must have the same draw count.")
  specs <- .contrast_specs(levels)
  families <- .selection_families(grid)
  results <- list(main_effects = list(), interactions = list(), best_sets = list())
  described <- list(level_means = list(), cell_means = list(), simple_effects = list(), setting_values = list(),
                    interaction_max_contrasts = list())
  margins <- c(accuracy = accuracy_margin, abstention = abstention_margin)
  for (dataset in names(validated)) for (view in names(validated[[dataset]])) {
    for (outcome in outcomes) {
      x <- validated[[dataset]][[view]][[outcome]]
      tag <- data.frame(dataset = dataset, view = view, outcome = outcome)
      for (set in names(specs)) {
        draws <- .contrast_draws(x, grid, specs[[set]])
        results[[set]][[length(results[[set]]) + 1L]] <- cbind(tag, .summarise_contrasts(draws, specs[[set]]))
      }
      part <- .descriptive_tables(x, grid, levels)
      for (name in names(part))
        described[[name]][[length(described[[name]]) + 1L]] <- cbind(tag, part[[name]])
      largest <- .max_interaction_contrasts(x, grid, levels, margins[[outcome]])
      if (nrow(largest)) {
        largest$margin_provisional <- provisional & is.finite(largest$margin)
        described$interaction_max_contrasts[[length(described$interaction_max_contrasts) + 1L]] <- cbind(tag, largest)
      }
      for (family in names(families)) {
        selection <- .best_selection(x, families[[family]], outcome != "abstention")
        results$best_sets[[length(results$best_sets) + 1L]] <- cbind(tag, family = family, selection)
      }
    }
  }
  table <- lapply(results, .stack_result)
  for (name in c("main_effects", "interactions")) {
    contrasts <- table[[name]]
    if (!nrow(contrasts)) next
    contrasts$margin <- unname(margins[contrasts$outcome])
    contrasts$margin_provisional <- provisional & is.finite(contrasts$margin)
    contrasts <- cbind(contrasts, with(contrasts, .contrast_labels(lower, upper, margin, status)))
    table[[name]] <- contrasts
  }
  table <- c(table, lapply(described, .stack_result))
  table$factor_answers <- .factor_answers(table$main_effects)
  table <- c(table, .dataset_counts(table, dataset_names, primary))
  lapply(table, function(t) {
    t$data_origin <- rep(origins, nrow(t))
    t
  })
}

.bootstrap_slice <- function(views, draws) {
  lapply(views, function(benchmark) lapply(benchmark, function(view) {
    for (metric in study_main_outcomes)
      view[[metric]] <- view[[metric]][c(1L, draws + 1L), , drop = FALSE]
    view
  }))
}

# The rows whose result differs between two runs: the label of every contrast (main effects, interactions, maximum
# interaction contrasts) and the membership of every candidate in its best set.
.bootstrap_changes <- function(first, second) {
  keys <- c("dataset", "view", "outcome", "family", "setting", "factor1", "low1", "high1", "factor2", "low2", "high2")
  compare <- function(name) {
    x <- first[[name]]
    y <- second[[name]]
    key <- intersect(keys, names(x))
    stopifnot(identical(x[key], y[key]))
    if (!nrow(x)) return(NULL)
    same <- function(a, b) (is.na(a) & is.na(b)) | (!is.na(a) & !is.na(b) & a == b)
    stable <- if (name == "best_sets") same(x$in_winner_set, y$in_winner_set) else same(x$label, y$label)
    cbind(table = rep(name, sum(!stable)), x[!stable, key, drop = FALSE])
  }
  tables <- c("main_effects", "interactions", "interaction_max_contrasts", "best_sets")
  # A shared set of columns keeps individual disagreements locatable across tables.
  rows <- lapply(tables, function(name) {
    changed <- compare(name)
    if (is.null(changed)) return(NULL)
    for (column in setdiff(keys, names(changed))) changed[[column]] <- rep("", nrow(changed))
    changed[c("table", keys)]
  })
  do.call(rbind, rows)
}

# provisional: the margins are not the study's (the generated scores compare with the margins of their plan).
check_study_bootstrap <- function(initial_views, more_draws, initial_draws, seed_offsets,
                                  accuracy_margin, abstention_margin, grouping_levels,
                                  provisional = FALSE) {
  compare <- function(views)
    compare_study(views, grouping_levels, accuracy_margin, abstention_margin, provisional)
  halves <- function(views, n) {
    middle <- n %/% 2L
    .bootstrap_changes(compare(.bootstrap_slice(views, seq_len(middle))),
                       compare(.bootstrap_slice(views, seq.int(middle + 1L, n))))
  }
  initial <- halves(initial_views, initial_draws)
  doubled <- nrow(initial) > 0L
  draws <- if (doubled) 2L * initial_draws else initial_draws
  final_views <- if (doubled) more_draws(draws, 0L) else initial_views
  comparisons <- compare(final_views)
  final <- if (doubled) halves(final_views, draws) else initial
  other_seeds <- lapply(seed_offsets, function(offset)
    .bootstrap_changes(comparisons, compare(more_draws(draws, offset))))
  changes <- Map(function(name, rows) cbind(check = rep(name, nrow(rows)), rows),
                 c("initial_halves", "final_halves", names(seed_offsets)),
                 c(list(initial, final), other_seeds))
  list(comparisons = comparisons, draws = draws, initial_disagreements = nrow(initial),
       final_disagreements = nrow(final), seed_disagreements = vapply(other_seeds, nrow, integer(1L)),
       disagreements = do.call(rbind, changes))
}
