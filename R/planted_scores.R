# The generated data set with planted effects: scores per unit and prompt setting, entering the study's
# analysis at the bootstrap. The plan is src/quali_coding/preregistration/planted_effects.toml.
#
# For each dataset, each of the 32 settings and each unit (interview, participant, dialogue, discussion
# thread) the generator draws two numbers between 0 and 1: answer quality and abstention rate. Their
# expected value in a setting is the planted mean. There are no texts, prompts, answers or scoring: the
# scores take the place of what the study computes from scored judgments (R/study_outcomes.R).

planted_plan_file <- "src/quali_coding/preregistration/planted_effects.toml"
planted_outcomes <- c("accuracy", "abstention")
.planted_switches <- c("examples", "reasoning", "quote")

# The plan, read with the Python standard library (R has no TOML reader here).
planted_plan <- function(path = planted_plan_file, runtime = study_python()) {
  answer <- processx::run(runtime$path, c("-B", "-c", paste(
    "import json, sys, tomllib",
    "print(json.dumps(tomllib.load(open(sys.argv[1], 'rb'))))", sep = "\n"), path))
  plan <- jsonlite::fromJSON(answer$stdout, simplifyVector = FALSE)
  margins <- unlist(plan$margins)
  stopifnot(setequal(names(margins), planted_outcomes), all(margins > 0),
            setequal(names(plan$units), names(plan$datasets)), all(unlist(plan$units) >= 2),
            plan$scatter$unit_share >= 0, plan$scatter$unit_share <= 1,
            setequal(names(plan$scatter$spread), names(plan$datasets)),
            all(vapply(plan$scatter$spread, function(s) setequal(names(s), planted_outcomes), logical(1L))),
            all(unlist(plan$scatter$spread) > 0), all(unlist(plan$scatter$spread) < 0.5))
  plan
}

# The 32 settings in the study's order and with its condition ids (study_contract.Condition.id).
planted_grid <- function(grouping_levels) {
  grid <- expand.grid(bundle = grouping_levels, quote = c(FALSE, TRUE), reasoning = c(FALSE, TRUE),
                      examples = c(FALSE, TRUE), stringsAsFactors = FALSE)[, c("examples", "reasoning", "quote", "bundle")]
  grid <- cbind(condition_id = sprintf("examples-%d_reasoning-%d_quote-%d_%s", grid$examples, grid$reasoning,
                                       grid$quote, grid$bundle), grid, stringsAsFactors = FALSE)
  grid <- grid[order(grid$condition_id), ]
  rownames(grid) <- NULL
  grid
}

# The level of every setting in the plan's words: with / without, or the number of codes.
.planted_level <- function(grid, factor) {
  if (factor == "bundle") grid$bundle else ifelse(grid[[factor]], "with", "without")
}

.planted_numbers <- function(table, levels, what) {
  if (!setequal(names(table), levels)) stop(what, ": expected the levels ", paste(sort(levels), collapse = ", "))
  unlist(table)[levels]
}

# Half the centred change of the effect of `factor` at each level of `by`: + with, - without.
.interaction_part <- function(spec, grid) {
  by <- .planted_level(grid, spec$by)
  if (!spec$factor %in% .planted_switches || identical(spec$by, spec$factor)) stop("Unsupported interaction factors")
  change <- if (!is.null(spec$change_of_effect)) {
    .planted_numbers(spec$change_of_effect, unique(by), paste(spec$factor, "by", spec$by))
  } else {
    if (!spec$by %in% .planted_switches) stop("A difference of differences needs a with/without factor")
    c(with = 1, without = -1) * spec$difference_of_differences / 2
  }
  change <- change - mean(change)
  unname(change[by] / 2 * ifelse(.planted_level(grid, spec$factor) == "with", 1, -1))
}

# The small shifts use centred level effects and centred two-factor interactions.
.near_zero_part <- function(shifts, divisor, grid) {
  value <- numeric(nrow(grid))
  if (is.null(shifts)) return(value)
  for (factor in names(shifts$main)) {
    levels <- .planted_level(grid, factor)
    change <- shifts$main[[factor]]
    offsets <- if (factor == "bundle") .planted_numbers(change, unique(levels), factor) else
      c(without = -change / 2, with = change / 2)
    value <- value + unname(offsets[levels])
  }
  for (factor in names(shifts$interactions)) {
    for (by in names(shifts$interactions[[factor]])) {
      change <- shifts$interactions[[factor]][[by]]
      spec <- list(factor = factor, by = by)
      if (by == "bundle") spec$change_of_effect <- change else spec$difference_of_differences <- change
      value <- value + .interaction_part(spec, grid)
    }
  }
  value / divisor
}

