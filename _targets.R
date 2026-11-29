library(targets)
source("R/study_targets.R")
source("R/study_outcomes.R")
source("R/study_comparisons.R")
source("R/study_tables.R")
source("R/study_kappa.R")
source("R/study_real_counts.R")
source("R/study_guards.R")
check_study_versions()

tar_option_set(error = "stop")
shared_code <- shared_folder(study_python())
dataset_sources <- study_sources(shared_code)
dataset_ids <- names(dataset_sources)
# Invented or real data (Data-Origin) decides which targets exist: real data have no fixture, no pilot
# and no simulated answers. The expected_data_origin target reads the same entry; every target
# whose command or output folder depends on the origin takes that target.
data_origin <- study_data_origin("R/collection_policy.dcf")
base_targets <- list(
  # All Quali-Trends interviews, including the former training interviews, are part of the sealed material.
  tar_target(development_sources, study_development_sources(dataset_ids, expected_data_origin)),
  tar_target(collection_policy_file, "R/collection_policy.dcf", format = "file"),
  # The release gate: NULL while Preregistration-Published is empty, then the address and date of the
  # published preregistration. The origin checks refuse real data while it is NULL.
  tar_target(release_gate, study_release_gate(collection_policy_file)),
  # The data origin the study checks expect: synthetic or real (Data-Origin). Real stops while the gate is off.
  # It must be the origin the targets were defined for above.
  tar_target_raw("expected_data_origin", substitute({
    origin <- study_data_origin(collection_policy_file)
    if (!identical(origin, DEFINED)) stop("Data-Origin changed while the pipeline was starting; run it again")
    origin
  }, list(DEFINED = data_origin))),
  tar_target(civic_context, unname(read.dcf(collection_policy_file, fields = "Civic-Context")[1L, 1L])),
  tar_target(civic_minimum_yes_reports, collection_integer(collection_policy_file, "Civic-Minimum-Yes-Reports")),
  tar_target(goemotions_votes_for_an_emotion,
             collection_integer(collection_policy_file, "GoEmotions-Votes-For-An-Emotion")),
  tar_target(goemotions_comments_per_emotion,
             collection_integer(collection_policy_file, "GoEmotions-Comments-Per-Emotion")),
  # The study value. The rehearsal on invented comments draws a smaller neutral sample.
  tar_target(goemotions_neutral_comments,
             collection_integer(collection_policy_file, "GoEmotions-Neutral-Comments")),
  # The cap applies within each primary label and speaker role.
  tar_target(persuasion_sentences_per_label,
             collection_integer(collection_policy_file, "Persuasion-Sentences-Per-Label")),
  tar_target(quali_trends_interview_plan, "R/synthetic_interview_lengths.csv", format = "file"),
  # Which levels the study uses, in display order. Python implements how each one splits the questions.
  tar_target(grouping_levels, collection_words(collection_policy_file, "Grouping-Levels")),
  tar_target(sample_seed, 20261121L),
  tar_target(order_seed, 20261121L),
  tar_target(answer_seed, 20261121L),
  tar_target(independent_runs_per_prompt, collection_integer(collection_policy_file, "Runs-Per-Prompt")),
  tar_target(response_max_retries, collection_integer(collection_policy_file, "Response-Max-Retries")),
  tar_target(repair_before_retry, collection_logical(collection_policy_file, "Repair-Before-Retry")),
  tar_target(study_model, collection_text(collection_policy_file, "Study-Model")),
  # Built-in model effort is held fixed across the visible explanation conditions.
  tar_target(study_reasoning_effort, collection_text(collection_policy_file, "Study-Reasoning-Effort")),
  # The answer token caps: the pilot's, and the factor on the longest pilot answer for the pilot's sizing.
  tar_target(pilot_answer_token_cap, collection_integer(collection_policy_file, "Pilot-Answer-Token-Cap")),
  tar_target(main_answer_token_cap_factor, collection_integer(collection_policy_file, "Main-Answer-Token-Cap-Factor")),
  # The main run's fixed sizes (no pilot is sent): its answer cap and its requests
  # per upload file. The batch layouts use them, and send_batches.py main reads the same settings.
  tar_target(main_answer_token_cap, collection_integer(collection_policy_file, "Main-Answer-Token-Cap")),
  tar_target(main_requests_per_upload_file,
             collection_integer(collection_policy_file, "Main-Requests-Per-Upload-File")),
  tar_target(prompt_wording_final, TRUE),
  tar_target(pilot_request_count, 250L),
  tar_target(main_batch_request_ceiling, 1000L),
  tar_target(batch_upload_limit_bytes, 10000000L),
  tar_target(batch_result_target_bytes, 50000000L),
  tar_target(synthetic_scenario, "planted"),
  tar_target(bootstrap_units, study_bootstrap_units()),
  # The bootstrap settings are defined in R/study_outcomes.R; the generated scores use them too.
  tar_target(bootstrap_seed, study_bootstrap$seed),
  tar_target(bootstrap_rehearsal, study_bootstrap$rehearsal),
  tar_target(bootstrap_final_draws, study_bootstrap$final_draws),
  tar_target(bootstrap_seed_offsets, study_bootstrap$seed_offsets),
  tar_target(bootstrap_draws, study_draws(bootstrap_rehearsal, bootstrap_final_draws)),
  # One tolerance for every outcome, as a proportion: the setting the preregistration reads too.
  tar_target(comparison_tolerance,
             collection_integer(collection_policy_file, "Comparison-Delta-Percentage-Points") / 100),
  tar_target(accuracy_margin, comparison_tolerance),
  tar_target(abstention_margin, comparison_tolerance),
  tar_target(python_runtime, study_python()),
  tar_target(import_worker, c(stage_files("stage_import.py", "collection_policy.py"),
                              shared_files(shared_code, "coder_stage_io.py")), format = "file"),
  tar_target(prompt_worker, c(stage_files("stage_prompts.py", "conditions.py", "study_contract.py",
                                           "prompt_layout.py", "prompt_parts.toml", "prompt_order.toml",
                                           "prompt_hashes.py"),
                              shared_files(shared_code, "coder_stage_io.py", "coder_common.py")), format = "file"),
  tar_target(answer_worker, c(stage_files("stage_answers.py", "study_contract.py", "response_repair.py",
                                           "prompt_layout.py", "prompt_parts.toml", "prompt_order.toml"),
                              shared_files(shared_code, "coder_stage_io.py", "coder_common.py")), format = "file"),
  # Real data: the sending command's answers into the records the scoring reads.
  tar_target(sent_answers_worker, c(stage_files("stage_sent_answers.py", "study_contract.py", "response_repair.py"),
                                    shared_files(shared_code, "coder_stage_io.py")), format = "file"),
  tar_target(usage_worker, c(stage_files("stage_usage.py", "conditions.py", "study_contract.py",
                                          "prompt_layout.py", "prompt_parts.toml", "prompt_order.toml"),
                             shared_files(shared_code, "coder_stage_io.py")), format = "file"),
  # The shared batch code builds the request lines that are measured, so its files are inputs too.
  tar_target(batch_plan_worker, c(stage_files("stage_batch_plan.py",
                                              "../providers/batch_format.py"),
                                  shared_files(shared_code, "coder_stage_io.py", "llm_batch/batch.py",
                                               "llm_batch/client.py")), format = "file"),
  tar_target(pilot_request_worker, c(stage_files("stage_pilot_requests.py", "study_contract.py"),
                                     shared_files(shared_code, "coder_common.py")), format = "file"),
  tar_target(pilot_result_worker, c(stage_files("stage_pilot_result.py"),
                                    shared_files(shared_code, "coder_stage_io.py")), format = "file"),
  tar_target(score_worker, c(stage_files("stage_score.py", "study_contract.py", "response_repair.py", "quote_check.py"),
                             shared_files(shared_code, "coder_stage_io.py")), format = "file")
)
# Real data: the registered freeze value of the prompts (prompt_hashes.py), one row per dataset. The prompt
# step of a run on real data stops when its prompts differ from it. Invented data do not use it.
freeze_targets <- if (identical(data_origin, "real")) list(
  tar_target(prompt_freeze_file, "preregistration/prompt_hashes.csv", format = "file")
) else list()
dataset_targets <- unlist(lapply(seq_along(dataset_ids), function(k) {
  targets_for_task(dataset_ids[k], dataset_sources[[k]], k, data_origin)
}), recursive = FALSE)

