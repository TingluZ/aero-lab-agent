<!-- Estimated spend for one month against the demo's budget (admin only, GET /api/admin/costs).
     Estimates use list prices before free tiers, so they read higher than the real bill. -->
<template>
  <el-card>
    <template #header>
      <div class="head">
        <span>Costs</span>
        <el-date-picker
          v-model="month"
          type="month"
          value-format="YYYY-MM"
          placeholder="This month"
          :clearable="false"
          @change="load"
        />
      </div>
    </template>
    <p v-if="error" class="error">
      Couldn't load the cost report: {{ error }}. If the API was deployed before this page existed,
      deploy it again (docs/deploy.md, Updating).
    </p>
    <div v-if="data" v-loading="loading">
      <div class="tiles">
        <div class="tile">
          <small>Estimated spend</small>
          <b>{{ usd(data.total_usd) }}</b>
          <small>of {{ usd(data.budget_usd) }} budget</small>
        </div>
        <div class="tile">
          <small>Budget used</small>
          <b :class="{ warn: (data.budget_used ?? 0) >= 0.8 }">{{ pct(data.budget_used) }}</b>
          <small>at 100% the demo pauses (admins excepted)</small>
        </div>
        <div class="tile">
          <small>Guest accounts</small>
          <b>{{ data.guest_accounts }}</b>
          <small>one visitor may be several</small>
        </div>
      </div>

      <h4>By kind</h4>
      <el-table :data="data.by_kind" size="small">
        <el-table-column prop="kind" label="Kind" />
        <el-table-column prop="count" label="Count" align="right" />
        <el-table-column label="Cost" align="right">
          <template #default="{ row }">{{ usd(row.cost_usd) }}</template>
        </el-table-column>
      </el-table>

      <h4>By user</h4>
      <el-table :data="data.by_user" size="small">
        <el-table-column prop="name" label="Account" />
        <el-table-column prop="role" label="Role" />
        <el-table-column prop="chat" label="Messages" align="right" />
        <el-table-column prop="predictions" label="Predictions" align="right" />
        <el-table-column prop="openfoam" label="OpenFOAM" align="right" />
        <el-table-column label="Network" min-width="110">
          <template #default="{ row }">
            <span class="mono">{{ (row.networks || []).join(' ') }}</span>
          </template>
        </el-table-column>
        <el-table-column label="Cost" align="right">
          <template #default="{ row }">{{ usd(row.cost_usd) }}</template>
        </el-table-column>
        <el-table-column label="First seen" min-width="110">
          <template #default="{ row }">{{ when(row.first_seen) }}</template>
        </el-table-column>
        <el-table-column label="Last active" min-width="110">
          <template #default="{ row }">{{ when(row.last_seen) }}</template>
        </el-table-column>
      </el-table>
      <p class="note">
        First seen and last active: the first and last start, message, prediction or run this month,
        in your time zone. Opening the page without doing anything isn't counted here; Vercel
        Analytics counts those visits. Network: the start of a daily-salted hash of the visitor's
        address, never the address itself. Guests with the same value on the same day came from the
        same network.
      </p>

      <h4>By day</h4>
      <el-table :data="data.by_day" size="small">
        <el-table-column prop="day" label="Day (UTC)" />
        <el-table-column prop="chat" label="Messages" align="right" />
        <el-table-column prop="guest_accounts" label="Guest accounts" align="right" />
        <el-table-column label="Cost" align="right">
          <template #default="{ row }">{{ usd(row.cost_usd) }}</template>
        </el-table-column>
      </el-table>

      <p class="note">
        Rates: {{ usd(data.rates.llm_input_per_m) }} / {{ usd(data.rates.llm_output_per_m) }} per
        million input / output tokens, {{ usd(data.rates.compute_per_s * 3600) }} per API hour,
        {{ usd(data.rates.openfoam_run) }} per OpenFOAM run. List prices before free tiers.
      </p>
    </div>
  </el-card>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { getCostsApi } from '@/api/admin'
import { when } from '@/utils/when'

const month = ref(null)
const data = ref(null)
const loading = ref(false)
const error = ref('')

const usd = (v) => (v == null ? '–' : v < 0.01 && v > 0 ? `$${v.toFixed(4)}` : `$${v.toFixed(2)}`)
const pct = (v) => (v == null ? '–' : `${(v * 100).toFixed(1)} %`)

async function load() {
  loading.value = true
  error.value = ''
  try {
    const res = await getCostsApi(month.value)
    if (res.code === 200) data.value = res.data
    else error.value = res.message || `error ${res.code}`
  } catch (err) {
    const status = err?.response?.status
    error.value =
      status === 404 ? 'the API has no /api/admin/costs (404)' : err?.message || 'no answer'
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
}
.head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 16px;
  font-weight: bold;
}
.tiles {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px;
  margin-bottom: 8px;
}
.tile {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 12px 14px;
  border: 1px solid var(--line-2);
  border-radius: 6px;
}
.tile b {
  font-size: 22px;
  font-variant-numeric: tabular-nums;
}
.tile b.warn {
  color: var(--warn, #e0a030);
}
.tile small {
  color: var(--text-3);
}
h4 {
  margin: 18px 0 6px;
}
.error {
  color: var(--warn, #e0a030);
  font-size: 13px;
}
.note {
  margin-top: 14px;
  font-size: 12px;
  color: var(--text-3);
}
</style>
