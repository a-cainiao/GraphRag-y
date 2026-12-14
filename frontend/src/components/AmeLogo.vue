<template>
  <svg :width="size" :height="size" viewBox="0 0 40 40" fill="none" style="flex:none;display:block" aria-hidden="true">
    <rect width="40" height="40" rx="12" fill="var(--ame-solid)"/>
    <path d="M8.8 28 17.4 11.6Q20 6.8 22.6 11.6L31.2 28M12.5 22.5H22" stroke="white" stroke-width="4" stroke-linecap="round"/>
    <circle cx="21" cy="29" r="2.7" fill="#9cf4cb"/>
  </svg>
</template>
<script setup lang="ts">
withDefaults(defineProps<{size?: number}>(), { size: 34 })
</script>
