<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { api } from '../api';
import LineChart, { type Series } from '../components/LineChart.vue';
import UserAvatar from '../components/UserAvatar.vue';
import { formatDate, formatNumber, formatPercent } from '../format';
import { currentGroup, session } from '../session';
import type { GroupStats, StatsSummary } from '../types';

const MAX_SERIES = 8;

const route = useRoute();
const router = useRouter();

const stats = ref<GroupStats | null>(null);
const error = ref<string | null>(null);

/** ?jahr=2025 oder ?jahr=gesamt; ohne Angabe das neueste Jahr mit Spielen */
const yearParam = computed(() => (typeof route.query.jahr === 'string' ? route.query.jahr : null));
const year = computed<number | undefined>(() => {
  if (yearParam.value === 'gesamt') return undefined;
  if (yearParam.value && /^\d{4}$/.test(yearParam.value)) return Number(yearParam.value);
  return stats.value?.years[0];
});

async function load() {
  if (!currentGroup.value) return;
  try {
    const groupId = currentGroup.value.id;
    let result = await api.stats(groupId, year.value);
    // Ohne Angabe kennen wir das neueste Jahr erst aus der ersten Antwort
    if (yearParam.value === null && result.years.length > 1) result = await api.stats(groupId, result.years[0]);
    stats.value = result;
    error.value = null;
  } catch (e) {
    error.value = (e as Error).message;
  }
}

function selectYear(value: number | 'gesamt') {
  void router.replace({ query: { ...route.query, jahr: String(value) } });
}

const leaderboard = computed(() => stats.value?.players.filter((p) => p.games >= stats.value!.leaderboardMinGames) ?? []);

/** Farbe folgt dem Spieler: Slot nach Spieler-ID, nicht nach Rang. Mehr als 8 Spieler passen nicht gleichzeitig ins Diagramm. */
function seriesOf(summary: StatsSummary): Series[] {
  const byId = [...summary.players].sort((a, b) => a.playerId - b.playerId);
  return byId.map((p, i) => ({
    id: p.playerId,
    name: p.name,
    avatarUrl: p.avatarUrl,
    slot: (i % MAX_SERIES) + 1,
    points: summary.timeline
      .filter((t) => t.averages[p.playerId] !== undefined)
      .map((t) => ({ date: t.date, value: t.averages[p.playerId] })),
  }));
}

/** Angeklickter Spieler bzw. Team: nur diese Linie im Diagramm. Bleibt beim Jahreswechsel, sofern es ihn dort gibt. */
const focusPlayer = ref<number | null>(null);
const focusTeam = ref<number | null>(null);

function togglePlayer(id: number) {
  focusPlayer.value = focusPlayer.value === id ? null : id;
}
function toggleTeam(id: number) {
  focusTeam.value = focusTeam.value === id ? null : id;
}

/** Alle Serien, oder nur die angeklickte; ohne Auswahl höchstens MAX_SERIES */
function visible(all: Series[], focus: number | null) {
  const one = focus !== null ? all.filter((s) => s.id === focus) : [];
  return one.length ? { series: one, focused: true } : { series: all.slice(0, MAX_SERIES), focused: false };
}

const allPlayerSeries = computed(() => (stats.value ? seriesOf(stats.value) : []));
const playerChart = computed(() => visible(allPlayerSeries.value, focusPlayer.value));
const chartSeries = computed(() => playerChart.value.series);
const hiddenInChart = computed(() => (playerChart.value.focused ? 0 : Math.max(0, allPlayerSeries.value.length - MAX_SERIES)));
/** Tabelle „Verlauf“: immer alle Spieler aus dem Diagramm ohne Auswahl */
const timelineSeries = computed(() => allPlayerSeries.value.slice(0, MAX_SERIES));
const dates = computed(() => stats.value?.timeline.map((t) => t.date) ?? []);

const teams = computed(() => stats.value?.teams.players ?? []);
const allTeamSeries = computed(() => (stats.value ? seriesOf(stats.value.teams) : []));
const teamChart = computed(() => visible(allTeamSeries.value, focusTeam.value));
const teamSeries = computed(() => teamChart.value.series);
const hiddenTeams = computed(() => (teamChart.value.focused ? 0 : Math.max(0, teams.value.length - MAX_SERIES)));
const teamDates = computed(() => stats.value?.teams.timeline.map((t) => t.date) ?? []);

