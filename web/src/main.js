import {
  App,
  PostMessageTransport,
  applyDocumentTheme,
  applyHostStyleVariables,
  applyHostFonts,
} from '@modelcontextprotocol/ext-apps'

const chart = /** @type {HTMLElement} */ (document.getElementById('chart'))

function asNumber(value) {
  if (typeof value === 'number') return Number.isFinite(value) ? value : null
  if (typeof value === 'string' && value.trim() !== '') {
    const parsed = Number(value)
    return Number.isFinite(parsed) ? parsed : null
  }
  return null
}

function dayLabel(day) {
  const name = day.day_name || day.dayName
  if (typeof name === 'string' && name.length > 0) return name.slice(0, 3)
  if (!day.date) return ''
  const parsed = new Date(`${day.date}T12:00:00`)
  if (Number.isNaN(parsed.getTime())) return day.date
  return parsed.toLocaleDateString(undefined, { weekday: 'short' })
}

function barHeight(value, minTemp, maxTemp) {
  if (value === null) return 0
  const range = Math.max(1, maxTemp - minTemp)
  return Math.max(8, ((value - minTemp) / range) * 132 + 18)
}

function forecastFromResult(params) {
  // structuredContent is the canonical channel for UI data per MCP spec.
  const structured = params?.structuredContent
  if (Array.isArray(structured?.forecast)) return structured.forecast
  if (Array.isArray(structured)) return structured

  // Fallback: parse the text content the model sees, in case the host
  // forwarded only the unstructured content for this tool.
  const blocks = Array.isArray(params?.content) ? params.content : []
  for (const block of blocks) {
    if (block?.type === 'text' && typeof block.text === 'string') {
      try {
        const parsed = JSON.parse(block.text)
        if (Array.isArray(parsed)) return parsed
        if (Array.isArray(parsed?.forecast)) return parsed.forecast
      } catch {
        // fall through
      }
    }
  }

  return []
}

function render(days) {
  const list = Array.isArray(days) ? days.filter((d) => d && (d.hi != null || d.lo != null)) : []
  const forecast = list.slice(0, 7)
  chart.style.setProperty('--day-count', String(Math.max(1, forecast.length || 7)))

  if (!forecast.length) {
    chart.innerHTML = '<div class="empty">Waiting for forecast data...</div>'
    return
  }

  const temps = forecast
    .flatMap((day) => [asNumber(day.hi), asNumber(day.lo)])
    .filter((value) => value !== null)

  if (!temps.length) {
    chart.innerHTML = '<div class="empty">No temperature values were returned.</div>'
    return
  }

  const minTemp = Math.min(...temps)
  const maxTemp = Math.max(...temps)

  chart.innerHTML = forecast
    .map((day) => {
      const hi = asNumber(day.hi)
      const lo = asNumber(day.lo)
      const hiHeight = barHeight(hi, minTemp, maxTemp)
      const loHeight = barHeight(lo, minTemp, maxTemp)
      return `
        <article class="day">
          <div class="bars">
            <div class="bar-wrap" aria-label="High ${hi ?? 'not available'}">
              <span class="value">${hi ?? ''}</span>
              <div class="bar high" style="height:${hiHeight}px"></div>
            </div>
            <div class="bar-wrap" aria-label="Low ${lo ?? 'not available'}">
              <span class="value">${lo ?? ''}</span>
              <div class="bar low" style="height:${loHeight}px"></div>
            </div>
          </div>
          <div class="label">${dayLabel(day)}</div>
        </article>
      `
    })
    .join('')
}

const app = new App(
  { name: 'NWS Forecast Chart', version: '1.0.0' },
  {},
)

// Handlers MUST be registered before connect() so we don't miss the
// first ui/notifications/tool-result the host delivers right after init.
app.ontoolinput = () => {
  render([])
}

app.ontoolresult = (params) => {
  render(forecastFromResult(params))
}

app.onhostcontextchanged = (ctx) => {
  if (ctx.theme) applyDocumentTheme(ctx.theme)
  if (ctx.styles?.variables) applyHostStyleVariables(ctx.styles.variables)
  if (ctx.styles?.css?.fonts) applyHostFonts(ctx.styles.css.fonts)
  if (ctx.safeAreaInsets) {
    const { top, right, bottom, left } = ctx.safeAreaInsets
    document.body.style.padding = `${top + 12}px ${right + 12}px ${bottom + 12}px ${left + 12}px`
  }
}

render([])

await app.connect(new PostMessageTransport(window.parent, window.parent))
