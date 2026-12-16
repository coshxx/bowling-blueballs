<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import { formatEuro } from '../format';
import type { EveningAttendee, EveningItem, MenuItem, Order } from '../types';
import OrderToast, { type OrderFeedback } from './OrderToast.vue';
import UserAvatar from './UserAvatar.vue';

/** Getippt, aber noch nicht vom Server bestätigt; delta -1 = rückgängig gemacht */
export interface PendingOrder {
  playerIds: number[];
  menuItemId: number;
  delta: 1 | -1;
}

const props = defineProps<{
  attendees: EveningAttendee[];
  items: EveningItem[];
  menu: MenuItem[];
  pending: PendingOrder[];
  feedback: OrderFeedback | null;
}>();
const emit = defineEmits<{
  order: [order: Order, name: string];
  /** Eins wieder wegnehmen */
  remove: [menuItem: MenuItem, playerId: number];
  undo: [];
  /** Geteilte Position eintragen, name = was schon getippt wurde */
  shared: [name: string];
}>();

/** Ausgewählte Teilnehmer; null = geschlossen */
const selected = defineModel<number[] | null>({ required: true });

const dialog = ref<HTMLDialogElement | null>(null);
/** Kacheln, Suche bzw. Name eines neuen Artikels, oder dessen Preis */
const step = ref<'tiles' | 'search' | 'price'>('tiles');
const search = ref('');
const searchInput = ref<HTMLInputElement | null>(null);
/** Mehrere Personen für eine Runde auswählen */
const multi = ref(false);

const people = computed(() => props.attendees.filter((a) => selected.value?.includes(a.playerId)));
const single = computed(() => (!multi.value && people.value.length === 1 ? people.value[0] : null));
const allSelected = computed(() => people.value.length === props.attendees.length);

function quantityOf(menuItemId: number, playerId?: number): number {
  const saved = props.items
    .filter((i) => i.menuItemId === menuItemId && (playerId === undefined || i.playerId === playerId))
    .reduce((sum, i) => sum + i.quantity, 0);
  const open = props.pending
    .filter((p) => p.menuItemId === menuItemId)
    .reduce((sum, p) => sum + p.delta * (playerId === undefined ? p.playerIds.length : Number(p.playerIds.includes(playerId))), 0);
  return saved + open;
}

/** Steckt der Artikel heute schon in einer geteilten Position (Leihschuhe in der Bahn), gilt das auch fürs nächste Mal */
function containerOf(menuItemId: number): EveningItem | null {
  const last = props.items.filter((i) => i.menuItemId === menuItemId).at(-1);
  return props.items.find((i) => i.id === last?.containedInId) ?? null;
}

/** Beliebtes zuerst: was heute am meisten bestellt wurde, danach was hier sonst gut geht.
 *  Reihenfolge nur beim Öffnen oder Personenwechsel neu bestimmen, sonst springen die Kacheln unter dem Finger weg */
const order = ref<{ id: number; today: number }[]>([]);
function sortTiles() {
  order.value = props.menu
    .map((m) => ({ id: m.id, name: m.name, today: quantityOf(m.id), uses: m.uses }))
    .sort((a, b) => b.today - a.today || b.uses - a.uses || a.name.localeCompare(b.name))
    .map(({ id, today }) => ({ id, today }));
}

/** Gewählte Person ganz ins Bild holen und die Kacheln wieder von oben zeigen */
async function reveal() {
  await nextTick();
  dialog.value?.querySelector('.person.on')?.scrollIntoView({ inline: 'center', block: 'nearest' });
  dialog.value?.querySelector('.tiles')?.scrollTo({ top: 0 });
}

const tiles = computed(() => {
  const rank = new Map(order.value.map((o, i) => [o.id, i]));
  const query = step.value === 'search' ? nameKey(search.value) : '';
  return props.menu
    .filter((m) => nameKey(m.name).includes(query))
    .sort((a, b) => (rank.get(a.id) ?? Infinity) - (rank.get(b.id) ?? Infinity) || a.name.localeCompare(b.name))
    .map((m) => ({
      menuItem: m,
      count: single.value ? quantityOf(m.id, single.value.playerId) : 0,
      container: containerOf(m.id),
    }));
});

const sections = computed(() => {
  if (step.value === 'search') return [{ title: null, tiles: tiles.value }];
  const hot = new Set(order.value.filter((o) => o.today > 0).map((o) => o.id));
  if (hot.size === 0) return [{ title: 'Beliebt auf der Karte', tiles: tiles.value }];
  return [
    { title: '🔥 Heute beliebt', tiles: tiles.value.filter((t) => hot.has(t.menuItem.id)) },
    { title: 'Von der Karte', tiles: tiles.value.filter((t) => !hot.has(t.menuItem.id)) },
  ].filter((s) => s.tiles.length);
});

