<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button v-if="isInspection" class="btn primary" data-testid="open-batch" type="button" @click="openBatchPanel">
          按证据批量确认（{{ selectedIds.length }} 项）
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <!-- 船舶检验：复检包入口与多选批量受理 -->
    <div v-if="isInspection" class="batch-bar" data-testid="batch-bar">
      <div class="batch-info">
        <label class="batch-check">
          <input v-model="selectAll" type="checkbox" data-testid="select-all" @change="toggleSelectAll" />
          全选本页
        </label>
        <span class="batch-tip">勾选同船的复检分项后批量确认，系统保存多选结果并生成一只复检包</span>
      </div>
      <div class="page-actions">
        <RouterLink class="btn" to="/inspection_package">打开复检包工作台</RouterLink>
        <button
          class="btn primary"
          data-testid="submit-batch"
          type="button"
          :disabled="!selectedIds.length || batching"
          @click="submitBatch"
        >
          {{ batching ? '受理中…' : `批量确认所选 ${selectedIds.length} 项` }}
        </button>
      </div>
    </div>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <table class="data-table">
      <thead>
        <tr>
          <th v-if="isInspection" class="col-check">多选</th>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th v-if="isMaintenance">关联批次/凭据</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-if="isInspection" class="col-check">
            <input
              :checked="selectedIds.includes(Number(row.id))"
              type="checkbox"
              :data-testid="`pick-${row.id}`"
              @change="toggleRow(Number(row.id))"
            />
          </td>
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td v-if="isMaintenance" class="evidence-cell">
            <template v-if="row['核验凭据']">
              <strong>凭据：</strong>{{ row['核验凭据'] }}
            </template>
            <template v-else-if="row['关联批次']">
              <strong>批次：</strong>{{ row['关联批次'] }} / {{ row['关联分项'] }}
            </template>
            <template v-else>—</template>
            <p v-if="row['核验说明']" class="evidence-note">{{ row['核验说明'] }}</p>
          </td>
          <td class="row-actions">
            <button
              v-for="action in availableActions(row)"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="tableColspan" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" required />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 保养申请验收：选择检验证据批次与复检分项 -->
    <div v-if="showApply" class="modal-backdrop" data-testid="apply-modal">
      <form class="modal" @submit.prevent="submitApply">
        <h3>申请验收 · 保养记录 {{ applyTarget?.id }}</h3>
        <p class="page-desc">
          保养核验必须关联检验证据批次；仅同船且分项已取得收件事实（已收件/新件已收件）的项目可申请。
        </p>
        <label class="create-field">
          <span>检验证据批次（复检包）</span>
          <select v-model="applyForm.packageId" data-testid="apply-package" required @change="onPackageChange">
            <option value="" disabled>请选择复检包</option>
            <option v-for="pkg in packageOptions" :key="pkg.id" :value="String(pkg.id)">
              {{ pkg['批次编号'] }} · {{ pkg['船舶编号'] }} · {{ pkg['批次状态'] }}
            </option>
          </select>
        </label>
        <label class="create-field">
          <span>复检分项</span>
          <select v-model="applyForm.itemId" data-testid="apply-item" required>
            <option value="" disabled>请选择分项</option>
            <option v-for="item in itemOptions" :key="item.item_id" :value="String(item.item_id)">
              {{ item['检验类型'] }} · {{ item['收件状态'] }} · {{ item['证据名称'] || '证据未命名' }}
            </option>
          </select>
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showApply = false">取消</button>
          <button class="btn primary" data-testid="submit-apply" type="submit" :disabled="applying">
            {{ applying ? '提交中…' : '提交验收申请' }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  batchConfirmInspections,
  createEntry,
  downloadEntries,
  listEntries,
  loadPackage,
  moduleMeta,
  runAction as applyAction,
} from '@/api/backend-service'
import type { EntryRow, InspectionPackage, PackageItem } from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})

const isInspection = props.moduleKey === 'inspection'
const isMaintenance = props.moduleKey === 'maintenance'
const selectedIds = ref<number[]>([])
const selectAll = ref(false)
const batching = ref(false)

