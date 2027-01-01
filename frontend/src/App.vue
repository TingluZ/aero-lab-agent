<script setup>
// Vercel Web Analytics: page views and visitors, no cookies (docs/decisions/0031).
// It reports only on the Vercel deployment once Analytics is enabled there; locally it does nothing.
import { Analytics } from '@vercel/analytics/vue'
</script>

<template>
  <Analytics />
  <router-view />
</template>
