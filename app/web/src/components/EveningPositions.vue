<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { api } from '../api';
import { centsToInput, formatEuro, parseEuro } from '../format';
import type { Evening, EveningItem } from '../types';
import UserAvatar from './UserAvatar.vue';

/** Was bisher eingetragen ist: pro Person zum Aufklappen, darüber die geteilten Positionen */
const props = defineProps<{
  evening: Evening;
  busy: boolean;
  run: (action: () => Promise<Evening | void>) => Promise<void>;
}>();
/** Menge ändern läuft über die Warteschlange der Seite, damit schnelle Tipps sich nicht überholen */
const emit = defineEmits<{ quantity: [item: EveningItem, next: number]; error: [message: string] }>();

const editable = computed(() => props.evening.can.edit);
const attendees = computed(() => props.evening.attendees);
const sharedItems = computed(() => props.evening.items.filter((i) => i.shared));
const singleItems = computed(() => props.evening.items.filter((i) => !i.shared));

/** Anteile einer Person an geteilten Positionen, gleichnamige (z. B. zwei Mal "Bowling") zusammengefasst */
function sharesOf(playerId: number) {
  const byName = new Map<string, { cents: number; items: EveningItem[] }>();
  for (const item of sharedItems.value) {
    const cents = item.shares.find((s) => s.playerId === playerId)?.cents;
    if (cents == null) continue;
    const sum = byName.get(item.itemName) ?? { cents: 0, items: [] };
    sum.cents += cents;
    sum.items.push(item);
    byName.set(item.itemName, sum);
  }
  return [...byName].map(([name, { cents, items }]) => ({
    name,
    cents,
    hint:
      items.length === 1
        ? `${formatEuro(items[0].netCents ?? items[0].totalCents)} ÷ ${items[0].shares.length}`
        : `aus ${items.length} geteilten Posten`,
  }));
}

const groups = computed(() => [
  ...(sharedItems.value.length
    ? [{ key: 'shared', person: null, shares: [], items: sharedItems.value, cents: sharedItems.value.reduce((sum, i) => sum + i.totalCents, 0) }]
    : []),
  ...attendees.value
    .map((a) => ({
      key: `p${a.playerId}`,
      person: a,
      shares: sharesOf(a.playerId),
      items: singleItems.value.filter((i) => i.playerId === a.playerId),
      cents: a.amountCents,
    }))
    .filter((g) => g.shares.length || g.items.length),
]);

function countLabel(items: EveningItem[], shares: number): string {
  const count = items.reduce((sum, i) => sum + i.quantity, shares);
  return `${count} Posten`;
}

/** Was in einer geteilten Position steckt, nach Artikel zusammengefasst: "Leihschuhe ×3 (12,00 €)" */
function containedSummary(sharedId: number): string {
  const byName = new Map<string, { quantity: number; cents: number }>();
  for (const item of singleItems.value.filter((i) => i.containedInId === sharedId)) {
    const sum = byName.get(item.itemName) ?? { quantity: 0, cents: 0 };
    sum.quantity += item.quantity;
    sum.cents += item.totalCents;
    byName.set(item.itemName, sum);
  }
  return [...byName].map(([name, sum]) => `${name} ×${sum.quantity} (${formatEuro(sum.cents)})`).join(', ');
}

function containerName(id: number | null): string {
  return props.evening.items.find((i) => i.id === id)?.itemName ?? '';
}

// --- Bearbeiten ---

/** Wer bei einer geteilten Position mitzahlt */
const editingSharesOf = ref<number | null>(null);
const editShareIds = ref<number[]>([]);
/** Welche Einzelpositionen in einer geteilten stecken */
const editingContainedOf = ref<number | null>(null);
const editContainedIds = ref<number[]>([]);

// Auswahlen auf Teilnehmer und Positionen beschränken, die es noch gibt
watch(
  () => props.evening,
  (e) => {
    editShareIds.value = editShareIds.value.filter((id) => e.attendees.some((a) => a.playerId === id));
    editContainedIds.value = editContainedIds.value.filter((id) => e.items.some((i) => i.id === id));
  },
);
watch(editable, (now) => {
  if (now) return;
  editingSharesOf.value = null;
  editingContainedOf.value = null;
});

function changeQuantity(item: EveningItem, delta: number) {
  if (item.quantity + delta < 1) removeItem(item);
  else emit('quantity', item, item.quantity + delta);
}

