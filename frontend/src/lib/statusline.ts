/** The texts of the status bar (BRK-06, BRK-09, SUB-07, UI-05). The order was decided 2026-11-27
 * (owner, WP-0.8 review): the browser's connection, the stream, the subscriptions, the broker's
 * requests, the mark.
 * The bar is compact and easy to grasp: short texts, abbreviated where it can be. Each part has a
 * `title` with the whole sentence, and the information icon of the bar explains the figures.
 *
 * Each part has a level. The level picks the colour of a dot, and the text says the same in words,
 * so that no state is told by colour alone. Instants of the backend are compared with the time of
 * its data, which is the fake broker's own clock on the fake broker. Times are written in `zone`
 * (UI-12). */
import {
  type BrokerDetail,
  BrokerPhase,
  type BrokerState,
  SourceKind,
  type Source,
  type StreamState,
  StreamPhase,
  type Subscriptions,
} from '../gen/s3t/wire/v1/status_pb'
import type { ConnectionState } from './connection'
import { count, decimal, hm, seconds, time } from './format'
import { MARKET_ZONE, zoneName } from './zones'

export type Level = 'ok' | 'warn' | 'error' | 'quiet'

export interface Part {
  /** For the bar: short. */
  text: string
  /** The whole sentence. */
  title: string
  level: Level
}

/** A gap stays in the bar this long after it ended; on the status screen it stays. */
const RECENT_GAP_US = 10 * 60 * 1_000_000

/** The browser's connection to the backend (UI-05). */
export function connectionPart(state: ConnectionState, now: number): Part {
  switch (state.phase) {
    case 'open':
      return { text: 'Backend ok', title: 'This page is connected to the backend.', level: 'ok' }
    case 'connecting':
      return state.opened === 0
        ? { text: 'Connecting', title: 'Connecting to the backend.', level: 'warn' }
        : {
            text: 'Backend lost · connecting',
            title: `Connection lost (${state.reason}); connecting again.`,
            level: 'error',
          }
    case 'waiting': {
      const wait = seconds((state.retryAt ?? now) - now)
      return {
        text: `Backend lost · retry ${wait}`,
        title: `Connection lost (${state.reason}), retrying in ${wait}.`,
        level: 'error',
      }
    }
    case 'ended':
      return { text: 'Logged out', title: `Not connected: ${state.reason}.`, level: 'error' }
    case 'idle':
      return { text: 'Not connected', title: 'Not connected.', level: 'quiet' }
  }
}

/** Whether a screen must say that the connection is lost: it is neither open nor stopped. */
export function connectionLost(state: ConnectionState): boolean {
  return state.phase !== 'open' && state.phase !== 'idle'
}

const PHASES: Record<StreamPhase, string> = {
  [StreamPhase.UNSPECIFIED]: 'unknown',
  [StreamPhase.IDLE]: 'idle',
  [StreamPhase.CONNECTING]: 'connecting',
  [StreamPhase.CONNECTED]: 'connected',
  [StreamPhase.STALLED]: 'stalled',
  [StreamPhase.DISCONNECTED]: 'disconnected',
  [StreamPhase.CLOSED]: 'closed',
}

export function phaseName(phase: StreamPhase): string {
  return PHASES[phase] ?? 'unknown'
}

/** The broker's stream (BRK-06): connected, resubscribing, stalled, a gap. An error that the
 * session did not expect is a fault of the backend: the part says so until a restart. */
export function streamPart(
  stream: StreamState | undefined,
  nowUs: number | null,
  zone: string = MARKET_ZONE,
): Part {
  const part = streamState(stream, nowUs, zone)
  if (stream === undefined || stream.loopErrors === 0) return part
  return {
    text: part.text,
    title: `${part.title} ${count(stream.loopErrors)} unexpected errors of the session: see the log.`,
    level: part.level === 'ok' ? 'warn' : part.level,
  }
}

function streamState(stream: StreamState | undefined, nowUs: number | null, zone: string): Part {
  if (stream === undefined) return { text: 'Stream ?', title: 'No status yet.', level: 'quiet' }
  const z = zoneName(zone)
  const g = stream.lastGap
  const gapTitle = g
    ? ` Last gap ${time(g.sinceUs, zone)}–${time(g.untilUs, zone)} ${z} (${g.reason}).`
    : ''
  const recent = g !== undefined && nowUs !== null && nowUs - g.untilUs < RECENT_GAP_US
  const gap = recent ? ` · gap ${seconds((g.untilUs - g.sinceUs) / 1000)}` : ''
  if (stream.stalled) {
    return {
      text: `Stream stalled${gap}`,
      title: `Stream stalled: no data since ${time(stream.lastDataAtUs, zone)} ${z}; reconnecting.${gapTitle}`,
      level: 'warn',
    }
  }
  switch (stream.phase) {
    case StreamPhase.CONNECTED: {
      const period = stream.aggregationPeriod
      const every = period === undefined ? '' : `, quotes every ${period} s`
      if (stream.resubscribing) {
        return {
          text: `Stream resubscribing${gap}`,
          title: `Stream connected${every}; sending the subscriptions again.${gapTitle}`,
          level: 'warn',
        }
      }
      return {
        text: `Stream ok${period === undefined ? '' : ` · ${period} s`}${gap}`,
        title: `Stream connected${every}.${gapTitle}`,
        level: 'ok',
      }
    }
    case StreamPhase.IDLE:
      return { text: 'Stream idle', title: 'Stream idle: nothing is subscribed.', level: 'quiet' }
    case StreamPhase.CONNECTING:
      return {
        text: `Stream connecting${gap}`,
        title: `Stream connecting.${gapTitle}`,
        level: 'warn',
      }
    case StreamPhase.DISCONNECTED:
      return {
        text: `Stream down${gap}`,
        title: `Stream disconnected${stream.reason ? `: ${stream.reason}` : ''}; reconnecting.${gapTitle}`,
        level: 'error',
      }
    default:
      return {
        text: `Stream ${phaseName(stream.phase)}`,
        title: `Stream ${phaseName(stream.phase)}.${gapTitle}`,
        level: 'error',
      }
  }
}

