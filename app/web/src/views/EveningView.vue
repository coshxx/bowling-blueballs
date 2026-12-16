<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router';
import { api, NotFoundError } from '../api';
import EveningBilling from '../components/EveningBilling.vue';
import EveningGames from '../components/EveningGames.vue';
import EveningItemForm from '../components/EveningItemForm.vue';
import EveningPositions from '../components/EveningPositions.vue';
import EveningSetup from '../components/EveningSetup.vue';
import OrderSheet, { type PendingOrder } from '../components/OrderSheet.vue';
import OrderToast, { type OrderFeedback } from '../components/OrderToast.vue';
import UserAvatar from '../components/UserAvatar.vue';
import { EVENING_STATUS_LABELS, formatDate, formatEuro } from '../format';
import { useLive } from '../live';
import type { Evening, EveningItem, Location, MenuItem, Order, Player } from '../types';

const props = defineProps<{ id: number }>();
const route = useRoute();
const router = useRouter();

const evening = ref<Evening | null>(null);
const players = ref<Player[]>([]);
const locations = ref<Location[]>([]);
const menu = ref<MenuItem[]>([]);
/** Namen geteilter Positionen an dieser Location (Vorschläge ohne Preis) */
const sharedNames = ref<string[]>([]);
const loadError = ref<string | null>(null);
const error = ref<string | null>(null);
const busy = ref(false);

// Schnell eintragen
/** Für wen das Feld offen ist; null = zu */
const orderFor = ref<number[] | null>(null);
const pendingOrders = ref<PendingOrder[]>([]);
const feedback = ref<OrderFeedback | null>(null);
const orderSheet = ref<InstanceType<typeof OrderSheet> | null>(null);
const itemForm = ref<InstanceType<typeof EveningItemForm> | null>(null);

const editable = computed(() => evening.value?.can.edit ?? false);
const attendees = computed(() => evening.value?.attendees ?? []);
const me = computed(() => attendees.value.find((a) => a.isMe) ?? null);

// --- Tabs ---

const TABS = [
  { id: 'verzehr', label: 'Verzehr' },
  { id: 'spiele', label: 'Spiele' },
  { id: 'abrechnung', label: 'Abrechnung' },
  { id: 'einstellungen', label: 'Einstellungen' },
] as const;
type TabId = (typeof TABS)[number]['id'];

/** Was ohne Angabe in der Adresse erscheint. Wird nur beim Öffnen bestimmt: Rechnet jemand anderes ab,
 *  soll einem die Seite nicht unter dem Finger wegspringen */
const startTab = ref<TabId>('verzehr');
/** Der Tab steht in der Adresse, damit man ihn teilen kann und „Zurück“ wieder dort landet */
const tab = computed<TabId>(() => TABS.find((t) => t.id === route.query.tab)?.id ?? startTab.value);

function pickStartTab(e: Evening): TabId {
  if (e.status !== 'open') return 'abrechnung';
  return e.can.edit && (!e.location || e.attendees.length === 0) ? 'einstellungen' : 'verzehr';
}

function tabLink(id: TabId) {
  return { query: { ...route.query, tab: id } };
}

const tabsTop = ref<HTMLElement | null>(null);
/** Ist die Tab-Leiste oben angeheftet, beginnt der neue Tab direkt darunter statt irgendwo in der Mitte */
watch(tab, async () => {
  await nextTick();
  if (tabsTop.value && tabsTop.value.getBoundingClientRect().top < 0) tabsTop.value.scrollIntoView();
});

const gamesToReview = ref(0);

// --- Laden ---

async function loadMenu() {
  const location = evening.value?.location;
  const [items, names] = location ? await Promise.all([api.menu(location.id), api.sharedNames(location.id)]) : [[], []];
  if (evening.value?.location?.id !== location?.id) return; // inzwischen andere Location gewählt
  menu.value = items;
  sharedNames.value = names;
}
watch(
  () => evening.value?.location?.id,
  () => loadMenu().catch((err) => (error.value = (err as Error).message)),
);

/** Nach dem Eintragen; scheitert das Nachladen, holt es das nächste Signal nach */
function reloadMenu() {
  void loadMenu().catch(() => undefined);
}

