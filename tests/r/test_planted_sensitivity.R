# Check sample-size planning and nesting without running the bootstrap or rendering a report.
source("R/study_targets.R")
source("R/planted_scores.R")
plan <- planted_plan()
levels <- collection_words("R/collection_policy.dcf", "Grouping-Levels")
sizes <- planted_sensitivity_sizes(plan, "preregistration/selection_counts.csv")
expected <- list(
  quali_trends = rbind(c(9, 17, 34, 51, 68), c(9, 17, 34, 51, 68)),
  civic = rbind(c(355, 710, 1420, 2130, 2840), c(34, 68, 135, 203, 270)),
  goemotions = rbind(c(609, 1217, 2434, 3651, 4868), c(597, 1193, 2385, 3578, 4770)),
  persuasion = rbind(c(871, 1741, 3482, 5223, 6964), c(73, 147, 293, 440, 586))
)
stopifnot(identical(sort(unique(sizes$percent)), c(25L, 50L, 100L, 150L, 200L)), nrow(sizes) == 20L)
for (dataset in names(expected)) {
  selected <- sizes[sizes$dataset == dataset, ]
  stopifnot(all(rbind(selected$texts, selected$units) == expected[[dataset]]))
}

# Small fixture: the 100% subset reproduces the ordinary scores exactly, and
# the 50% subset contains the same scores in the 100% and 200% samples.
plan$units$civic <- 4L
pool <- list(civic = planted_scores(plan, "civic", levels, extra_units = 4L))
sample_at <- function(scores, units) planted_nested_scores(scores, data.frame(dataset = "civic", units = units))
planned <- sample_at(pool, 4L)
stopifnot(length(unique(pool$civic$unit_id)) == 8L,
          identical(planned$civic, planted_scores(plan, "civic", levels)),
          identical(sample_at(pool, 2L), sample_at(planned, 2L)))
cat("test_planted_sensitivity.R: all checks passed\n")
