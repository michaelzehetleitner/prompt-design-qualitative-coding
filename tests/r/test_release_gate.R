# The release gate and the data origin in R/collection_policy.dcf, read by R. tests/test_release_gate.py
# checks the Python readers with the same cases. Run from the project root.
source("R/study_targets.R")

refused <- function(expr, pattern = "") {
  error <- tryCatch({ force(expr); NULL }, error = function(e) e)
  inherits(error, "error") && grepl(pattern, conditionMessage(error), fixed = TRUE)
}
policy_with <- function(gate, origin = "synthetic", extra = character()) {
  path <- tempfile(fileext = ".dcf")
  writeLines(c("Study-Model: gpt-6-luna", paste0("Preregistration-Published: ", gate),
               paste0("Data-Origin: ", origin), extra), path)
  path
}
doi <- "https://doi.org/10.17605/OSF.IO/ABCDE"
osf <- "https://osf.io/abcde"

# The study's own file: the gate is off and the data are invented.
stopifnot(is.null(study_release_gate("R/collection_policy.dcf")),
          identical(study_data_origin("R/collection_policy.dcf"), "synthetic"))

# Off: an empty entry.
stopifnot(is.null(study_release_gate(policy_with(""))),
          identical(study_data_origin(policy_with("")), "synthetic"))
# On: a DOI or OSF address, one space, a past or today's date.
stopifnot(identical(study_release_gate(policy_with(paste(doi, "2026-01-15"))), list(address = doi, date = "2026-01-15")),
          identical(study_release_gate(policy_with(paste(osf, "2026-01-15"))), list(address = osf, date = "2026-01-15")),
          identical(study_release_gate(policy_with(paste(osf, Sys.Date())))$date, format(Sys.Date())))
# Refused: a future date, no calendar date, TRUE, a bare date, an http address, extra words.
gate <- "Preregistration-Published"
stopifnot(refused(study_release_gate(policy_with(paste(osf, "9999-12-31"))), "future"),
          refused(study_release_gate(policy_with(paste(osf, Sys.Date() + 1L))), "future"),
          refused(study_release_gate(policy_with(paste(osf, "2026-02-30"))), "calendar date"),
          refused(study_release_gate(policy_with("TRUE")), gate),
          refused(study_release_gate(policy_with("2026-01-15")), gate),
          refused(study_release_gate(policy_with(paste("http://osf.io/abcde", "2026-01-15"))), gate),
          refused(study_release_gate(policy_with(paste(doi, "2026-01-15", "published"))), gate),
          refused(study_release_gate(policy_with(paste0(doi, "  2026-01-15"))), gate))
# Refused: a missing or repeated entry.
missing <- tempfile(fileext = ".dcf")
writeLines("Data-Origin: synthetic", missing)
stopifnot(refused(study_release_gate(missing), gate),
          refused(study_release_gate(policy_with("", extra = paste0(gate, ": ", osf, " 2026-01-15"))), gate))

# The origin: real only with the gate on; nothing but synthetic or real.
stopifnot(refused(study_data_origin(policy_with("", "real")), gate),
          identical(study_data_origin(policy_with(paste(osf, "2026-01-15"), "real")), "real"),
          identical(study_data_origin(policy_with(paste(osf, "2026-01-15"), "synthetic")), "synthetic"),
          refused(study_data_origin(policy_with("", "mixed")), "Data-Origin"),
          refused(study_data_origin(policy_with("", "Real")), "Data-Origin"),
          refused(study_data_origin(policy_with("TRUE", "synthetic")), gate))
cat("test_release_gate.R: all checks passed\n")
