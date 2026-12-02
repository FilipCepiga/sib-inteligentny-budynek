// Typy danych REST API (nazwy pól jak w rozdz. 4.5).
export type Role = 'OPERATOR' | 'ADMINISTRATOR' | 'NAJEMCA'

export interface UnitRef {
  unitId: number
  number: string
  name: string
}

export interface User {
  userId: number
  login: string
  fullName: string
  email: string
  role: Role
  active: boolean
  station?: string | null
  scope?: string | null
  company?: string | null
  phone?: string | null
  unit: UnitRef | null
  locked?: boolean
}

export interface FloorRef {
  floorId: number
  number: number
  name: string
  active: boolean
  alarmCount: number
  roomCount: number
}

export interface Building {
  buildingId: number
  name: string
  address: string
  timezone: string
  floors: FloorRef[]
  configDirty: boolean
  configActivatedAt: string | null
  serverTime: string
  timeOffsetMin: number
}

export type RoomStatus = 'NORMALNY' | 'ALARM' | 'MANUALNY' | 'BRAK_ŁĄCZNOŚCI'
export type Mode = 'AUTOMATYCZNY' | 'MANUALNY'

export interface RoomSummary {
  roomId: number
  number: string
  name: string
  floorId: number
  floor: { floorId: number; number: number; name: string }
  unit: UnitRef | null
  polygon: [number, number][]
  active: boolean
  status: RoomStatus
  mode: Mode
  manualUntil: string | null
  temperature: number | null
  alarmCount: number
  defaultProfileId: number | null
  workScheduleId: number | null
  motionScheduleId: number | null
  returnAfterMin: number | null
  returnAtPeriodStart: boolean
}

export type DeviceKind = 'TEMPERATURA' | 'RUCH' | 'DYM' | 'OŚWIETLENIE' | 'OGRZEWANIE'
export type ConnState = 'NIESPRAWDZONE' | 'AKTYWNE' | 'NIEDOSTĘPNE' | 'W_SERWISIE'

export interface Device {
  deviceId: string
  kind: DeviceKind
  className: string
  roomId: number | null
  floorId: number
  x: number
  y: number
  address: string
  topic: string
  interfaceType: string
  connectionState: ConnState
  lastContact: string | null
  readPeriod: number
  active: boolean
  holdS?: number | null
  accuracy?: number | null
  sensitivity?: number | null
  value?: number | null
  unit?: string | null
  measuredAt?: string | null
  on?: boolean
  brightness?: number
  setpoint?: number | null
  valveOpening?: number
  location?: string
}

export interface Floor {
  floorId: number
  number: number
  name: string
  active: boolean
  plan: { width: number; height: number; imageUrl: string | null }
  rooms: RoomSummary[]
  devices: Device[]
}

export interface Sensor {
  deviceId: string
  type: 'TEMPERATURA' | 'RUCH' | 'DYM'
  value: number | null
  unit: string | null
  measuredAt: string | null
  connectionState: ConnState
  lastContact: string | null
}

export interface RoomState {
  roomId: number
  number: string
  name: string
  floor: { floorId: number; number: number; name: string }
  unit: UnitRef | null
  status: RoomStatus
  mode: Mode
  manualUntil: string | null
  lighting: { deviceId: string; on: boolean; brightness: number; connectionState: ConnState; lastContact: string | null } | null
  heating: {
    deviceId: string
    setpoint: number | null
    valveOpening: number
    on: boolean
    connectionState: ConnState
    lastContact: string | null
  } | null
  sensors: Sensor[]
  activeAlarms: { alarmId: string; type: AlarmType; state: AlarmState; detectedAt: string; reactionDeadline: string }[]
  automation: {
    profile: { profileId: number; name: string; temperature: number; hysteresis: number; lightOffAfterMin: number } | null
    inWorkPeriod: boolean
    manualUntilPreview: string | null
    returnAfterMin: number | null
    returnAtPeriodStart: boolean
    lastMotionAt: string | null
  }
  generatedAt: string
}

export type AlarmType = 'DYM' | 'RUCH_POZA_GODZINAMI' | 'UTRATA_ŁĄCZNOŚCI'
export type AlarmState = 'ZGŁOSZONY' | 'POTWIERDZONY' | 'PRZEKAZANY' | 'ZAMKNIĘTY'

export interface Alarm {
  alarmId: string
  type: AlarmType
  typeLabel: string
  state: AlarmState
  roomId: number | null
  floorId: number | null
  location: string
  room: { number: string; name: string } | null
  unit: UnitRef | null
  device: { deviceId: string; kind?: DeviceKind; address?: string } | null
  detectedAt: string
  reactionDeadline: string
  remainingS: number | null
  overdue: boolean
  autoNotified: boolean
  confirmedBy: { userId: number; login: string; fullName: string } | null
  confirmedAt: string | null
  description: string | null
  closedAt: string | null
  availableActions: string[]
}

export interface HistoryEvent {
  eventId: number
  time: string
  type: string
  description: string
  location: string
  roomId: number | null
  alarmId: string | null
  user: string | null
  automatic: boolean
}

export interface Attempt {
  channel: string
  type: string
  address: string
  result: 'PRZYJĘTE' | 'BŁĄD' | 'BRAK_ODPOWIEDZI'
  error?: string | null
}

export interface NotificationDto {
  notificationId: number
  contactId: number
  contactName: string
  sentTo: { channel: string; type: string; address: string } | null
  sentAt: string
  automatic: boolean
  delivered: boolean
  attempts: Attempt[]
  fallbackPhone: string | null
  text: string
}

export interface AlarmDetail extends Alarm {
  history: HistoryEvent[]
  notifications: NotificationDto[]
}

export interface Channel {
  channelId: number
  name: string
  type: 'SMS' | 'EMAIL' | 'TELEFON'
  priority: number
  active: boolean
}

export interface Recipient {
  contactId: number
  name: string
  serviceType: string
  address: string | null
  channel: Channel | null
  otherChannels: { address: string; channel: Channel }[]
  available: boolean
  selected: boolean
}

export interface CommandResult {
  commandId: string
  deviceId: string
  kind: DeviceKind
  action: string
  value: number | null
  source: string
  issuedAt: string
  confirmed: boolean
  result: string | null
}

export interface ModeResult {
  room: RoomState
  commands: CommandResult[]
  unconfirmedDevices: string[]
  manualUntil: string | null
}

export interface Profile {
  profileId: number
  name: string
  temperature: number
  hysteresis: number
  lightOffAfterMin: number
  isDefault: boolean
  roomCount: number
  periodCount: number
}

export interface Period {
  periodId?: number
  days: string[]
  timeFrom: string
  timeTo: string
  profileId: number | null
  profileName?: string | null
}

export interface Schedule {
  scheduleId: number
  name: string
  kind: 'GODZINY_PRACY' | 'DOZWOLONY_RUCH'
  roomCount: number
  periods: Period[]
}

export interface ContactAddressDto {
  addressId?: number
  channelId: number
  channel?: Channel
  address: string
  testState?: string | null
  testAt?: string | null
  testError?: string | null
}

export interface Contact {
  contactId: number
  name: string
  serviceType: 'OCHRONA' | 'STRAŻ_POŻARNA' | 'SERWIS'
  ruleTypes: string[]
  addresses: ContactAddressDto[]
}

export interface Rule {
  ruleId: number
  alarmType: AlarmType
  alarmLabel: string
  reactionS: number
  autoNotify: boolean
  contactIds: number[]
}

export interface ValidationError {
  code: string
  message: string
  floorId?: number
  roomIds?: number[]
  deviceId?: string
}
