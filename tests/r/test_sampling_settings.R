# Check the registered sampling values and the stage that consumes each, without opening data.
source("R/study_targets.R")
policy <- "R/collection_policy.dcf"
edges <- targets::tar_network(targets_only = TRUE)$edges
stopifnot(identical(collection_integer(policy, "GoEmotions-Votes-For-An-Emotion"), 3L))
stopifnot(identical(edges$to[edges$from == "goemotions_votes_for_an_emotion"], "import_goemotions"))
stopifnot(identical(collection_integer(policy, "GoEmotions-Comments-Per-Emotion"), 80L))
stopifnot(identical(edges$to[edges$from == "goemotions_comments_per_emotion"], "import_goemotions"))
stopifnot(identical(collection_integer(policy, "GoEmotions-Neutral-Comments"), 500L))
stopifnot(identical(edges$to[edges$from == "goemotions_neutral_comments"], "import_goemotions"))
stopifnot(identical(collection_integer(policy, "Persuasion-Sentences-Per-Label"), 80L))
stopifnot(identical(edges$to[edges$from == "persuasion_sentences_per_label"], "import_persuasion"))