function changePrice(item: EveningItem) {
  const text = prompt(`Einzelpreis für ${item.itemName}:`, centsToInput(item.unitCents));
  if (text === null) return;
  const cents = parseEuro(text);
  if (cents === null) {
    emit('error', 'Bitte einen Preis wie 4,80 eingeben.');
    return;
  }
  if (cents !== item.unitCents) void props.run(() => api.updateConsumption(item.id, { unitCents: cents }));
}

function removeItem(item: EveningItem) {
  const who = item.shared ? 'geteilt' : `von ${item.playerName}`;
  if (confirm(`${item.quantity} × ${item.itemName} (${who}) entfernen?`)) {
    void props.run(() => api.deleteConsumption(item.id));
  }
}

function startEditShares(item: EveningItem) {
  editingSharesOf.value = item.id;
  editShareIds.value = item.shares.map((s) => s.playerId);
}

function saveShares(item: EveningItem) {
  void props.run(async () => {
    const result = await api.updateConsumption(item.id, { sharedWith: editShareIds.value });
    editingSharesOf.value = null;
    return result;
  });
}

function startEditContained(item: EveningItem) {
  editingContainedOf.value = item.id;
  editContainedIds.value = singleItems.value.filter((i) => i.containedInId === item.id).map((i) => i.id);
}

function saveContained(item: EveningItem) {
  void props.run(async () => {
    const result = await api.setContained(item.id, editContainedIds.value);
    editingContainedOf.value = null;
    return result;
  });
}
</script>

<template>
  <section class="positions">
    <p v-if="groups.length === 0" class="muted empty">Noch nichts eingetragen.</p>
    <!-- Der eigene Posten ist anfangs offen; danach entscheidet der Finger, Nachladen klappt nichts auf oder zu -->
    <details v-for="g in groups" :key="g.key" :open="g.person?.isMe" class="group">
      <summary>
        <UserAvatar v-if="g.person" :name="g.person.playerName" :url="g.person.avatarUrl" :size="32" :zoom="false" />
        <span v-else class="shared-icon" aria-hidden="true">👥</span>
        <span class="who">
          <span class="name">{{ g.person?.playerName ?? 'Geteilt' }}</span>
          <small class="muted">{{ countLabel(g.items, g.shares.length) }}</small>
        </span>
        <strong class="num">{{ formatEuro(g.cents) }}</strong>
      </summary>

      <div v-for="s in g.shares" :key="s.name" class="item">
        <div class="what">
          <span>{{ s.name }} <span class="muted">(Anteil)</span></span>
          <small class="muted">{{ s.hint }}</small>
        </div>
        <span class="num sum">{{ formatEuro(s.cents) }}</span>
      </div>

      <div v-for="item in g.items" :key="item.id" class="item">
        <div class="what">
          <span>{{ item.itemName }}</span>
          <small v-if="item.containedInId !== null" class="muted">in {{ containerName(item.containedInId) }}</small>
        </div>
        <span class="num sum">{{ formatEuro(item.totalCents) }}</span>
        <div class="controls">
          <button
            v-if="editable"
            type="button"
            class="unit"
            :disabled="busy"
            :aria-label="`${item.itemName} Preis ändern, je ${formatEuro(item.unitCents)}`"
            @click="changePrice(item)"
          >
            je {{ formatEuro(item.unitCents) }}
          </button>
          <small v-else class="muted">{{ item.quantity }} × {{ formatEuro(item.unitCents) }}</small>
          <div v-if="editable" class="qty-cell">
            <button
              type="button"
              class="small secondary outline"
              :disabled="busy"
              :aria-label="`${item.itemName} eins weniger`"
              @click="changeQuantity(item, -1)"
            >
              −
            </button>
            <span>{{ item.quantity }}</span>
            <button
              type="button"
              class="small secondary outline"
              :disabled="busy || item.quantity >= 99"
              :aria-label="`${item.itemName} eins mehr`"
              @click="changeQuantity(item, 1)"
            >
              +
            </button>
            <button
              type="button"
              class="small secondary outline remove"
              :disabled="busy"
              :aria-label="`${item.itemName} entfernen`"
              @click="removeItem(item)"
            >
              ✕
            </button>
          </div>
        </div>

        <div v-if="item.shared" class="extra">
          <!-- Wer zahlt mit -->
          <template v-if="editingSharesOf === item.id">
            <div class="checks">
              <label v-for="a in attendees" :key="a.playerId">
                <input v-model="editShareIds" type="checkbox" :value="a.playerId" :disabled="busy" />
                {{ a.playerName }}
              </label>
            </div>
            <div class="actions">
              <button type="button" class="small" :disabled="busy || editShareIds.length === 0" @click="saveShares(item)">Speichern</button>
              <button type="button" class="small secondary outline" @click="editingSharesOf = null">Abbrechen</button>
            </div>
          </template>
          <div v-else class="note">
            <small class="muted">geteilt · {{ item.shares.map((s) => s.playerName).join(', ') }}</small>
            <button v-if="editable" type="button" class="link" @click="startEditShares(item)">ändern</button>
          </div>
          <!-- Was steckt darin -->
          <template v-if="editingContainedOf === item.id">
            <div class="checks">
              <label v-for="i in singleItems" :key="i.id">
                <input v-model="editContainedIds" type="checkbox" :value="i.id" :disabled="busy" />
                {{ i.itemName }} ×{{ i.quantity }} ({{ i.playerName }})
              </label>
            </div>
            <div class="actions">
              <button type="button" class="small" :disabled="busy" @click="saveContained(item)">Speichern</button>
              <button type="button" class="small secondary outline" @click="editingContainedOf = null">Abbrechen</button>
            </div>
          </template>
          <div v-else-if="containedSummary(item.id) || (editable && singleItems.length)" class="note">
            <small v-if="containedSummary(item.id)" class="muted">
              enthält {{ containedSummary(item.id)
              }}<template v-if="item.netCents !== null"> · verteilt: {{ formatEuro(item.netCents) }}</template>
            </small>
            <button v-if="editable && singleItems.length" type="button" class="link" @click="startEditContained(item)">
              {{ containedSummary(item.id) ? 'ändern' : '+ enthält …' }}
            </button>
          </div>
        </div>
      </div>
    </details>
  </section>
