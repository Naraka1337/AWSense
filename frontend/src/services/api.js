import * as mock from '../mock'
import {
  adaptAlerts,
  adaptMeta,
  adaptOverview,
  adaptRecommendationAction,
  adaptRecommendations,
  adaptResources,
  adaptTraffic,
  describeApiError,
} from './adapters.js'

// Flip VITE_USE_MOCK=false in .env to call the FastAPI backend
export const USE_MOCK = (import.meta.env.VITE_USE_MOCK ?? 'true') !== 'false'
export const API_BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1'
const BASE = API_BASE

const local = (value, ms = 250) =>
  new Promise((resolve) => setTimeout(() => resolve(structuredClone(value)), ms))

const REQUEST_TIMEOUT_MS = 15000

async function http(path, options = {}) {
  const { signal, ...rest } = options
  // Callers may pass their own AbortSignal (SimulatePanel does); only impose
  // the default timeout when they did not.
  let controller = null
  let timer = null
  let effectiveSignal = signal
  if (!effectiveSignal) {
    controller = new AbortController()
    effectiveSignal = controller.signal
    timer = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS)
  }
  try {
    const res = await fetch(`${BASE}${path}`, {
      headers: { 'Content-Type': 'application/json' },
      ...rest,
      signal: effectiveSignal,
    })
    if (!res.ok) {
      let body = null
      try {
        body = await res.json()
      } catch {
        // Non-JSON error body: fall through to the generic message.
      }
      const detail = describeApiError(body)
      throw new Error(
        detail
          ? `Request to ${path} failed (${res.status}): ${detail}`
          : `Request to ${path} failed (${res.status})`,
      )
    }
    return res.json()
  } catch (err) {
    if (controller?.signal.aborted) {
      throw new Error(
        `Request to ${path} timed out after ${REQUEST_TIMEOUT_MS / 1000}s`,
      )
    }
    throw err
  } finally {
    if (timer) clearTimeout(timer)
  }
}

// Which data source/account/regions the dashboard is showing.
export const getMeta = () =>
  USE_MOCK ? local(mock.meta) : http('/meta').then(adaptMeta)
export const getOverview = () =>
  USE_MOCK ? local(mock.overview) : http('/overview').then(adaptOverview)
export const getResources = () =>
  USE_MOCK ? local(mock.resources) : http('/resources').then(adaptResources)
export const getAlerts = () =>
  USE_MOCK ? local(mock.alerts) : http('/alerts').then(adaptAlerts)
export const getTraffic = () =>
  USE_MOCK ? local(mock.traffic) : http('/traffic').then(adaptTraffic)
export const getRecommendations = () =>
  USE_MOCK ? local(mock.recommendations) : http('/recommendations').then(adaptRecommendations)

// action: 'pending' | 'approved' | 'dismissed'
export const actOnRecommendation = (id, action) =>
  USE_MOCK
    ? local({ id, state: action })
    : http(`/recommendations/${id}/action`, {
        method: 'POST',
        body: JSON.stringify({ action }),
      }).then(adaptRecommendationAction)

// scenario: 'iam_breach' | 'bot_traffic' | 'resource_waste'
// Live mode only: offline sample mode renders local previews inside SimulatePanel.
// Returns the raw response body; SimulatePanel parses it for display.
export const runSimulation = (scenario, { signal } = {}) =>
  http('/simulate', {
    method: 'POST',
    body: JSON.stringify({ scenario }),
    signal,
  })

// status: 'open' | 'investigating' | 'resolved' | 'dismissed'
export const updateAlertStatus = (id, status) =>
  USE_MOCK
    ? local({ id, status })
    : http(`/alerts/${encodeURIComponent(id)}/status`, {
        method: 'POST',
        body: JSON.stringify({ status }),
      }).then((res) => {
        const item = res?.alert ?? res ?? {}
        const nextStatus = String(item.status ?? status).toLowerCase()
        const out = {
          id: String(item.alert_id ?? item.id ?? id),
          status: nextStatus,
        }
        if (res?.previous_status != null) {
          out.previousStatus = String(res.previous_status).toLowerCase()
        }
        if (res?.message != null) {
          out.message = String(res.message)
        }
        return out
      })