// 保养申请验收弹窗状态
const showApply = ref(false)
const applying = ref(false)
const applyTarget = ref<EntryRow | null>(null)
const applyForm = ref<{ packageId: string; itemId: string }>({ packageId: '', itemId: '' })
const packageOptions = ref<InspectionPackage[]>([])
const currentPackage = ref<InspectionPackage | null>(null)

const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === meta.statuses[meta.statuses.length - 1]).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)
const tableColspan = computed(() => meta.fields.length + 2 + (isInspection ? 1 : 0) + (isMaintenance ? 1 : 0))
const itemOptions = computed<PackageItem[]>(() => currentPackage.value?.items ?? [])

function availableActions(row: EntryRow): string[] {
  if (!isMaintenance) return meta.actions
  // 已核验/已逾期记录只保留核对原件等追溯动作，避免重复核验
  if (String(row.status) === '已核验' || String(row.status) === '已逾期') {
    return meta.actions.filter((action) => ['核对原件', '调整周期', '标记逾期'].includes(action))
  }
  if (String(row.status) === '待核验') {
    return meta.actions.filter((action) => ['核验保养', '调整周期', '标记逾期'].includes(action))
  }
  return meta.actions.filter((action) => ['申请验收', '调整周期', '标记逾期'].includes(action))
}

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

function toggleRow(id: number) {
  if (selectedIds.value.includes(id)) {
    selectedIds.value = selectedIds.value.filter((value) => value !== id)
  } else {
    selectedIds.value = [...selectedIds.value, id]
  }
  selectAll.value = rows.value.length > 0 && rows.value.every((row) => selectedIds.value.includes(Number(row.id)))
}

function toggleSelectAll() {
  selectedIds.value = selectAll.value ? rows.value.map((row) => Number(row.id)) : []
}

function openBatchPanel() {
  errorMessage.value = ''
  if (!selectedIds.value.length) {
    errorMessage.value = '请先勾选需要按证据批量确认的检验记录'
  }
}

async function submitBatch() {
  if (!selectedIds.value.length) return
  batching.value = true
  errorMessage.value = ''
  try {
    const result = await batchConfirmInspections(selectedIds.value)
    if (!result.ok) throw new Error(result.message)
    const packageEntry = result.entry as InspectionPackage | undefined
    errorMessage.value = ''
    selectedIds.value = []
    selectAll.value = false
    await reload()
    window.alert(`${result.message}${packageEntry ? `（复检包编号：${packageEntry['批次编号']}）` : ''}`)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '批量确认失败'
  } finally {
    batching.value = false
  }
}

async function openApply(row: EntryRow) {
  applyTarget.value = row
  applyForm.value = { packageId: '', itemId: '' }
  currentPackage.value = null
  errorMessage.value = ''
  try {
    const payload = await listEntries('inspection_package', {})
    packageOptions.value = payload.items as unknown as InspectionPackage[]
    if (!packageOptions.value.length) errorMessage.value = '当前还没有复检包，请先在船舶检验中批量确认'
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '复检包列表读取失败'
  }
  showApply.value = true
}

async function onPackageChange() {
  applyForm.value.itemId = ''
  if (!applyForm.value.packageId) return
  currentPackage.value = await loadPackage(Number(applyForm.value.packageId))
}

async function submitApply() {
  if (!applyTarget.value) return
  applying.value = true
  errorMessage.value = ''
  try {
    const result = await applyAction(
      meta.key,
      Number(applyTarget.value.id),
      '申请验收',
      {
        evidence_package_id: Number(applyForm.value.packageId),
        evidence_item_id: Number(applyForm.value.itemId),
      },
    )
    if (!result.ok) throw new Error(result.message)
    showApply.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '验收申请失败'
  } finally {
    applying.value = false
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  try {
    if (isMaintenance && action === '申请验收') {
      await openApply(row)
      return
    }
    const result = await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

async function reload() {
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    rows.value = payload.items
    total.value = payload.total
    selectAll.value = false
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>