function applyEvening(e: Evening) {
  evening.value = e;
  if (orderFor.value) orderFor.value = orderFor.value.filter((id) => attendeeIds.value.has(id));
  // Neue Gäste gehören ab jetzt zur Gruppe
  if (e.attendees.some((a) => !players.value.some((p) => p.id === a.playerId))) {
    void api.listPlayers(e.groupId).then((list) => (players.value = list), () => undefined);
  }
}
const attendeeIds = computed(() => new Set(attendees.value.map((a) => a.playerId)));

async function load() {
  try {
    const e = await api.getEvening(props.id);
    [players.value, locations.value] = await Promise.all([api.listPlayers(e.groupId), api.listLocations()]);
    startTab.value = pickStartTab(e);
    applyEvening(e);
    loadError.value = null;
  } catch (err) {
    loadError.value = (err as Error).message;
  }
}

/** Zählt eigene Änderungen, um überholte Antworten beim Nachladen zu erkennen */
let ownChanges = 0;

/** Änderungen von anderen übernehmen; halb ausgefüllte Formulare bleiben stehen */
async function refresh() {
  const seen = ownChanges;
  try {
    const e = await api.getEvening(props.id);
    const [p, l] = await Promise.all([api.listPlayers(e.groupId), api.listLocations()]);
    if (seen !== ownChanges) {
      triggerRefresh();
      return;
    }
    players.value = p;
    locations.value = l;
    applyEvening(e);
    loadError.value = null;
    await loadMenu();
  } catch (err) {
    if (!(err instanceof NotFoundError)) throw err;
    evening.value = null;
    loadError.value = 'Dieser Abend wurde inzwischen gelöscht.';
  }
}

/** Führt eine Änderung aus und übernimmt den zurückgegebenen Abend. */
async function run(action: () => Promise<Evening | void>) {
  ownChanges++;
  busy.value = true;
  error.value = null;
  try {
    const result = await action();
    if (result) applyEvening(result);
  } catch (err) {
    error.value = (err as Error).message;
  } finally {
    busy.value = false;
  }
}

// --- Schnell eintragen ---

const FEEDBACK_MS = 8000;
let feedbackTimer: number | undefined;
let undoLast: (() => void) | null = null;

/** Ich zuerst, sonst alphabetisch wie überall */
const orderPeople = computed(() => [...attendees.value].sort((a, b) => Number(b.isMe) - Number(a.isMe)));

function showFeedback(next: OrderFeedback, undo: (() => void) | null = null) {
  clearTimeout(feedbackTimer);
  feedback.value = next;
  undoLast = undo;
  feedbackTimer = window.setTimeout(() => (feedback.value = null), FEEDBACK_MS);
}

function namesOf(playerIds: number[]): string {
  if (playerIds.length > 2) return `${playerIds.length} Personen`;
  return attendees.value.filter((a) => playerIds.includes(a.playerId)).map((a) => a.playerName).join(' und ');
}

function placeOrder(data: Order, name: string) {
  const { playerIds, menuItemId } = data;
  const what = `${name} für ${namesOf(playerIds)}`;
  /** Neue Artikel haben noch keine Kachel, deren Zähler man vorab hochzählen könnte */
  const count = (delta: 1 | -1) => {
    if (menuItemId !== undefined) pendingOrders.value.push({ playerIds, menuItemId, delta });
  };
  const refreshMenu = async () => {
    // Der Artikel ist neu auf der Karte (oder wieder weg); scheitert das Nachladen, holt es das nächste Signal nach
    if (menuItemId === undefined) await loadMenu().catch(() => undefined);
  };
  const onError = (message: string) => showFeedback({ text: message, error: true });
  let saved = false;

  navigator.vibrate?.(10);
  count(1);
  enqueue(async () => {
    const result = await api.order(props.id, data);
    saved = true;
    await refreshMenu();
    return result;
  }, onError);

  showFeedback({ text: `${what} eingetragen`, canUndo: true }, () => {
    count(-1);
    showFeedback({ text: `${what} zurückgenommen` });
    // Kam die Bestellung nie an, gibt es nichts zurückzunehmen
    enqueue(async () => {
      if (!saved) return;
      const result = await api.undoOrder(props.id, data);
      await refreshMenu();
      return result;
    }, onError);
  });
}

