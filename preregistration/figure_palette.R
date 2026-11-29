# The colours of the figures in the preregistration, one set per kind of box. Every figure script reads
# them from here, so that a colour means the same in all figures: what goes in, what is done with it,
# and what comes out. Source this file before a figure script.

figure_palette <- list(
  input = c(fill = "#EEEDFE", stroke = "#534AB7", title = "#3C3489", sub = "#534AB7"),
  step = c(fill = "#FFFFFF", stroke = "#888780", title = "#2C2C2A", sub = "#5F5E5A"),
  outcome = c(fill = "#E1F5EE", stroke = "#0F6E56", title = "#085041", sub = "#0F6E56")
)
# Lines and arrows, small labels outside boxes, and marks drawn inside a step box.
figure_line <- "#888780"
figure_label <- "#5F5E5A"
figure_mark <- "#888780"
# The class of a prompt setting in a ranking: in the best set (the smallest set of settings whose summed
# probability of being best reaches .95) or not. Okabe-Ito blue against grey, told apart with colour-vision
# deficiencies; each class also has its own mark shape.
figure_class <- c(best_set = "#0072B2", not_best_set = "#888780")
