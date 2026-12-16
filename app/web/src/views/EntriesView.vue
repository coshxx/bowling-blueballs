<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { api } from '../api';
import EntryCard from '../components/EntryCard.vue';
import { dateFromFilename, todayYmd } from '../format';
import { useLive } from '../live';
import { currentGroup, session } from '../session';
import type { Entry } from '../types';

const PAGE_SIZE = 5;

const route = useRoute();
const router = useRouter();

const entries = ref<Entry[]>([]);
const total = ref(0);
const filter = ref<'all' | 'review'>('all');
/** Seite steht in der URL, damit „Zurück“ aus der Detailansicht wieder auf derselben Seite landet */
const page = computed(() => {
  const n = Number(route.query.seite);
  return Number.isInteger(n) && n > 1 ? n : 1;
});
const pageCount = computed(() => Math.max(1, Math.ceil(total.value / PAGE_SIZE)));

function goTo(p: number) {
  const { seite: _, ...rest } = route.query;
  void router.push({ query: p > 1 ? { ...rest, seite: String(p) } : rest });
}
const loadError = ref<string | null>(null);

const fileInput = ref<HTMLInputElement | null>(null);
const playedOn = ref(todayYmd());
const uploading = ref(false);
/** Zuletzt hochgeladenes Foto, um dessen Analyse zu verfolgen */
const uploaded = ref<Entry | null>(null);
const uploadError = ref<string | null>(null);

let loadSeq = 0;

/** background: Nachladen durch ein Live-Signal; scheitert es, bleibt der angezeigte Stand stehen */
async function load(background = false) {
  const seq = ++loadSeq;
  if (!currentGroup.value) {
    entries.value = [];
    total.value = 0;
    return;
  }
  try {
    const res = await api.listEntries(currentGroup.value.id, {
      filter: filter.value === 'review' ? 'review' : undefined,
      page: page.value,
      pageSize: PAGE_SIZE,
    });
    if (seq !== loadSeq) return; // inzwischen wurde eine andere Seite angefordert
    entries.value = res.items;
    total.value = res.total;
    loadError.value = null;
    if (uploaded.value) {
      const { id } = uploaded.value;
      // Steht es nicht auf dieser Seite, einzeln holen; null, wenn es inzwischen gelöscht wurde
      const latest = res.items.find((e) => e.id === id) ?? (await api.getEntry(id).catch(() => null));
      if (uploaded.value?.id === id) uploaded.value = latest;
      if (seq !== loadSeq) return;
    }
    // z. B. nach dem Löschen des letzten Eintrags einer Seite
    if (res.items.length === 0 && page.value > 1) {
      goTo(Math.max(1, Math.ceil(res.total / PAGE_SIZE)));
    }
  } catch (e) {
    if (seq === loadSeq && !background) loadError.value = (e as Error).message;
  }
}

function onFileChange() {
  const file = fileInput.value?.files?.[0];
  if (file) {
    playedOn.value = dateFromFilename(file.name) ?? todayYmd();
  }
}

const MAX_EDGE = 2000;

/** Handy-Fotos (oft 5–12 MB) vor dem Upload verkleinern; bei jedem Problem geht das Original raus */
async function shrink(file: File): Promise<File> {
  if (file.type !== 'image/jpeg' && file.type !== 'image/png' && file.type !== 'image/webp') return file;
  try {
    const bmp = await createImageBitmap(file, { imageOrientation: 'from-image' });
    const scale = Math.min(1, MAX_EDGE / Math.max(bmp.width, bmp.height));
    if (scale === 1 && file.size < 3 * 1024 * 1024) {
      bmp.close();
      return file;
    }
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(bmp.width * scale);
    canvas.height = Math.round(bmp.height * scale);
    canvas.getContext('2d')!.drawImage(bmp, 0, 0, canvas.width, canvas.height);
    bmp.close();
    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.9));
    if (!blob || blob.size >= file.size) return file;
    return new File([blob], file.name.replace(/\.\w+$/, '') + '.jpg', { type: 'image/jpeg', lastModified: file.lastModified });
  } catch {
    return file;
  }
}

