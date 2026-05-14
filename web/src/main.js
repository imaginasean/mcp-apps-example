import {
  App,
  PostMessageTransport,
  applyDocumentTheme,
  applyHostStyleVariables,
  applyHostFonts,
} from '@modelcontextprotocol/ext-apps'

const chart = /** @type {HTMLElement} */ (document.getElementById('chart'))
const titleEl = /** @type {HTMLElement} */ (document.getElementById('title'))
const subtitleEl = /** @type {HTMLElement} */ (document.getElementById('subtitle'))
const legendEl = /** @type {HTMLElement} */ (document.getElementById('legend'))
const backBtn = /** @type {HTMLButtonElement} */ (document.getElementById('back-btn'))

const state = {
  view: 'daily', // 'daily' | 'hourly'
  daily: /** @type {any[]} */ ([]),
  location: /** @type {{ latitude: number, longitude: number, label?: string } | null} */ (null),
  units: 'F',
  hourly: /** @type {any[] | null} */ (null),
  hourlyLoading: false,
  hourlyError: /** @type {string | null} */ (null),
  selectedDate: /** @type {string | null} */ (null),
  selectedDayName: /** @type {string | null} */ (null),
}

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

function fullDayLabel(day) {
  const name = day.day_name || day.dayName
  if (typeof name === 'string' && name.length > 0) return name
  if (!day.date) return ''
  const parsed = new Date(`${day.date}T12:00:00`)
  if (Number.isNaN(parsed.getTime())) return day.date
  return parsed.toLocaleDateString(undefined, { weekday: 'long' })
}

function barHeight(value, minTemp, maxTemp, max = 132, min = 18) {
  if (value === null) return 0
  const range = Math.max(1, maxTemp - minTemp)
  return Math.max(8, ((value - minTemp) / range) * max + min)
}

// ---------- Forecast normalization ----------

function looksLikeDaily(arr) {
  return arr.some((d) => d && (d.hi != null || d.lo != null))
}

function looksLikePeriods(arr) {
  return arr.some(
    (p) => p && typeof p === 'object' && 'temp' in p && ('time' in p || 'name' in p),
  )
}

function periodsToDaily(periods) {
  const isNight = (p) => {
    const name = typeof p?.name === 'string' ? p.name.toLowerCase() : ''
    if (name.includes('night') || name === 'tonight' || name === 'overnight') return true
    if (typeof p?.time === 'string') {
      const m = p.time.match(/T(\d{2}):/)
      if (m) {
        const hour = Number(m[1])
        if (Number.isFinite(hour)) return hour < 6 || hour >= 18
      }
    }
    return false
  }
  const dateOf = (p) => (typeof p?.time === 'string' ? p.time.slice(0, 10) : '')
  const weekday = (iso) => {
    if (!iso) return ''
    const d = new Date(`${iso}T12:00:00`)
    return Number.isNaN(d.getTime()) ? '' : d.toLocaleDateString(undefined, { weekday: 'long' })
  }
  const byDate = new Map()
  for (const p of periods) {
    if (!p) continue
    const date = dateOf(p)
    if (!date) continue
    let rec = byDate.get(date)
    if (!rec) {
      rec = { date, day_name: weekday(date) }
      byDate.set(date, rec)
    }
    const t = asNumber(p.temp)
    if (isNight(p)) {
      if (rec.lo == null && t != null) rec.lo = t
      if (!rec.night_short && p.short) rec.night_short = p.short
    } else {
      if (rec.hi == null && t != null) rec.hi = t
      if (!rec.day_short && p.short) rec.day_short = p.short
    }
  }
  return Array.from(byDate.values()).filter((r) => r.hi != null || r.lo != null)
}

function coerceDaily(value) {
  if (!Array.isArray(value)) return null
  if (looksLikeDaily(value)) return value
  if (looksLikePeriods(value)) return periodsToDaily(value)
  return null
}

function locationFromStructured(structured) {
  // NWS relativeLocation GeoJSON Feature: geometry.coordinates = [lon, lat]
  const coords = structured?.location?.geometry?.coordinates
  if (Array.isArray(coords) && coords.length >= 2) {
    const lon = asNumber(coords[0])
    const lat = asNumber(coords[1])
    if (lat != null && lon != null) {
      const props = structured?.location?.properties || {}
      const city = props.city
      const region = props.state
      const label = city && region ? `${city}, ${region}` : city || null
      return { latitude: lat, longitude: lon, label: label || undefined }
    }
  }
  return null
}

