<template>
  <el-row :gutter="16">
    <!-- Study list -->
    <el-col :span="7">
      <el-card shadow="never">
        <template #header>
          <div style="display: flex; justify-content: space-between; align-items: center">
            <span>Studies</span>
            <el-button size="small" type="primary" @click="showNewStudy = true">New</el-button>
          </div>
        </template>
        <el-empty v-if="!studies.length" description="No studies yet" :image-size="60" />
        <el-menu v-else :default-active="String(selectedId)" @select="selectStudy">
          <el-menu-item v-for="s in studies" :key="s.id" :index="String(s.id)">
            {{ s.name }}
          </el-menu-item>
        </el-menu>
      </el-card>
    </el-col>

    <!-- Cases of the selected study -->
    <el-col :span="17">
      <el-card shadow="never" v-if="selectedId">
        <template #header>Cases</template>
        <el-form :model="caseForm" inline @submit.prevent="addCase">
          <el-form-item label="Airfoil">
            <el-input v-model="caseForm.airfoil" placeholder="NACA 2412" style="width: 130px" />
          </el-form-item>
          <el-form-item label="Angle (deg)">
            <el-input-number v-model="caseForm.aoa_deg" :step="1" :min="-90" :max="90" />
          </el-form-item>
          <el-form-item label="Speed (m/s)">
            <el-input-number v-model="caseForm.u_inf" :step="5" :min="1" :max="340" />
          </el-form-item>
          <el-form-item>
            <el-button type="primary" native-type="submit" :loading="adding">Predict</el-button>
          </el-form-item>
        </el-form>

        <el-table :data="rows" stripe style="width: 100%">
          <el-table-column prop="airfoil" label="Airfoil" width="110" />
          <el-table-column prop="aoa_deg" label="Angle (deg)" width="100" />
          <el-table-column prop="u_inf" label="Speed (m/s)" width="100" />
          <el-table-column label="Cl" width="80">
            <template #default="{ row }">{{ fmt(row.latest?.cl, 3) }}</template>
          </el-table-column>
          <el-table-column label="Cd" width="90">
            <template #default="{ row }">{{ fmt(row.latest?.cd, 4) }}</template>
          </el-table-column>
          <el-table-column label="L/D" width="80">
            <template #default="{ row }">{{ fmt(row.latest?.l_over_d, 1) }}</template>
          </el-table-column>
          <el-table-column label="Source" width="120">
            <template #default="{ row }">
              <el-tag size="small" type="info">{{ row.latest?.source }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="Trust">
            <template #default="{ row }">
              <el-tooltip
                v-if="!row.trust.in_envelope"
                :content="row.trust.reasons.join('; ')"
                placement="top"
              >
                <el-tag size="small" type="warning">outside training range</el-tag>
              </el-tooltip>
              <el-tag v-else size="small" type="success">in range</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="Status" width="120">
            <template #default="{ row }">{{ row.status }}</template>
          </el-table-column>
          <el-table-column width="110">
            <template #default="{ row }">
              <el-button
                size="small"
                :disabled="row.status === 'verifying'"
                @click="verify(row)"
                >Verify CFD</el-button
              >
            </template>
          </el-table-column>
        </el-table>
        <p style="color: #999; font-size: 12px">
          Predictions currently come from a thin-airfoil-theory placeholder, not the GNN. It ignores
          stall and pressure drag.
        </p>
      </el-card>
      <el-empty v-else description="Pick or create a study" />
    </el-col>
  </el-row>

  <el-dialog v-model="showNewStudy" title="New study" width="420px">
    <el-form :model="studyForm" label-width="90px">
      <el-form-item label="Name"><el-input v-model="studyForm.name" /></el-form-item>
      <el-form-item label="Description">
        <el-input v-model="studyForm.description" type="textarea" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="showNewStudy = false">Cancel</el-button>
      <el-button type="primary" @click="addStudy">Create</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  createCaseApi,
  createStudyApi,
  listCasesApi,
  listStudiesApi,
  verifyCaseApi
} from '@/api/studies'

const studies = ref([])
const selectedId = ref(null)
const cases = ref([])
const adding = ref(false)
const showNewStudy = ref(false)
const studyForm = reactive({ name: '', description: '' })
const caseForm = reactive({ airfoil: 'NACA 2412', aoa_deg: 4, u_inf: 50 })

// newest result per case (the solver's, once it exists, comes after the surrogate's)
const rows = computed(() => cases.value.map((c) => ({ ...c, latest: c.results.at(-1) })))
const fmt = (v, digits) => (v == null ? '' : Number(v).toFixed(digits))

async function loadStudies() {
  const res = await listStudiesApi()
  if (res.code === 200) studies.value = res.data
}

async function selectStudy(id) {
  selectedId.value = Number(id)
  const res = await listCasesApi(selectedId.value)
  if (res.code === 200) cases.value = res.data
}

async function addStudy() {
  const res = await createStudyApi(studyForm)
  if (res.code !== 200) return
  showNewStudy.value = false
  studyForm.name = ''
  studyForm.description = ''
  await loadStudies()
  await selectStudy(res.data.id)
}

async function addCase() {
  adding.value = true
  try {
    const res = await createCaseApi(selectedId.value, caseForm)
    if (res.code === 200) cases.value.push(res.data)
  } finally {
    adding.value = false
  }
}

async function verify(row) {
  const res = await verifyCaseApi(row.id)
  if (res.code === 200) {
    ElMessage.success('Solver run queued')
    await selectStudy(selectedId.value)
  }
}

onMounted(loadStudies)
</script>
