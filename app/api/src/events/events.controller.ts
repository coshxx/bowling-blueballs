import { Controller, MessageEvent, Param, ParseIntPipe, Sse } from '@nestjs/common';
import type { Observable } from 'rxjs';
import { CurrentUser } from '../auth/decorators';
import type { SessionUser } from '../auth/session';
import { AccessService } from '../common/access.service';
import { EventsService } from './events.service';

@Controller()
export class EventsController {
  constructor(
    private readonly events: EventsService,
    private readonly access: AccessService,
  ) {}

  @Sse('groups/:groupId/events')
  async stream(
    @CurrentUser() user: SessionUser,
    @Param('groupId', ParseIntPipe) groupId: number,
  ): Promise<Observable<MessageEvent>> {
    await this.access.member(user, groupId);
    return this.events.stream(groupId);
  }
}