// --- Suchen oder neuer Artikel: Name → Preis ---

/** Wie im Backend */
const MAX_CENTS = 100_000;

function cleanName(name: string): string {
  return name.trim().replace(/\s+/g, ' ');
}

/** Wie im Backend: Namen ohne Rücksicht auf Groß-/Kleinschreibung und doppelte Leerzeichen */
function nameKey(name: string): string {
  return cleanName(name).toLowerCase();
}

const newName = computed(() => cleanName(search.value));
const known = computed(() => props.menu.find((m) => nameKey(m.name) === nameKey(search.value)) ?? null);

/** Betrag wie an der Kasse: Ziffern rücken von rechts nach */
const cents = ref(0);
/** Steckt in dieser geteilten Position, z. B. Leihschuhe in der Bahn */
const containedIn = ref<number | null>(null);
const containers = computed(() => props.items.filter((i) => i.shared));

function openSearch() {
  step.value = 'search';
  search.value = '';
  // Im selben Tipp fokussieren, sonst öffnet iOS die Tastatur nicht: Das Feld ist immer da, nur versteckt
  searchInput.value?.focus();
}

function openPrice() {
  if (!newName.value) return;
  // Gibt es ihn schon, reicht ein Tipp – ohne Umweg über den Preis
  if (known.value) return orderItem(known.value);
  cents.value = 0;
  containedIn.value = null;
  step.value = 'price';
  searchInput.value?.blur();
}

function press(key: string) {
  const next = key === '⌫' ? Math.floor(cents.value / 10) : Number(`${cents.value}${key}`);
  if (next <= MAX_CENTS) cents.value = next;
}

/** Am Rechner geht das Tastenfeld auch über die Tastatur */
function onKeydown(e: KeyboardEvent) {
  if (step.value !== 'price') return;
  if (/^\d$/.test(e.key)) press(e.key);
  else if (e.key === 'Backspace') press('⌫');
  else if (e.key === 'Enter') orderNew();
  else return;
  e.preventDefault();
}

function orderItem(menuItem: MenuItem) {
  if (people.value.length === 0) return;
  const container = containerOf(menuItem.id);
  emit(
    'order',
    {
      playerIds: people.value.map((p) => p.playerId),
      menuItemId: menuItem.id,
      unitCents: menuItem.priceCents,
      ...(container ? { containedInId: container.id } : {}),
    },
    menuItem.name,
  );
  step.value = 'tiles';
}

const LINGER_MS = 700;
/** Das Minus bleibt nach dem letzten Stück kurz wirkungslos stehen, sonst bestellt der nächste schnelle Tipp wieder eins */
const lingering = ref<number | null>(null);
let lingerTimer: number | undefined;

function removeItem(menuItem: MenuItem, count: number) {
  clearTimeout(lingerTimer);
  lingering.value = menuItem.id;
  lingerTimer = window.setTimeout(() => (lingering.value = null), LINGER_MS);
  if (count > 0 && single.value) emit('remove', menuItem, single.value.playerId);
}
onBeforeUnmount(() => clearTimeout(lingerTimer));

function orderNew() {
  if (people.value.length === 0 || !newName.value || cents.value === 0) return;
  justCreated.value = nameKey(newName.value);
  emit(
    'order',
    {
      playerIds: people.value.map((p) => p.playerId),
      itemName: newName.value,
      unitCents: cents.value,
      ...(containedIn.value !== null ? { containedInId: containedIn.value } : {}),
    },
    newName.value,
  );
  step.value = 'tiles';
}

/** Sobald der neue Artikel auf der Karte steht, rückt er zu den heute beliebten auf */
const justCreated = ref<string | null>(null);
watch(
  () => props.menu.some((m) => nameKey(m.name) === justCreated.value && quantityOf(m.id) > 0),
  (arrived) => {
    if (!arrived) return;
    justCreated.value = null;
    sortTiles();
  },
);

/** Ein Schritt zurück: Preis → Name → Kacheln → zu */
function back() {
  if (step.value === 'price') step.value = 'search';
  else if (step.value === 'search') step.value = 'tiles';
  else close();
}
defineExpose({ back });

function onCancel(e: Event) {
  if (step.value === 'tiles') return;
  e.preventDefault();
  back();
}

