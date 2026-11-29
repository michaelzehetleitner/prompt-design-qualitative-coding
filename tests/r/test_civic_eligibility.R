# Check the registered value and the stage that consumes it, without opening data.
source("R/study_targets.R")
stopifnot(identical(collection_integer("R/collection_policy.dcf", "Civic-Minimum-Yes-Reports"), 15L))
edges <- targets::tar_network(targets_only = TRUE)$edges
stopifnot(identical(edges$to[edges$from == "civic_minimum_yes_reports"], "import_civic"))
