<template>
  <section class="metric-strip" aria-label="关键指标">
    <article v-for="(m, i) in items" :key="m.label" :class="{ lead: !i }">
      <div class="metric-top"><span>{{ m.label }}</span><small>{{ m.code }}</small></div>
      <strong :class="m.tone">{{ m.value }}<small v-if="m.value !== '—'">{{ m.unit }}</small></strong>
      <div class="metric-detail"><span :class="m.subTone">{{ m.note }}</span>
        <svg v-if="m.trace?.length > 1" viewBox="0 0 90 32" aria-hidden="true">
          <polyline :points="points(m.trace)" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" />
        </svg>
      </div>
    </article>
  </section>
</template>
<script setup>
defineProps({ items: { type: Array, required: true } })
function points(trace) {
  const rows = trace.slice(-40)
  const min = Math.min(...rows)
  const span = Math.max(...rows) - min
  return rows.map((v, i) => [1 + i * 88 / (rows.length - 1), span ? 29 - (v - min) * 26 / span : 16].join(',')).join(' ')
}
</script>
