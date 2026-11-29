# The ranking figure of the results report, drawn as a standalone SVG file: one row per prompt setting, from rank 1
# (best, top) to the last rank. Per row the median rank (mark) and the 95% rank interval (horizontal line); colour
# and mark shape show whether the setting is in the best set. On the left the factor levels of each setting:
# a filled dot for with, an open dot for without, and the number of codes per prompt as a word. The colours come
# from figure_palette.R, which the caller sources first. Plain SVG attributes only, as in bootstrap_figure.R, so
# that browsers, rsvg-convert and Word draw it alike; each row carries a <title> that browsers show on hover.
#
# rows: one row per setting in the order drawn, with columns median_rank, rank_lower, rank_upper, class (a name
#   of figure_class) and tip (the hover text).
# switches: a data frame of logical columns (with / without), one per two-level factor, named by their headings.
# words: a character vector, the number of codes per prompt of each row; words_heading its heading.
# class_label: the legend text of each class in figure_class that the figure can show.
ranking_svg <- function(rows, switches, words, words_heading, class_label) {
  n <- nrow(rows)
  stopifnot(n > 0L, nrow(switches) == n, length(words) == n, all(rows$class %in% names(figure_class)),
            all(vapply(switches, is.logical, TRUE)), !anyNA(as.matrix(switches)))
  ranks <- c(rows$median_rank, rows$rank_lower, rows$rank_upper)
  stopifnot(all(is.finite(ranks)), all(ranks >= 1 & ranks <= n))
  # A text line centred on (x, y): the baseline sits about 0.35 em below the centre.
  text <- function(x, y, label, size, colour, anchor = "middle", bold = FALSE) {
    sprintf('<text x="%g" y="%g" font-size="%d"%s fill="%s" text-anchor="%s">%s</text>', x,
            y + round(0.35 * size), size, if (bold) ' font-weight="bold"' else "", colour, anchor,
            htmltools::htmlEscape(label))
  }
  # Marks: circle (in the best set), square (not in the best set).
  mark <- function(x, y, class) {
    col <- figure_class[[class]]
    switch(class,
      best_set = sprintf('<circle cx="%g" cy="%g" r="4.5" fill="%s" stroke="#FFFFFF" stroke-width="1"/>', x, y, col),
      not_best_set = sprintf('<rect x="%g" y="%g" width="9" height="9" fill="%s" stroke="#FFFFFF" stroke-width="1"/>',
                             x - 4.5, y - 4.5, col))
  }
  # Columns of the factor levels, then the rank axis.
  column_x <- 36 + 72 * (seq_along(switches) - 1L)
  words_x <- max(column_x) + 100
  left <- words_x + 72
  right <- 700
  width <- right + 24
  row_h <- 16
  top <- 92
  bottom <- top + n * row_h
  height <- bottom + 58
  x_of <- function(r) left + (r - 1) / max(n - 1, 1) * (right - left)
  y_of <- function(i) top + (i - 0.5) * row_h
  # Every fifth rank, the first and the last; a fifth too close to the last is left out so the labels do not touch.
  ticks <- unique(c(1, Filter(function(r) r <= n - 3, seq(5, n, by = 5)), n))
  shown <- intersect(names(figure_class), names(class_label))
  legend_x <- 20 + c(0, cumsum(24 + 6.2 * nchar(class_label[shown])))[seq_along(shown)]
  paste(c(
    sprintf('<svg xmlns="http://www.w3.org/2000/svg" width="%g" height="%g" viewBox="0 0 %g %g" font-family="Arial, Helvetica, sans-serif">',
            width, height, width, height),
    unlist(lapply(seq_along(shown), function(k) c(mark(legend_x[k] + 6, 20, shown[k]),
      text(legend_x[k] + 18, 20, class_label[[shown[k]]], 12L, figure_label, anchor = "start")))),
    # Every other row shaded, so that a row's levels and its rank stay on one line for the eye.
    sprintf('<rect x="8" y="%g" width="%g" height="%g" fill="#F4F3EF"/>', top + (seq(2L, n, by = 2L) - 1L) * row_h,
            right + 8, row_h),
    sprintf('<line x1="%g" y1="%g" x2="%g" y2="%g" stroke="#E2E1DC" stroke-width="1"/>', x_of(ticks), top,
            x_of(ticks), bottom),
    text(column_x, top - 14, names(switches), 11L, figure_label),
    text(words_x, top - 14, words_heading, 11L, figure_label),
    text((left + right) / 2, top - 30, "Rank (1 = best)", 12L, figure_label),
    text(x_of(ticks), top - 14, format(ticks), 11L, figure_label),
    unlist(lapply(seq_len(n), function(i) {
      y <- y_of(i)
      c("<g>", sprintf("<title>%s</title>", htmltools::htmlEscape(rows$tip[i])),
        sprintf('<rect x="8" y="%g" width="%g" height="%g" fill="#FFFFFF" fill-opacity="0"/>', y - row_h / 2,
                right + 8, row_h),
        vapply(seq_along(switches), function(j) sprintf(
          '<circle cx="%g" cy="%g" r="3.5" fill="%s" stroke="%s" stroke-width="1.2"/>', column_x[j], y,
          if (switches[[j]][i]) figure_label else "#FFFFFF", figure_label), ""),
        text(words_x, y, words[i], 11L, figure_label),
        sprintf('<line x1="%g" y1="%g" x2="%g" y2="%g" stroke="%s" stroke-width="2" stroke-linecap="round"/>',
                x_of(rows$rank_lower[i]), y, x_of(rows$rank_upper[i]), y, figure_class[[rows$class[i]]]),
        mark(x_of(rows$median_rank[i]), y, rows$class[i]), "</g>")
    })),
    sprintf('<line x1="%g" y1="%g" x2="%g" y2="%g" stroke="%s" stroke-width="1"/>', left, bottom, right, bottom,
            figure_line),
    sprintf('<line x1="%g" y1="%g" x2="%g" y2="%g" stroke="%s" stroke-width="1"/>', x_of(ticks), bottom,
            x_of(ticks), bottom + 4, figure_line),
    text(x_of(ticks), bottom + 14, format(ticks), 11L, figure_label),
    text(20, bottom + 36, "Mark: median rank. Line: 95% rank interval. Filled dot: with, open dot: without.",
         11L, figure_label, anchor = "start"),
    "</svg>"
  ), collapse = "\n")
}
