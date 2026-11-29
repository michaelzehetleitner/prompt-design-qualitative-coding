# Confirm the pipeline asks an interpreter for its version instead of trusting
# that the file exists. Cloud sync can turn the links in .venv/bin into text files.
source("R/study_targets.R")
root <- tempfile("study-python-")
dir.create(file.path(root, "project", ".venv", "bin"), recursive = TRUE)
dir.create(file.path(root, "search"))
script <- function(path, lines) {
  writeLines(lines, path)
  Sys.chmod(path, "755")
  path
}
answers <- function(version)
  c("#!/bin/sh", sprintf("[ \"$1\" = \"--version\" ] && echo \"Python %s\"", version), "exit 0")
working <- script(file.path(root, "working"), answers("3.12.5"))
too_old <- script(file.path(root, "too-old"), answers("3.11.9"))
# What the sync leaves behind: an executable text file holding the old link target.
flattened <- script(file.path(root, "project", ".venv", "bin", "python"), working)
stopifnot(file.exists(flattened), is.na(python_version(flattened)), is.na(python_version(too_old)),
          is.na(python_version(file.path(root, "missing"))), is.na(python_version("")),
          identical(python_version(working), "Python 3.12.5"))

old <- setwd(file.path(root, "project"))
old_path <- Sys.getenv("PATH")
Sys.setenv(PATH = file.path(root, "search"))
# No uv and no python3 on the search path: the flattened file must not be accepted.
failure <- try(study_python(), silent = TRUE)
stopifnot(inherits(failure, "try-error"), grepl("Python 3.12 or newer is required", failure, fixed = TRUE))
stopifnot(file.copy(too_old, file.path(root, "search", "python3")),
          inherits(try(study_python(), silent = TRUE), "try-error"),
          file.copy(working, file.path(root, "search", "python3"), overwrite = TRUE))
stopifnot(identical(study_python(), list(path = normalizePath(file.path(root, "search", "python3")),
                                         version = "Python 3.12.5")))
# An interpreter named by uv comes before python3 on the search path.
managed <- script(file.path(root, "managed"), answers("3.12.9"))
invisible(script(file.path(root, "search", "uv"), c("#!/bin/sh", sprintf("echo \"%s\"", managed))))
stopifnot(identical(study_python(), list(path = normalizePath(managed), version = "Python 3.12.9")))
# A working project interpreter wins over both.
invisible(script(flattened, answers("3.13.1")))
stopifnot(identical(study_python(), list(path = normalizePath(flattened), version = "Python 3.13.1")))
Sys.setenv(PATH = old_path)
setwd(old)
unlink(root, recursive = TRUE)
cat("Interpreter choice rejects a flattened link, an old version and a missing file.\n")
