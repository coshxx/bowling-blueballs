import {
  ArrayMaxSize,
  ArrayMinSize,
  IsArray,
  IsBoolean,
  IsInt,
  IsOptional,
  IsString,
  Length,
  Matches,
  Max,
  MaxLength,
  Min,
  ValidateIf,
} from 'class-validator';
import { DATE_PATTERN } from '../entries/entries.dto';
import { MAX_CENTS } from '../locations/locations.dto';

export class CreateEveningDto {
  @Matches(DATE_PATTERN, { message: 'Das Datum muss im Format JJJJ-MM-TT sein.' })
  date: string;

  @IsOptional()
  @IsInt()
  locationId?: number;

  @IsOptional()
  @IsString()
  @MaxLength(60, { message: 'Die Bezeichnung darf höchstens 60 Zeichen lang sein.' })
  label?: string;
}

export class UpdateEveningDto {
  @IsOptional()
  @Matches(DATE_PATTERN, { message: 'Das Datum muss im Format JJJJ-MM-TT sein.' })
  date?: string;

  /** null entfernt die Location */
  @IsOptional()
  @ValidateIf((_, v) => v !== null)
  @IsInt()
  locationId?: number | null;

  /** Leer oder null entfernt die Bezeichnung */
  @IsOptional()
  @ValidateIf((_, v) => v !== null)
  @IsString()
  @MaxLength(60, { message: 'Die Bezeichnung darf höchstens 60 Zeichen lang sein.' })
  label?: string | null;
}

export class AddAttendeeDto {
  /** Bestehender Spieler … */
  @IsOptional()
  @IsInt()
  playerId?: number;

  /** … oder neuer Gast mit diesem Namen */
  @IsOptional()
  @IsString()
  @Length(1, 40, { message: 'Der Name muss 1 bis 40 Zeichen lang sein.' })
  newPlayerName?: string;
}

export class AddConsumptionDto {
  /** Einzelposition: bestehender Spieler … */
  @IsOptional()
  @IsInt()
  playerId?: number;

  /** … oder neuer Spieler mit diesem Namen */
  @IsOptional()
  @IsString()
  @Length(1, 40, { message: 'Der Spielername muss 1 bis 40 Zeichen lang sein.' })
  newPlayerName?: string;

  /** Geteilte Position: diese Teilnehmer zahlen zu gleichen Teilen (statt playerId/newPlayerName) */
  @IsOptional()
  @IsArray()
  @ArrayMaxSize(50)
  @IsInt({ each: true })
  sharedWith?: number[];

  /** Einzelposition, die in dieser geteilten Position steckt (z. B. Leihschuhe in "Bowling") */
  @IsOptional()
  @IsInt()
  containedInId?: number;

  /** Name des Artikels; bei Einzelpositionen wird er auf der Karte angelegt, falls er noch fehlt */
  @IsString()
  @Length(1, 60, { message: 'Der Artikelname muss 1 bis 60 Zeichen lang sein.' })
  itemName: string;

  @IsInt()
  @Min(1, { message: 'Die Menge muss mindestens 1 sein.' })
  @Max(99)
  quantity: number;

  @IsInt()
  @Min(0)
  @Max(MAX_CENTS)
  unitCents: number;
}

/** Schnell eintragen: je ein Stück für jede dieser Personen */
export class OrderDto {
  @IsArray()
  @ArrayMinSize(1, { message: 'Bitte mindestens eine Person wählen.' })
  @ArrayMaxSize(50)
  @IsInt({ each: true })
  playerIds: number[];

  /** Artikel von der Karte … */
  @IsOptional()
  @IsInt()
  menuItemId?: number;

  /** … oder ein neuer mit diesem Namen, der dabei auf die Karte kommt */
  @IsOptional()
  @IsString()
  @Length(1, 60, { message: 'Der Artikelname muss 1 bis 60 Zeichen lang sein.' })
  itemName?: string;

  /** Der Preis, der auf der Kachel stand bzw. eingegeben wurde */
  @IsInt()
  @Min(0)
  @Max(MAX_CENTS)
  unitCents: number;

  /** Steckt in dieser geteilten Position (z. B. Leihschuhe in "Bowling") */
  @IsOptional()
  @IsInt()
  containedInId?: number;
}

export class UpdateConsumptionDto {
  @IsOptional()
  @IsInt()
  @Min(1, { message: 'Die Menge muss mindestens 1 sein.' })
  @Max(99)
  quantity?: number;

  @IsOptional()
  @IsInt()
  @Min(0)
  @Max(MAX_CENTS)
  unitCents?: number;

  /** Nur geteilte Positionen: neue Auswahl, wer mitzahlt */
  @IsOptional()
  @IsArray()
  @ArrayMaxSize(50)
  @IsInt({ each: true })
  sharedWith?: number[];

  /** Nur Einzelpositionen: steckt in dieser geteilten Position; null löst die Verbindung */
  @IsOptional()
  @ValidateIf((_, v) => v !== null)
  @IsInt()
  containedInId?: number | null;
}

export class SetContainedDto {
  /** Einzelpositionen, die in der geteilten Position stecken; alle anderen werden gelöst */
  @IsArray()
  @ArrayMaxSize(200)
  @IsInt({ each: true })
  itemIds: number[];
}

export class BillDto {
  /** Teilnehmer mit Konto, der das Geld bekommt; Standard ist der Besitzer */
  @IsOptional()
  @IsInt()
  recipientId?: number;
}

export class MarkPaidDto {
  @IsBoolean()
  paid: boolean;
}
