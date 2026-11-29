<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { settingsApi } from '../api'
import type { ModelProfile, ModelProfilePayload, ModelProviderPreset } from '../types'
import ThemeSettings from '../components/ThemeSettings.vue'
import '../styles/pages/settings.css'

const loading = ref(true)
const saving = ref(false)
const testing = ref(false)
const dialogVisible = ref(false)
const dialogSaving = ref(false)
const editingId = ref('')
const busyId = ref('')
const profiles = ref<ModelProfile[]>([])
const activeId = ref('')
const presets = ref<ModelProviderPreset[]>([])

const retrieval = reactive({
  embedding_provider: 'hash',
  embedding_model: '',
  retrieval_top_k: 5,
  retrieval_score_threshold: 0.15,
})

const profileForm = reactive<ModelProfilePayload>({
  name: '',
  provider_preset: 'custom',
  llm_provider: 'openai_compat',
  llm_base_url: '',
  llm_model: '',
  llm_api_key: '',
  llm_temperature: 0.2,
  llm_timeout: 60,
  activate: true,
})

async function load() {
  loading.value = true
  try {
    const s = await settingsApi.getModel()
    retrieval.embedding_provider = s.embedding_provider
    retrieval.embedding_model = s.embedding_model
    retrieval.retrieval_top_k = s.retrieval_top_k
    retrieval.retrieval_score_threshold = s.retrieval_score_threshold
    profiles.value = s.profiles || []
    activeId.value = s.active_profile_id
    presets.value = s.provider_presets || []
    window.dispatchEvent(new Event('la:model-changed'))
  } catch {
    /* */
  } finally {
    loading.value = false
  }
}
onMounted(load)

const currentPreset = computed(() => presets.value.find((p) => p.key === profileForm.provider_preset))

function uniquePresetName(label: string) {
  const used = new Set(profiles.value.map((p) => p.name))
  if (!used.has(label)) return label
  let n = 2
  while (used.has(`${label} ${n}`)) n += 1
  return `${label} ${n}`
}

function applyPreset(key: string, rename: boolean) {
  const preset = presets.value.find((p) => p.key === key)
  if (!preset) return
  profileForm.provider_preset = key
  profileForm.llm_provider = preset.is_mock ? 'mock' : 'openai_compat'
  profileForm.llm_base_url = preset.base_url
  profileForm.llm_model = preset.default_model
  profileForm.llm_api_key = ''
  if (rename) profileForm.name = uniquePresetName(preset.label)
}

function onPresetChange(key: string) {
  applyPreset(key, true)
}

function openCreate() {
  const active = profiles.value.find((p) => p.is_active) || profiles.value[0]
  editingId.value = ''
  Object.assign(profileForm, {
    name: '',
    provider_preset: 'deepseek',
    llm_provider: 'openai_compat',
    llm_base_url: '',
    llm_model: '',
    llm_api_key: '',
    llm_temperature: active?.llm_temperature ?? 0.2,
    llm_timeout: active?.llm_timeout ?? 60,
    activate: true,
  })
  applyPreset('deepseek', true)
  dialogVisible.value = true
}

function openEdit(profile: ModelProfile) {
  editingId.value = profile.id
  Object.assign(profileForm, {
    name: profile.name,
    provider_preset: profile.provider_preset || 'custom',
    llm_provider: profile.llm_provider,
    llm_base_url: profile.llm_base_url,
    llm_model: profile.llm_model,
    llm_api_key: '',
    llm_temperature: profile.llm_temperature,
    llm_timeout: profile.llm_timeout,
    activate: false,
  })
  dialogVisible.value = true
}

