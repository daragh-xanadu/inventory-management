<template>
  <Teleport to="body">
    <Transition name="modal">
      <div v-if="isOpen && backlogItem" class="modal-overlay" @click="close">
        <div class="modal-container" @click.stop>
          <div class="modal-header">
            <h3 class="modal-title">
              {{ mode === 'view' ? t('purchaseOrder.viewTitle') : t('purchaseOrder.createTitle') }}
            </h3>
            <button class="close-button" @click="close" :aria-label="t('common.close')">
              <svg width="20" height="20" viewBox="0 0 20 20" fill="none">
                <path d="M15 5L5 15M5 5L15 15" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
              </svg>
            </button>
          </div>

          <!-- View mode: read-only purchase order -->
          <template v-if="mode === 'view'">
            <div class="modal-body">
              <div class="item-summary">
                <h4 class="item-name">{{ translateProductName(backlogItem.item_name) }}</h4>
                <div class="item-sku">SKU: {{ backlogItem.item_sku }}</div>
              </div>

              <div v-if="po" class="info-grid">
                <div class="info-item">
                  <div class="info-label">{{ t('purchaseOrder.poNumber') }}</div>
                  <div class="info-value mono">{{ po.id }}</div>
                </div>
                <div class="info-item">
                  <div class="info-label">{{ t('purchaseOrder.status') }}</div>
                  <div class="info-value"><span class="badge">{{ statusLabel(po.status) }}</span></div>
                </div>
                <div class="info-item">
                  <div class="info-label">{{ t('purchaseOrder.supplierName') }}</div>
                  <div class="info-value">{{ po.supplier_name }}</div>
                </div>
                <div class="info-item">
                  <div class="info-label">{{ t('purchaseOrder.quantity') }}</div>
                  <div class="info-value">{{ po.quantity }}</div>
                </div>
                <div class="info-item">
                  <div class="info-label">{{ t('purchaseOrder.unitCost') }}</div>
                  <div class="info-value">{{ money(po.unit_cost) }}</div>
                </div>
                <div class="info-item">
                  <div class="info-label">{{ t('purchaseOrder.total') }}</div>
                  <div class="info-value strong">{{ money(po.quantity * po.unit_cost) }}</div>
                </div>
                <div class="info-item">
                  <div class="info-label">{{ t('purchaseOrder.expectedDelivery') }}</div>
                  <div class="info-value">{{ formatDate(po.expected_delivery_date) }}</div>
                </div>
                <div class="info-item">
                  <div class="info-label">{{ t('purchaseOrder.createdDate') }}</div>
                  <div class="info-value">{{ formatDate(po.created_date) }}</div>
                </div>
                <div class="info-item full">
                  <div class="info-label">{{ t('purchaseOrder.notesLabel') }}</div>
                  <div class="info-value">{{ po.notes || t('purchaseOrder.noNotes') }}</div>
                </div>
              </div>
            </div>

            <div class="modal-footer">
              <button class="btn-secondary" @click="close">{{ t('common.close') }}</button>
            </div>
          </template>

          <!-- Create mode: form -->
          <form v-else novalidate @submit.prevent="submit">
            <div class="modal-body">
              <div class="item-summary">
                <h4 class="item-name">{{ translateProductName(backlogItem.item_name) }}</h4>
                <div class="item-sku">SKU: {{ backlogItem.item_sku }}</div>
                <div class="item-shortage">{{ t('purchaseOrder.shortage') }}: {{ shortage }}</div>
              </div>

              <div class="form-grid">
                <div class="form-field full">
                  <label for="po-supplier">{{ t('purchaseOrder.supplierName') }} *</label>
                  <input id="po-supplier" v-model="form.supplier_name" type="text" maxlength="120" />
                  <span v-if="touched && errors.supplier_name" class="field-error">{{ errors.supplier_name }}</span>
                </div>

                <div class="form-field">
                  <label for="po-quantity">{{ t('purchaseOrder.quantity') }} *</label>
                  <input id="po-quantity" v-model.number="form.quantity" type="number" min="1" step="1" />
                  <span v-if="touched && errors.quantity" class="field-error">{{ errors.quantity }}</span>
                </div>

                <div class="form-field">
                  <label for="po-unit-cost">{{ t('purchaseOrder.unitCost') }} (USD) *</label>
                  <input id="po-unit-cost" v-model.number="form.unit_cost" type="number" min="0" step="0.01" />
                  <span v-if="touched && errors.unit_cost" class="field-error">{{ errors.unit_cost }}</span>
                </div>

                <div class="form-field">
                  <label for="po-date">{{ t('purchaseOrder.expectedDelivery') }} *</label>
                  <input id="po-date" v-model="form.expected_delivery_date" type="date" />
                  <span v-if="touched && errors.expected_delivery_date" class="field-error">{{ errors.expected_delivery_date }}</span>
                </div>

                <div class="form-field total-field">
                  <label>{{ t('purchaseOrder.total') }}</label>
                  <div class="total-value">{{ formatCurrencyWithDecimals(total, 'USD', 2) }}</div>
                </div>

                <div class="form-field full">
                  <label for="po-notes">{{ t('purchaseOrder.notes') }}</label>
                  <textarea id="po-notes" v-model="form.notes" rows="3" maxlength="500"></textarea>
                </div>
              </div>

              <div v-if="submitError" class="submit-error" role="alert">{{ submitError }}</div>
            </div>

            <div class="modal-footer">
              <button type="button" class="btn-secondary" @click="close">{{ t('common.cancel') }}</button>
              <button type="submit" class="btn-primary" :disabled="saving || !isValid">
                {{ saving ? t('purchaseOrder.saving') : t('purchaseOrder.submit') }}
              </button>
            </div>
          </form>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<script setup>
