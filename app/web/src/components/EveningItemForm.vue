<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue';
import { api } from '../api';
import { centsToInput, formatEuro, parseEuro } from '../format';
import type { Evening, EveningAttendee, MenuItem } from '../types';

/** Ausführlich eintragen: geteilte Positionen, größere Mengen, abweichende Preise. Das Übliche geht über die Kacheln. */
const props = defineProps<{
  evening: Evening;
  menu: MenuItem[];
  /** Namen geteilter Positionen an dieser Location (Vorschläge ohne Preis) */
  sharedNames: string[];
  busy: boolean;
  run: (action: () => Promise<Evening | void>) => Promise<void>;
}>();
/** Neue Artikel und Preise stehen jetzt auf der Karte */
const emit = defineEmits<{ added: [] }>();

const NEW_PLAYER = '__new__';

const details = ref<HTMLDetailsElement | null>(null);
const itemInput = ref<HTMLInputElement | null>(null);

const mode = ref<'single' | 'shared'>('shared');
const playerChoice = ref('');
const newPlayerName = ref('');
const shareIds = ref<number[]>([]);
const containedIn = ref('');
const itemName = ref('');
const quantity = ref(1);
const priceText = ref('');
/** Preis von Hand geändert? Dann überschreibt die Artikelauswahl ihn nicht mehr */
const priceTouched = ref(false);

const attendees = computed(() => props.evening.attendees);
const sharedItems = computed(() => props.evening.items.filter((i) => i.shared));

// Auswahlen auf Teilnehmer und Positionen beschränken, die es noch gibt
watch(
  () => props.evening,
  (e) => {
    const isAttendee = (id: number) => e.attendees.some((a) => a.playerId === id);
    shareIds.value = shareIds.value.filter(isAttendee);
    if (playerChoice.value && playerChoice.value !== NEW_PLAYER && !isAttendee(Number(playerChoice.value))) playerChoice.value = '';
    if (containedIn.value && !e.items.some((i) => i.id === Number(containedIn.value))) containedIn.value = '';
  },
);

const formError = computed(() => {
  if (mode.value === 'single') {
    if (!playerChoice.value) return 'Bitte eine Person wählen.';
    if (playerChoice.value === NEW_PLAYER && !newPlayerName.value.trim()) return 'Name der neuen Person fehlt.';
  } else if (shareIds.value.length === 0) {
    return 'Mindestens eine Person muss mitzahlen.';
  }
  if (!itemName.value.trim()) return 'Bitte einen Artikel eingeben.';
  if (!Number.isInteger(quantity.value) || quantity.value < 1) return 'Die Menge muss mindestens 1 sein.';
  if (parseEuro(priceText.value) === null) return 'Bitte einen Preis wie 4,80 eingeben.';
  return null;
});

function setMode(next: 'single' | 'shared') {
  mode.value = next;
  // Geteilt: standardmäßig zahlen alle Teilnehmer mit
  if (next === 'shared') shareIds.value = attendees.value.map((a) => a.playerId);
}

/** Frisch aufgeklappt: alle vorauswählen, die inzwischen dabei sind */
function onToggle() {
  if (!details.value?.open || mode.value !== 'shared') return;
  if (!itemName.value.trim() || shareIds.value.length === 0) setMode('shared');
}

function onItemInput() {
  // Geteilte Positionen kosten jedes Mal anders, dafür gibt es keinen Preisvorschlag
  if (mode.value === 'shared') return;
  const known = props.menu.find((m) => m.name.toLowerCase() === itemName.value.trim().toLowerCase());
  if (known && !priceTouched.value) priceText.value = centsToInput(known.priceCents);
}

function onPlayerChange() {
  if (playerChoice.value !== NEW_PLAYER) newPlayerName.value = '';
}

function resetItemFields() {
  itemName.value = '';
  quantity.value = 1;
  priceText.value = '';
  priceTouched.value = false;
  containedIn.value = '';
}

async function submit() {
  if (formError.value) return;
  const newName = mode.value === 'single' && playerChoice.value === NEW_PLAYER ? newPlayerName.value.trim() : null;
  let created: EveningAttendee | undefined;
  await props.run(async () => {
    const target =
      mode.value === 'shared'
        ? { sharedWith: shareIds.value }
        : {
            ...(newName ? { newPlayerName: newName } : { playerId: Number(playerChoice.value) }),
            ...(containedIn.value ? { containedInId: Number(containedIn.value) } : {}),
          };
    const result = await api.addConsumption(props.evening.id, {
      ...target,
      itemName: itemName.value.trim(),
      quantity: quantity.value,
      unitCents: parseEuro(priceText.value)!,
    });
    if (newName) created = result.attendees.find((a) => a.playerName.toLowerCase() === newName.toLowerCase());
    resetItemFields();
    emit('added');
    return result;
  });
  if (created) {
    playerChoice.value = String(created.playerId);
    newPlayerName.value = '';
  }
}

/** Geteilte Position eintragen, ohne Reste vom letzten Mal; name = was schon getippt wurde */
function openShared(name: string) {
  // Direkt am Element statt über Vue: iOS öffnet die Tastatur nur, wenn das Feld noch im selben Tipp den Fokus bekommt
  if (details.value) details.value.open = true;
  resetItemFields();
  setMode('shared');
  itemName.value = name;
  itemInput.value?.focus({ preventScroll: true });
  void nextTick(() => itemInput.value?.scrollIntoView({ block: 'center' }));
}
defineExpose({ openShared });
</script>