# The pilot runs on invented data only. The main run's sizes do not come from it but from the settings
# (main_answer_token_cap, main_requests_per_upload_file), so a run on real data has no pilot targets.
pilot_targets <- if (identical(data_origin, "real")) list() else list(
  tar_target(pilot_requests, python_stage(python_runtime, expected_data_origin,
             c(pilot_request_worker, batch_plan_worker), "stage_pilot_requests", "pilot", "luna-requests.jsonl",
             c("{output}", study_model, study_reasoning_effort, pilot_request_count, batch_upload_limit_bytes,
               prompts_goemotions, prompts_civic, prompts_persuasion, prompts_quali_trends,
               "--grouping-levels", grouping_levels, "--answer-token-cap", pilot_answer_token_cap)), format = "file"),
  # The local rehearsal stays available while the prompts are edited; the pilot is released only with final prompts.
  tar_target(pilot_submission_file, if (prompt_wording_final) pilot_requests else character(0)),
  tar_target(pilot_files, c(pilot_requests, if (length(pilot_submission_file))
             Sys.glob("data/preregistration/pilot/luna-results.jsonl")),
             cue = tar_cue(mode = "always"), format = "file"),
  tar_target(pilot_calibration, python_stage(python_runtime, expected_data_origin, pilot_result_worker,
             "stage_pilot_result", "pilot", "batch-calibration.json",
             c("{output}", pilot_request_count, main_batch_request_ceiling, batch_result_target_bytes,
               pilot_files, "--pilot-answer-token-cap", pilot_answer_token_cap,
               "--main-answer-token-cap-factor", main_answer_token_cap_factor,
               if (!prompt_wording_final) "--await-final-wording")), format = "file")
)