</template>

<style scoped>
.muted {
  color: var(--pico-muted-color);
}
.empty {
  padding: 1rem 0;
  text-align: center;
}
.num {
  flex: none;
  text-align: right;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.group {
  margin-bottom: 0.5rem;
  padding: 0 0.75rem;
  border: 0;
  border-radius: var(--pico-border-radius);
  background: var(--pico-card-background-color);
  box-shadow: var(--pico-card-box-shadow);
}
.group summary {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  min-height: 3.5rem;
  margin: 0;
  touch-action: manipulation;
}
/* Pico graut den Titel aus, sobald aufgeklappt ist */
.group > summary:not(:focus-visible) {
  color: inherit !important;
}
/* Der Pfeil von Pico ist hier ein Flex-Element und braucht keinen eigenen Außenabstand */
.group summary::after {
  flex: none;
  margin: 0;
}
.shared-icon {
  width: 32px;
  font-size: 1.4rem;
  line-height: 1;
  text-align: center;
}
.who {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
  line-height: 1.25;
}
.name {
  overflow: hidden;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}
/* Handy: Name und Summe oben, Preis und Menge darunter */
.item {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 0.15rem 0.75rem;
  padding: 0.5rem 0;
  border-top: 1px solid var(--pico-muted-border-color);
}
.what {
  display: flex;
  flex-direction: column;
  min-width: 0;
  line-height: 1.3;
  overflow-wrap: anywhere;
}
.controls {
  display: flex;
  grid-column: 1 / -1;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
}
.qty-cell {
  display: flex;
  align-items: center;
  gap: 0.25rem;
}
.qty-cell span {
  min-width: 1.75em;
  text-align: center;
  font-variant-numeric: tabular-nums;
}
.qty-cell .remove {
  margin-left: 0.5rem;
}
.controls button {
  margin: 0;
  touch-action: manipulation;
}
/* Sieht aus wie ein Link, hat aber die volle Tippfläche */
.unit,
.link {
  width: auto;
  margin: 0;
  padding: 0;
  border: 0;
  background: none;
  box-shadow: none;
  color: var(--pico-primary);
  font-size: 0.875rem;
  text-decoration: underline;
  text-underline-offset: 0.2em;
}
.link {
  flex: none;
  min-width: 44px;
}
.extra {
  grid-column: 1 / -1;
}
.note {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  line-height: 1.3;
}
.checks {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 11rem), 1fr));
  gap: 0 1rem;
  margin: 0.25rem 0 0.5rem;
  font-size: 0.9em;
}
.checks label {
  display: flex;
  align-items: center;
  min-height: 44px;
  margin: 0;
}
.checks input {
  flex: none;
}
@media (min-width: 601px) {
  .item {
    grid-template-columns: minmax(0, 1fr) auto 6rem;
  }
  .controls {
    grid-row: 1;
    grid-column: 2;
    gap: 1.5rem;
  }
  .sum {
    grid-row: 1;
    grid-column: 3;
  }
}
</style>
