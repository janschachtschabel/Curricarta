<script setup lang="ts">
/** A text a search found, what was found in it marked (plan M4 A5): pieces of text, never markup of the server's. */
import type { SearchPiece } from "@/api";

defineProps<{ pieces: SearchPiece[] }>();
</script>

<template>
  <bdi><template v-for="(piece, at) in pieces" :key="at"><mark v-if="piece.hit" class="hit-mark">{{ piece.text }}</mark><template v-else>{{ piece.text }}</template></template></bdi>
</template>

<style scoped>
/* Weight beside the wash: the colour is not the only sign. */
.hit-mark {
  padding-inline: 0.1em;
  border-radius: var(--radius-sm);
  background: var(--accent-wash);
  color: var(--text);
  font-weight: 700;
}
</style>