async function upload() {
  const file = fileInput.value?.files?.[0];
  if (!file || !currentGroup.value) {
    uploadError.value = 'Bitte zuerst ein Bild auswählen.';
    return;
  }
  uploading.value = true;
  uploaded.value = null;
  uploadError.value = null;
  try {
    uploaded.value = await api.upload(currentGroup.value.id, await shrink(file), playedOn.value);
    fileInput.value!.value = '';
    playedOn.value = todayYmd();
    if (page.value > 1) goTo(1);
    else await load();
  } catch (e) {
    uploadError.value = (e as Error).message;
  } finally {
    uploading.value = false;
  }
}

// Gruppe oder Filter gewechselt: zurück auf Seite 1 (der Seitenwechsel lädt dann neu)
watch([() => session.groupId, filter], ([groupId], [oldGroupId]) => {
  if (groupId !== oldGroupId) uploaded.value = null;
  if (page.value > 1) goTo(1);
  else void load();
}, { immediate: true });
watch(page, () => void load());
useLive((c) => c.type === 'entry', () => load(true));
</script>

<template>
  <template v-if="!currentGroup">
    <article v-if="session.me?.user.isAdmin">
      Es gibt noch keine Gruppe. Lege in der <RouterLink :to="{ name: 'admin' }">Verwaltung</RouterLink> eine an.
    </article>
    <article v-else>Du bist noch in keiner Gruppe. Ein Admin muss dich aufnehmen.</article>
  </template>

  <template v-else>
    <article v-if="currentGroup.canUpload">
      <form @submit.prevent="upload">
        <div class="grid">
          <label>
            Foto der Anzeige
            <input
              ref="fileInput"
              type="file"
              accept="image/jpeg,image/png,image/webp"
              :disabled="uploading"
              @change="onFileChange"
            />
            <small>JPG, PNG oder WebP, maximal 20 MB. Hochladen in „{{ currentGroup.name }}“.</small>
          </label>
          <label>
            Spieldatum
            <input v-model="playedOn" type="date" required :disabled="uploading" />
            <small>Wird aus dem Dateinamen übernommen, wenn möglich.</small>
          </label>
        </div>
        <button type="submit" :aria-busy="uploading" :disabled="uploading">Hochladen</button>
      </form>
      <p v-if="uploaded" role="status" class="upload-status">
        <span v-if="uploaded.status === 'pending'" aria-busy="true">Hochgeladen, wartet auf die Analyse …</span>
        <span v-else-if="uploaded.status === 'running'" aria-busy="true">Foto wird analysiert …</span>
        <span v-else-if="uploaded.status === 'failed'" class="msg-error">Die Analyse ist fehlgeschlagen.</span>
        <template v-else-if="uploaded.status === 'review'">
          <span class="msg-ok">Fertig analysiert!</span>
          <RouterLink v-if="uploaded.can.approve" :to="{ name: 'entry', params: { id: uploaded.id } }" role="button" class="small">
            Jetzt prüfen
          </RouterLink>
          <span v-else>Jetzt muss es jemand anderes prüfen und freigeben.</span>
        </template>
        <span v-else class="msg-ok">Freigegeben<template v-if="uploaded.approvedBy"> von {{ uploaded.approvedBy }}</template>.</span>
      </p>
      <p v-if="uploadError" class="msg-error">{{ uploadError }}</p>
    </article>

    <div class="filter" role="group">
      <button type="button" :class="{ outline: filter !== 'all' }" @click="filter = 'all'">Alle</button>
      <button type="button" :class="{ outline: filter !== 'review' }" @click="filter = 'review'">Zu prüfen</button>
    </div>

    <p v-if="loadError" class="msg-error">Einträge konnten nicht geladen werden: {{ loadError }}</p>
    <p v-else-if="entries.length === 0">{{ filter === 'review' ? 'Nichts zu prüfen.' : 'Noch keine Einträge.' }}</p>
    <EntryCard v-for="entry in entries" :key="entry.id" :entry="entry" @changed="load" />

    <nav v-if="pageCount > 1" class="pager" aria-label="Seiten">
      <button type="button" class="small outline" :disabled="page <= 1" @click="goTo(page - 1)">« Zurück</button>
      <span>Seite {{ page }} von {{ pageCount }} · {{ total }} Einträge</span>
      <button type="button" class="small outline" :disabled="page >= pageCount" @click="goTo(page + 1)">Weiter »</button>
    </nav>
  </template>
</template>

<style scoped>
.upload-status {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem 1rem;
  margin: 0;
}
.filter {
  max-width: 20rem;
}
.pager {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
  margin-bottom: 2rem;
}
</style>
