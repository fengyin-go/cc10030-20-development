/** 纯前端数据层的公共类型：与全栈版后端返回的结构保持一致，换回后端时页面不用改。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
  entry?: Record<string, unknown>
}

/** 复检包分项：每条对应一次多选的船舶检验，保留独立收件事实。 */
export type PackageItem = {
  item_id: number
  inspection_id: number
  检验类型: string
  检验机构: string
  收件状态: string
  证据名称: string
  收件记录: { 动作: string; 证据名称: string; 时间: string; 备注: string }[]
  consumed_by: number | null
}

/** 检验证据批次（复检包）。 */
export type InspectionPackage = EntryRow & {
  批次编号: string
  船舶编号: string
  批次状态: string
  经办人员: string
  建立日期: string
  签名时间: string
  items: PackageItem[]
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