# The balanced bonus per unit of bonus, at every setting. x, y, z: +1 where a with/without factor has the
# named setting's level, -1 where not. At the named number of codes: xyz/2 + (xy + xz + yz)/6, which is 1 at
# the named setting. At the balancing number of codes: -(xy + xz + yz)/6. Elsewhere 0. Inside each number of
# codes the pattern has no constant and no linear part, and the pair parts cancel over the numbers of codes,
# so no level mean of a factor and no mean of a pair of factors changes.
.bonus_pattern <- function(grid, named, balanced_at) {
  s <- vapply(.planted_switches, function(f) ifelse(.planted_level(grid, f) == named[[f]], 1, -1), numeric(nrow(grid)))
  pairs <- (s[, 1] * s[, 2] + s[, 1] * s[, 3] + s[, 2] * s[, 3]) / 6
  ifelse(grid$bundle == named$bundle, s[, 1] * s[, 2] * s[, 3] / 2 + pairs, ifelse(grid$bundle == balanced_at, -pairs, 0))
}

# Planted mean per setting (grid order), in multiples of the outcome's margin relative to the base level.
planted_relative <- function(plan, dataset, outcome, grid, bonus = TRUE) {
  entry <- plan$datasets[[dataset]][[outcome]]
  value <- numeric(nrow(grid))
  for (f in c(.planted_switches, "bundle")) {
    levels <- .planted_level(grid, f)
    value <- value + unname(.planted_numbers(entry[[f]], unique(levels), paste(dataset, outcome, f))[levels])
  }
  if (!is.null(entry$interaction) && entry$interaction != "none") {
    spec <- plan$interactions[[entry$interaction]]
    if (!identical(spec$outcome, outcome)) stop("Interaction ", entry$interaction, " is planned for ", spec$outcome, ", not ", outcome)
    value <- value + .interaction_part(spec, grid)
  }
  value <- value + .near_zero_part(entry$near_zero, plan$near_zero_divisor, grid)
  if (bonus) for (b in entry$best_setting_bonus) {
    if (!b$bundle %in% grid$bundle || !b$balanced_at %in% grid$bundle || b$balanced_at == b$bundle ||
        !all(unlist(b[.planted_switches]) %in% c("with", "without")))
      stop(dataset, " ", outcome, ": invalid best-setting bonus")
    value <- value + b$bonus * .bonus_pattern(grid, b, b$balanced_at)
  }
  setNames(value, grid$condition_id)
}

# Planted mean per setting in proportion units: base + margin x relative.
planted_means <- function(plan, dataset, outcome, grid) {
  means <- plan$datasets[[dataset]][[outcome]]$base + plan$margins[[outcome]] * planted_relative(plan, dataset, outcome, grid)
  if (any(means <= 0 | means >= 1)) stop(dataset, " ", outcome, ": a planted mean lies outside (0, 1)")
  means
}

# One reproducible random stream per dataset and outcome, as .cluster_weights() does for the bootstrap.
.with_stream <- function(seed, key, draw) {
  local_seed <- as.double(seed) %% 2147483647
  for (ch in utf8ToInt(key)) local_seed <- (local_seed * 131 + ch) %% 2147483647
  had_rng <- exists(".Random.seed", envir = globalenv(), inherits = FALSE)
  if (had_rng) old_rng <- get(".Random.seed", envir = globalenv())
  on.exit(if (had_rng) assign(".Random.seed", old_rng, envir = globalenv())
          else if (exists(".Random.seed", globalenv(), inherits = FALSE)) rm(".Random.seed", envir = globalenv()))
  set.seed(as.integer(local_seed), kind = "Mersenne-Twister", normal.kind = "Inversion")
  draw()
}

# Unit x setting scores of one outcome. A unit's normal score in a setting is its own part, shared by all
# settings (share unit_share), plus a setting part; through the normal distribution function it becomes the
# quantile of a Beta distribution with the planted mean of the setting and the plan's spread for the dataset
# and outcome. Each score
# therefore has exactly the planted mean as its expected value and lies in [0, 1].
.unit_scores <- function(means, units, spread, unit_share, seed, key) {
  precision <- 0.25 / spread^2 - 1
  .with_stream(seed, key, function() {
    shared <- stats::rnorm(units)
    own <- matrix(stats::rnorm(units * length(means)), units)
    latent <- sqrt(unit_share) * shared + sqrt(1 - unit_share) * own
    matrix(stats::qbeta(stats::pnorm(latent), rep(means * precision, each = units),
                        rep((1 - means) * precision, each = units)), units, dimnames = list(NULL, names(means)))
  })
}

