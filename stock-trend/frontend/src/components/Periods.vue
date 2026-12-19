<template>
  <div class="periods" role="group" aria-label="显示区间">
    <button v-for="(text, n) in { 1:'1月', 3:'3月', 6:'半年', 12:'1年' }" :key="n"
      :aria-pressed="months === +n" @click="months = +n">{{ text }}</button>
  </div>
</template>
<script setup>
const months = defineModel({ type: Number, required: true })
</script>
