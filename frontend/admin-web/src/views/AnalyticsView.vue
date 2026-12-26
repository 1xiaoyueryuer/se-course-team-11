<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { getReport, type Report, type Status } from '@/api/analytics'
import { toApiError } from '@/api/client'

const statusLabels: Record<Status, string> = {
  pending: '待受理',
  processing: '处理中',
  supervising: '督办中',
  closed: '已办结',
  cancelled: '已取消',
}
const ratingLabels = ['不满意', '一般', '满意', '很不错', '非常满意']
const intervals = { day: '日', month: '月', year: '年' }
const range = ref(recentDays(30))
const report = ref<Report>()
const loading = ref(false)
const error = ref('')
const ratingKind = ref<'ratings' | 'follow_ups'>('ratings')
const scores = computed(() => report.value?.[ratingKind.value])
const groups = computed(() => [
  { name: '单位分布', items: report.value?.by_unit ?? [] },
  { name: '主题分布', items: report.value?.by_topic ?? [] },
])
const peak = computed(() => Math.max(1, ...(report.value?.trend.items.map(item => item.count) ?? [])))

function recentDays(days: number): [string, string] {
  const today = new Date(Date.now() + 8 * 3600_000)
  const end = today.toISOString().slice(0, 10)
  today.setUTCDate(today.getUTCDate() - days + 1)
  return [today.toISOString().slice(0, 10), end]
}

function selectDays(days: number) {
  range.value = recentDays(days)
  void load()
}

function percent(value: number | null): string {
  return value === null ? '无数据' : value.toLocaleString('zh-CN') + '%'
}