selections <- setNames(lapply(dataset_ids, function(x) as.name(paste0("import_", x))), dataset_ids)
volumes <- setNames(lapply(dataset_ids, function(x) as.name(paste0("usage_", x))), dataset_ids)
views <- setNames(lapply(dataset_ids, function(x) as.name(paste0("outcomes_", x))), dataset_ids)
scores <- setNames(lapply(dataset_ids, function(x) as.name(paste0("score_", x))), dataset_ids)
groups <- setNames(lapply(dataset_ids, function(x) as.name(paste0("bootstrap_groups_", x))), dataset_ids)
named_targets <- function(x) as.call(c(quote(list), x))
c(base_targets, freeze_targets, dataset_targets, pilot_targets, list(
  tar_target_raw("bootstrap_check", substitute({
    rerun <- function(draws, offset) {
      setNames(lapply(seq_along(SCORES), function(i)
        outcome_draws(SCORES[[i]], bootstrap_seed + i + offset, draws, GROUPS[[i]], grouping_levels)), names(SCORES))
    }
    check_study_bootstrap(VIEWS, rerun, bootstrap_draws, bootstrap_seed_offsets,
                          accuracy_margin, abstention_margin, grouping_levels)
  }, list(VIEWS = named_targets(views), SCORES = named_targets(scores), GROUPS = named_targets(groups)))),
  tar_target(comparisons, bootstrap_check$comparisons),
  tar_target_raw("study_checks", substitute(check_study_run(INPUTS, USE, VIEWS, comparisons, development_sources,
                                                           grouping_levels, expected_data_origin, release_gate),
                list(INPUTS = named_targets(selections), USE = named_targets(volumes), VIEWS = named_targets(views)))),
  # Cohen's kappa between the model's answers and the main human codes, a description (R/study_kappa.R).
  tar_target_raw("kappa_tables", substitute(study_kappa(SCORES), list(SCORES = named_targets(scores)))),
  tar_target_raw("result_tables", substitute(study_tables(VIEWS, comparisons, bootstrap_check, study_checks,
                                                          expected_data_origin, release_gate, kappa = kappa_tables),
                list(VIEWS = as.call(c(quote(list), views)))), format = "file"),
  tar_target(results_source, "results.qmd", format = "file"),
  tar_target(results_code, results_code_files, format = "file"),
  # Browser-tab title; the report's own title stays.
  tar_target(results_report, render_results(results_source, result_tables, results_code, pagetitle = "QUALM Results"),
             format = "file"),
  # The Supplement is not rendered, and its file supplement.qmd is not part of this repository; its steps stay
  # here as comments.
  # The Supplement builds the report once more, so it depends on the report's source and renders after it.
  # tar_target(supplement_source, "supplement.qmd", format = "file"),
  # tar_target(supplement_report, render_results(supplement_source, results_source, results_report, result_tables,
  #                                              results_code, pagetitle = "QUALM Supplement"), format = "file"),
  # The preregistration, in the formats Preregistration-Output names (html, pdf or both), next to its source.
  # It reads its values from the study code and, where present, from the original data on every render, which
  # the pipeline cannot list as inputs; so it is rendered on every run.
  tar_target(preregistration_source, "preregistration/preregistration.qmd", format = "file"),
  tar_target(preregistration_pdf_settings, "preregistration/pdf-settings.yml", format = "file"),
  tar_target(preregistration_formats, preregistration_output(collection_policy_file)),
  tar_target(preregistration_report, render_preregistration(preregistration_source, preregistration_formats,
                                                            preregistration_pdf_settings),
             format = "file", cue = tar_cue(mode = "always"))
))
