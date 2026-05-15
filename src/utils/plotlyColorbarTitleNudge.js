const PATHOGENICITY_TITLE_FILL = '#64748b'
const AXIS_TITLE_FILL = '#000000'

function paintAxisTitlesBlack(plotEl) {
  plotEl.querySelectorAll('g.axis-title').forEach((g) => {
    g.setAttribute('fill', AXIS_TITLE_FILL)
    g.querySelectorAll('text, tspan').forEach((node) => {
      node.setAttribute('fill', AXIS_TITLE_FILL)
    })
  })
}

function findColorbarTitleGroup(plotEl) {
  return (
    plotEl.querySelector('g.colorbar g.cbtitle') ||
    plotEl.querySelector('g.colorbar > g.cbtitle') ||
    plotEl.querySelector('.colorbar g.cbtitle') ||
    plotEl.querySelector('g.cbtitle')
  )
}

/**
 * Plotly ties colorbar title position to the bar; shift only the title inside the colorbar.
 * Re-applied on every `plotly_afterplot` (e.g. after scroll-stop + autosize) so SVG fills are
 * not left at Plotly’s default gray.
 *
 * Avoid `colorbar.title.font.color` on the trace: it can map to SVG `fill` on a parent and
 * inherit into axis labels. Gray is applied only to text inside the real colorbar title group.
 */
export function nudgePlotlyColorbarTitleRight(plotEl, px = 16) {
  if (!plotEl || typeof plotEl.querySelector !== 'function') return

  const run = () => {
    paintAxisTitlesBlack(plotEl)

    const titleG = findColorbarTitleGroup(plotEl)
    if (!titleG) return

    titleG.style.transform = `translateX(${px}px)`
    titleG.setAttribute('fill', 'none')
    titleG.querySelectorAll('text, tspan').forEach((node) => {
      node.setAttribute('fill', PATHOGENICITY_TITLE_FILL)
    })
  }

  requestAnimationFrame(run)

  if (typeof plotEl.on !== 'function') return

  if (plotEl.__colorbarTitleNudgeHandler) {
    try {
      plotEl.removeListener('plotly_afterplot', plotEl.__colorbarTitleNudgeHandler)
    } catch {
      plotEl.__colorbarTitleNudgeHandler = null
    }
  }
  plotEl.__colorbarTitleNudgeHandler = run
  plotEl.on('plotly_afterplot', run)
  run()
  requestAnimationFrame(run)
}

export function detachPlotlyColorbarTitleNudge(plotEl) {
  if (!plotEl?.__colorbarTitleNudgeHandler || typeof plotEl.removeListener !== 'function') return
  try {
    plotEl.removeListener('plotly_afterplot', plotEl.__colorbarTitleNudgeHandler)
  } catch {
    /* ignore */
  }
  plotEl.__colorbarTitleNudgeHandler = null
}