async function saveProfile() {
  if (!profileForm.name.trim()) {
    ElMessage.warning('请填写配置名称')
    return
  }
  if (!profileForm.llm_model.trim()) {
    ElMessage.warning('请填写模型名称')
    return
  }
  if (!currentPreset.value?.is_mock && !profileForm.llm_base_url.trim()) {
    ElMessage.warning('请填写接口地址')
    return
  }
  const apiKey = (profileForm.llm_api_key || '').trim()
  if (currentPreset.value?.require_key && !editingId.value && !apiKey) {
    ElMessage.warning('新增该提供方模型必须填写 API 密钥')
    return
  }
  dialogSaving.value = true
  try {
    const payload: ModelProfilePayload = {
      name: profileForm.name.trim(),
      provider_preset: profileForm.provider_preset,
      llm_provider: profileForm.llm_provider,
      llm_base_url: profileForm.llm_base_url.trim(),
      llm_model: profileForm.llm_model.trim(),
      llm_temperature: profileForm.llm_temperature,
      llm_timeout: profileForm.llm_timeout,
    }
    if (apiKey) payload.llm_api_key = apiKey
    if (editingId.value) {
      await settingsApi.updateProfile(editingId.value, payload)
      ElMessage.success('模型配置已更新')
    } else {
      payload.activate = profileForm.activate
      await settingsApi.createModel(payload)
      ElMessage.success(payload.activate ? '模型已添加并切换为当前模型' : '模型配置已添加')
    }
    dialogVisible.value = false
    await load()
  } catch {
    /* */
  } finally {
    dialogSaving.value = false
  }
}

async function switchProfile(profile: ModelProfile) {
  if (profile.is_active || busyId.value) return
  busyId.value = profile.id
  try {
    await settingsApi.activateModel(profile.id)
    ElMessage.success(`已切换为「${profile.name}」`)
    await load()
  } catch {
    /* */
  } finally {
    busyId.value = ''
  }
}

async function removeProfile(profile: ModelProfile) {
  try {
    await ElMessageBox.confirm(`确定删除「${profile.name}」吗？`, '删除模型配置', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消',
    })
  } catch {
    return
  }
  try {
    await settingsApi.deleteModel(profile.id)
    ElMessage.success('已删除模型配置')
    await load()
  } catch {
    /* */
  }
}

async function test(profileId?: string) {
  testing.value = true
  try {
    const r = await settingsApi.testModel(profileId)
    if (r.ok) ElMessage.success(r.message)
    else ElMessage.warning(r.message)
  } catch {
    /* */
  } finally {
    testing.value = false
  }
}

async function saveRetrieval() {
  saving.value = true
  try {
    await settingsApi.updateModel({ ...retrieval })
    ElMessage.success('检索设置已保存')
    await load()
  } catch {
    /* */
  } finally {
    saving.value = false
  }
}

function providerLabel(profile: ModelProfile) {
  return presets.value.find((p) => p.key === profile.provider_preset)?.label
    || (profile.llm_provider === 'mock' ? '模拟模型' : 'OpenAI 兼容')
}
</script>