# The scores of one dataset: one row per unit and setting. A sensitivity pool adds
# units on a separate deterministic stream so the planned-size scores are reproduced exactly.
planted_scores <- function(plan, dataset, grouping_levels, extra_units = 0L) {
  grid <- planted_grid(grouping_levels)
  units <- plan$units[[dataset]]
  stopifnot(length(extra_units) == 1L, is.finite(extra_units), extra_units >= 0, extra_units == floor(extra_units))
  ids <- sprintf("%s-%04d", gsub("_", "-", dataset), seq_len(units + extra_units))
  scores <- lapply(setNames(nm = planted_outcomes), function(o) {
    means <- planted_means(plan, dataset, o, grid)
    spread <- plan$scatter$spread[[dataset]][[o]]
    draw <- function(n, key) .unit_scores(means, n, spread, plan$scatter$unit_share, plan$scatter$seed, key)
    planned <- draw(units, paste(dataset, o))
    if (extra_units > 0L) rbind(planned, draw(extra_units, paste(dataset, o, "extra units"))) else planned
  })
  rows <- expand.grid(unit = seq_along(ids), setting = seq_len(nrow(grid)))
  data.frame(unit_id = ids[rows$unit], grid[rows$setting, ], accuracy = as.vector(scores$accuracy),
             abstention = as.vector(scores$abstention), row.names = NULL, stringsAsFactors = FALSE)
}

# Round coded-text totals first, then choose the nearest number of bootstrap units
# that gives the planned number of texts per unit on average.
planted_sensitivity_sizes <- function(plan, selection_counts) {
  text_keys <- c(quali_trends = "selected_interviews", civic = "selected_reports",
                 goemotions = "selected_comments", persuasion = "selected_sentences")
  units <- unlist(plan$units)
  percent <- unlist(plan$sensitivity$percent_of_texts)
  stopifnot(setequal(names(units), names(text_keys)), is.numeric(percent), all(is.finite(percent)),
            all(percent > 0 & percent == floor(percent)), !anyDuplicated(percent), 100 %in% percent)
  counts <- utils::read.csv(selection_counts)
  by_dataset <- lapply(names(units), function(dataset) {
    planned <- counts$value[counts$dataset == dataset & counts$quantity == text_keys[[dataset]]]
    stopifnot(length(planned) == 1L, is.finite(planned), planned == floor(planned), planned >= units[[dataset]])
    texts <- floor(planned * percent / 100 + 0.5)
    n_units <- floor(units[[dataset]] * texts / planned + 0.5)
    stopifnot(all(n_units >= 2))
    data.frame(dataset = dataset, percent = percent, texts = texts, units = n_units)
  })
  do.call(rbind, by_dataset)
}

planted_nested_scores <- function(scores, sizes) {
  Map(function(data, dataset) {
    n <- sizes$units[match(dataset, sizes$dataset)]
    ids <- unique(data$unit_id)
    stopifnot(!is.na(n), n >= 2, n <= length(ids))
    subset <- data[data$unit_id %in% head(ids, n), , drop = FALSE]
    rownames(subset) <- NULL
    subset
  }, scores, names(scores))
}

write_planted_scores <- function(scores, folder) {
  vapply(names(scores), function(dataset) .publish_file(file.path(folder, "scores", paste0(dataset, ".csv")),
    function(path) utils::write.csv(scores[[dataset]], path, row.names = FALSE)), "", USE.NAMES = FALSE)
}

# The entry at the bootstrap: the study's random weights per unit (.cluster_weights, the same weights for all
# settings within a draw, independent between datasets), and per setting the weighted mean of the unit scores.
# The first row is the observed estimate (all weights 1). The view has the shape compare_study() reads; there is
# one human reference per dataset ("main").
planted_view <- function(scores, dataset, seed, draws) {
  grid <- unique(scores[c("condition_id", "examples", "reasoning", "quote", "bundle")])
  grid <- grid[order(grid$condition_id), ]
  rownames(grid) <- NULL
  units <- sort(unique(scores$unit_id))
  weights <- .cluster_weights(units, seed, draws, dataset)
  estimate <- function(outcome) {
    y <- matrix(NA_real_, length(units), nrow(grid), dimnames = list(units, grid$condition_id))
    y[cbind(match(scores$unit_id, units), match(scores$condition_id, grid$condition_id))] <- scores[[outcome]]
    if (anyNA(y)) stop("Every unit needs a score in every setting")
    (weights %*% y) / rowSums(weights)
  }
  list(main = list(grid = grid, accuracy = estimate("accuracy"), abstention = estimate("abstention"),
                   data_origin = "synthetic", dataset = dataset))
}

# All datasets, with the study's seeds: dataset i in the study's order gets seed + i (+ offset in the check).
planted_views <- function(scores, seed, draws) {
  setNames(lapply(seq_along(scores), function(i)
    planted_view(scores[[i]], gsub("_", "-", names(scores)[i]), seed + i, draws)), names(scores))
}

