<template>
  <section class="page" data-module="inspection_package">
    <header class="page-head">
      <div>
        <h2>检验证据批次（复检包）工作台</h2>
        <p class="page-desc">
          码头把同船多选的复检项目收入一只复检包，经办人逐条核对物料原件：先到先收、迟到旧证标等新件、补报后签新件；
          全部分项取得收件事实后才出具正式签名。
        </p>
      </div>
      <div class="page-actions">
        <RouterLink class="btn" to="/inspection">返回船舶检验</RouterLink>
        <button class="btn" type="button" @click="reload">刷新收件进度</button>
      </div>
    </header>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">复检包总数</span>
        <strong class="stat-value">{{ packages.length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">处理中（含待新件）</span>
        <strong class="stat-value">{{ processingCount }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">已出具正式签名</span>
        <strong class="stat-value">{{ signedCount }}</strong>
      </article>
    </div>

    <p v-if="errorMessage" class="error-text">{{ errorMessage }}</p>

    <div v-for="pkg in packages" :key="pkg.id" class="package-card" :data-testid="`package-${pkg.id}`">
      <header class="package-head">
        <div>
          <strong>{{ pkg['批次编号'] }}</strong>
          <span class="package-meta">船舶 {{ pkg['船舶编号'] }} · 建立 {{ pkg['建立日期'] }} · 经办 {{ pkg['经办人员'] }}</span>
        </div>
        <div class="page-actions">
          <span class="status-badge" :data-status="pkg['批次状态']">{{ pkg['批次状态'] }}</span>
          <button
            class="btn primary"
            type="button"
            :data-testid="`sign-${pkg.id}`"
            :disabled="pkg['批次状态'] === '已签名' || hasWaitingItem(pkg)"
            @click="submitSign(pkg)"
          >
            出具正式签名
          </button>
        </div>
      </header>
      <p v-if="pkg.签名时间" class="page-desc">正式签名时间：{{ pkg.签名时间 }}</p>
      <p v-else-if="hasWaitingItem(pkg)" class="error-text">
        尚有分项未取得收件事实（{{ waitingItems(pkg) }}），复检包保留各自收件事实、暂不能签名
      </p>

      <table class="data-table">
        <thead>
          <tr>
            <th>分项</th>
            <th>检验类型</th>
            <th>检验机构</th>
            <th>收件状态</th>
            <th>证据名称</th>
            <th>核验资格</th>
            <th>收件操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in pkg.items" :key="item.item_id" :data-testid="`item-${pkg.id}-${item.item_id}`">
            <td>#{{ item.item_id }}</td>
            <td>{{ item['检验类型'] }}</td>
            <td>{{ item['检验机构'] }}</td>
            <td>
              <span class="status-badge" :data-status="item['收件状态']">{{ item['收件状态'] }}</span>
            </td>
            <td>{{ item['证据名称'] || '—' }}</td>
            <td>
              <span v-if="item.consumed_by" class="evidence-note">已用于保养记录 {{ item.consumed_by }}（资格已消费）</span>
              <span v-else-if="isReceived(item)" class="evidence-note">可赋予一次保养核验资格</span>
              <span v-else class="error-text">无资格（新证明未核查）</span>
            </td>
            <td class="row-actions">
              <button
                v-if="item['收件状态'] === '待收件'"
                class="link"
                type="button"
                :data-testid="`receive-${pkg.id}-${item.item_id}`"
                @click="submitItemAction(pkg, item, '接收原件')"
              >
                接收原件
              </button>
              <button
                v-if="item['收件状态'] === '待收件'"
                class="link"
                type="button"
                :data-testid="`wait-${pkg.id}-${item.item_id}`"
                @click="submitItemAction(pkg, item, '标记等新件')"
              >
                标记等新件
              </button>
              <button
                v-if="item['收件状态'] === '待新件'"
                class="link"
                type="button"
                :data-testid="`new-${pkg.id}-${item.item_id}`"
                @click="submitNewProof(pkg, item)"
              >
                签收新件
              </button>
              <span v-if="isReceived(item)" class="evidence-note">收件事实已保留</span>
            </td>
          </tr>
        </tbody>
      </table>

      <details class="receipt-log">
        <summary>查看收件事实流水</summary>
        <ul v-for="item in pkg.items" :key="item.item_id">
          <li v-for="(record, index) in item['收件记录']" :key="index">
            {{ item['检验类型'] }} · {{ record['时间'] }} · {{ record['动作'] }} ·
            {{ record['证据名称'] || '证据未命名' }}<span v-if="record['备注']">（{{ record['备注'] }}）</span>
          </li>
        </ul>
      </details>
    </div>

    <p v-if="!packages.length" class="empty-state">暂无复检包，请先在船舶检验中按证据批量确认。</p>

    <footer class="page-foot">
      <RouterLink class="link" to="/maintenance">前往船舶保养申请验收</RouterLink>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { listEntries, packageItemAction, signPackage } from '@/api/backend-service'
import type { InspectionPackage, PackageItem } from '@/data/types'

const packages = ref<InspectionPackage[]>([])
const errorMessage = ref('')

const processingCount = computed(
  () => packages.value.filter((pkg) => ['待收件', '处理中', '待签名'].includes(pkg['批次状态'])).length,
)
const signedCount = computed(() => packages.value.filter((pkg) => pkg['批次状态'] === '已签名').length)

function isReceived(item: PackageItem): boolean {
  return item['收件状态'] === '已收件' || item['收件状态'] === '新件已收件'
}

function hasWaitingItem(pkg: InspectionPackage): boolean {
  return pkg.items.some((item) => !isReceived(item))
}

function waitingItems(pkg: InspectionPackage): string {
  return pkg.items.filter((item) => !isReceived(item)).map((item) => item['检验类型']).join('、')
}

async function submitItemAction(pkg: InspectionPackage, item: PackageItem, action: string) {
  errorMessage.value = ''
  const result = await packageItemAction(Number(pkg.id), item.item_id, action)
  if (!result.ok) {
    errorMessage.value = result.message
    return
  }
  await reload()
}

async function submitNewProof(pkg: InspectionPackage, item: PackageItem) {
  errorMessage.value = ''
  const evidenceName = window.prompt(`请输入「${item['检验类型']}」补报新证明的文件名称`, `${item['检验类型']}-新证明.pdf`)
  if (evidenceName === null) return
  const result = await packageItemAction(Number(pkg.id), item.item_id, '签收新件', evidenceName)
  if (!result.ok) {
    errorMessage.value = result.message
    return
  }
  await reload()
}

async function submitSign(pkg: InspectionPackage) {
  errorMessage.value = ''
  const result = await signPackage(Number(pkg.id))
  if (!result.ok) {
    errorMessage.value = result.message
    return
  }
  await reload()
}

async function reload() {
  errorMessage.value = ''
  try {
    const payload = await listEntries('inspection_package', {})
    packages.value = payload.items as unknown as InspectionPackage[]
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '复检包读取失败'
  }
}

onMounted(reload)
</script>