<template>
  <div class="page-container settings-page page-stack" v-loading="loading">
    <section class="panel">
      <div class="panel-header">
        <div>
          <h3 class="section-title" style="margin-bottom: 2px"><el-icon><Brush /></el-icon>外观设置</h3>
          <p class="panel-desc">选择主题与显示模式，实时预览并自动保存。</p>
        </div>
        <span class="chip">实时预览</span>
      </div>
      <ThemeSettings />
    </section>

    <section class="panel">
      <div class="panel-header">
        <div>
          <h3 class="section-title" style="margin-bottom: 2px"><el-icon><Cpu /></el-icon>模型管理</h3>
          <p class="panel-desc">密钥仅保存在后端本地配置中，前端只显示掩码，不进入版本库或日志。</p>
        </div>
        <el-button size="small" type="primary" plain @click="openCreate">
          <el-icon><Plus /></el-icon>添加模型
        </el-button>
      </div>

      <div class="model-profiles">
        <article
          v-for="profile in profiles"
          :key="profile.id"
          class="model-profile"
          :class="{ 'is-active': profile.is_active }"
        >
          <div class="model-profile-main">
            <div class="model-profile-name">
              <span class="model-profile-dot" />
              <strong>{{ profile.name }}</strong>
              <span v-if="profile.is_active" class="model-profile-current">当前</span>
              <span class="model-profile-kind">{{ providerLabel(profile) }}</span>
            </div>
            <p class="model-profile-meta">
              {{ profile.llm_model }}
              <span v-if="profile.llm_base_url"> · {{ profile.llm_base_url }}</span>
              <span v-if="profile.api_key_configured"> · 密钥 {{ profile.api_key_masked }}</span>
            </p>
          </div>
          <div class="model-profile-actions">
            <el-button size="small" text :disabled="busyId === profile.id" @click="test(profile.id)">测试</el-button>
            <el-button size="small" text @click="openEdit(profile)">编辑</el-button>
            <el-button
              v-if="!profile.is_active"
              size="small"
              :loading="busyId === profile.id"
              @click="switchProfile(profile)"
            >
              设为当前
            </el-button>
            <el-button size="small" text type="danger" :disabled="profiles.length <= 1" @click="removeProfile(profile)">
              <el-icon><Delete /></el-icon>
            </el-button>
          </div>
        </article>
      </div>
    </section>

    <section class="panel">
      <div class="panel-header">
        <div>
          <h3 class="section-title" style="margin-bottom: 2px"><el-icon><Connection /></el-icon>知识库与检索</h3>
          <p class="panel-desc">嵌入方式与检索参数；更换嵌入模型后需重建索引。</p>
        </div>
      </div>

      <el-form label-position="top" class="form-grid">
        <el-form-item label="嵌入提供方">
          <el-select v-model="retrieval.embedding_provider">
            <el-option label="本地 Hash 嵌入（离线，无需下载）" value="hash" />
            <el-option label="sentence-transformers（需另行安装依赖）" value="sentence_transformers" />
          </el-select>
        </el-form-item>
        <el-form-item label="嵌入模型">
          <el-input v-model="retrieval.embedding_model" placeholder="BAAI/bge-small-zh-v1.5" />
        </el-form-item>
        <el-form-item label="返回条数 top_k">
          <el-input-number v-model="retrieval.retrieval_top_k" :min="1" :max="20" style="width: 160px" />
        </el-form-item>
        <el-form-item label="相似度阈值">
          <el-slider
            v-model="retrieval.retrieval_score_threshold"
            :min="0"
            :max="1"
            :step="0.01"
            show-input
            :show-input-controls="false"
          />
        </el-form-item>
      </el-form>

      <div class="settings-actions">
        <el-button type="primary" :loading="saving" @click="saveRetrieval">保存检索设置</el-button>
        <el-button :loading="testing" @click="test()">测试当前模型连接</el-button>
        <el-button text @click="load">重置</el-button>
        <span class="actions-hint">外观设置无需保存，切换即生效。</span>
      </div>
    </section>

    <el-dialog v-model="dialogVisible" :title="editingId ? '编辑模型配置' : '添加模型配置'" width="min(560px, 94vw)">
      <el-form label-position="top" class="form-grid profile-form">
        <el-form-item label="模型提供方">
          <el-select v-model="profileForm.provider_preset" @change="onPresetChange">
            <el-option v-for="p in presets" :key="p.key" :label="p.label" :value="p.key" />
          </el-select>
        </el-form-item>
        <el-form-item label="配置名称">
          <el-input v-model="profileForm.name" maxlength="40" placeholder="选择提供方后自动生成" />
        </el-form-item>
        <el-form-item label="模型名称">
          <el-input v-model="profileForm.llm_model" :placeholder="currentPreset?.is_mock ? '模拟模型' : '例如 deepseek-chat'" />
        </el-form-item>
        <el-form-item v-if="!currentPreset?.is_mock" label="接口地址">
          <el-input v-model="profileForm.llm_base_url" placeholder="选择提供方后自动填入，可修改" />
        </el-form-item>
        <el-form-item
          v-if="currentPreset?.require_key"
          :label="editingId ? 'API 密钥（留空不修改）' : 'API 密钥（必填）'"
          class="form-span-2"
        >
          <el-input
            v-model="profileForm.llm_api_key"
            type="password"
            show-password
            :placeholder="editingId ? '留空表示不修改 API 密钥' : '请输入 API 密钥'"
          />
        </el-form-item>
        <el-form-item v-else class="form-span-2">
          <div class="preset-hint">该提供方无需填写密钥，切换后不会向接口发送密钥。</div>
        </el-form-item>
        <el-form-item label="温度">
          <el-slider v-model="profileForm.llm_temperature" :min="0" :max="2" :step="0.1" show-input :show-input-controls="false" />
        </el-form-item>
        <el-form-item label="超时（秒）">
          <el-input-number v-model="profileForm.llm_timeout" :min="5" :max="600" :step="5" style="width: 160px" />
        </el-form-item>
        <el-form-item v-if="!editingId" class="form-span-2">
          <el-checkbox v-model="profileForm.activate">保存后立即切换为当前模型</el-checkbox>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="dialogSaving" @click="saveProfile">保存配置</el-button>
      </template>
    </el-dialog>
  </div>
</template>