import { ref, reactive, computed, watch } from 'vue'
import { api } from '../api'
import { useI18n } from '../composables/useI18n'
import { formatCurrencyWithDecimals } from '../utils/currency'

const { t, currentCurrency, currentLocale, translateProductName } = useI18n()

const props = defineProps({
  isOpen: { type: Boolean, default: false },
  backlogItem: { type: Object, default: null },
  mode: { type: String, default: 'create' }
})

const emit = defineEmits(['close', 'po-created', 'po-conflict'])

const form = reactive({
  supplier_name: '',
  quantity: 1,
  unit_cost: null,
  expected_delivery_date: '',
  notes: ''
})
const saving = ref(false)
const submitError = ref('')
const touched = ref(false)

const shortage = computed(() => {
  if (!props.backlogItem) return 0
  return Math.max(props.backlogItem.quantity_needed - props.backlogItem.quantity_available, 0)
})

const po = computed(() => props.backlogItem?.purchase_order || null)

// Reset the form each time the modal opens so a previous item's values never leak in
watch(
  () => [props.isOpen, props.backlogItem, props.mode],
  ([open]) => {
    if (!open) return
    form.supplier_name = ''
    form.quantity = Math.max(shortage.value, 1)
    form.unit_cost = null
    form.expected_delivery_date = ''
    form.notes = ''
    saving.value = false
    submitError.value = ''
    touched.value = false
  },
  { immediate: true }
)

// v-model.number yields '' when the field is cleared, so treat non-numbers as invalid
const errors = computed(() => {
  const e = {}
  if (!form.supplier_name.trim()) e.supplier_name = t('purchaseOrder.errors.supplierRequired')
  if (!Number.isInteger(form.quantity) || form.quantity <= 0) e.quantity = t('purchaseOrder.errors.quantityInvalid')
  if (typeof form.unit_cost !== 'number' || !Number.isFinite(form.unit_cost) || form.unit_cost < 0) {
    e.unit_cost = t('purchaseOrder.errors.unitCostInvalid')
  }
  if (!form.expected_delivery_date || isNaN(new Date(form.expected_delivery_date).getTime())) {
    e.expected_delivery_date = t('purchaseOrder.errors.dateRequired')
  }
  return e
})

const isValid = computed(() => Object.keys(errors.value).length === 0)

const total = computed(() => {
  const q = Number.isFinite(form.quantity) ? form.quantity : 0
  const c = Number.isFinite(form.unit_cost) ? form.unit_cost : 0
  return q * c
})

const money = (amount) => formatCurrencyWithDecimals(Number(amount) || 0, currentCurrency.value, 2)

const statusLabel = (status) => {
  const key = `purchaseOrder.statuses.${String(status || '').toLowerCase()}`
  const label = t(key)
  return label === key ? status : label
}

const formatDate = (dateString) => {
  if (!dateString) return 'N/A'
  const date = new Date(dateString)
  if (isNaN(date.getTime())) return dateString
  // PO dates are plain YYYY-MM-DD strings, which Date parses as UTC midnight.
  // Format in UTC too, or browsers west of UTC show the previous day.
  return date.toLocaleDateString(currentLocale.value === 'ja' ? 'ja-JP' : 'en-US', {
    year: 'numeric',
    month: 'long',
    day: 'numeric',
    timeZone: 'UTC'
  })
}

// FastAPI returns detail as a string (404/409) or a list of {loc, msg} objects (422)
const extractError = (err) => {
  const detail = err?.response?.data?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail
      .map((d) => {
        const field = Array.isArray(d.loc) ? d.loc.filter((p) => p !== 'body').join('.') : ''
        return field ? `${field}: ${d.msg}` : d.msg
      })
      .join('; ')
  }
  return t('purchaseOrder.errors.generic')
}

const submit = async () => {
  touched.value = true
  if (!isValid.value || saving.value) return
  saving.value = true
  submitError.value = ''
  try {
    const created = await api.createPurchaseOrder({
      backlog_item_id: props.backlogItem.id,
      supplier_name: form.supplier_name.trim(),
      quantity: form.quantity,
      unit_cost: form.unit_cost,
      expected_delivery_date: form.expected_delivery_date,
      notes: form.notes.trim() || null
    })
    emit('po-created', created)
  } catch (err) {
    console.error('Failed to create purchase order:', err)
    submitError.value = extractError(err)
    // 409: a PO already exists for this item (another tab, or a stale list).
    // Ask the parent to reload so the row switches to "View PO".
    if (err?.response?.status === 409) emit('po-conflict')
  } finally {
    saving.value = false
  }
}

