/** 分户到达与搬迁缺口交班台接口封装。 */
import { request } from './client'

export type DeskData = Record<string, any>

async function getJson<T = DeskData>(path: string): Promise<T> {
  const response = await request(path)
  if (!response.ok) {
    let detail = `接口返回 ${response.status}`
    try {
      const body = await response.json()
      detail = body?.detail || body?.message || detail
    } catch {
      /* 非 JSON 错误体 */
    }
    throw new Error(detail)
  }
  return (await response.json()) as T
}

async function postJson<T = DeskData>(path: string, body: Record<string, unknown>): Promise<T> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
  const payload = (await response.json().catch(() => ({}))) as T & { message?: string }
  if (!response.ok) {
    throw new Error((payload as any)?.detail || payload?.message || `操作失败（${response.status}）`)
  }
  return payload
}

const qs = (params: Record<string, string | undefined>) =>
  new URLSearchParams(
    Object.entries(params).filter(
      (entry): entry is [string, string] => entry[1] !== undefined && entry[1] !== '',
    ),
  ).toString()

export const deskApi = {
  overview: (hazardPoint = 'HP-25002') =>
    getJson(`/api/relocation-desk/overview?${qs({ hazard_point: hazardPoint })}`),
  batches: (hazardPoint?: string) =>
    getJson(`/api/relocation-desk/batches?${qs({ hazard_point: hazardPoint })}`),
  batchArrivals: (batchCode: string) =>
    getJson(`/api/relocation-desk/batches/${encodeURIComponent(batchCode)}/arrivals`),
  families: (params: { hazard_point?: string; batch?: string; category?: string } = {}) =>
    getJson(`/api/relocation-desk/families?${qs(params)}`),
  gapRoster: (params: { hazard_point?: string; batch?: string; handover?: string } = {}) =>
    getJson(`/api/relocation-desk/gap-roster?${qs(params)}`),
  familyLink: (familyCode: string) =>
    getJson(`/api/relocation-desk/families/${encodeURIComponent(familyCode)}/link`),
  transfer: (body: Record<string, unknown>) =>
    postJson('/api/relocation-desk/transfers', body),
  signArrival: (familyCode: string, body: Record<string, unknown>) =>
    postJson(`/api/relocation-desk/families/${encodeURIComponent(familyCode)}/sign-arrival`, body),
  handover: (code: string) =>
    getJson(`/api/relocation-desk/handovers/${encodeURIComponent(code)}`),
  completeHandover: (code: string, body: Record<string, unknown>) =>
    postJson(`/api/relocation-desk/handovers/${encodeURIComponent(code)}/complete`, body),
  recheck: (code: string) =>
    getJson(`/api/relocation-desk/handovers/${encodeURIComponent(code)}/recheck`),
  reconcile: (hazardPoint = 'HP-25002', handover = 'SH-824') =>
    getJson(`/api/relocation-desk/reconcile?${qs({ hazard_point: hazardPoint, handover })}`),
}
