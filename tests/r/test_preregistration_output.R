# The formats the pipeline renders the preregistration in: Preregistration-Output in R/collection_policy.dcf,
# read by preregistration_output(). Run from the project root.
source("R/study_targets.R")

refused <- function(expr, pattern = "") {
  error <- tryCatch({ force(expr); NULL }, error = function(e) e)
  inherits(error, "error") && grepl(pattern, conditionMessage(error), fixed = TRUE)
}
policy_with <- function(lines) {
  path <- tempfile(fileext = ".dcf")
  writeLines(c("Study-Model: gpt-6-luna", lines), path)
  path
}
output <- function(value) preregistration_output(policy_with(paste("Preregistration-Output:", value)))

# The study's own file renders HTML.
stopifnot(identical(preregistration_output("R/collection_policy.dcf"), "html"))
# Accepted: html, pdf, both (first HTML, then PDF).
stopifnot(identical(output("html"), "html"), identical(output("pdf"), "pdf"),
          identical(output("both"), c("html", "pdf")))
# Refused with the allowed values named: another value, an empty entry, a missing or repeated field.
allowed <- "Preregistration-Output must be html, pdf or both"
stopifnot(refused(output("docx"), allowed), refused(output("HTML"), allowed), refused(output("html pdf"), allowed),
          refused(output(""), allowed),
          refused(preregistration_output(policy_with(character())), "Expected exactly one Preregistration-Output"),
          refused(preregistration_output(policy_with(c("Preregistration-Output: html", "Preregistration-Output: pdf"))),
                  "Expected exactly one Preregistration-Output"))
cat("test_preregistration_output.R: all checks passed\n")
