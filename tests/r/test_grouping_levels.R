# Check the registered grouping levels and every step that receives them, without opening data.
source("R/study_targets.R")
stopifnot(identical(collection_words("R/collection_policy.dcf", "Grouping-Levels"),
                    c("single", "quarters", "halves", "all")))
edges <- targets::tar_network(targets_only = TRUE)$edges
tasks <- c("civic", "goemotions", "persuasion", "quali_trends")
stopifnot(setequal(edges$to[edges$from == "grouping_levels"],
                   c(paste0("prompts_", tasks), paste0("score_", tasks), paste0("outcomes_", tasks),
                     "pilot_requests", "bootstrap_check", "study_checks")))