check_planted_bootstrap <- function(views, scores, plan, grouping_levels, draws) {
  check_study_bootstrap(
    views, function(n, offset) planted_views(scores, study_bootstrap$seed + offset, n),
    draws, study_bootstrap$seed_offsets,
    plan$margins$accuracy, plan$margins$abstention, grouping_levels, provisional = TRUE)
}

# Ground truth uses the same contrasts as the analysis, applied to the expected
# setting means in margin units. Count each dataset and outcome once.
planted_sensitivity_recovery <- function(checks, sizes, plan, grouping_levels, path) {
  grid <- planted_grid(grouping_levels)
  specs <- .contrast_specs(.prompt_levels(grouping_levels))
  keys <- c("family", "dataset", "outcome", names(specs$main_effects))
  truth <- do.call(rbind, lapply(names(plan$datasets), function(dataset)
    do.call(rbind, lapply(planted_outcomes, function(outcome) {
      means <- matrix(planted_relative(plan, dataset, outcome, grid), nrow = 1L)
      do.call(rbind, lapply(names(specs), function(family) {
        spec <- specs[[family]]
        data.frame(family = family, dataset = dataset, outcome = outcome, spec,
                   planted = as.vector(.contrast_draws(means, grid, spec)))
      }))
    }))))
  truth$expected <- .rope_class(truth$planted, truth$planted, 1)
  stopifnot(all(truth$expected != "undecided"), !anyDuplicated(truth[keys]))

  join <- function(check) {
    observed <- do.call(rbind, lapply(names(specs), function(family)
      data.frame(family = family, check$comparisons[[family]])))
    observed$dataset <- gsub("-", "_", observed$dataset, fixed = TRUE)
    observed <- observed[observed$view == "main", ]
    stopifnot(!anyDuplicated(observed[keys]))
    joined <- merge(truth, observed, by = keys)
    stopifnot(nrow(joined) == nrow(truth), nrow(joined) == nrow(observed))
    joined
  }
  tally <- function(d, percent, method, draws = NA_integer_) {
    reported <- .rope_class(d$lower, d$upper, d$margin)
    stopifnot(!anyNA(reported))
    within <- d$expected == "within"
    beyond <- reported %in% c("above", "below")
    data.frame(percent = percent, method = method, draws = draws, contrasts = nrow(d),
      planted_beyond = sum(!within), planted_within = sum(within),
      recovered = sum(!within & reported == d$expected), false_alarms = sum(within & beyond),
      correct_within = sum(within & reported == "within"), undecided = sum(reported == "undecided"),
      wrong_direction = sum(!within & beyond & reported != d$expected),
      missed_as_within = sum(!within & reported == "within"))
  }
  percents <- vapply(checks, `[[`, numeric(1L), "percent")
  stopifnot(!anyDuplicated(percents), setequal(percents, sizes$percent))
  observed <- lapply(checks, join)
  baseline <- observed[[match(100, percents)]]
  planned_units <- unlist(plan$units)[baseline$dataset]
  projected <- lapply(sort(percents), function(percent) {
    variant <- sizes[sizes$percent == percent, ]
    factor <- sqrt(planned_units / variant$units[match(baseline$dataset, variant$dataset)])
    adjusted <- baseline
    adjusted$lower <- baseline$estimate + (baseline$lower - baseline$estimate) * factor
    adjusted$upper <- baseline$estimate + (baseline$upper - baseline$estimate) * factor
    tally(adjusted, percent, "projection")
  })
  measured <- Map(function(d, check) tally(d, check$percent, "observed", check$draws), observed, checks)
  summary <- do.call(rbind, c(measured, projected))
  .publish_file(path, function(file) utils::write.csv(summary, file, row.names = FALSE, na = ""))
}

# The tables the report reads: the comparisons, the bootstrap check and the values per setting.
planted_tables <- function(views, bootstrap_check, folder) {
  stability <- bootstrap_check$disagreements
  stability$data_origin <- rep("synthetic", nrow(stability))
  per_condition <- do.call(rbind, lapply(views, function(v) with(v$main, data.frame(
    data_origin = data_origin, dataset = dataset, view = "main", grid,
    answered_accuracy = accuracy[1L, ], abstention = abstention[1L, ], row.names = NULL))))
  tables <- c(bootstrap_check$comparisons, list(bootstrap_disagreements = stability, per_condition = per_condition))
  stopifnot(all(vapply(tables, function(t) all(t$data_origin == "synthetic"), logical(1L))))
  vapply(names(tables), function(name) .publish_file(file.path(folder, paste0(name, ".csv")),
    function(path) utils::write.csv(tables[[name]], path, row.names = FALSE, na = "")), "", USE.NAMES = FALSE)
}
