# The generated data set with planted effects: scores per unit and prompt setting, generated from
# src/quali_coding/preregistration/planted_effects.toml (R/planted_scores.R), enter the study's analysis at
# the bootstrap. Same weights, comparisons, stability check and report as the study; no texts, prompts,
# answers or scoring. Its own store (_targets_generated/), output folder (data/preregistration/generated/)
# and report (data/preregistration/generated/results.html). Run it with
#   Rscript -e 'Sys.setenv(TAR_PROJECT = "generated"); targets::tar_make()'
# Use TAR_PROJECT = "generated_sensitivity" to append the sample-size comparison to that report.
library(targets)
source("R/study_targets.R")
source("R/study_outcomes.R")
source("R/study_comparisons.R")
source("R/study_tables.R")
source("R/planted_scores.R")
check_study_versions()

tar_option_set(error = "stop")
generated_folder <- file.path("data", "preregistration", "generated")
sensitivity_folder <- file.path(generated_folder, "sensitivity")
# Browser-tab title of the generated-score report, so it is not mistaken for the study's report.
generated_tab_title <- "QUALM Synth Results Prereg"
# Example figures of the report for the preregistration, written as picture files when the report is rendered.
example_figures <- file.path("preregistration", "figures", c("example-rq1-main-effects.png",
  "example-rq2-interaction-codes.png", "example-rq2-interaction-two-level.png", "example-rq3-best-sets.png"))
common_targets <- list(
  tar_target(plan_file, planted_plan_file, format = "file"),
  tar_target(collection_policy_file, "R/collection_policy.dcf", format = "file"),
  tar_target(grouping_levels, collection_words(collection_policy_file, "Grouping-Levels")),
  tar_target(plan, planted_plan(plan_file)),
  tar_target(bootstrap_draws, study_draws(study_bootstrap$rehearsal, study_bootstrap$final_draws)),
  tar_target(results_source, "results.qmd", format = "file"),
  tar_target(results_code, results_code_files, format = "file")
  # The Supplement is not rendered, and its file supplement.qmd is not part of this repository; its steps stay
  # here as comments.
  # tar_target(supplement_source, "supplement.qmd", format = "file")
)
planned_targets <- list(
  # The datasets in the study's order, which sets their bootstrap seeds.
  tar_target(scores, lapply(setNames(nm = names(study_sources(""))), planted_scores, plan = plan,
                            grouping_levels = grouping_levels)),
  tar_target(score_files, write_planted_scores(scores, generated_folder), format = "file"),
  tar_target(views, planted_views(scores, study_bootstrap$seed, bootstrap_draws)),
  tar_target(bootstrap_check, check_planted_bootstrap(views, scores, plan, grouping_levels, bootstrap_draws)),
  tar_target(result_tables, planted_tables(views, bootstrap_check, generated_folder), format = "file"),
  tar_target(results_report, render_results(results_source, result_tables, results_code, tables = generated_folder,
             label = paste0("Generated scores with planted effects (", planted_plan_file, ")"),
             pagetitle = generated_tab_title, figures = example_figures), format = "file")
  # The Supplement is not rendered, and its file supplement.qmd is not part of this repository; its steps stay
  # here as comments.
  # The Supplement builds the report once more, so it depends on the report's source and renders after it.
  # tar_target(supplement_report, render_results(supplement_source, results_source, results_report, result_tables,
  #            results_code, tables = generated_folder,
  #            label = paste0("Generated scores with planted effects (", planted_plan_file, ")"),
  #            pagetitle = "QUALM Synth Supplement Prereg"), format = "file")
)

sensitivity_targets <- list(
  tar_target(selection_counts, "preregistration/selection_counts.csv", format = "file"),
  tar_target(sensitivity_sizes, planted_sensitivity_sizes(plan, selection_counts)),
  tar_target(variant, split(sensitivity_sizes, sensitivity_sizes$percent), iteration = "list"),
  tar_target(score_pool, {
    largest <- tapply(sensitivity_sizes$units, sensitivity_sizes$dataset, max)
    lapply(setNames(nm = names(study_sources(""))), function(dataset)
      planted_scores(plan, dataset, grouping_levels, extra_units = largest[[dataset]] - plan$units[[dataset]]))
  }),
  tar_target(variant_scores, planted_nested_scores(score_pool, variant), pattern = map(variant), iteration = "list"),
  tar_target(variant_views, planted_views(variant_scores, study_bootstrap$seed, bootstrap_draws),
             pattern = map(variant_scores), iteration = "list"),
  tar_target(variant_bootstrap, {
    checked <- check_planted_bootstrap(variant_views, variant_scores, plan, grouping_levels, bootstrap_draws)
    checked$percent <- unique(variant$percent)
    checked
  }, pattern = map(variant, variant_views, variant_scores), iteration = "list"),
  tar_target(variant_tables, {
    folder <- file.path(sensitivity_folder, paste0("n", unique(variant$percent)))
    planted_tables(variant_views, variant_bootstrap, folder)
  }, pattern = map(variant, variant_views, variant_bootstrap), format = "file"),
  tar_target(sensitivity_summary, planted_sensitivity_recovery(
    variant_bootstrap, sensitivity_sizes, plan, grouping_levels, file.path(sensitivity_folder, "recovery.csv")),
    format = "file"),
  tar_target(sensitivity_report, render_results(results_source, variant_tables, results_code,
    tables = file.path(sensitivity_folder, "n100"), output_folder = generated_folder, sensitivity = sensitivity_summary,
    label = paste0("Generated scores with planted effects (", planted_plan_file, ")"),
    pagetitle = generated_tab_title), format = "file")
)

c(common_targets, if (Sys.getenv("TAR_PROJECT") == "generated_sensitivity") sensitivity_targets else planned_targets)
