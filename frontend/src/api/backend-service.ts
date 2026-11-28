import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, InspectionPackage, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}?${query}`)
  if (!response.ok) throw new Error('业务数据读取失败')
  return await response.json()
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
  values: Record<string, string | number> = {},
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action, values }),
  })
  return await response.json()
}

/** 按证据批量确认船舶检验：多选结果保存为一个检验证据批次（复检包）。 */
export async function batchConfirmInspections(inspectionIds: number[]): Promise<ActionResult> {
  const response = await request('/api/inspection/batch-confirm', {
    method: 'POST',
    body: JSON.stringify({ inspection_ids: inspectionIds }),
  })
  return await response.json()
}

export async function loadPackage(packageId: number): Promise<InspectionPackage> {
  const response = await request(`/api/inspection_package/${packageId}`)
  if (!response.ok) throw new Error('复检包读取失败')
  return await response.json()
}

export async function packageItemAction(
  packageId: number,
  itemId: number,
  action: string,
  evidenceName = '',
): Promise<ActionResult> {
  const response = await request(`/api/inspection_package/${packageId}/items/${itemId}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action, evidence_name: evidenceName }),
  })
  return await response.json()
}

export async function signPackage(packageId: number): Promise<ActionResult> {
  const response = await request(`/api/inspection_package/${packageId}/sign`, {
    method: 'POST',
    body: JSON.stringify({}),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}
