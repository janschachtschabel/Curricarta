<script setup lang="ts">
/**
 * A wrong file taken off an entry of no account by an editor (backend app/api/deleting.py), beside the file's name on
 * the entry's page: asked first, with what goes and what stays. The entry is then a candidate again, whose file may be
 * fetched anew. Where no answer came, or another took the file off meanwhile, the entry itself says how it stands. The
 * region that says so stays in the page once the button has gone with the file; the page moves the keyboard on.
 */
import { onUnmounted, ref } from "vue";

import { ApiError, getSource, removeFile, type SourceDetail } from "@/api";
import AppIcon from "@/components/AppIcon.vue";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import NoticeText from "@/components/NoticeText.vue";
import { isLost } from "@/conceptRefusals";
import { t } from "@/i18n/de";
import { sayAnew } from "@/liveRegion";
import { failureNotice, type Notice } from "@/notice";

/** `name`: the file's; null once it has been taken off. */
const props = defineProps<{ sourceId: string; name: string | null }>();
// removed: the entry as the server has it without the file; unreadable: taken off, but the entry could not be read
const emit = defineEmits<{ removed: [source: SourceDetail]; unreadable: [] }>();

const asking = ref(false);
const busy = ref(false);
const failure = ref<Notice | null>(null);
const status = ref("");
let left = false;

function ask(): void {
  if (!busy.value) asking.value = true;
}

async function remove(): Promise<void> {
  asking.value = false;
  busy.value = true;
  failure.value = null;
  try {
    const refused = await removeFile(props.sourceId).then(
      () => null,
      (error: unknown) => ({ error }),
    );
    const error = refused?.error;
    const code = error instanceof ApiError ? error.code : undefined;
    if (refused && !isLost(error) && code !== "no_file") {
      failure.value = notRemoved(error, code);
      return;
    }
    const found = await getSource(props.sourceId).catch(() => null);
    if (left) return;
    if (found && !found.file) {
      status.value = sayAnew(status.value, t("entryPage.removal.done"));
      emit("removed", found);
    } else if (!refused) emit("unreadable");
    else failure.value = found ? notRemoved(error, code) : { text: t("entryPage.removal.unknown"), failed: true };
  } finally {
    busy.value = false;
  }
}

function notRemoved(error: unknown, code: string | undefined): Notice {
  const text = t("entryPage.removal.failed");
  // the general words speak of a document's job
  if (code === "job_open") return { text, explanation: t("entryPage.removal.jobOpen"), failed: true };
  return failureNotice(error, text);
}

onUnmounted(() => {
  left = true;
});
</script>

<template>
  <div data-test="file-removal">
    <template v-if="name !== null">
      <!-- aria-disabled, not disabled: a disabled button drops the focus it holds -->
      <button
        type="button"
        class="btn secondary danger removal__open"
        data-test="file-remove"
        :aria-disabled="busy || undefined"
        @click="ask"
      >
        {{ t("entryPage.removal.open") }}
      </button>
      <p v-if="failure" class="field__error" role="alert"><AppIcon name="warning" /> <NoticeText :notice="failure" /></p>
      <ConfirmDialog
        v-if="asking"
        :title="t('entryPage.removal.title')"
        :message="t('entryPage.removal.message', { name })"
        :confirm-label="t('entryPage.removal.confirm')"
        @confirm="remove"
        @cancel="asking = false"
      />
    </template>
    <!-- always in the page, so a screen reader hears each change of its text -->
    <p class="visually-hidden" role="status" data-test="file-status">{{ status }}</p>
  </div>
</template>

<style scoped>
.removal__open {
  margin-block-start: var(--space-1);
}
</style>
