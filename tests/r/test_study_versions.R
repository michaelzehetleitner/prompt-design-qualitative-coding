# Confirm the pipeline and the preregistration stop when R or Quarto differs
# from the version the study is set up with, and accept the recorded one.
source("R/study_targets.R")
root <- tempfile("study-versions-")
dir.create(root)
lockfile <- file.path(root, "renv.lock")
writeLines('{"R": {"Version": "4.5.1"}, "Packages": {}}', lockfile)
config <- file.path(root, "_quarto.yml")
writeLines('quarto-required: "1.9.37"', config)

stopifnot(identical(check_r_version(lockfile, running = "4.5.1"), "4.5.1"))
failure <- try(check_r_version(lockfile, running = "4.5.2"), silent = TRUE)
stopifnot(inherits(failure, "try-error"),
          grepl("set up for R 4.5.1 (recorded in renv.lock), but this is R 4.5.2", failure, fixed = TRUE))

stopifnot(identical(check_quarto_version(config, running = "1.9.37"), "1.9.37"))
failure <- try(check_quarto_version(config, running = "1.9.38"), silent = TRUE)
stopifnot(inherits(failure, "try-error"),
          grepl("set up for Quarto 1.9.37 (quarto-required in _quarto.yml), but the quarto command is version 1.9.38",
                failure, fixed = TRUE))
failure <- try(check_quarto_version(config, running = NA_character_), silent = TRUE)
stopifnot(inherits(failure, "try-error"), grepl("the quarto command is missing", failure, fixed = TRUE))
# A version range is not an exact version.
writeLines('quarto-required: ">=1.9.37"', config)
stopifnot(inherits(try(check_quarto_version(config, running = "1.9.37"), silent = TRUE), "try-error"))
unlink(root, recursive = TRUE)
cat("R and Quarto checks accept the recorded versions and stop on others.\n")
