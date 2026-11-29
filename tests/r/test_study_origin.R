# Rscript tests/r/test_study_origin.R, from the project or package root
file_arg <- grep("^--file=", commandArgs(FALSE), value = TRUE)
root <- if (length(file_arg)) {
  dirname(dirname(dirname(normalizePath(sub("^--file=", "", file_arg[1L])))))
} else "."
source(file.path(root, "R", "study_guards.R"))
source(file.path(root, "R", "study_tables.R"))

# An error is a refusal; with a pattern, its message must name the failed origin condition.
refused <- function(expr, pattern = "") {
  error <- tryCatch({ force(expr); NULL }, error = function(e) e)
  inherits(error, "error") && grepl(pattern, conditionMessage(error), fixed = TRUE)
}
datasets <- c("civic", "goemotions")
fixtures <- setNames(lapply(datasets, function(d)
  list(native_operation = "fixture", released_real_groups = character(0))), datasets)
native <- setNames(lapply(datasets, function(d)
  list(native_operation = "download", released_real_groups = "all")), datasets)
samples_of <- function(origin) setNames(lapply(datasets, function(d) list(data_origin = origin)), datasets)
# The release gate as study_release_gate() returns it: NULL while off, address and date once published.
off <- NULL
on <- list(address = "https://osf.io/abcde", date = "2026-01-15")
closed <- "Preregistration-Published"

# Only "synthetic" and "real" are accepted as the expected origin, and "real" only with the gate on.
stopifnot(refused(.check_expected_origin("mixed", on)), refused(.check_expected_origin(c("synthetic", "real"), on)),
          refused(.check_expected_origin(NULL, on)),
          identical(.check_expected_origin("synthetic", off), "synthetic"),
          identical(.check_expected_origin("synthetic", on), "synthetic"),
          refused(.check_expected_origin("real", off), closed),
          identical(.check_expected_origin("real", on), "real"),
          refused(.check_expected_origin("real", TRUE)), refused(.check_expected_origin("synthetic")))

# Synthetic samples on fixtures pass under "synthetic"; this is today's pipeline.
stopifnot(isTRUE(.check_sample_origin(samples_of("synthetic"), fixtures, "synthetic", off)))
# A real sample is refused under "synthetic", also when only one dataset is real.
mixed <- samples_of("synthetic")
mixed$civic$data_origin <- "real"
stopifnot(refused(.check_sample_origin(samples_of("real"), fixtures, "synthetic", on)),
          refused(.check_sample_origin(mixed, fixtures, "synthetic", on)))
# Under "synthetic", a non-fixture source or a released real group is refused.
released <- fixtures
released$civic$released_real_groups <- "all"
stopifnot(refused(.check_sample_origin(samples_of("synthetic"), native, "synthetic", on)),
          refused(.check_sample_origin(samples_of("synthetic"), released, "synthetic", on)))
# A synthetic sample is refused under "real", and real samples may not come from a fixture.
stopifnot(refused(.check_sample_origin(samples_of("synthetic"), native, "real", on)),
          refused(.check_sample_origin(samples_of("real"), fixtures, "real", on)),
          isTRUE(.check_sample_origin(samples_of("real"), native, "real", on)))
# Real samples from real sources are refused while the gate is off.
stopifnot(refused(.check_sample_origin(samples_of("real"), native, "real", off), closed))

# check_study_run reads the samples from files and refuses before any later check.
folder <- tempfile()
dir.create(folder)
write_samples <- function(origin) setNames(vapply(datasets, function(d) {
  path <- file.path(folder, paste0(d, "-", origin, ".json"))
  jsonlite::write_json(list(data_origin = origin), path, auto_unbox = TRUE)
  path
}, ""), datasets)
stopifnot(refused(check_study_run(write_samples("real"), list(), list(), list(), fixtures, character(0),
                                  "synthetic", off), "data_origin"),
          refused(check_study_run(write_samples("synthetic"), list(), list(), list(), native, character(0),
                                  "real", on), "data_origin"),
          refused(check_study_run(write_samples("real"), list(), list(), list(), native, character(0),
                                  "real", off), closed))

# Every table must carry the expected origin in each row.
tables <- list(first = data.frame(data_origin = c("synthetic", "synthetic"), x = 1:2),
               second = data.frame(data_origin = "synthetic", y = 3))
stopifnot(isTRUE(.check_table_origin(tables, "synthetic", off)),
          refused(.check_table_origin(tables, "real", on)))
tables$second$data_origin <- "real"
stopifnot(refused(.check_table_origin(tables, "synthetic", on)))
# Real tables pass only with the gate on.
tables$first$data_origin <- "real"
stopifnot(isTRUE(.check_table_origin(tables, "real", on)),
          refused(.check_table_origin(tables, "real", off), closed))
# study_tables refuses a mismatched table before it writes any file.
view <- list(data_origin = "real", dataset = "civic",
             grid = data.frame(condition_id = "c1"), accuracy = matrix(.5),
             abstention = matrix(.1), diagnostics = data.frame(q = 1), coverage = data.frame(n = 1),
             prompt_diagnostics = data.frame(p = 1))
stopifnot(refused(study_tables(list(civic = list(main = view)), list(), list(disagreements = data.frame(d = 1)),
                               TRUE, "synthetic", off), "table$data_origin"),
          refused(study_tables(list(), list(), list(disagreements = data.frame()), TRUE, "mixed", on),
                  "expected_origin"),
          refused(study_tables(list(civic = list(main = view)), list(), list(disagreements = data.frame(d = 1)),
                               TRUE, "real", off), closed))
cat("test_study_origin.R: all checks passed\n")
