# Project exactly the grouping workload observed for each kind of target onto
# the real source sizes. Input bytes vary with text and are not projected.
.cohort_workload <- function(volumes, civic_sample, quali_sample) {
  civic_size <- if (identical(civic_sample$data_origin, "real")) length(civic_sample$targets) else NA_integer_
  # Every Quali-Trends interview is selected; the invented roster has as many interviews as the real one.
  quali_size <- length(quali_sample$targets)
  population <- list(goemotions = c(all = 2434L),
                     civic = c(all = civic_size),
                     persuasion = c(persuader = 1829L, persuadee = 1653L),
                     quali_trends = c(all = quali_size))
  stopifnot(setequal(names(volumes), names(population)))
  do.call(rbind, lapply(names(volumes), function(id) {
    roles <- volumes[[id]]$by_role
    n <- population[[id]]
    stopifnot(setequal(names(roles), names(n)))
    work <- vapply(names(n), function(role) {
      observed <- roles[[role]]
      measured <- c(requests = observed$requests, judgments = observed$judgments)
      stopifnot(is.numeric(measured), length(measured) == 2L, observed$targets > 0L,
                all(measured %% observed$targets == 0))
      n[[role]] * (measured / observed$targets)
    }, c(requests = 0, judgments = 0))
    data.frame(dataset = id, targets = sum(n), requests = sum(work["requests", ]),
               judgments = sum(work["judgments", ]))
  }))
}
