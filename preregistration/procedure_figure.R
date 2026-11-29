# The figure "Experimental procedure" of the preregistration, drawn as a standalone SVG file.
# The caller passes the number of prompt settings and the model name, read from the study code on each render.
# The drawing uses only plain SVG attributes (no style sheet, no arrow markers, no baseline alignment), so that
# browsers (HTML), rsvg-convert (which Quarto uses to turn SVG into PDF for LaTeX) and Word draw it alike.

# The colours come from figure_palette.R, which the caller sources first.

# x, y, width, height, kind, title lines, subtitle. {settings} and {model} are filled in by procedure_svg().
.procedure_boxes <- list(
  list(16, 16, 108, 52, "input", "Codebook", "codes, examples"),
  list(16, 84, 108, 66, "input", c("Experimental", "design"), "{settings} settings"),
  list(16, 196, 108, 52, "input", "Dataset", "texts and codes"),
  list(146, 54, 108, 52, "step", "Prompt", "per setting"),
  list(146, 196, 108, 52, "step", "Import", "select texts"),
  list(276, 114, 108, 52, "step", "Texts", "model input"),
  list(276, 189, 108, 66, "step", "Split", c("separate text", "and codes")),
  list(276, 278, 108, 52, "step", "Human codes", "kept from model"),
  list(406, 54, 108, 110, "step", c("Language", "model"), "{model}"),
  list(406, 196, 108, 52, "step", "Model answer", "verdict per code"),
  list(536, 196, 124, 52, "outcome", "Abstention rate", "share abstained"),
  list(536, 278, 124, 52, "outcome", "Answer quality", "vs human codes")
)

# Each arrow as the corner points of its line; the head sits at the last point.
.procedure_arrows <- list(
  rbind(c(124, 42), c(135, 42), c(135, 70), c(144, 70)),
  rbind(c(124, 117), c(135, 117), c(135, 90), c(144, 90)),
  rbind(c(254, 80), c(404, 80)),
  rbind(c(124, 222), c(144, 222)),
  rbind(c(254, 222), c(274, 222)),
  rbind(c(330, 189), c(330, 168)),
  rbind(c(330, 255), c(330, 276)),
  rbind(c(384, 140), c(404, 140)),
  rbind(c(460, 164), c(460, 194)),
  rbind(c(514, 222), c(534, 222)),
  rbind(c(460, 248), c(460, 292), c(534, 292)),
  rbind(c(384, 316), c(534, 316))
)

procedure_svg <- function(prompt_settings, model) {
  stopifnot(length(prompt_settings) == 1L, !is.na(prompt_settings), length(model) == 1L, nzchar(model))
  esc <- function(x) htmltools::htmlEscape(x)
  fill_in <- function(x) gsub("{model}", model, gsub("{settings}", format(prompt_settings), x, fixed = TRUE),
                              fixed = TRUE)
  # A text line centred on (x, y): the baseline sits about 0.35 em below the centre.
  text <- function(x, y, label, size, colour, bold = FALSE, anchor = "middle") {
    sprintf('<text x="%g" y="%g" font-size="%d"%s fill="%s" text-anchor="%s">%s</text>', x,
            y + round(0.35 * size), size, if (bold) ' font-weight="bold"' else "", colour, anchor, esc(label))
  }
  box <- function(b) {
    names(b) <- c("x", "y", "w", "h", "kind", "title", "sub")
    col <- figure_palette[[b$kind]]
    lines <- c(b$title, fill_in(b$sub))
    centres <- b$y + b$h / 2 + (seq_along(lines) - (length(lines) + 1) / 2) * 18
    c(sprintf('<rect x="%g" y="%g" width="%g" height="%g" rx="6" fill="%s" stroke="%s" stroke-width="0.75"/>',
              b$x, b$y, b$w, b$h, col[["fill"]], col[["stroke"]]),
      vapply(seq_along(lines), function(i) {
        is_title <- i <= length(b$title)
        text(b$x + b$w / 2, centres[i], lines[i], if (is_title) 14L else 12L,
             col[[if (is_title) "title" else "sub"]], bold = is_title)
      }, ""))
  }
  arrow <- function(p) {
    n <- nrow(p)
    dir <- p[n, ] - p[n - 1, ]
    dir <- dir / sqrt(sum(dir^2))
    back <- p[n, ] - 5.4 * dir
    side <- 3.6 * c(-dir[2], dir[1])
    c(sprintf('<polyline points="%s" fill="none" stroke="%s" stroke-width="1.5"/>',
              paste(p[, 1], p[, 2], sep = ",", collapse = " "), figure_line),
      sprintf('<polyline points="%g,%g %g,%g %g,%g" fill="none" stroke="%s" stroke-width="1.35" stroke-linecap="round" stroke-linejoin="round"/>',
              back[1] + side[1], back[2] + side[2], p[n, 1], p[n, 2], back[1] - side[1], back[2] - side[2],
              figure_line))
  }
  legend <- function(x, kind, label) {
    col <- figure_palette[[kind]]
    c(sprintf('<rect x="%g" y="350" width="14" height="14" rx="3" fill="%s" stroke="%s" stroke-width="0.75"/>',
              x, col[["fill"]], col[["stroke"]]),
      text(x + 22, 357, label, 12L, figure_label, anchor = "start"))
  }
  paste(c(
    '<svg xmlns="http://www.w3.org/2000/svg" width="680" height="380" viewBox="0 0 680 380" font-family="Arial, Helvetica, sans-serif">',
    unlist(lapply(.procedure_boxes, box)),
    unlist(lapply(.procedure_arrows, arrow)),
    legend(16, "input", "inputs"), legend(100, "step", "steps and data"), legend(230, "outcome", "outcomes"),
    "</svg>"
  ), collapse = "\n")
}
