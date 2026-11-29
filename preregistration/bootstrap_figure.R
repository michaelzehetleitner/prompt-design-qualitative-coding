# The figure "From codes to the bootstrap posterior" of the preregistration, drawn as a standalone SVG file.
# The caller passes the number of bootstrap draws and of prompt settings, read from the study code on each
# render. The colours come from figure_palette.R, which the caller sources first. The codes and their
# answer quality values are an invented example. Plain SVG attributes only, as in procedure_figure.R, so that
# browsers, rsvg-convert and Word draw it alike.

bootstrap_svg <- function(draws, prompt_settings) {
  stopifnot(length(draws) == 1L, !is.na(draws), length(prompt_settings) == 1L, !is.na(prompt_settings))
  draws <- format(draws, big.mark = ",")
  codes <- figure_palette$input
  step <- figure_palette$step
  result <- figure_palette$outcome
  # A text line centred on (x, y): the baseline sits about 0.35 em below the centre.
  text <- function(x, y, label, size, colour, bold = FALSE, anchor = "middle") {
    sprintf('<text x="%g" y="%g" font-size="%d"%s fill="%s" text-anchor="%s">%s</text>', x,
            y + round(0.35 * size), size, if (bold) ' font-weight="bold"' else "", colour, anchor,
            htmltools::htmlEscape(label))
  }
  box <- function(x, y, w, h, col, title, sub, title_y = y + h / 2 - 10) {
    c(sprintf('<rect x="%g" y="%g" width="%g" height="%g" rx="6" fill="%s" stroke="%s" stroke-width="0.75"/>',
              x, y, w, h, col[["fill"]], col[["stroke"]]),
      text(x + w / 2, title_y, title, 14L, col[["title"]], bold = TRUE),
      text(x + w / 2, title_y + 20, sub, 12L, col[["sub"]]))
  }
  arrow <- function(x1, y1, x2, y2) {
    p <- c(x2, y2)
    dir <- p - c(x1, y1)
    dir <- dir / sqrt(sum(dir^2))
    back <- p - 5.4 * dir
    side <- 3.6 * c(-dir[2], dir[1])
    c(sprintf('<line x1="%g" y1="%g" x2="%g" y2="%g" stroke="%s" stroke-width="1.5"/>', x1, y1, x2, y2, figure_line),
      sprintf('<polyline points="%g,%g %g,%g %g,%g" fill="none" stroke="%s" stroke-width="1.35" stroke-linecap="round" stroke-linejoin="round"/>',
              back[1] + side[1], back[2] + side[2], p[1], p[2], back[1] - side[1], back[2] - side[2], figure_line))
  }
  legend <- function(x, kind, label) {
    col <- figure_palette[[kind]]
    c(sprintf('<rect x="%g" y="546" width="14" height="14" rx="3" fill="%s" stroke="%s" stroke-width="0.75"/>',
              x, col[["fill"]], col[["stroke"]]),
      text(x + 22, 553, label, 12L, figure_label, anchor = "start"))
  }
  bars <- c(8, 18, 32, 44, 30, 16, 6)
  paste(c(
    '<svg xmlns="http://www.w3.org/2000/svg" width="680" height="576" viewBox="0 0 680 576" font-family="Arial, Helvetica, sans-serif">',
    sprintf('<rect x="40" y="20" width="600" height="230" rx="8" fill="none" stroke="%s" stroke-width="0.75" stroke-dasharray="5 4"/>',
            figure_line),
    text(56, 42, sprintf("One bootstrap draw (units reweighted), repeated %s times", draws), 12L, figure_label,
         anchor = "start"),
    box(70, 60, 160, 56, codes, "Code: joy", "answer quality 0.70"),
    box(260, 60, 160, 56, codes, "Code: anger", "answer quality 0.50"),
    box(450, 60, 160, 56, codes, "Code: fear", "answer quality 0.60"),
    arrow(150, 116, 252, 168), arrow(340, 116, 340, 168), arrow(530, 116, 428, 168),
    box(190, 170, 300, 56, step, "Mean over the codes: 0.60", "one value for this prompt setting"),
    arrow(340, 226, 340, 288),
    box(190, 290, 300, 120, step, sprintf("%s values per setting", draws), "posterior distribution",
        title_y = 310),
    sprintf('<rect x="%g" y="%g" width="16" height="%g" fill="%s"/>', 272 + 20 * (seq_along(bars) - 1),
            396 - bars, bars, figure_mark),
    arrow(290, 410, 150, 468), arrow(340, 410, 340, 468), arrow(390, 410, 530, 468),
    box(40, 470, 186, 56, result, "Difference", "one level minus the other"),
    box(247, 470, 186, 56, result, "Best set", "of levels or combinations of levels"),
    box(454, 470, 186, 56, result, "Interaction", "difference of differences"),
    legend(40, "input", "inputs"), legend(124, "step", "steps and data"), legend(254, "outcome", "results"),
    "</svg>"
  ), collapse = "\n")
}