<template>
  <details ref="details" class="more" @toggle="onToggle">
    <summary>Geteilt oder ausführlich eintragen</summary>
    <div role="group" class="mode">
      <button type="button" :class="{ outline: mode !== 'shared' }" @click="setMode('shared')">Geteilt</button>
      <button type="button" :class="{ outline: mode !== 'single' }" @click="setMode('single')">Für eine Person</button>
    </div>
    <form class="add-form" @submit.prevent="submit">
      <template v-if="mode === 'single'">
        <label>
          Person
          <select v-model="playerChoice" :disabled="busy" @change="onPlayerChange">
            <option value="">– bitte wählen –</option>
            <option v-for="a in attendees" :key="a.playerId" :value="String(a.playerId)">{{ a.playerName }}</option>
            <option :value="NEW_PLAYER">+ Neue Person …</option>
          </select>
        </label>
        <label v-if="playerChoice === NEW_PLAYER">
          Name
          <input v-model="newPlayerName" maxlength="40" :disabled="busy" />
        </label>
      </template>
      <label class="item">
        Artikel
        <input
          ref="itemInput"
          v-model="itemName"
          list="menu-items"
          maxlength="60"
          autocomplete="off"
          :placeholder="mode === 'shared' ? 'z. B. Bowling' : 'z. B. Pils 0,5'"
          :disabled="busy"
          @input="onItemInput"
        />
        <datalist id="menu-items">
          <template v-if="mode === 'shared'">
            <option v-for="n in sharedNames" :key="n" :value="n"></option>
          </template>
          <template v-else>
            <option v-for="m in menu" :key="m.id" :value="m.name">{{ formatEuro(m.priceCents) }}</option>
          </template>
        </datalist>
      </label>
      <label class="qty">
        Menge
        <input v-model.number="quantity" type="number" inputmode="numeric" min="1" max="99" :disabled="busy" />
      </label>
      <label class="price">
        Einzelpreis €
        <input v-model="priceText" inputmode="decimal" placeholder="4,80" :disabled="busy" @input="priceTouched = true" />
      </label>
      <label v-if="mode === 'single' && sharedItems.length" class="contained">
        Steckt in
        <select v-model="containedIn" :disabled="busy">
          <option value="">– nein –</option>
          <option v-for="s in sharedItems" :key="s.id" :value="String(s.id)">{{ s.itemName }}</option>
        </select>
      </label>
      <fieldset v-if="mode === 'shared'" class="share-list">
        <legend>Wer zahlt mit? <small class="muted">(zu gleichen Teilen)</small></legend>
        <label v-for="a in attendees" :key="a.playerId">
          <input v-model="shareIds" type="checkbox" :value="a.playerId" :disabled="busy" />
          <span>{{ a.playerName }}</span>
        </label>
      </fieldset>
      <button type="submit" :aria-busy="busy" :disabled="busy || !!formError" :title="formError ?? ''">Eintragen</button>
    </form>
    <small class="muted">
      <template v-if="mode === 'shared'">
        Zum Beispiel die Bahnen: der Betrag wird gleichmäßig verteilt. Geteilte Positionen kommen nicht auf die Karte.
      </template>
      <template v-else-if="sharedItems.length">
        „Steckt in“: z. B. Leihschuhe, die auf der Rechnung im Bowling-Betrag enthalten sind. Die Person zahlt sie allein, und
        sie werden vor dem Verteilen vom Bowling abgezogen.
      </template>
      <template v-if="mode === 'single'"> Neue Artikel landen automatisch auf der Karte von {{ evening.location?.name }}.</template>
    </small>
  </details>
</template>

<style scoped>
.muted {
  color: var(--pico-muted-color);
}
.more {
  margin: 1rem 0;
  padding: 0 0.75rem;
  border: 0;
  border-radius: var(--pico-border-radius);
  background: var(--pico-card-background-color);
  box-shadow: var(--pico-card-box-shadow);
}
.more summary {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 3rem;
  margin: 0;
}
.more > summary:not(:focus-visible) {
  color: inherit !important;
}
.more summary::after {
  flex: none;
  margin: 0;
}
.more[open] {
  padding-bottom: 0.75rem;
}
.mode {
  max-width: 22rem;
  margin-top: 0.5rem;
}
.add-form {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 0 1rem;
  margin-bottom: 0;
}
.add-form > label {
  flex: 1;
  min-width: 9rem;
}
.add-form > .item {
  flex: 2;
  min-width: 12rem;
}
.add-form > .qty {
  flex: 1 1 5rem;
  min-width: 0;
}
.add-form > .price {
  flex: 1 1 7rem;
  min-width: 0;
}
.add-form button {
  margin-bottom: var(--pico-spacing);
}
.share-list {
  display: grid;
  flex: 1 0 100%;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 9rem), 1fr));
  gap: 0 1rem;
  margin-bottom: 0.5rem;
}
.share-list label {
  display: flex;
  align-items: center;
  min-width: 0;
  min-height: 44px;
  margin: 0;
}
.share-list input {
  flex: none;
}
.share-list span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
