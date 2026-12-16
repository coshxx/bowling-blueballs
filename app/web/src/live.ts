import { onBeforeUnmount, watch } from 'vue';
import { api } from './api';
import { currentGroup } from './session';

/** Signal vom Server, dass sich etwas geändert hat; die Daten holt jede Ansicht selbst */
export interface Change {
  type: 'entry' | 'evening' | 'lanes';
  id: number;
}

/** null = frisch verbunden, es könnte alles Mögliche verpasst worden sein */
type Listener = (change: Change | null) => void;

/** Der Server meldet sich alle 25 s; bleibt es länger still, ist die Verbindung tot (z. B. WLAN → Mobilfunk) */
const SILENCE_MS = 60_000;
const RETRY_MIN_MS = 2_000;
const RETRY_MAX_MS = 60_000;
/** Mehrere Änderungen kurz hintereinander lösen nur ein Nachladen aus */
const DEBOUNCE_MS = 200;

const listeners = new Set<Listener>();
let source: EventSource | null = null;
let silenceTimer: number | undefined;
let retryTimer: number | undefined;
let retryMs = RETRY_MIN_MS;

function disconnect() {
  source?.close();
  source = null;
  clearTimeout(silenceTimer);
  clearTimeout(retryTimer);
}

function connect() {
  disconnect();
  const groupId = currentGroup.value?.id;
  // Im Hintergrund kappt das Handy die Verbindung ohnehin; beim Zurückkommen wird neu verbunden und nachgeladen
  if (!groupId || document.hidden) return;

  const es = new EventSource(`/api/groups/${groupId}/events`);
  source = es;
  const alive = () => {
    clearTimeout(silenceTimer);
    silenceTimer = window.setTimeout(connect, SILENCE_MS);
  };
  alive();
  es.onopen = () => {
    retryMs = RETRY_MIN_MS;
    alive();
    listeners.forEach((l) => l(null));
  };
  es.addEventListener('ping', alive);
  es.addEventListener('change', (e) => {
    alive();
    const change = JSON.parse((e as MessageEvent<string>).data) as Change;
    listeners.forEach((l) => l(change));
  });
  es.onerror = () => {
    // Nach einem Abbruch verbindet der Browser selbst neu, nach einer Fehlerantwort (z. B. 502 beim Deploy) nicht
    if (es.readyState !== EventSource.CLOSED || source !== es) return;
    disconnect();
    retryTimer = window.setTimeout(() => void retry(groupId), retryMs);
    retryMs = Math.min(RETRY_MAX_MS, retryMs * 2);
  };
}

async function retry(groupId: number) {
  // EventSource verrät den Statuscode nicht; eine normale Anfrage leitet bei abgelaufener Session zum Login
  await api.listEntries(groupId, { pageSize: 1 }).catch(() => undefined);
  if (!source && currentGroup.value?.id === groupId) connect();
}

/** Einmal in App.vue: hält die Verbindung für die aktuelle Gruppe, solange die App sichtbar ist. */
export function startLive() {
  watch(() => currentGroup.value?.id, connect, { immediate: true });
  document.addEventListener('visibilitychange', connect);
  window.addEventListener('online', connect);
}

/** Lädt nach, wenn eine passende Änderung gemeldet wird. Solange busy() gilt (eigene Änderung läuft), wird gewartet.
 *  Gibt eine Funktion zurück, die das Nachladen von Hand anstößt. */
export function useLive(matches: (change: Change) => boolean, reload: () => Promise<void>, busy: () => boolean = () => false) {
  let timer: number | undefined;
  let loading = false;
  let unmounted = false;

  function trigger() {
    clearTimeout(timer);
    if (!unmounted) timer = window.setTimeout(run, DEBOUNCE_MS);
  }

  async function run() {
    if (loading || busy()) return trigger();
    loading = true;
    try {
      await reload();
    } catch {
      // Der angezeigte Stand bleibt stehen, nachgeladen wird beim nächsten Signal
    } finally {
      loading = false;
    }
  }

  const listener: Listener = (change) => {
    if (change === null || matches(change)) trigger();
  };
  listeners.add(listener);
  onBeforeUnmount(() => {
    unmounted = true;
    clearTimeout(timer);
    listeners.delete(listener);
  });
  return trigger;
}