function parseToolResult(params) {
  const structured = params?.structuredContent
  let daily = coerceDaily(structured?.forecast)
  if (!daily) daily = coerceDaily(structured?.periods)
  if (!daily) daily = coerceDaily(structured)

  if (!daily) {
    const blocks = Array.isArray(params?.content) ? params.content : []
    for (const block of blocks) {
      if (block?.type === 'text' && typeof block.text === 'string') {
        try {
          const parsed = JSON.parse(block.text)
          daily =
            coerceDaily(parsed) ??
            coerceDaily(parsed?.forecast) ??
            coerceDaily(parsed?.periods)
          if (daily) break
        } catch {
          // fall through
        }
      }
    }
  }

  return {
    daily: daily || [],
    location: locationFromStructured(structured),
    units: typeof structured?.units === 'string' ? structured.units : 'F',
  }
}

function periodsFromHourlyResult(result) {
  if (!result) return []
  const structured = result?.structuredContent
  if (Array.isArray(structured?.periods)) return structured.periods
  if (Array.isArray(structured)) return structured

  const blocks = Array.isArray(result?.content) ? result.content : []
  for (const block of blocks) {
    if (block?.type === 'text' && typeof block.text === 'string') {
      try {
        const parsed = JSON.parse(block.text)
        if (Array.isArray(parsed)) return parsed
        if (Array.isArray(parsed?.periods)) return parsed.periods
      } catch {
        // fall through
      }
    }
  }
  return []
}

// ---------- Rendering ----------

function setHeader({ title, subtitle, showBack, legend }) {
  titleEl.textContent = title
  subtitleEl.textContent = subtitle
  backBtn.hidden = !showBack
  legendEl.innerHTML = legend
    .map(
      ({ cls, label }) =>
        `<span><i class="swatch ${cls}"></i>${label}</span>`,
    )
    .join('')
}

function render() {
  if (state.view === 'daily') {
    renderDaily()
  } else {
    renderHourly()
  }
}

function renderDaily() {
  const locLabel = state.location?.label
  setHeader({
    title: locLabel ? `7 Day Forecast — ${locLabel}` : '7 Day Forecast',
    subtitle: `High / low, °${state.units}`,
    showBack: false,
    legend: [
      { cls: 'swatch-high', label: 'High' },
      { cls: 'swatch-low', label: 'Low' },
    ],
  })

  chart.classList.remove('chart-hourly')
  chart.classList.add('chart-daily')

  const list = Array.isArray(state.daily)
    ? state.daily.filter((d) => d && (d.hi != null || d.lo != null))
    : []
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
  const canDrill = state.location != null

  chart.innerHTML = forecast
    .map((day, idx) => {
      const hi = asNumber(day.hi)
      const lo = asNumber(day.lo)
      const hiHeight = barHeight(hi, minTemp, maxTemp)
      const loHeight = barHeight(lo, minTemp, maxTemp)
      const tag = canDrill ? 'button' : 'article'
      const attrs = canDrill
        ? `type="button" class="day day-clickable" data-idx="${idx}" aria-label="Show hourly forecast for ${fullDayLabel(day)}"`
        : 'class="day"'
      return `
        <${tag} ${attrs}>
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
        </${tag}>
      `
    })
    .join('')

  if (canDrill) {
    for (const el of chart.querySelectorAll('.day-clickable')) {
      el.addEventListener('click', () => {
        const idx = Number(el.getAttribute('data-idx'))
        const day = forecast[idx]
        if (day && day.date) onDayClicked(day)
      })
    }
  }
}

function hourLabel(hour) {
  if (hour === 0) return '12a'
  if (hour === 12) return '12p'
  if (hour < 12) return `${hour}a`
  return `${hour - 12}p`
}