function share(count: number, total: number): string {
  return total ? (count / total * 100).toFixed(1) + '%' : '0%'
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    report.value = await getReport(...range.value)
    ratingKind.value = report.value.ratings.count || !report.value.follow_ups.count
      ? 'ratings' : 'follow_ups'
  } catch (cause) {
    report.value = undefined
    error.value = toApiError(cause).message
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<template>
  <section class="report" aria-label="统计报表" :aria-busy="loading">
    <div class="heading">
      <div>
        <h1>统计报表</h1>
        <p>全校咨询 · 北京时间，含起止日</p>
      </div>
      <div class="filters">
        <el-button-group>
          <el-button v-for="days in [7, 30]" :key="days" :disabled="loading"
            :type="range.join() === recentDays(days).join() ? 'primary' : 'default'"
            @click="selectDays(days)">近 {{ days }} 天</el-button>
        </el-button-group>
        <el-date-picker v-model="range" type="daterange" value-format="YYYY-MM-DD"
          range-separator="至" start-placeholder="开始日期" end-placeholder="结束日期"
          :clearable="false" :disabled="loading" :editable="false" @change="load" />
        <el-button :loading="loading" @click="load">刷新</el-button>
      </div>
    </div>

    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false">
      <el-button link type="primary" @click="load">重新加载</el-button>
    </el-alert>
    <el-skeleton v-else-if="loading" :rows="8" animated class="page-card" />
    <template v-else-if="report">
      <div class="metrics">
        <article>
          <h2>咨询总量</h2>
          <strong class="primary">{{ report.total.toLocaleString() }}</strong>
          <p>期间提交 · 当前已办结 {{ report.statuses.closed }} 件</p>
        </article>
        <article>
          <h2>按期办结率</h2>
          <strong>{{ percent(report.on_time_rate) }}</strong>
          <p>按期首次回复 {{ report.on_time }} 件 / 期间办结 {{ report.closed }} 件</p>
          <p v-if="report.missing_deadline" class="warning">
            {{ report.missing_deadline }} 件缺少首回复时间或时限
          </p>
        </article>
        <article>
          <h2>平均办理时长</h2>
          <strong>{{ report.average_hours ?? '无数据' }}<small v-if="report.average_hours !== null"> 小时</small></strong>
          <p>期间办结 · 从提交到办结</p>
        </article>
        <article>
          <h2>满意率</h2>
          <strong>{{ percent(report.ratings.satisfaction_rate) }}</strong>
          <p>初评 {{ report.ratings.count }} 条 · 满意及以上占比</p>
        </article>
      </div>
      <div class="supervision">
        <span>超时单量 <b>{{ report.supervision.overdue_count ?? '—' }}</b></span>
        <span>督办次数 <b>{{ report.supervision.supervision_count ?? '—' }}</b></span>
        <span v-if="report.supervision.status === 'not_ready'">待接入自动督办记录</span>
        <span v-else>按督办记录创建时间统计，超时单量按咨询去重</span>
      </div>

      <el-empty v-if="report.no_data" class="page-card" description="所选日期内暂无提交、办结或评价记录" />
      <template v-else>
        <div class="charts">
          <article class="trend">
            <div class="row">
              <h2>咨询提交趋势</h2>
              <span>按{{ intervals[report.trend.interval] }}统计 · 件</span>
            </div>
            <template v-if="report.total">
              <div class="plot" aria-label="按时间统计的提交量">
                <span class="limit">{{ peak }}</span>
                <span class="zero">0</span>
                <el-tooltip v-for="item in report.trend.items" :key="item.period"
                  :content="item.period + ' · ' + item.count + ' 件'" placement="top">
                  <div class="column" tabindex="0" :aria-label="item.period + '，' + item.count + ' 件'">
                    <div class="bar" :style="{ height: share(item.count, peak) }"></div>
                  </div>
                </el-tooltip>
              </div>
              <div class="axis">
                <span>{{ report.from }}</span>
                <span v-if="report.from !== report.to">{{ report.to }}</span>
              </div>
            </template>
            <p v-else class="empty">期间暂无提交</p>
          </article>
          <article>
            <div class="row"><h2>当前状态分布</h2><span>期间提交</span></div>
            <div class="breakdown">
              <div v-for="(label, key) in statusLabels" :key="key" class="entry">
                <span>{{ label }}</span>
                <div class="track"><i :class="key" :style="{ width: share(report.statuses[key], report.total) }"></i></div>
                <b>{{ report.statuses[key] }}</b>
              </div>
            </div>
          </article>
        </div>
        <div class="details">
          <article v-for="group in groups" :key="group.name">
            <div class="row"><h2>{{ group.name }}</h2><span>期间提交 · 件</span></div>
            <div v-if="group.items.length" class="breakdown ranked">
              <div v-for="item in group.items" :key="item.id">
                <div class="row">
                  <span>{{ item.name }}</span>
                  <b>{{ item.count }} <small>{{ share(item.count, report.total) }}</small></b>
                </div>
                <div class="track"><i :style="{ width: share(item.count, report.total) }"></i></div>
              </div>
            </div>
            <p v-else class="empty">期间暂无提交</p>
          </article>
          <article v-if="scores">
            <div class="row">
              <h2>评价分布</h2>
              <el-radio-group v-model="ratingKind" size="small" aria-label="评价类型">
                <el-radio-button value="ratings">初评</el-radio-button>
                <el-radio-button value="follow_ups">追评</el-radio-button>
              </el-radio-group>
            </div>
            <p>期间评价 {{ scores.count }} 条，含非公开评分
              <template v-if="ratingKind === 'ratings' && report.ratings.average !== null">
                · 均分 {{ report.ratings.average }} / 5
              </template>
            </p>
            <div v-if="scores.count" class="breakdown">
              <div v-for="(count, i) in scores.distribution" :key="i" class="entry">
                <span>{{ ratingLabels[i] }}</span>
                <div class="track"><i class="rating" :style="{ width: share(count, scores.count) }"></i></div>
                <b>{{ count }}</b>
              </div>
            </div>
            <p v-else class="empty">暂无{{ ratingKind === 'ratings' ? '初评' : '追评' }}数据</p>
          </article>
        </div>
      </template>
    </template>
  </section>
</template>

<style scoped>
.report {
  max-width: 1480px;
  margin: 0 auto;
  color: #243650;
  font-variant-numeric: tabular-nums;
}
.heading, .filters, .row, .supervision {
  display: flex;
  align-items: center;
  gap: 12px;
}
.heading, .row { justify-content: space-between; }
.heading { margin: 4px 0 20px; flex-wrap: wrap; }
.filters { flex-wrap: wrap; max-width: 100%; gap: 8px; }
.filters :deep(.el-date-editor) { width: 278px; max-width: 100%; flex-grow: 0; }
h1, h2, p { margin: 0; }
h1 { font-size: 23px; }
h2 { font-size: 16px; font-weight: 600; }
p, .row > span, .axis, .supervision, .plot {
  font-size: 13px;
  color: #63748b;
}
p { margin-top: 6px; line-height: 1.6; }
.metrics, .charts, .details { display: grid; gap: 16px; }
.metrics { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.charts { grid-template-columns: minmax(0, 1.7fr) minmax(290px, 1fr); }
.details { margin-top: 16px; grid-template-columns: repeat(3, minmax(0, 1fr)); }
article, .supervision {
  background: white;
  padding: 18px 20px;
  border: 1px solid #e3e9f1;
  border-radius: 10px;
}
.metrics h2 { font-size: 14px; color: #53637b; font-weight: 500; }
.metrics strong { display: block; font-size: 29px; margin-top: 8px; }
.metrics small { font-size: 14px; font-weight: 500; }
.primary { color: #226bc4; }
.warning { color: #a45a0d; }
.supervision { flex-wrap: wrap; margin: 12px 0 16px; padding: 10px 20px; gap: 6px 24px; }
.supervision b { margin-left: 6px; color: #354864; }
.plot {
  height: 148px;
  display: flex;
  align-items: end;
  position: relative;
  margin: 26px 4px 0 36px;
  background: repeating-linear-gradient(to bottom, #e8edf4 0 1px, transparent 1px 25%);
  border-bottom: 1px solid #d8e1ec;
}
.limit, .zero { position: absolute; right: calc(100% + 8px); }
.limit { top: -8px; }
.zero { bottom: -8px; }
.column { display: flex; justify-content: center; align-items: end; flex: 1; min-width: 0; height: 100%; }
.column:hover, .column:focus-visible { background: #ebf4ff; }
.bar { width: 68%; max-width: 36px; background: #448aea; border-radius: 4px 4px 0 0; }
.column:hover .bar { background: #226bc4; }
.axis { display: flex; justify-content: space-between; margin: 8px 0 0 36px; }
.breakdown { display: grid; gap: 17px; margin-top: 20px; font-size: 14px; }
.entry { display: grid; grid-template-columns: 60px 1fr minmax(30px, auto); align-items: center; gap: 10px; }
.entry b { text-align: right; }
.track { height: 7px; background: #edf1f7; border-radius: 5px; }
.track i { display: block; height: 100%; background: #488ae1; border-radius: inherit; }
.track .pending { background: #e2a33c; }
.track .supervising { background: #db6868; }
.track .closed, .track .rating { background: #23a18b; }
.track .cancelled { background: #95a6bc; }
.ranked { max-height: 218px; overflow-y: auto; padding-right: 4px; }
.ranked .row { margin-bottom: 7px; }
.ranked span { color: #384a63; overflow-wrap: anywhere; }
.ranked b { white-space: nowrap; }
.ranked small { display: inline-block; width: 58px; text-align: right; font-weight: 400; color: #63748b; }
.empty { padding: 48px 0; text-align: center; }
@media (max-width: 960px) {
  .metrics, .details { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .details article:last-child { grid-column: 1 / -1; }
}
@media (max-width: 700px) {
  .details, .charts { grid-template-columns: minmax(0, 1fr); }
  .metrics, .charts, .details { gap: 10px; }
  article { padding: 14px; }
  .metrics strong { font-size: 23px; }
  .filters :deep(.el-date-editor) { order: 1; width: 100%; }
}
</style>
