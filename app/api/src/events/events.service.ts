import { Injectable, MessageEvent } from '@nestjs/common';
import { filter, interval, map, merge, Observable, Subject, takeUntil, timer } from 'rxjs';

export type ChangeType = 'entry' | 'evening' | 'lanes';

interface Change {
  groupId: number;
  type: ChangeType;
  id: number;
}

const PING_MS = 25_000;
/** Danach verbindet sich der Browser neu; dabei werden Login und Mitgliedschaft frisch geprüft */
const MAX_STREAM_MS = 15 * 60_000;

/** Verteilt „hat sich geändert“-Signale an verbundene Browser. Bewusst ohne Daten: Die Clients laden über die
 *  normalen Endpunkte nach, dort gelten die Rechte. Nur im Speicher, reicht für einen einzelnen API-Prozess. */
@Injectable()
export class EventsService {
  private readonly changes = new Subject<Change>();

  /** Erst nach dem Schreiben in die DB aufrufen, sonst laden die Clients den alten Stand */
  changed(groupId: number, type: ChangeType, id: number) {
    this.changes.next({ groupId, type, id });
  }

  stream(groupId: number): Observable<MessageEvent> {
    return merge(
      this.changes.pipe(
        filter((c) => c.groupId === groupId),
        map(({ type, id }) => ({ type: 'change', data: { type, id } })),
      ),
      // Hält die Verbindung offen und zeigt dem Client, dass sie noch lebt
      interval(PING_MS).pipe(map(() => ({ type: 'ping', data: {} }))),
    ).pipe(takeUntil(timer(MAX_STREAM_MS)));
  }
}
