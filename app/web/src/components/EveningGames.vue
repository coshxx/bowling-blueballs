<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { api } from '../api';
import { formatDate } from '../format';
import { shrink } from '../images';
import { useLive } from '../live';
import { session } from '../session';
import type { Entry, Evening } from '../types';
import EntryCard from './EntryCard.vue';

/** Spiele des Abends: Fotos und Abende sind nicht verknüpft, es zählt das Spieldatum */
const props = defineProps<{ evening: Evening }>();
/** Anzahl der Fotos, die auf Freigabe warten */
const reviewCount = defineModel<number>('reviewCount', { required: true });

/** So viele gibt die API höchstens auf einmal heraus */
const MAX_ENTRIES = 50;

const entries = ref<Entry[] | null>(null);
const loadError = ref<string | null>(null);
const uploadError = ref<string | null>(null);
/** Läuft gerade ein Upload: das wievielte von wie vielen */
const uploading = ref<{ current: number; total: number } | null>(null);

const canUpload = computed(() => session.me?.groups.find((g) => g.id === props.evening.groupId)?.canUpload ?? false);

let loadSeq = 0;

/** background: Nachladen durch ein Live-Signal; scheitert es, bleibt der angezeigte Stand stehen */
async function load(background = false) {
  const seq = ++loadSeq;
  try {
    const { items } = await api.listEntries(props.evening.groupId, { playedOn: props.evening.date, pageSize: MAX_ENTRIES });
    if (seq !== loadSeq) return;
    entries.value = items;
    reviewCount.value = items.filter((e) => e.status === 'review').length;
    loadError.value = null;
  } catch (e) {
    if (seq === loadSeq && !background) loadError.value = (e as Error).message;
  }
}

/** Auswählen genügt: Das Datum steht durch den Abend fest, auch bei Spielen nach Mitternacht */
async function upload(e: Event) {
  const input = e.target as HTMLInputElement;
  const files = [...(input.files ?? [])];
  input.value = '';
  uploadError.value = null;
  const failed: string[] = [];
  let reason = '';
  for (const [i, file] of files.entries()) {
    uploading.value = { current: i + 1, total: files.length };
    try {
      await api.upload(props.evening.groupId, await shrink(file), props.evening.date);
    } catch (err) {
      failed.push(file.name);
      reason = (err as Error).message;
    }
  }
  uploading.value = null;
  if (failed.length) uploadError.value = `Nicht hochgeladen: ${failed.join(', ')}. ${reason}`;
  await load();
}

watch(
  () => props.evening.date,
  () => {
    entries.value = null;
    void load();
  },
  { immediate: true },
);
useLive((c) => c.type === 'entry', () => load(true));
</script>

<template>
  <section>
    <div class="games-actions">
      <label v-if="canUpload" class="upload" :class="{ busy: uploading }">
        <input type="file" accept="image/jpeg,image/png,image/webp" multiple :disabled="!!uploading" @change="upload" />
        <span v-if="uploading" aria-busy="true">
          Wird hochgeladen<template v-if="uploading.total > 1"> ({{ uploading.current }} von {{ uploading.total }})</template> …
        </span>
        <span v-else>📷 Foto der Anzeige</span>
      </label>
      <RouterLink
        v-if="evening.attendees.length > 1"
        :to="{ name: 'lanes', params: { id: evening.id } }"
        role="button"
        class="secondary outline"
      >
        🎳 Bahnen auslosen
      </RouterLink>
    </div>
    <p v-if="uploadError" class="msg-error" role="alert">{{ uploadError }}</p>

    <p v-if="loadError" class="msg-error">Spiele konnten nicht geladen werden: {{ loadError }}</p>
    <p v-else-if="entries === null" aria-busy="true">Spiele werden geladen …</p>
    <p v-else-if="entries.length === 0" class="muted empty">Noch keine Spiele vom {{ formatDate(evening.date) }}.</p>
    <template v-else>
      <EntryCard v-for="entry in entries" :key="entry.id" :entry="entry" :evening-id="evening.id" @changed="load()" />
      <small class="muted">Hier stehen alle Fotos der Gruppe vom {{ formatDate(evening.date) }}.</small>
    </template>
  </section>
</template>

<style scoped>
.muted {
  color: var(--pico-muted-color);
}
.empty {
  padding: 1.5rem 0;
  text-align: center;
}
.games-actions {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(13rem, 1fr));
  gap: 0.5rem;
  margin-bottom: 1rem;
}
.games-actions > * {
  margin: 0;
}
/* Sieht aus wie ein Button, ist aber die Dateiauswahl selbst: ein Tipp, dann Kamera oder Galerie */
.upload {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 3rem;
  padding: 0.5rem 1rem;
  border-radius: var(--pico-border-radius);
  background: var(--pico-primary-background);
  color: var(--pico-primary-inverse);
  cursor: pointer;
}
.upload.busy {
  opacity: 0.7;
}
.upload input {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  margin: 0;
  opacity: 0;
  cursor: pointer;
}
.upload:focus-within {
  outline: 3px solid var(--pico-primary-focus);
  outline-offset: 1px;
}
</style>
