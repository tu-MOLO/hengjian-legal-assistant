<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { settingsApi } from '../api'
import ThemeSettings from '../components/ThemeSettings.vue'
import '../styles/pages/settings.css'

const loading = ref(true)
const saving = ref(false)
const testing = ref(false)

const apiKeyMasked = ref('')
const apiKeyConfigured = ref(false)

const form = reactive({
  llm_provider: 'mock',
  llm_base_url: '',
  llm_model: '',
  llm_api_key: '',
  llm_temperature: 0.2,
  llm_timeout: 60,
  embedding_provider: 'hash',
  embedding_model: '',
  retrieval_top_k: 5,
  retrieval_score_threshold: 0.15,
})

async function load() {
  loading.value = true
  try {
    const s = await settingsApi.getModel()
    form.llm_provider = s.llm_provider
    form.llm_base_url = s.llm_base_url
    form.llm_model = s.llm_model
    form.llm_temperature = s.llm_temperature
    form.llm_timeout = s.llm_timeout
    form.embedding_provider = s.embedding_provider
    form.embedding_model = s.embedding_model
    form.retrieval_top_k = s.retrieval_top_k
    form.retrieval_score_threshold = s.retrieval_score_threshold
    apiKeyMasked.value = s.api_key_masked
    apiKeyConfigured.value = s.api_key_configured
    form.llm_api_key = ''
  } catch {
    /* */
  } finally {
    loading.value = false
  }
}
onMounted(load)

async function save() {
  saving.value = true
  try {
    const payload: Record<string, unknown> = {
      llm_provider: form.llm_provider,
      llm_base_url: form.llm_base_url,
      llm_model: form.llm_model,
      llm_temperature: form.llm_temperature,
      llm_timeout: form.llm_timeout,
      embedding_provider: form.embedding_provider,
      embedding_model: form.embedding_model,
      retrieval_top_k: form.retrieval_top_k,
      retrieval_score_threshold: form.retrieval_score_threshold,
    }
    if (form.llm_api_key.trim()) payload.llm_api_key = form.llm_api_key.trim()
    await settingsApi.updateModel(payload)
    ElMessage.success('已保存模型与检索设置')
    await load()
  } catch {
    /* */
  } finally {
    saving.value = false
  }
}

async function test() {
  testing.value = true
  try {
    const r = await settingsApi.testModel()
    if (r.ok) ElMessage.success(r.message)
    else ElMessage.warning(r.message)
  } catch {
    /* */
  } finally {
    testing.value = false
  }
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
          <h3 class="section-title" style="margin-bottom: 2px"><el-icon><Cpu /></el-icon>模型接入</h3>
          <p class="panel-desc">统一 OpenAI 兼容接口，更换模型地址或名称无需修改业务代码。</p>
        </div>
        <span class="chip">OpenAI 兼容</span>
      </div>

      <el-alert
        type="info"
        :closable="false"
        show-icon
        title="密钥仅保存在后端本地配置中，前端只显示掩码，不进入版本库或日志。无密钥时可使用“模拟模型”演示完整流程。"
        class="settings-alert"
      />

      <el-form label-position="top" class="form-grid">
        <el-form-item label="模型提供方">
          <el-select v-model="form.llm_provider">
            <el-option label="模拟模型（演示用，无需密钥）" value="mock" />
            <el-option label="OpenAI 兼容接口" value="openai_compat" />
          </el-select>
        </el-form-item>
        <el-form-item label="模型名称">
          <el-input v-model="form.llm_model" placeholder="gpt-4o-mini" />
        </el-form-item>
        <el-form-item label="接口地址" class="form-span-2">
          <el-input v-model="form.llm_base_url" placeholder="https://api.openai.com/v1" />
        </el-form-item>
        <el-form-item label="API 密钥" class="form-span-2">
          <el-input
            v-model="form.llm_api_key"
            type="password"
            show-password
            :placeholder="apiKeyConfigured ? `已配置（${apiKeyMasked}），留空则不修改` : '未配置（使用模拟模型时可留空）'"
          />
        </el-form-item>
        <el-form-item label="温度">
          <el-slider
            v-model="form.llm_temperature"
            :min="0"
            :max="2"
            :step="0.1"
            show-input
            :show-input-controls="false"
          />
        </el-form-item>
        <el-form-item label="超时（秒）">
          <el-input-number v-model="form.llm_timeout" :min="5" :max="600" :step="5" style="width: 160px" />
        </el-form-item>
      </el-form>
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
          <el-select v-model="form.embedding_provider">
            <el-option label="本地 Hash 嵌入（离线，无需下载）" value="hash" />
            <el-option label="sentence-transformers（需另行安装依赖）" value="sentence_transformers" />
          </el-select>
        </el-form-item>
        <el-form-item label="嵌入模型">
          <el-input v-model="form.embedding_model" placeholder="BAAI/bge-small-zh-v1.5" />
        </el-form-item>
        <el-form-item label="返回条数 top_k">
          <el-input-number v-model="form.retrieval_top_k" :min="1" :max="20" style="width: 160px" />
        </el-form-item>
        <el-form-item label="相似度阈值">
          <el-slider
            v-model="form.retrieval_score_threshold"
            :min="0"
            :max="1"
            :step="0.01"
            show-input
            :show-input-controls="false"
          />
        </el-form-item>
      </el-form>

      <div class="settings-actions">
        <el-button type="primary" :loading="saving" @click="save">保存模型与检索设置</el-button>
        <el-button :loading="testing" @click="test">测试模型连接</el-button>
        <el-button text @click="load">重置</el-button>
        <span class="actions-hint">外观设置无需保存，切换即生效。</span>
      </div>
    </section>
  </div>
</template>