/** Minus auf der Kachel: eins wieder wegnehmen, auch lange nach dem Eintragen */
function removeOne(menuItem: MenuItem, playerId: number) {
  const what = `${menuItem.name} für ${namesOf([playerId])}`;
  const onError = (message: string) => showFeedback({ text: message, error: true });
  let removed: Order | null = null;

  navigator.vibrate?.(10);
  pendingOrders.value.push({ playerIds: [playerId], menuItemId: menuItem.id, delta: -1 });
  enqueue(async () => {
    // Erst hier nachsehen: Bei schnellen Tipps ist der angezeigte Stand noch der alte. Gibt es den Artikel
    // mehrfach (anderer Preis oder „steckt in“), geht das zuletzt Eingetragene zuerst.
    const now = await api.getEvening(props.id);
    const item = now.items.filter((i) => i.playerId === playerId && i.menuItemId === menuItem.id).at(-1);
    if (!item) return now;
    const data: Order = {
      playerIds: [playerId],
      menuItemId: menuItem.id,
      unitCents: item.unitCents,
      ...(item.containedInId !== null ? { containedInId: item.containedInId } : {}),
    };
    const result = await api.undoOrder(props.id, data);
    removed = data;
    return result;
  }, onError);

  showFeedback({ text: `${what} entfernt`, canUndo: true }, () => {
    pendingOrders.value.push({ playerIds: [playerId], menuItemId: menuItem.id, delta: 1 });
    showFeedback({ text: `${what} wieder eingetragen` });
    enqueue(async () => (removed ? api.order(props.id, removed) : undefined), onError);
  });
}

/** Geteilte Position: weiter im ausführlichen Formular */
function openSharedForm(name: string) {
  orderFor.value = null;
  itemForm.value?.openShared(name);
}

// Inzwischen abgerechnet: nichts mehr einzutragen
watch(editable, (now) => {
  if (!now) orderFor.value = null;
});
// Die Zurück-Taste schließt erst das Feld, nicht die Seite
onBeforeRouteLeave(() => {
  if (orderFor.value === null) return true;
  orderSheet.value?.back();
  return false;
});
onBeforeUnmount(() => clearTimeout(feedbackTimer));

// --- Warteschlange ---

/** Schnelle Klicks nacheinander senden, damit sie sich nicht überholen */
let queue: Promise<void> = Promise.resolve();
let queued = 0;

/** Sendet eine Änderung im Hintergrund, ohne die Seite zu sperren. */
function enqueue(action: () => Promise<Evening | void>, onError: (message: string) => void) {
  ownChanges++;
  queued++;
  queue = queue.then(async () => {
    let result: Evening | void = undefined;
    try {
      result = await action();
    } catch (err) {
      onError((err as Error).message);
    }
    // Erst nach der letzten Änderung den Stand vom Server übernehmen, sonst springt die Zahl zurück
    if (queued === 1) result ??= await api.getEvening(props.id).catch(() => undefined);
    if (--queued > 0) return;
    if (result) applyEvening(result);
    pendingOrders.value = [];
  });
}

/** Ändert die Menge sofort in der Anzeige (ohne die Seite zu sperren) und speichert im Hintergrund.
 *  Die Beträge pro Person kommen mit der Antwort vom Server. */
function setQuantity(item: EveningItem, next: number) {
  const e = evening.value!;
  const local = e.items.find((i) => i.id === item.id)!;
  local.quantity = next;
  local.totalCents = next * local.unitCents;
  e.totalCents = e.items.filter((i) => i.containedInId === null).reduce((sum, i) => sum + i.totalCents, 0);
  enqueue(
    () => api.updateConsumption(item.id, { quantity: next }),
    (message) => (error.value = message),
  );
}

async function deleteEvening() {
  const e = evening.value;
  if (!e) return;
  const question = e.items.length
    ? `Abend mit ${e.items.length} ${e.items.length === 1 ? 'Position' : 'Positionen'} und ${e.attendees.length} ` +
      `${e.attendees.length === 1 ? 'Teilnehmer' : 'Teilnehmern'} löschen? Das lässt sich nicht rückgängig machen.`
    : 'Diesen Abend löschen?';
  if (!confirm(question)) return;
  await run(async () => {
    await api.deleteEvening(props.id);
    await router.push({ name: 'evenings' });
  });
}

