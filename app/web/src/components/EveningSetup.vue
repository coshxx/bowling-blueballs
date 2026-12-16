<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { api } from '../api';
import type { Evening, Location, Player } from '../types';
import LocationSelect from './LocationSelect.vue';
import UserAvatar from './UserAvatar.vue';

/** Was man einmal am Abend einstellt: Datum, Location, Bezeichnung und wer dabei ist */
const props = defineProps<{
  evening: Evening;
  players: Player[];
  locations: Location[];
  busy: boolean;
  run: (action: () => Promise<Evening | void>) => Promise<void>;
}>();
const emit = defineEmits<{ locationCreated: [location: Location]; done: []; delete: [] }>();

const editable = computed(() => props.evening.can.edit);
const ready = computed(() => props.evening.location !== null && props.evening.attendees.length > 0);
/** Teams spielen nur, sie essen und zahlen nicht */
const persons = computed(() => props.players.filter((p) => !p.isTeam));
const attendeesById = computed(() => new Map(props.evening.attendees.map((a) => [a.playerId, a])));

// Eigene Eingabefelder, damit Nachladen kein halb getipptes Feld überschreibt
const dateDraft = ref(props.evening.date);
const labelDraft = ref(props.evening.label ?? '');
const guestName = ref('');
watch(
  () => props.evening.date,
  (now, before) => {
    if (dateDraft.value === before) dateDraft.value = now;
  },
);
watch(
  () => props.evening.label ?? '',
  (now, before) => {
    if (labelDraft.value === before) labelDraft.value = now;
  },
);

function saveDate() {
  const date = dateDraft.value;
  if (date && date !== props.evening.date) void props.run(() => api.updateEvening(props.evening.id, { date }));
}

function saveLabel() {
  const label = labelDraft.value.trim().replace(/\s+/g, ' ');
  labelDraft.value = label;
  if (label !== (props.evening.label ?? '')) void props.run(() => api.updateEvening(props.evening.id, { label: label || null }));
}

function saveLocation(locationId: number | null) {
  void props.run(() => api.updateEvening(props.evening.id, { locationId }));
}

function toggleAttendee(player: Player, checked: boolean) {
  const { id } = props.evening;
  void props.run(() => (checked ? api.addAttendee(id, { playerId: player.id }) : api.removeAttendee(id, player.id)));
}

function addGuest() {
  const name = guestName.value.trim();
  if (!name) return;
  void props.run(async () => {
    const result = await api.addAttendee(props.evening.id, { newPlayerName: name });
    guestName.value = '';
    return result;
  });
}
</script>

<template>
  <section>
    <article>
      <header>Abend</header>
      <div class="grid">
        <label>
          Datum
          <input v-model="dateDraft" type="date" required :disabled="!editable || busy" @change="saveDate" />
        </label>
        <label>
          Location
          <LocationSelect
            :model-value="evening.location?.id ?? null"
            :locations="locations"
            :disabled="!editable || busy || evening.items.length > 0"
            @update:model-value="saveLocation"
            @created="(l) => emit('locationCreated', l)"
          />
          <small v-if="editable && evening.items.length" class="muted">Steht fest, sobald etwas eingetragen ist.</small>
        </label>
        <label>
          Bezeichnung <small class="muted">(optional)</small>
          <input v-model="labelDraft" maxlength="60" placeholder="z. B. Firmenfeier" :disabled="!editable || busy" @change="saveLabel" />
        </label>
      </div>
      <small v-if="evening.owner" class="muted">Angelegt von {{ evening.owner }}</small>
    </article>

    <article v-if="editable">
      <header>Wer ist dabei?</header>
      <div class="attendee-list">
        <label v-for="p in persons" :key="p.id" :title="attendeesById.get(p.id)?.locked ? 'Hat schon Positionen oder Anteile' : ''">
          <input
            type="checkbox"
            :checked="attendeesById.has(p.id)"
            :disabled="busy || attendeesById.get(p.id)?.locked"
            @change="toggleAttendee(p, ($event.target as HTMLInputElement).checked)"
          />
          <UserAvatar :name="p.name" :url="p.avatarUrl" :size="28" :zoom="false" />
          <span class="name">{{ p.name }}</span>
        </label>
      </div>
      <form class="inline-form" @submit.prevent="addGuest">
        <input v-model="guestName" maxlength="40" placeholder="Gast hinzufügen, z. B. Gerd" :disabled="busy" />
        <button type="submit" class="secondary outline" :disabled="busy || !guestName.trim()">+ Gast</button>
      </form>
    </article>

    <button v-if="editable" type="button" class="done" :disabled="!ready" @click="emit('done')">
      {{ ready ? 'Weiter zum Verzehr' : evening.location ? 'Noch niemand dabei' : 'Bitte zuerst eine Location wählen' }}
    </button>
    <button v-if="evening.can.delete" type="button" class="secondary outline small" :disabled="busy" @click="emit('delete')">
      Abend löschen
    </button>
  </section>
</template>

<style scoped>
.muted {
  color: var(--pico-muted-color);
}
.attendee-list {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 11rem), 1fr));
  gap: 0 1rem;
}
.attendee-list label {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  min-width: 0;
  min-height: 44px;
  margin: 0;
}
.attendee-list input {
  flex: none;
  margin: 0;
}
.name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.inline-form {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  margin-top: 0.75rem;
}
.inline-form input {
  flex: 1;
  min-width: 10rem;
  margin-bottom: 0;
}
.inline-form button {
  width: auto;
  margin-bottom: 0;
}
/* Am Handy volle Breite, gut mit dem Daumen zu treffen */
.done {
  display: block;
  width: 100%;
  max-width: 24rem;
  margin-bottom: 1.5rem;
}
</style>
