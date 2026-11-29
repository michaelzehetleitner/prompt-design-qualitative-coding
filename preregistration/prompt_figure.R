# The figure "Parts of one request" of the preregistration, drawn as a standalone SVG file in the shape of a document.
# The caller passes what the prompt builder's settings files say, read on each render through
# prompt_layout.figure(): per message its sections in order, per section its parts in order, and for the
# block of codes the fields of one code. Each part brings its placeholder, its note and its kind:
#   kind  "same" = identical in all prompt settings, "exp" = changes with the prompt setting,
#         "text" = the target text and its context.

prompt_svg <- function(layout) {
  esc <- htmltools::htmlEscape
  W <- 680; left <- 24; right <- W - 24
  y <- 24
  out <- character()
  add <- function(...) out <<- c(out, paste0(...))
  caption <- function(x, text) {
    add(sprintf('<text class="pp-cap" x="%d" y="%d">%s</text>', x, y + 9, esc(text)))
    y <<- y + 22
  }
  row <- function(x, p, end = right - 16) {
    w <- end - x
    add(sprintf('<g class="pp-%s"><rect x="%d" y="%d" width="%d" height="26" rx="4"/>', p$kind, x, y, w))
    add(sprintf('<text class="pp-ph" x="%d" y="%d">%s</text>', x + 10, y + 13, esc(p$placeholder)))
    if (nzchar(p$note)) add(sprintf('<text class="pp-note" x="%d" y="%d">%s</text>', x + w - 10, y + 13, esc(p$note)))
    add("</g>")
    y <<- y + 32
  }
  message_name <- c(system = "System message, in this order", user = "User message, in this order")
  for (message in layout$messages) {
    caption(left + 16, message_name[[message$message]])
    for (section in message$sections) {
      if (nzchar(section$heading)) caption(left + 32, section$heading)
      for (p in section$rows) {
        if (is.null(p$fields)) {
          row(left + 32, p)
          next
        }
        # The block of codes: one block per code, drawn as the fields of one code in their order.
        top <- y
        y <- y + 8
        caption(left + 48, "One block per code; how many per prompt is set by the prompt setting;")
        y <- y - 6
        caption(left + 48, "order shuffled once per text")
        for (field in p$fields) row(left + 48, field, end = right - 32)
        add(sprintf('<text class="pp-ph" x="%d" y="%d">%s</text>', left + 58, y + 7, esc("<next code> …")))
        y <- y + 22
        add(sprintf('<rect class="pp-frame" x="%d" y="%d" width="%d" height="%d" rx="6"/>',
                    left + 32, top, right - 16 - (left + 32), y - top))
        y <- y + 6
      }
      y <- y + 4
    }
    y <- y + 2
  }
  for (note in c("Plain text with headings. The answer format is enforced by the provider, not printed.",
                 "A part named with a dataset appears only in that dataset's prompts.")) {
    add(sprintf('<text class="pp-cap" x="%d" y="%d">%s</text>', left + 16, y + 9, esc(note)))
    y <- y + 20
  }
  y <- y + 6
  # The page: straight top and sides, bottom edge a wave from the lower left up to the lower right.
  B <- y + 14
  page <- sprintf(paste0('<path class="pp-page" d="M%d %d H%d V%d Q%d %d %d %d T%d %d Z"/>'),
                  left, 8, right, B - 14, right - 160, B - 44, (left + right) / 2, B,
                  left, B)
  legend_y <- B + 40
  legend <- c(
    sprintf('<g class="pp-same"><rect x="%d" y="%d" width="16" height="14" rx="3"/></g><text class="pp-leg" x="%d" y="%d">same in all prompt settings</text>',
            left, legend_y, left + 22, legend_y + 7),
    sprintf('<g class="pp-exp"><rect x="%d" y="%d" width="16" height="14" rx="3"/></g><text class="pp-leg" x="%d" y="%d">changes with the prompt setting</text>',
            left + 200, legend_y, left + 222, legend_y + 7),
    sprintf('<g class="pp-text"><rect x="%d" y="%d" width="16" height="14" rx="3"/></g><text class="pp-leg" x="%d" y="%d">target text and its context</text>',
            left + 420, legend_y, left + 442, legend_y + 7)
  )
  H <- legend_y + 24
  paste0(
    sprintf('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" font-family="Arial, Helvetica, sans-serif">\n',
            W, H, W, H),
    '<style>
  .pp-page { fill: #FFFFFF; stroke: #5F5E5A; stroke-width: 1.25; }
  .pp-cap { font-size: 12px; fill: #5F5E5A; dominant-baseline: central; }
  .pp-ph { font-size: 13px; fill: #2C2C2A; dominant-baseline: central; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
  .pp-note { font-size: 11.5px; fill: #5F5E5A; dominant-baseline: central; text-anchor: end; }
  .pp-leg { font-size: 12px; fill: #2C2C2A; dominant-baseline: central; }
  .pp-same rect { fill: #FFFFFF; stroke: #888780; stroke-width: 0.75; }
  .pp-exp rect { fill: #E4E3DE; stroke: #2C2C2A; stroke-width: 1; stroke-dasharray: 4 3; }
  .pp-text rect { fill: #FFFFFF; stroke: #2C2C2A; stroke-width: 2; }
  .pp-frame { fill: none; stroke: #2C2C2A; stroke-width: 1; stroke-dasharray: 4 3; }
</style>\n',
    page, "\n", paste(out, collapse = "\n"), "\n", paste(legend, collapse = "\n"), "\n</svg>"
  )
}