void load();
const triggerRefresh = useLive(
  (c) => c.type === 'evening' && c.id === props.id,
  refresh,
  () => busy.value || queued > 0,
);
</script>

<template>
  <p class="back"><RouterLink :to="{ name: 'evenings' }">← Zurück zu den Abenden</RouterLink></p>
  <p v-if="loadError" class="msg-error">{{ loadError }}</p>

  <template v-if="evening">
    <hgroup class="title">
      <h2>
        {{ formatDate(evening.date) }}
        <span class="status" :class="`status-${evening.status}`">{{ EVENING_STATUS_LABELS[evening.status] }}</span>
      </h2>
      <p v-if="evening.label || evening.location" class="where">
        {{ [evening.label, evening.location?.name].filter(Boolean).join(' · ') }}
      </p>
      <p v-if="evening.items.length" class="sums">
        Gesamt <strong>{{ formatEuro(evening.totalCents) }}</strong>
        <template v-if="me && me.amountCents > 0"> · du <strong>{{ formatEuro(me.amountCents) }}</strong></template>
      </p>
    </hgroup>

    <div ref="tabsTop"></div>
    <div class="tabs">
      <nav aria-label="Bereiche des Abends">
        <RouterLink
          v-for="t in TABS"
          :key="t.id"
          :to="tabLink(t.id)"
          replace
          :class="{ on: tab === t.id, gear: t.id === 'einstellungen' }"
          :aria-current="tab === t.id ? 'page' : undefined"
          :aria-label="t.id === 'einstellungen' ? t.label : undefined"
        >
          <span v-if="t.id === 'einstellungen'" aria-hidden="true">⚙</span>
          <template v-else>{{ t.label }}</template>
          <span v-if="t.id === 'spiele' && gamesToReview" class="count" :title="`${gamesToReview} zu prüfen`">{{ gamesToReview }}</span>
          <span v-if="t.id === 'abrechnung' && evening.problems.length" class="count problem" title="Hier stimmt etwas nicht">!</span>
        </RouterLink>
      </nav>
      <!-- In der angehefteten Leiste, damit man die Meldung auch weit unten auf der Seite sieht -->
      <p v-if="error" class="msg-error error" role="alert">
        <span>{{ error }}</span>
        <button type="button" class="small secondary outline" aria-label="Meldung schließen" @click="error = null">✕</button>
      </p>
    </div>

    <!-- Alle Tabs bleiben bestehen und werden nur versteckt, damit halb ausgefüllte Felder und laufende Uploads überleben -->
    <section v-show="tab === 'verzehr'">
      <article v-if="editable" class="quick">
        <header>Wer bekommt was?</header>
        <p v-if="!evening.location || attendees.length === 0">
          {{ evening.location ? 'Es ist noch niemand dabei.' : 'Es fehlt noch die Location, zu ihr gehört die Karte.' }}
          <RouterLink :to="tabLink('einstellungen')" replace role="button" class="small">Abend einrichten</RouterLink>
        </p>
        <div v-else class="quick-people">
          <button v-for="a in orderPeople" :key="a.playerId" type="button" @click="orderFor = [a.playerId]">
            <UserAvatar :name="a.playerName" :url="a.avatarUrl" :size="48" :zoom="false" />
            <span>{{ a.playerName }}</span>
          </button>
        </div>
        <OrderSheet
          ref="orderSheet"
          v-model="orderFor"
          :attendees="orderPeople"
          :items="evening.items"
          :menu="menu"
          :pending="pendingOrders"
          :feedback="feedback"
          @order="placeOrder"
          @remove="removeOne"
          @undo="undoLast?.()"
          @shared="openSharedForm"
        />
      </article>
      <p v-for="(p, i) in evening.problems" :key="i" class="msg-error">{{ p }}</p>
      <EveningPositions :evening="evening" :busy="busy" :run="run" @quantity="setQuantity" @error="(message) => (error = message)" />
      <EveningItemForm
        v-if="editable && evening.location"
        ref="itemForm"
        :evening="evening"
        :menu="menu"
        :shared-names="sharedNames"
        :busy="busy"
        :run="run"
        @added="reloadMenu"
      />
    </section>

    <EveningGames v-show="tab === 'spiele'" v-model:review-count="gamesToReview" :evening="evening" />

    <section v-show="tab === 'abrechnung'">
      <p v-for="(p, i) in evening.problems" :key="i" class="msg-error">{{ p }}</p>
      <EveningBilling :evening="evening" :busy="busy" :run="run" />
    </section>

    <EveningSetup
      v-show="tab === 'einstellungen'"
      :evening="evening"
      :players="players"
      :locations="locations"
      :busy="busy"
      :run="run"
      @location-created="(l) => locations.push(l)"
      @done="router.replace(tabLink('verzehr'))"
      @delete="deleteEvening"
    />

    <div v-if="feedback && orderFor === null" class="floating">
      <OrderToast :feedback="feedback" @undo="undoLast?.()" />
    </div>
  </template>
