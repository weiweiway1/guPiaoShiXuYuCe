<template>
  <RouterLink to="/" class="brand" :aria-label="title">
    <svg viewBox="0 0 36 36" width="35" height="35" fill="none" aria-hidden="true">
      <rect width="36" height="36" rx="10" :fill="accent"/>
      <g stroke="white" stroke-linecap="round" stroke-width="2.6">
        <template v-if="pages.curve">
          <path d="M7 23C13 23 14 11 21 11H29"/>
          <path d="M7 29C15 29 16 17 23 17H29" opacity=".55"/>
          <path d="M7 16L12 11" opacity=".8"/>
        </template>
        <template v-else>
          <path d="M9 18V26M18 9V27M27 7V19" stroke-width="1.4"/>
          <path d="M9 20V24M18 13V22M27 10V16" stroke-width="4.6"/>
        </template>
      </g>
    </svg>
    {{ brand }}
  </RouterLink>
</template>
<script setup>
import { brand, title, accent, pages } from '../lib/theme'
</script>
