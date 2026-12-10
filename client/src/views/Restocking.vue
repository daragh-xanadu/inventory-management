<template>
  <div class="restocking">
    <div class="page-header">
      <h2>{{ t('restocking.title') }}</h2>
      <p>{{ t('restocking.description') }}</p>
    </div>

    <div v-if="loading" class="loading">{{ t('common.loading') }}</div>
    <div v-else-if="error" class="error">{{ error }}</div>
    <div v-else>
      <div class="card budget-card">
        <label class="stat-label" for="budget-slider">{{ t('restocking.budget') }}</label>
        <div class="budget-row">
          <input
            id="budget-slider"
            v-model.number="budget"
            type="range"
            min="0"
            :max="sliderMax"
            step="50"
            class="budget-slider"
            @input="scheduleRefresh"
          />
          <span class="budget-value">{{ formatCurrency(budget, currentCurrency) }}</span>
        </div>
      </div>

      <div class="stats-grid">
        <div class="stat-card">
          <div class="stat-label">{{ t('restocking.budget') }}</div>
          <div class="stat-value">{{ formatCurrency(budget, currentCurrency) }}</div>
        </div>
        <div class="stat-card info">
          <div class="stat-label">{{ t('restocking.plannedSpend') }}</div>
          <div class="stat-value">{{ money(recommendation.total_cost) }}</div>
        </div>
        <div class="stat-card success">
          <div class="stat-label">{{ t('restocking.remaining') }}</div>
          <div class="stat-value">{{ money(recommendation.remaining) }}</div>
        </div>
        <div class="stat-card warning">
          <div class="stat-label">{{ t('restocking.leadTime') }}</div>
          <div class="stat-value">{{ t('restocking.days', { count: longestLeadTime }) }}</div>
        </div>
      </div>

      <div v-if="orderResult" class="success-banner">
        <div>
          <strong>{{ t('restocking.orderPlaced', { orderNumber: orderResult.order_number }) }}</strong>
          <div>{{ t('restocking.orderSummary', { total: money(orderResult.total_value), date: formatDate(orderResult.expected_delivery) }) }}</div>
        </div>
        <router-link to="/orders" class="banner-link">{{ t('restocking.viewOrders') }}</router-link>
      </div>
      <div v-if="orderError" class="error">{{ t('restocking.orderFailed') }}: {{ orderError }}</div>
      <div v-if="refreshError" class="error">{{ refreshError }}</div>

      <div class="card">
        <div class="card-header header-with-action">
          <h3 class="card-title">{{ t('restocking.recommendations') }} ({{ items.length }})</h3>
          <button class="order-button" :disabled="!canOrder" @click="placeOrder">
            {{ placing ? t('restocking.placingOrder') : t('restocking.placeOrder') }}
          </button>
        </div>

        <div v-if="items.length === 0" class="empty-state">
          <strong>{{ t('restocking.emptyTitle') }}</strong>
          <p>{{ t('restocking.emptyDescription') }}</p>
        </div>
        <div v-else class="table-container">
          <table>
            <thead>
              <tr>
                <th>{{ t('restocking.table.item') }}</th>
                <th>{{ t('restocking.table.trend') }}</th>
                <th>{{ t('restocking.table.quantity') }}</th>
                <th>{{ t('restocking.table.unitCost') }}</th>
                <th>{{ t('restocking.table.lineTotal') }}</th>
                <th>{{ t('restocking.table.leadTime') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in items" :key="item.sku">
                <td>
                  <strong>{{ translateProductName(item.name) }}</strong>
                  <div class="sku">{{ item.sku }}</div>
                </td>
                <td>
                  <span :class="['badge', trendClass(item.trend)]">{{ t(`trends.${item.trend}`) }}</span>
                </td>
                <td>{{ item.quantity }}</td>
                <td>{{ money(item.unit_cost) }}</td>
                <td><strong>{{ money(item.line_total) }}</strong></td>
                <td>{{ t('restocking.days', { count: item.lead_time_days }) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import { api } from '../api'
import { useI18n } from '../composables/useI18n'
import { formatCurrency, formatCurrencyWithDecimals } from '../utils/currency'

const DEBOUNCE_MS = 250
const SLIDER_STEP = 50

export default {
  name: 'Restocking',
  setup() {
    const { t, currentCurrency, currentLocale, translateProductName } = useI18n()

    const loading = ref(true)
    const error = ref(null)
    // Kept separate from `error` so a failed slider refresh shows inline and leaves the slider usable
    const refreshError = ref(null)
    const budget = ref(0)
    const sliderMax = ref(0)
    const recommendation = ref({ total_cost: 0, remaining: 0, items: [] })
    const refreshing = ref(false)
    const placing = ref(false)
    const orderResult = ref(null)
    const orderError = ref(null)

    let debounceTimer = null
    // Incremented per request so a slow older response cannot overwrite a newer one
    let latestRequestId = 0

    const items = computed(() => recommendation.value.items || [])

    const longestLeadTime = computed(() =>
      items.value.reduce((max, item) => Math.max(max, item.lead_time_days), 0)
    )

    // Block ordering whenever the table may not match the slider: a debounce is pending, a request
    // is in flight, or the last refresh failed (the table would still show the previous budget)
    const canOrder = computed(() =>
      items.value.length > 0 && !placing.value && !refreshing.value && !refreshError.value
    )

    // Costs are small amounts, so show cents (the plain formatter rounds to whole dollars)
    const money = (amount) => formatCurrencyWithDecimals(amount ?? 0, currentCurrency.value, 2)

    const formatDate = (dateString) => {
      const date = new Date(dateString)
      if (isNaN(date.getTime())) return ''
      return date.toLocaleDateString(currentLocale.value === 'ja' ? 'ja-JP' : 'en-US', {
        year: 'numeric',
        month: 'short',
        day: 'numeric'
      })
    }

    const trendClass = (trend) => (trend === 'increasing' ? 'success' : 'info')

    const fetchRecommendations = async (amount) => {
      const requestId = ++latestRequestId
      try {
        const data = await api.getRestockRecommendations(amount)
        return requestId === latestRequestId ? data : null
      } catch (err) {
        // A stale request failing is irrelevant; only the newest may surface an error
        if (requestId === latestRequestId) throw err
        return null
      }
    }

    const refresh = async () => {
      refreshing.value = true
      try {
        const data = await fetchRecommendations(budget.value)
        if (data) {
          recommendation.value = data
          refreshError.value = null
          refreshing.value = false
        }
      } catch (err) {
        refreshError.value = 'Failed to load recommendations: ' + err.message
        refreshing.value = false
      }
    }

    const scheduleRefresh = () => {
      // Invalidate any request already in flight: otherwise it could land during the debounce,
      // clear `refreshing` and enable Place Order for items from the previous budget
      latestRequestId++
      refreshing.value = true
      refreshError.value = null
      orderResult.value = null
      orderError.value = null
      clearTimeout(debounceTimer)
      debounceTimer = setTimeout(refresh, DEBOUNCE_MS)
    }

    const placeOrder = async () => {
      if (!canOrder.value) return
      placing.value = true
      orderResult.value = null
      orderError.value = null
      try {
        orderResult.value = await api.createRestockingOrder(items.value)
      } catch (err) {
        orderError.value = err.response?.data?.detail || err.message
      } finally {
        placing.value = false
      }
    }

    onMounted(async () => {
      try {
        // Budget 0 is a cheap call that still returns max_useful_budget, which sizes the slider
        const initial = await fetchRecommendations(0)
        const maxUseful = initial.max_useful_budget
        sliderMax.value = Math.ceil(maxUseful / 100) * 100
        budget.value = Math.round(sliderMax.value / 2 / SLIDER_STEP) * SLIDER_STEP
        loading.value = false
        await refresh()
      } catch (err) {
        error.value = 'Failed to load recommendations: ' + err.message
        loading.value = false
      }
    })

    onBeforeUnmount(() => clearTimeout(debounceTimer))

    return {
      t,
      currentCurrency,
      formatCurrency,
      translateProductName,
      loading,
      error,
      refreshError,
      budget,
      sliderMax,
      recommendation,
      items,
      longestLeadTime,
      canOrder,
      placing,
      orderResult,
      orderError,
      money,
      formatDate,
      trendClass,
      scheduleRefresh,
      placeOrder
    }
  }
}
</script>

<style scoped>
.budget-card {
  padding: 1.25rem;
  margin-bottom: 1.5rem;
}

.budget-row {
  display: flex;
  align-items: center;
  gap: 1.25rem;
}

.budget-slider {
  flex: 1;
  accent-color: #0f172a;
}

.budget-value {
  min-width: 7rem;
  text-align: right;
  font-size: 1.5rem;
  font-weight: 700;
  color: #0f172a;
}

.header-with-action {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.order-button {
  background: #0f172a;
  color: white;
  border: none;
  border-radius: 8px;
  padding: 0.625rem 1.25rem;
  font-size: 0.875rem;
  font-weight: 600;
  cursor: pointer;
}

.order-button:hover:not(:disabled) {
  background: #1e293b;
}

.order-button:disabled {
  background: #cbd5e1;
  cursor: not-allowed;
}

.sku {
  color: #64748b;
  font-size: 0.813rem;
}

.empty-state {
  padding: 2.5rem 1rem;
  text-align: center;
  color: #64748b;
}

.empty-state strong {
  color: #0f172a;
}

.success-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
  background: #d1fae5;
  border: 1px solid #a7f3d0;
  color: #065f46;
  padding: 1rem;
  border-radius: 8px;
  margin-bottom: 1.5rem;
  font-size: 0.938rem;
}

.banner-link {
  color: #065f46;
  font-weight: 600;
  text-decoration: underline;
}
</style>
