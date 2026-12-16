import { Body, Controller, Delete, Get, HttpCode, Param, ParseIntPipe, Patch, Post, Put } from '@nestjs/common';
import { CurrentUser } from '../auth/decorators';
import type { SessionUser } from '../auth/session';
import {
  AddAttendeeDto,
  AddConsumptionDto,
  BillDto,
  CreateEveningDto,
  MarkPaidDto,
  OrderDto,
  SetContainedDto,
  UpdateConsumptionDto,
  UpdateEveningDto,
} from './evenings.dto';
import { EveningsService } from './evenings.service';

@Controller()
export class EveningsController {
  constructor(private readonly evenings: EveningsService) {}

  @Get('groups/:groupId/evenings')
  list(@CurrentUser() user: SessionUser, @Param('groupId', ParseIntPipe) groupId: number) {
    return this.evenings.list(user, groupId);
  }

  @Post('groups/:groupId/evenings')
  create(@CurrentUser() user: SessionUser, @Param('groupId', ParseIntPipe) groupId: number, @Body() dto: CreateEveningDto) {
    return this.evenings.create(user, groupId, dto);
  }

  @Get('evenings/:id')
  get(@CurrentUser() user: SessionUser, @Param('id', ParseIntPipe) id: number) {
    return this.evenings.get(user, id);
  }

  @Patch('evenings/:id')
  update(@CurrentUser() user: SessionUser, @Param('id', ParseIntPipe) id: number, @Body() dto: UpdateEveningDto) {
    return this.evenings.update(user, id, dto);
  }

  @Delete('evenings/:id')
  @HttpCode(204)
  delete(@CurrentUser() user: SessionUser, @Param('id', ParseIntPipe) id: number) {
    return this.evenings.delete(user, id);
  }

  @Post('evenings/:id/attendees')
  addAttendee(@CurrentUser() user: SessionUser, @Param('id', ParseIntPipe) id: number, @Body() dto: AddAttendeeDto) {
    return this.evenings.addAttendee(user, id, dto);
  }

  @Delete('evenings/:id/attendees/:playerId')
  removeAttendee(
    @CurrentUser() user: SessionUser,
    @Param('id', ParseIntPipe) id: number,
    @Param('playerId', ParseIntPipe) playerId: number,
  ) {
    return this.evenings.removeAttendee(user, id, playerId);
  }

  @Post('evenings/:id/attendees/:playerId/paid')
  @HttpCode(200)
  markPaid(
    @CurrentUser() user: SessionUser,
    @Param('id', ParseIntPipe) id: number,
    @Param('playerId', ParseIntPipe) playerId: number,
    @Body() dto: MarkPaidDto,
  ) {
    return this.evenings.markPaid(user, id, playerId, dto.paid);
  }

  @Post('evenings/:id/bill')
  @HttpCode(200)
  bill(@CurrentUser() user: SessionUser, @Param('id', ParseIntPipe) id: number, @Body() dto: BillDto) {
    return this.evenings.bill(user, id, dto);
  }

  @Post('evenings/:id/reopen')
  @HttpCode(200)
  reopen(@CurrentUser() user: SessionUser, @Param('id', ParseIntPipe) id: number) {
    return this.evenings.reopen(user, id);
  }

  @Post('evenings/:id/consumptions')
  addConsumption(@CurrentUser() user: SessionUser, @Param('id', ParseIntPipe) id: number, @Body() dto: AddConsumptionDto) {
    return this.evenings.addConsumption(user, id, dto);
  }

  @Post('evenings/:id/orders')
  @HttpCode(200)
  order(@CurrentUser() user: SessionUser, @Param('id', ParseIntPipe) id: number, @Body() dto: OrderDto) {
    return this.evenings.order(user, id, dto);
  }

  @Post('evenings/:id/orders/undo')
  @HttpCode(200)
  undoOrder(@CurrentUser() user: SessionUser, @Param('id', ParseIntPipe) id: number, @Body() dto: OrderDto) {
    return this.evenings.undoOrder(user, id, dto);
  }

  @Patch('consumptions/:id')
  updateConsumption(@CurrentUser() user: SessionUser, @Param('id', ParseIntPipe) id: number, @Body() dto: UpdateConsumptionDto) {
    return this.evenings.updateConsumption(user, id, dto);
  }

  @Put('consumptions/:id/contained')
  setContained(@CurrentUser() user: SessionUser, @Param('id', ParseIntPipe) id: number, @Body() dto: SetContainedDto) {
    return this.evenings.setContained(user, id, dto.itemIds);
  }

  @Delete('consumptions/:id')
  deleteConsumption(@CurrentUser() user: SessionUser, @Param('id', ParseIntPipe) id: number) {
    return this.evenings.deleteConsumption(user, id);
  }
}