</template>

<style scoped>
.quick > p {
  margin-bottom: 0;
}
.quick-people {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(4.5rem, 1fr));
  gap: 0.25rem;
}
.quick-people button {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0.3rem;
  min-width: 0;
  margin: 0;
  padding: 0.4rem 0.2rem;
  border: 0;
  background: none;
  color: inherit;
  font-size: 0.8rem;
  line-height: 1.2;
  touch-action: manipulation;
}
.quick-people button span:last-child {
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
/* Meldung bei geschlossenem Feld, am Handy über der unteren Navigation */
.floating {
  position: fixed;
  right: 0.75rem;
  bottom: 1rem;
  left: 0.75rem;
  z-index: 20;
  display: flex;
  max-width: 30rem;
  margin: 0 auto;
}
@media (max-width: 767px) {
  .floating {
    bottom: calc(4.25rem + env(safe-area-inset-bottom));
  }
}
.back {
  margin-bottom: 0.5rem;
}
.title {
  margin-bottom: 0.5rem;
}
.title h2 {
  margin-bottom: 0;
}
.title .where {
  overflow-wrap: anywhere;
}
.title .sums {
  font-variant-numeric: tabular-nums;
}
.status {
  margin-left: 0.35rem;
  font-size: 0.6em;
  font-weight: 600;
  vertical-align: middle;
}
.status-open {
  color: var(--status-running);
}
.status-billed {
  color: var(--status-review);
}
.status-settled {
  color: var(--status-approved);
}
/* Bleibt beim Scrollen oben; am Handy über die volle Breite */
.tabs {
  position: sticky;
  top: 0;
  z-index: 5;
  margin-bottom: 1rem;
  background: var(--pico-background-color);
  border-bottom: 1px solid var(--pico-muted-border-color);
}
@media (max-width: 767px) {
  .tabs {
    margin-right: -0.75rem;
    margin-left: -0.75rem;
    padding: 0 0.25rem;
  }
}
.tabs nav {
  display: flex;
  justify-content: flex-start;
}
.tabs nav a {
  display: flex;
  flex: 1 1 auto;
  align-items: center;
  justify-content: center;
  gap: 0.35rem;
  min-height: 3rem;
  margin: 0;
  padding: 0 0.4rem;
  border-bottom: 3px solid transparent;
  border-radius: 0;
  color: var(--pico-muted-color);
  font-size: 1rem;
  text-decoration: none;
  white-space: nowrap;
  touch-action: manipulation;
}
.tabs nav a.on {
  border-bottom-color: var(--pico-primary);
  color: var(--pico-primary);
  font-weight: 700;
}
.tabs nav a.gear {
  flex: 0 0 3rem;
  font-size: 1.4rem;
}
.count {
  min-width: 1.5em;
  padding: 0 0.35em;
  border-radius: 1em;
  background: var(--status-review);
  color: #fff;
  font-size: 0.75rem;
  font-weight: 700;
  line-height: 1.5;
  text-align: center;
}
.count.problem {
  background: var(--status-failed);
}
.error {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
  margin: 0;
  padding: 0.25rem 0.5rem;
}
</style>