/** The subscription use (SUB-07). */
export function subscriptionsPart(s: Subscriptions | undefined): Part {
  if (s === undefined) return { text: 'Subs ?', title: 'No status yet.', level: 'quiet' }
  const pending = s.pending > 0 ? ` · ${count(s.pending)} pending` : ''
  const lost = s.lost > 0 ? ` · ${count(s.lost)} lost` : ''
  const refused = s.refusedMessages > 0 ? ` · ${count(s.refusedMessages)} refused` : ''
  const level: Level = s.lost > 0 || s.rateErrors > 0 || s.refusedMessages > 0 ? 'warn' : 'ok'
  return {
    text: `Subs ${count(s.granted)}/${count(s.budget)}${pending}${lost}${refused}`,
    title:
      `Subscriptions: ${count(s.granted)} of ${count(s.budget)} granted, ${count(s.pending)} ` +
      `changes pending, ${count(s.lost)} batches lost, ${count(s.rateErrors)} rate errors.` +
      (s.refusedMessages > 0
        ? ` The server refused ${count(s.refusedMessages)} subscription messages: see the log.`
        : ''),
    level,
  }
}

const BROKER: Record<BrokerPhase, string> = {
  [BrokerPhase.UNSPECIFIED]: 'unknown',
  [BrokerPhase.READY]: 'ready',
  [BrokerPhase.RETRYING]: 'retrying',
  [BrokerPhase.REFUSED]: 'refused',
}

export function brokerStateName(state: BrokerPhase): string {
  return BROKER[state] ?? 'unknown'
}

/** The value of one fact of the broker's own: its text, and its instant in `zone`. The app
 * knows neither the name nor the text (GEN-09): it shows what the broker module said. */
export function detailValue(detail: BrokerDetail, zone: string = MARKET_ZONE): string {
  const at = detail.atUs === undefined ? '' : `${time(detail.atUs, zone)} ${zoneName(zone)}`
  return [detail.text, at].filter((part) => part !== '').join(' ') || '—'
}

/** The broker's connection for requests (BRK-09): the requests of the last minute beside the
 * limit, a state that is not `ready`, and a wait that the broker asked for while it lasts. The
 * broker's own detail (with Tastytrade the state of its access token) is in the title. */
export function brokerPart(
  broker: BrokerState | undefined,
  nowUs: number | null,
  zone: string = MARKET_ZONE,
): Part {
  if (broker === undefined) return { text: 'Broker ?', title: 'No status yet.', level: 'quiet' }
  const z = zoneName(zone)
  const held =
    broker.heldUntilUs !== undefined && nowUs !== null && broker.heldUntilUs > nowUs
      ? broker.heldUntilUs
      : null
  const rate = `${count(broker.requestsLastMinute)}/min ≤${decimal(broker.rate, 0)}/s`
  const why = broker.lastError ? `: ${broker.lastError}` : ''
  let state = ''
  let title =
    `Broker: ${count(broker.requestsLastMinute)} requests in the last minute; the limit is ` +
    `${decimal(broker.rate, 1)} a second, ${count(broker.burst)} at once.`
  if (broker.state === BrokerPhase.REFUSED) {
    state = ' · refused'
    title += ` The broker refuses the access${why}; no request is made until the backend is started again.`
  } else if (broker.state === BrokerPhase.RETRYING) {
    state = ' · retrying'
    title += ` The broker could not be asked${why}; the next request tries again.`
  } else if (broker.state !== BrokerPhase.READY) {
    state = ' · ?'
  }
  if (held !== null) {
    title += ` Every request waits until ${time(held, zone)} ${z}: the broker said the limit was passed.`
  }
  if (broker.detail.length > 0) {
    title += ` ${broker.detail.map((d) => `${d.name}: ${detailValue(d, zone)}`).join('; ')}.`
  }
  const level: Level =
    broker.state === BrokerPhase.REFUSED
      ? 'error'
      : held !== null || broker.state !== BrokerPhase.READY
        ? 'warn'
        : 'ok'
  return {
    text: `Broker ${rate}${state}${held === null ? '' : ` · held ${hm(held, zone)}`}`,
    title,
    level,
  }
}

/** The permanent mark of GEN-11 as the backend states it ("SYNTHETIC DATA", "REPLAY 2026-11-20"),
 * or null on the live broker. */
export function sourceMark(source: Source | undefined): string | null {
  if (source === undefined || source.kind === SourceKind.LIVE) return null
  return source.mark || 'NOT LIVE'
}