function pick(playerId: number) {
  if (!multi.value) {
    selected.value = [playerId];
    sortTiles();
    void reveal();
  } else if (selected.value?.includes(playerId)) {
    selected.value = selected.value.filter((id) => id !== playerId);
  } else {
    selected.value = [...(selected.value ?? []), playerId];
  }
}

function toggleMulti() {
  multi.value = !multi.value;
  if (!multi.value) selected.value = [people.value[0]?.playerId ?? props.attendees[0].playerId];
  sortTiles();
}

function toggleAll() {
  selected.value = allSelected.value ? [] : props.attendees.map((a) => a.playerId);
}

function close() {
  selected.value = null;
}

function shared() {
  // Sofort schließen: iOS öffnet die Tastatur nur, wenn das Feld noch im selben Tipp den Fokus bekommt
  dialog.value?.close();
  emit('shared', newName.value);
}

watch(
  () => selected.value !== null,
  (open) => {
    if (open) {
      multi.value = false;
      step.value = 'tiles';
      sortTiles();
      dialog.value?.showModal();
      void reveal();
    } else if (dialog.value?.open) {
      dialog.value.close();
    }
    // Die Seite dahinter soll nicht mitscrollen
    document.documentElement.style.overflow = open ? 'hidden' : '';
  },
);
onBeforeUnmount(() => (document.documentElement.style.overflow = ''));
</script>

<template>
  <dialog ref="dialog" class="sheet" aria-label="Schnell eintragen" @close="close" @cancel="onCancel" @click.self="close" @keydown="onKeydown">
    <article v-if="selected" :class="{ tall: step === 'search' }">
      <div class="head">
        <button v-if="step !== 'tiles'" type="button" class="small secondary outline" aria-label="Einen Schritt zurück" @click="back">←</button>
        <div class="who">
          <strong>{{ single ? single.playerName : `Runde für ${people.length}` }}</strong>
          <small v-if="single" class="muted">bisher {{ formatEuro(single.amountCents) }}</small>
          <button v-else-if="step === 'tiles'" type="button" class="small secondary outline" @click="toggleAll">{{ allSelected ? 'Keiner' : 'Alle' }}</button>
        </div>
        <button v-if="step === 'tiles' && attendees.length > 1" type="button" class="small" :class="{ outline: !multi }" :aria-pressed="multi" @click="toggleMulti">
          Runde
        </button>
        <button type="button" class="small secondary outline" aria-label="Schließen" @click="close">✕</button>
      </div>

      <div v-if="step === 'tiles'" class="people">
        <button
          v-for="a in attendees"
          :key="a.playerId"
          type="button"
          class="person"
          :class="{ on: selected.includes(a.playerId) }"
          :aria-pressed="selected.includes(a.playerId)"
          @click="pick(a.playerId)"
        >
          <UserAvatar :name="a.playerName" :url="a.avatarUrl" :size="40" :zoom="false" />
          <span>{{ a.playerName }}</span>
        </button>
      </div>

      <button v-if="step === 'tiles'" type="button" class="secondary outline open-search" :disabled="people.length === 0" @click="openSearch">
        🔍 Suchen oder neuer Artikel
      </button>
      <form class="search" :class="{ away: step !== 'search' }" @submit.prevent="openPrice">
        <input
          ref="searchInput"
          v-model="search"
          maxlength="60"
          autocomplete="off"
          enterkeyhint="next"
          aria-label="Artikel suchen oder neu anlegen"
          placeholder="Was soll’s sein?"
          :tabindex="step === 'search' ? 0 : -1"
        />
        <button v-if="newName && !known" type="submit" class="create">
          <span>＋ „{{ newName }}“ neu</span><span aria-hidden="true">Preis →</span>
        </button>
      </form>

      <div v-if="step !== 'price'" class="tiles">
        <p v-if="menu.length === 0 && !newName" class="muted empty">Die Karte ist noch leer. Leg oben den ersten Artikel an.</p>
        <template v-for="s in sections" :key="s.title ?? 'search'">
          <h3 v-if="s.title && s.tiles.length" class="section">{{ s.title }}</h3>
          <div v-for="t in s.tiles" :key="t.menuItem.id" class="tile-box">
            <button type="button" class="tile" :disabled="people.length === 0" @click="orderItem(t.menuItem)">
              <span class="tile-name">{{ t.menuItem.name }}</span>
              <span class="tile-price">
                {{ formatEuro(t.menuItem.priceCents) }}
                <small v-if="t.container">in {{ t.container.itemName }}</small>
              </span>
              <span v-if="t.count > 0" class="tile-count"><span>×{{ t.count }}</span></span>
            </button>
            <button
              v-if="single && (t.count > 0 || lingering === t.menuItem.id)"
              type="button"
              class="minus"
              :class="{ spent: t.count <= 0 }"
              :aria-label="`${t.menuItem.name} eins weniger`"
              @click="removeItem(t.menuItem, t.count)"
            >
              <span aria-hidden="true"></span>
            </button>
          </div>
        </template>
        <button v-if="step === 'search'" type="button" class="tile other" @click="shared">Geteilt, z. B. Bahn …</button>
      </div>

      <!-- Preis wie an der Kasse: 4 8 0 → 4,80 € -->
      <div v-else class="price">
        <div class="display">
          <span class="display-name">{{ newName }}</span>
          <output :class="{ zero: cents === 0 }">{{ formatEuro(cents) }}</output>
        </div>
        <div v-if="containers.length" class="containers">
          <button
            v-for="c in containers"
            :key="c.id"
            type="button"
            class="small"
            :class="{ outline: containedIn !== c.id }"
            :aria-pressed="containedIn === c.id"
            @click="containedIn = containedIn === c.id ? null : c.id"
          >
            steckt in {{ c.itemName }}
          </button>
        </div>
        <div class="keypad">
          <button
            v-for="k in ['1', '2', '3', '4', '5', '6', '7', '8', '9', '00', '0', '⌫']"
            :key="k"
            type="button"
            class="secondary outline"
            :aria-label="k === '⌫' ? 'Ziffer löschen' : k"
            @click="press(k)"
          >
            {{ k }}
          </button>
        </div>
        <button type="button" class="confirm" :disabled="cents === 0 || people.length === 0" @click="orderNew">
          Für {{ single ? single.playerName : `${people.length} Personen` }} eintragen
        </button>
      </div>

      <!-- Platz ist immer reserviert, damit die Kacheln beim Eintragen nicht verrutschen -->
      <div v-if="step === 'tiles'" class="foot">
        <OrderToast v-if="feedback" :feedback="feedback" @undo="emit('undo')" />
        <small v-else class="muted">{{ people.length ? 'Antippen trägt sofort ein.' : 'Wähle oben, wer etwas bekommt.' }}</small>
      </div>
    </article>
  </dialog>
