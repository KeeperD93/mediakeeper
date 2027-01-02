<template>
  <div>
    <div class="pt-news-header">
      <button class="pt-btn pt-btn--primary" @click="openCreate">
        <i class="icon-plus" />
        {{ $t('portal.admin.createNews') }}
      </button>
    </div>

    <NewsSection
      :title="$t('portal.admin.news.currentTitle')"
      :empty="$t('portal.admin.news.currentEmpty')"
      :list="current"
      @edit="openEdit"
      @remove="remove($event.id)"
    />
    <NewsSection
      v-if="past.news.length || past.failed"
      :title="$t('portal.admin.news.pastTitle')"
      :list="past"
      @edit="openEdit"
      @remove="remove($event.id)"
    />

    <AdminNewsForm
      v-if="showForm"
      ref="formRef"
      :initial="editing"
      :editing-id="editingId"
      :error-message="formError"
      :busy="saving"
      @close="closeForm"
      @submit="onSubmit"
    />
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { useNewsDrafts } from '@/composables/portal/useNewsDrafts'
import { usePortalNews } from '@/composables/portal/usePortalNews'
import { useToast } from '@/composables/useToast'
import { useConfirm } from '@/composables/useConfirm'
import { TOAST_TYPE } from '@/constants/toast'
import { useI18n } from 'vue-i18n'
import AdminNewsForm from './AdminNewsForm.vue'
import NewsSection from './NewsSection.vue'
import { newsRefusal } from '@/utils/portal/newsForm'

const current = reactive(usePortalNews({ past: false }))
const past = reactive(usePortalNews({ past: true }))
const { createNews, updateNews, deleteNews } = current
const { showToast } = useToast()
const confirm = useConfirm()
const { t } = useI18n()
const { drop: dropDraft } = useNewsDrafts()

const reload = () => Promise.all([current, past].map(list => list.fetchNews(true, { admin: true })))

const formRef = ref(null)
const showForm = ref(false)
const editingId = ref(null)
const editing = ref(null)
const formError = ref('')
const saving = ref(false)

function openCreate() {
  editingId.value = null
  editing.value = null
  showForm.value = true
}

function openEdit(n) {
  editingId.value = n.id
  editing.value = n
  showForm.value = true
}

function closeForm() {
  showForm.value = false
  editingId.value = null
  editing.value = null
  formError.value = ''
}

async function onSubmit(payload) {
  const id = editingId.value
  formError.value = ''
  saving.value = true
  try {
    if (id) await updateNews(id, payload)
    else await createNews(payload)
    // The page may have been left meanwhile, and its form gone: the draft goes all the same.
    formRef.value?.forgetDraft()
    dropDraft(id)
    closeForm()
    showToast(t('common.saved'), TOAST_TYPE.OK)
    await reload()
  } catch (e) {
    console.error('[AdminNews.onSubmit]', e)
    formError.value = newsRefusal(e, 'common.apiError.saveFailed')
  } finally {
    saving.value = false
  }
}

async function remove(id) {
  const ok = await confirm({
    variant: 'danger',
    confirmLabel: t('common.delete'),
    message: t('portal.admin.news.confirmDelete'),
  })
  if (!ok) return
  try {
    await deleteNews(id)
    dropDraft(id)
    showToast(t('common.success'), TOAST_TYPE.OK)
    await reload()
  } catch (e) {
    console.error('[AdminNews.remove]', e)
    showToast(newsRefusal(e, 'common.apiError.deleteFailed'), TOAST_TYPE.ERR)
  }
}

onMounted(reload)
</script>

<style scoped>
.pt-btn {
  padding: 0.45rem 1rem;
  border-radius: var(--radius-btn);
  border: none;
  font-weight: var(--font-medium);
  cursor: pointer;
  font-size: var(--text-sm);
  display: inline-flex;
  align-items: center;
  gap: 0.3rem;
}
.pt-btn--primary {
  background: var(--accent);
  color: var(--text-primary);
}
.pt-news-header {
  display: flex;
  justify-content: flex-end;
  margin-bottom: 1rem;
}
.pt-empty {
  color: var(--text-muted);
  text-align: center;
  padding: 1.5rem 0;
}
</style>
