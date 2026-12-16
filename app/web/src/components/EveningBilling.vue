<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { api } from '../api';
import { formatDateTime, formatEuro, paypalLink } from '../format';
import { session } from '../session';
import type { Evening, EveningAttendee } from '../types';
import UserAvatar from './UserAvatar.vue';

const props = defineProps<{
  evening: Evening;
  busy: boolean;
  run: (action: () => Promise<Evening | void>) => Promise<void>;
}>();

const open = computed(() => props.evening.status === 'open');
const attendees = computed(() => props.evening.attendees);
const me = computed(() => attendees.value.find((a) => a.isMe) ?? null);
const recipientCandidates = computed(() => attendees.value.filter((a) => a.hasAccount));

const recipientChoice = ref('');
/** Vorauswahl: der Besitzer selbst, sonst der Erste mit Konto */
watch(
  recipientCandidates,
  (candidates) => {
    if (candidates.some((a) => String(a.playerId) === recipientChoice.value)) return;
    const preferred = (props.evening.isOwner && candidates.find((a) => a.isMe)) || candidates[0];
    recipientChoice.value = preferred ? String(preferred.playerId) : '';
  },
  { immediate: true },
);

function bill() {
  const recipient = attendees.value.find((a) => String(a.playerId) === recipientChoice.value);
  if (!recipient) return;
  const text =
    `Abend zur Zahlung freigeben? Danach lassen sich Positionen und Teilnehmer nicht mehr ändern.\n\n` +
    `Das Geld bekommt ${recipient.playerName}.`;
  if (confirm(text)) void props.run(() => api.billEvening(props.evening.id, recipient.playerId));
}

function reopen() {
  if (confirm('Abend wieder öffnen? Positionen und Teilnehmer lassen sich dann wieder ändern.')) {
    void props.run(() => api.reopenEvening(props.evening.id));
  }
}

function togglePaid(a: EveningAttendee) {
  void props.run(() => api.markPaid(props.evening.id, a.playerId, !a.paid));
}
</script>