</template>

<style scoped>
.muted {
  color: var(--pico-muted-color);
}
.sheet {
  align-items: flex-end;
  padding: 0;
}
.sheet > article {
  display: flex;
  flex-direction: column;
  width: 100%;
  max-width: 40rem;
  max-height: 88vh;
  max-height: 88dvh;
  margin: 0;
  padding: 0.75rem 0.75rem env(safe-area-inset-bottom);
  overflow: hidden;
  border-radius: 1rem 1rem 0 0;
}
.sheet button {
  margin: 0;
  touch-action: manipulation;
}
.head {
  display: flex;
  align-items: center;
  gap: 0.5rem;
}
.head > button {
  flex: none;
}
.who {
  display: flex;
  flex: 1;
  flex-wrap: wrap;
  align-items: center;
  gap: 0 0.6rem;
  min-width: 0;
}
.who strong {
  overflow: hidden;
  font-size: 1.15rem;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.people {
  display: flex;
  flex: none;
  gap: 0.25rem;
  margin: 0.25rem -0.75rem;
  padding: 0.25rem 0.75rem;
  overflow-x: auto;
  overscroll-behavior-x: contain;
}
.person {
  display: flex;
  flex: 0 0 4.25rem;
  flex-direction: column;
  align-items: center;
  gap: 0.2rem;
  min-width: 0;
  padding: 0.4rem 0.2rem;
  border: 2px solid transparent;
  border-radius: 0.6rem;
  background: none;
  color: inherit;
  font-size: 0.75rem;
  line-height: 1.2;
}
.person.on {
  border-color: var(--pico-primary);
  font-weight: 700;
}
.person span:last-child {
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.tiles {
  display: grid;
  flex: 1 1 auto;
  grid-template-columns: repeat(auto-fill, minmax(8rem, 1fr));
  grid-auto-rows: max-content;
  gap: 0.5rem;
  min-height: 0;
  /* Luft für den Fokusrahmen, den overflow sonst am Rand abschneidet */
  margin: -0.25rem;
  padding: 0.25rem;
  overflow-y: auto;
  overscroll-behavior: contain;
}
.section {
  grid-column: 1 / -1;
  margin: 0.15rem 0 0;
  color: var(--pico-muted-color);
  font-size: 0.8rem;
  font-weight: 700;
}
/* Hoch genug, dass das Suchfeld über der Bildschirmtastatur bleibt */
.sheet > article.tall {
  height: 88vh;
  height: 88dvh;
}
.open-search {
  flex: none;
  width: 100%;
  margin-bottom: 0.5rem !important;
  padding: 0.5rem;
}
.search {
  flex: none;
  margin: 0.5rem 0;
}
.search.away {
  position: absolute;
  margin: 0;
  opacity: 0;
  pointer-events: none;
}
.search input {
  margin: 0;
}
.search .create {
  display: flex;
  justify-content: space-between;
  gap: 0.5rem;
  width: 100%;
  margin-top: 0.5rem;
  text-align: left;
}
.create span:first-child {
  min-width: 0;
  overflow-wrap: anywhere;
}
.create span:last-child {
  flex: none;
}
.price {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  min-height: 0;
  margin: 0.25rem -0.25rem 0;
  padding: 0.25rem 0.25rem 0.75rem;
  overflow-y: auto;
}
.display {
  text-align: center;
}
.display-name {
  display: block;
  overflow: hidden;
  color: var(--pico-muted-color);
  text-overflow: ellipsis;
  white-space: nowrap;
}
.display output {
  font-size: 2.5rem;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  line-height: 1.2;
}
.display .zero {
  opacity: 0.35;
}
.containers {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 0.4rem;
}
.keypad {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 0.4rem;
}
.keypad button {
  min-height: 3rem;
  padding: 0;
  font-size: 1.35rem;
}
.keypad button:active {
  background: var(--pico-primary-background);
  color: var(--pico-primary-inverse);
}
.confirm {
  width: 100%;
}
.empty {
  grid-column: 1 / -1;
  margin: 0;
}
.tile-box {
  position: relative;
  display: flex;
  min-width: 0;
}
.tile-box .tile {
  flex: 1;
}
/* Tippfläche mindestens 44 px, sichtbar ist nur der kleinere Kreis. Gleich breit wie .tile-count, damit beide
   genau untereinander sitzen */
.minus {
  position: absolute;
  right: 0;
  bottom: 0;
  display: grid;
  place-items: center;
  width: max(44px, 2.75rem);
  height: max(44px, 2.75rem);
  padding: 0;
  border: 0;
  background: none;
  box-shadow: none;
}
.minus span {
  display: grid;
  place-items: center;
  width: 1.75rem;
  height: 1.75rem;
  border: 1px solid var(--pico-muted-color);
  border-radius: 50%;
  background: var(--pico-card-background-color);
  color: var(--pico-color);
}
/* Gezeichnet statt „−“, das säße je nach Schriftart nicht mittig */
.minus span::before {
  content: '';
  width: 0.75rem;
  height: 2px;
  border-radius: 1px;
  background: currentColor;
}
.minus:active span,
.minus:focus-visible span {
  border-color: var(--status-failed);
  color: var(--status-failed);
}
.minus.spent {
  opacity: 0.35;
}
.tile {
  position: relative;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 0.25rem;
  min-width: 0;
  min-height: 4.25rem;
  padding: 0.5rem 0.6rem;
  border: 1px solid var(--pico-muted-border-color);
  background: var(--pico-card-sectioning-background-color);
  color: inherit;
  line-height: 1.2;
  text-align: left;
}
.tile:active {
  border-color: var(--pico-primary);
  transform: scale(0.97);
}
.tile-name {
  padding-right: 2.25rem;
  font-weight: 700;
  overflow-wrap: anywhere;
}
.tile-price {
  /* Platz fürs Minus immer frei, damit die Kachel beim ersten Tipp nicht wächst */
  padding-right: 2rem;
  color: var(--pico-muted-color);
  font-size: 0.875rem;
  font-variant-numeric: tabular-nums;
}
.tile-count {
  position: absolute;
  top: 0.5rem;
  /* Rahmen der Kachel ausgleichen, das Minus liegt außerhalb davon */
  right: -1px;
  display: grid;
  place-items: center;
  width: max(44px, 2.75rem);
}
.tile-count span {
  padding: 0.1rem 0.4rem;
  border-radius: 1rem;
  background: var(--pico-primary-background);
  color: var(--pico-primary-inverse);
  font-size: 0.8rem;
  font-weight: 700;
}
.tile.other {
  justify-content: center;
  border-style: dashed;
  background: none;
}
.foot {
  display: flex;
  flex: none;
  align-items: center;
  min-height: 3.75rem;
}
</style>