const close = () => {
  emit('close')
}
</script>

<style scoped>
.modal-overlay {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: rgba(0, 0, 0, 0.5);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 2000;
  padding: 1rem;
}

.modal-container {
  background: white;
  border-radius: 12px;
  box-shadow: 0 20px 50px rgba(0, 0, 0, 0.15);
  max-width: 640px;
  width: 100%;
  max-height: 90vh;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}

.modal-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 1.5rem;
  border-bottom: 1px solid #e2e8f0;
}

.modal-title {
  font-size: 1.25rem;
  font-weight: 700;
  color: #0f172a;
  letter-spacing: -0.025em;
}

.close-button {
  background: none;
  border: none;
  color: #64748b;
  cursor: pointer;
  padding: 0.5rem;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 6px;
  transition: all 0.15s ease;
}

.close-button:hover {
  background: #f1f5f9;
  color: #0f172a;
}

.modal-body {
  flex: 1;
  overflow-y: auto;
  padding: 2rem;
}

.modal-container form {
  display: flex;
  flex-direction: column;
  min-height: 0;
  flex: 1;
}

.item-summary {
  padding-bottom: 1.25rem;
  border-bottom: 1px solid #e2e8f0;
  margin-bottom: 1.5rem;
}

.item-name {
  font-size: 1.25rem;
  font-weight: 700;
  color: #0f172a;
  margin: 0 0 0.5rem 0;
}

.item-sku {
  font-size: 0.875rem;
  color: #64748b;
  font-family: 'Monaco', 'Courier New', monospace;
}

.item-shortage {
  margin-top: 0.5rem;
  font-size: 0.875rem;
  font-weight: 600;
  color: #dc2626;
}

.info-grid,
.form-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 1.25rem;
}

.info-item,
.form-field {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  min-width: 0;
}

.info-item.full,
.form-field.full {
  grid-column: 1 / -1;
}

.info-label,
.form-field label {
  font-size: 0.813rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: #64748b;
}

.info-value {
  font-size: 0.938rem;
  color: #0f172a;
  font-weight: 500;
  overflow-wrap: anywhere;
}

.info-value.mono {
  font-family: 'Monaco', 'Courier New', monospace;
  color: #2563eb;
}

.info-value.strong {
  font-weight: 700;
}

.badge {
  display: inline-block;
  padding: 0.25rem 0.75rem;
  border-radius: 6px;
  font-size: 0.813rem;
  font-weight: 600;
  background: #dbeafe;
  color: #1e40af;
}

.form-field input,
.form-field textarea {
  padding: 0.625rem 0.75rem;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  font-size: 0.938rem;
  font-family: inherit;
  color: #0f172a;
  background: white;
  width: 100%;
  box-sizing: border-box;
}

.form-field textarea {
  resize: vertical;
}

.form-field input:focus,
.form-field textarea:focus {
  outline: none;
  border-color: #0f172a;
  box-shadow: 0 0 0 3px rgba(15, 23, 42, 0.1);
}

.field-error {
  font-size: 0.813rem;
  color: #dc2626;
}

.total-field {
  justify-content: flex-end;
}

.total-value {
  font-size: 1.5rem;
  font-weight: 700;
  color: #0f172a;
  padding: 0.25rem 0;
}

.submit-error {
  margin-top: 1.25rem;
  padding: 0.75rem 1rem;
  background: #fef2f2;
  border: 1px solid #fecaca;
  border-radius: 8px;
  color: #991b1b;
  font-size: 0.875rem;
}

.btn-primary {
  padding: 0.625rem 1.25rem;
  background: #0f172a;
  border: 1px solid #0f172a;
  border-radius: 8px;
  font-weight: 500;
  font-size: 0.875rem;
  color: white;
  cursor: pointer;
  transition: all 0.15s ease;
  font-family: inherit;
}

.btn-primary:hover:not(:disabled) {
  background: #1e293b;
}

.btn-primary:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

@media (max-width: 560px) {
  .info-grid,
  .form-grid {
    grid-template-columns: 1fr;
  }
}

.modal-footer {
  padding: 1.5rem;
  border-top: 1px solid #e2e8f0;
  display: flex;
  justify-content: flex-end;
  gap: 0.75rem;
}

.btn-secondary {
  padding: 0.625rem 1.25rem;
  background: #f1f5f9;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  font-weight: 500;
  font-size: 0.875rem;
  color: #334155;
  cursor: pointer;
  transition: all 0.15s ease;
  font-family: inherit;
}

.btn-secondary:hover {
  background: #e2e8f0;
  border-color: #cbd5e1;
}

/* Modal transition animations */
.modal-enter-active,
.modal-leave-active {
  transition: opacity 0.2s ease;
}

.modal-enter-from,
.modal-leave-to {
  opacity: 0;
}

.modal-enter-active .modal-container,
.modal-leave-active .modal-container {
  transition: transform 0.2s ease;
}

.modal-enter-from .modal-container,
.modal-leave-to .modal-container {
  transform: scale(0.95);
}
</style>