<template>
  <section>
    <!-- Eigener Anteil zuerst -->
    <article v-if="!open && me && !me.isRecipient && me.amountCents > 0" class="my-share">
      <header>Dein Anteil</header>
      <p class="my-amount">{{ formatEuro(me.amountCents) }}</p>
      <p v-if="me.paid" class="msg-ok">
        Bezahlt<template v-if="me.paidAt"> am {{ formatDateTime(me.paidAt) }}</template>
        <template v-if="me.paidBy && me.paidBy !== session.me?.user.username"> (abgehakt von {{ me.paidBy }})</template>.
      </p>
      <p v-else-if="evening.recipient" class="muted recipient">
        An
        <UserAvatar :name="evening.recipient.playerName" :url="evening.recipient.avatarUrl" :size="48" />
        <span><strong>{{ evening.recipient.playerName }}</strong>, der die Rechnung bezahlt hat.</span>
      </p>
      <div class="my-actions">
        <a
          v-if="!me.paid && evening.recipient?.paypalMe"
          :href="paypalLink(evening.recipient.paypalMe, me.amountCents)"
          target="_blank"
          rel="noopener"
          role="button"
        >
          Mit PayPal bezahlen
        </a>
        <button v-if="me.canMarkPaid" type="button" :class="{ secondary: !me.paid, outline: true }" :disabled="busy" @click="togglePaid(me)">
          {{ me.paid ? 'Doch nicht bezahlt' : 'Als bezahlt markieren' }}
        </button>
      </div>
      <small v-if="!me.paid && !evening.recipient?.paypalMe" class="muted">
        {{ evening.recipient?.playerName }} hat keinen PayPal.Me-Namen hinterlegt – bitte anders bezahlen und dann abhaken.
      </small>
    </article>

    <p v-if="attendees.length === 0" class="muted empty">Noch niemand dabei.</p>
    <article v-else>
      <header>
        {{ open ? 'Zwischenstand' : 'Wer hat bezahlt?' }}
        <small v-if="!open && evening.recipient" class="muted">
          · Geld an
          <span class="with-avatar">
            <UserAvatar :name="evening.recipient.playerName" :url="evening.recipient.avatarUrl" :size="24" />{{ evening.recipient.playerName }}
          </span>
        </small>
      </header>
      <div class="overflow-auto">
        <table class="totals">
          <tbody>
            <tr v-for="a in attendees" :key="a.playerId" :class="{ me: a.isMe }">
              <td class="t-name">
                <span class="with-avatar">
                  <UserAvatar :name="a.playerName" :url="a.avatarUrl" :size="40" />{{ a.playerName }}
                </span>
                <small v-if="a.isRecipient && !open" class="muted"> (Empfänger)</small>
                <small v-else-if="!a.hasAccount" class="muted"> (Gast)</small>
              </td>
              <td class="num t-amount">{{ formatEuro(a.amountCents) }}</td>
              <td v-if="!open" class="paid-cell t-paid">
                <template v-if="a.isRecipient">–</template>
                <span v-else-if="a.paid" class="msg-ok" :title="a.paidAt ? `${formatDateTime(a.paidAt)}${a.paidBy ? ' von ' + a.paidBy : ''}` : ''">
                  ✓ bezahlt
                </span>
                <span v-else class="msg-warn">offen</span>
                <small v-if="a.paidCentsDiffer" class="msg-warn"> · Betrag hat sich danach geändert</small>
              </td>
              <td v-if="!open" class="t-action">
                <button v-if="a.canMarkPaid && !a.isMe" type="button" class="small secondary outline" :disabled="busy" @click="togglePaid(a)">
                  {{ a.paid ? 'Zurücknehmen' : 'Als erhalten markieren' }}
                </button>
              </td>
            </tr>
          </tbody>
          <tfoot>
            <tr>
              <th scope="row" class="t-name">Gesamt</th>
              <th class="num t-amount">{{ formatEuro(evening.totalCents) }}</th>
              <th v-if="!open" colspan="2" class="t-paid">
                <span v-if="evening.openCents" class="msg-warn">{{ formatEuro(evening.openCents) }} offen</span>
                <span v-else class="msg-ok">alles bezahlt</span>
              </th>
            </tr>
          </tfoot>
        </table>
      </div>

      <div v-if="evening.can.bill && evening.items.length" class="bill-form">
        <label>
          Geld bekommt
          <select v-model="recipientChoice" :disabled="busy">
            <option v-for="a in recipientCandidates" :key="a.playerId" :value="String(a.playerId)">{{ a.playerName }}</option>
          </select>
          <small v-if="recipientCandidates.length === 0" class="msg-warn">
            Es braucht einen Teilnehmer mit Benutzerkonto, der das Geld bekommt.
          </small>
        </label>
        <button type="button" :disabled="busy || !recipientChoice || evening.problems.length > 0" @click="bill">Zur Zahlung freigeben</button>
      </div>
      <button v-if="evening.can.reopen" type="button" class="secondary outline small" :disabled="busy" @click="reopen">Wieder öffnen</button>
    </article>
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
.num {
  text-align: right;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.my-share {
  border-left: 4px solid var(--status-review);
}
.recipient {
  display: flex;
  align-items: center;
  gap: 0.6rem;
}
.my-amount {
  margin-bottom: 0.25rem;
  font-size: 2rem;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}
/* Am Handy volle Breite, sonst nebeneinander */
.my-actions {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 14rem), 1fr));
  gap: 0.5rem;
  max-width: 36rem;
}
.my-actions > * {
  margin: 0;
}
.totals {
  margin-bottom: 0.5rem;
}
/* Handy: Name und Betrag oben, Zahlstatus und Aktion darunter */
@media (max-width: 600px) {
  .totals,
  .totals tbody,
  .totals tfoot {
    display: block;
  }
  .totals tr {
    display: grid;
    grid-template-columns: 1fr auto;
    grid-template-areas:
      'name amount'
      'paid action';
    align-items: center;
    gap: 0.2rem 0.5rem;
    padding: 0.5rem 0;
    border-bottom: 1px solid var(--pico-muted-border-color);
  }
  .totals th,
  .totals td {
    padding: 0;
    border: 0;
  }
  .totals .t-name {
    grid-area: name;
  }
  .totals .t-amount {
    grid-area: amount;
  }
  .totals .t-paid {
    grid-area: paid;
  }
  .totals .t-action {
    grid-area: action;
    text-align: right;
  }
  .totals .t-action:empty {
    display: none;
  }
}
.totals tr.me td {
  font-weight: 700;
}
.paid-cell {
  white-space: nowrap;
}
.bill-form {
  display: flex;
  flex-wrap: wrap;
  gap: 0 1rem;
  align-items: flex-end;
  margin-top: 1rem;
}
.bill-form label {
  flex: 1;
  min-width: 12rem;
  max-width: 20rem;
}
.bill-form button {
  width: auto;
  margin-bottom: var(--pico-spacing);
}
</style>