watch(
  () => session.groupId,
  () => {
    stats.value = null;
    focusPlayer.value = null;
    focusTeam.value = null;
    void load();
  },
  { immediate: true },
);
// Beim Jahreswechsel bleibt die alte Statistik stehen, bis die neue da ist
watch(yearParam, load);
</script>

<template>
  <article v-if="!currentGroup">Du bist noch in keiner Gruppe. Ein Admin muss dich aufnehmen.</article>

  <template v-else>
    <h2>Statistik · {{ currentGroup.name }}</h2>
    <div v-if="stats && stats.years.length > 1" role="group" class="years">
      <button
        v-for="y in stats.years"
        :key="y"
        type="button"
        :class="{ outline: year !== y }"
        :aria-pressed="year === y"
        @click="selectYear(y)"
      >
        {{ y }}
      </button>
      <button type="button" :class="{ outline: year !== undefined }" :aria-pressed="year === undefined" @click="selectYear('gesamt')">
        Gesamt
      </button>
    </div>
    <p v-if="error" class="msg-error">{{ error }}</p>
    <p v-else-if="stats && stats.players.length === 0 && teams.length === 0">
      Noch keine freigegebenen, vollständigen Spiele. Sobald Einträge geprüft und freigegeben sind, erscheint hier die Statistik.
    </p>

    <template v-else-if="stats">
      <template v-if="stats.players.length">
        <section>
          <h3>Bestenliste</h3>
          <p v-if="leaderboard.length === 0" class="muted">
            Für die Bestenliste braucht ein Spieler mindestens {{ stats.leaderboardMinGames }} Spiele.
          </p>
          <ol v-else class="leaderboard">
            <li v-for="p in leaderboard" :key="p.playerId">
              <span class="with-avatar">
                <UserAvatar :name="p.name" :url="p.avatarUrl" :size="48" /><strong>{{ p.name }}</strong>
              </span>
              – Schnitt {{ formatNumber(p.average) }}
              <small class="muted">({{ p.games }} Spiele)</small>
            </li>
          </ol>
          <small class="muted">Sortiert nach Schnitt, ab {{ stats.leaderboardMinGames }} Spielen.</small>
        </section>

        <section>
          <h3>Spieler</h3>
          <div class="overflow-auto">
            <table class="stats striped">
              <thead>
                <tr>
                  <th>Spieler</th>
                  <th>Spiele</th>
                  <th>Schnitt</th>
                  <th>Bestes</th>
                  <th>Schlechtestes</th>
                  <th>Strikes</th>
                  <th>Spares</th>
                  <th>Offen</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="p in stats.players"
                  :key="p.playerId"
                  class="pickable"
                  :class="{ picked: focusPlayer === p.playerId }"
                  @click="togglePlayer(p.playerId)"
                >
                  <th scope="row">
                    <button type="button" class="pick" :aria-pressed="focusPlayer === p.playerId" @click.stop="togglePlayer(p.playerId)">
                      <span class="with-avatar"><UserAvatar :name="p.name" :url="p.avatarUrl" :size="32" />{{ p.name }}</span>
                    </button>
                  </th>
                  <td>{{ p.games }}</td>
                  <td><strong>{{ formatNumber(p.average) }}</strong></td>
                  <td>{{ p.best }}</td>
                  <td>{{ p.worst }}</td>
                  <td>{{ formatPercent(p.strikeRate) }}</td>
                  <td>{{ formatPercent(p.spareRate) }}</td>
                  <td>{{ formatPercent(p.openRate) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <small class="muted">
            Nur freigegebene, vollständige Spiele. Strikes: Anteil der Frames mit Strike. Spares: Anteil der Frames ohne Strike,
            die per Spare abgeräumt wurden. Offen: Anteil der Frames ohne Strike oder Spare. Klick auf einen Spieler zeigt nur
            ihn im Diagramm.
          </small>
        </section>

        <section>
          <h3>Verlauf des Schnitts</h3>
          <article>
            <p v-if="playerChart.focused" class="focus-note">
              Nur {{ chartSeries[0].name }}.
              <button type="button" class="small outline" @click="focusPlayer = null">Alle anzeigen</button>
            </p>
            <LineChart :series="chartSeries" :dates="dates" @select="togglePlayer($event)" />
            <small v-if="hiddenInChart" class="muted">
              {{ hiddenInChart }} weitere Spieler sind nur in der Tabelle, das Diagramm zeigt höchstens {{ MAX_SERIES }}.
            </small>
          </article>
          <details>
            <summary>Verlauf als Tabelle</summary>
            <div class="overflow-auto">
              <table class="stats">
                <thead>
                  <tr>
                    <th>Spielabend</th>
                    <th v-for="s in timelineSeries" :key="s.id">{{ s.name }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="t in stats.timeline" :key="t.date">
                    <th scope="row">{{ formatDate(t.date) }}</th>
                    <td v-for="s in timelineSeries" :key="s.id">
                      {{ t.averages[s.id] !== undefined ? formatNumber(t.averages[s.id]) : '–' }}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </details>
        </section>
      </template>

      <section v-if="teams.length">
        <h3>Teamspiele</h3>
        <div class="overflow-auto">
          <table class="stats striped">
            <thead>
              <tr>
                <th>Team</th>
                <th>Spiele</th>
                <th>Schnitt</th>
                <th>Bestes</th>
                <th>Schlechtestes</th>
                <th>Strikes</th>
                <th>Spares</th>
                <th>Offen</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="t in teams"
                :key="t.playerId"
                class="pickable"
                :class="{ picked: focusTeam === t.playerId }"
                @click="toggleTeam(t.playerId)"
              >
                <th scope="row">
                  <button type="button" class="pick" :aria-pressed="focusTeam === t.playerId" @click.stop="toggleTeam(t.playerId)">
                    <span class="with-avatar"><UserAvatar :name="t.name" :url="t.avatarUrl" :size="32" />{{ t.name }}</span>
                  </button>
                </th>
                <td>{{ t.games }}</td>
                <td><strong>{{ formatNumber(t.average) }}</strong></td>
                <td>{{ t.best }}</td>
                <td>{{ t.worst }}</td>
                <td>{{ formatPercent(t.strikeRate) }}</td>
                <td>{{ formatPercent(t.spareRate) }}</td>
                <td>{{ formatPercent(t.openRate) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <article>
          <p v-if="teamChart.focused" class="focus-note">
            Nur {{ teamSeries[0].name }}.
            <button type="button" class="small outline" @click="focusTeam = null">Alle anzeigen</button>
          </p>
          <LineChart :series="teamSeries" :dates="teamDates" @select="toggleTeam($event)" />
          <small v-if="hiddenTeams" class="muted">
            {{ hiddenTeams }} weitere Teams sind nur in der Tabelle, das Diagramm zeigt höchstens {{ MAX_SERIES }}.
          </small>
        </article>
        <small class="muted">Teamspiele zählen nur hier, nicht in der Einzelstatistik.</small>
      </section>
    </template>
  </template>
</template>

<style scoped>
.muted {
  color: var(--pico-muted-color);
}
section {
  margin-bottom: 2rem;
}
.stats {
  font-variant-numeric: tabular-nums;
}
.stats td {
  white-space: nowrap;
}
.years {
  max-width: 24rem;
}
.leaderboard li {
  margin-bottom: 0.5rem;
}
.pickable {
  cursor: pointer;
}
.pickable:hover > * {
  background-color: var(--pico-table-row-stripped-background-color);
}
.picked > * {
  background-color: var(--pico-primary-background) !important;
  color: var(--pico-primary-inverse) !important;
}
.pick {
  all: unset;
  cursor: pointer;
}
.pick:focus-visible {
  outline: 2px solid var(--pico-primary-focus);
}
.focus-note {
  display: flex;
  align-items: center;
  gap: 1rem;
  margin-bottom: 0.5rem;
}
</style>