function renderHourly() {
  const locLabel = state.location?.label
  const dayName = state.selectedDayName || ''
  setHeader({
    title: locLabel
      ? `${dayName} hourly — ${locLabel}`
      : `${dayName} hourly forecast`,
    subtitle: `Temperature, °${state.units}`,
    showBack: true,
    legend: [{ cls: 'swatch-temp', label: 'Temp' }],
  })

  chart.classList.remove('chart-daily')
  chart.classList.add('chart-hourly')
  chart.style.setProperty('--day-count', '24')

  if (state.hourlyLoading) {
    chart.innerHTML = '<div class="empty">Loading hourly forecast…</div>'
    return
  }
  if (state.hourlyError) {
    chart.innerHTML = `<div class="empty">${state.hourlyError}</div>`
    return
  }

  const all = Array.isArray(state.hourly) ? state.hourly : []
  const forDay = all.filter(
    (p) => typeof p?.time === 'string' && p.time.slice(0, 10) === state.selectedDate,
  )

  if (!forDay.length) {
    chart.innerHTML = '<div class="empty">No hourly data for this day.</div>'
    return
  }

  // Bucket by hour-of-day (0-23). Partial first/last days naturally land in
  // their hour-of-day slots, giving right-alignment for a late-starting day
  // and left-alignment for an early-ending day.
  const slots = new Array(24).fill(null)
  for (const p of forDay) {
    const m = p.time.match(/T(\d{2}):/)
    if (!m) continue
    const hour = Number(m[1])
    if (!Number.isFinite(hour) || hour < 0 || hour > 23) continue
    if (slots[hour] == null) slots[hour] = p
  }

  const temps = slots
    .map((p) => (p ? asNumber(p.temp) : null))
    .filter((v) => v !== null)
  if (!temps.length) {
    chart.innerHTML = '<div class="empty">No temperature values for this day.</div>'
    return
  }
  const minTemp = Math.min(...temps)
  const maxTemp = Math.max(...temps)

  chart.innerHTML = slots
    .map((p, hour) => {
      if (p == null) {
        return `
          <div class="hour empty-slot" aria-hidden="true">
            <div class="bars hour-bars">
              <div class="bar-wrap"></div>
            </div>
            <div class="label hour-label">${hour % 3 === 0 ? hourLabel(hour) : ''}</div>
          </div>
        `
      }
      const t = asNumber(p.temp)
      const h = barHeight(t, minTemp, maxTemp, 110, 14)
      return `
        <article class="hour" title="${hourLabel(hour)} · ${t ?? '?'}°${state.units}${p.short ? ' · ' + p.short.replace(/"/g, '&quot;') : ''}">
          <div class="bars hour-bars">
            <div class="bar-wrap" aria-label="${hourLabel(hour)}, ${t ?? 'unknown'} degrees">
              <span class="value hour-value">${t ?? ''}</span>
              <div class="bar temp" style="height:${h}px"></div>
            </div>
          </div>
          <div class="label hour-label">${hour % 3 === 0 ? hourLabel(hour) : ''}</div>
        </article>
      `
    })
    .join('')
}

// ---------- Drill-down flow ----------

async function onDayClicked(day) {
  state.view = 'hourly'
  state.selectedDate = day.date
  state.selectedDayName = fullDayLabel(day)

  if (state.hourly && state.hourly.length) {
    render()
    return
  }

  state.hourlyLoading = true
  state.hourlyError = null
  render()

  try {
    if (!state.location) {
      throw new Error('Missing location for hourly drill-down')
    }
    const result = await app.callServerTool({
      name: 'get_forecast_hourly_7day',
      arguments: {
        latitude: state.location.latitude,
        longitude: state.location.longitude,
        hours: 168,
        step: 1,
        detail: 'ultra',
      },
    })
    if (result?.isError) {
      throw new Error('Server returned an error for hourly forecast')
    }
    state.hourly = periodsFromHourlyResult(result)
  } catch (err) {
    state.hourlyError =
      err && typeof err === 'object' && 'message' in err
        ? String(err.message)
        : 'Failed to load hourly forecast.'
  } finally {
    state.hourlyLoading = false
    render()
  }
}

backBtn.addEventListener('click', () => {
  state.view = 'daily'
  render()
})

// ---------- App lifecycle ----------

const app = new App({ name: 'NWS Forecast Chart', version: '1.0.0' }, {})

app.ontoolinput = () => {
  // A new tool call is starting; clear the daily series but keep cached hourly
  // so a refresh of the same location keeps the drill-down responsive.
  state.daily = []
  state.view = 'daily'
  render()
}

app.ontoolresult = (params) => {
  const parsed = parseToolResult(params)
  state.daily = parsed.daily
  if (parsed.location) {
    // Invalidate hourly cache if the location changes.
    if (
      !state.location ||
      state.location.latitude !== parsed.location.latitude ||
      state.location.longitude !== parsed.location.longitude
    ) {
      state.hourly = null
      state.hourlyError = null
    }
    state.location = parsed.location
  }
  state.units = parsed.units
  state.view = 'daily'
  render()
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

render()

await app.connect(new PostMessageTransport(window.parent, window.parent))
