/** Reading the bulk snapshots of the backend: columns as one Arrow IPC stream (API-06; the
 * backend's `s3t.arrow`). The only module that imports the Arrow library, as `s3t.arrow` is the
 * only one that imports pyarrow: what reads a snapshot asks for its columns by name and kind and
 * gets plain arrays that it owns.
 *
 * The backend writes three kinds of column: float64, text and bool. A number that is missing is
 * NaN and never a null (`s3t.arrow`); a null that comes anyway is read as NaN, an empty text or
 * false, so that no slot holds what the buffer happened to hold.
 *
 * It is loaded when the first snapshot is asked for (`stores/chain.svelte.ts`), so a screen that
 * reads none does not carry the library. */
import { tableFromIPC, type Vector } from 'apache-arrow'

export interface Columns {
  /** The number of rows: every column has it. */
  rows: number
  /** The names of the columns, in their order. */
  names: readonly string[]
  /** The metadata of the schema: text by name. */
  metadata: ReadonlyMap<string, string>
  /** A float64 column, as an array of its own. Throws when there is none of that name and kind. */
  numbers(name: string): Float64Array
  /** A text column. */
  texts(name: string): string[]
  /** A bool column: 1 for true. */
  flags(name: string): Uint8Array
}

/** The columns of one IPC stream. Throws when the bytes are no such stream. */
export function readColumns(bytes: ArrayBuffer | Uint8Array): Columns {
  const table = tableFromIPC(bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes))
  const rows = table.numRows

  function column(name: string): Vector {
    const vector = table.getChild(name)
    if (vector === null) throw new Error(`the snapshot has no column ${name}`)
    if (vector.length !== rows) throw new Error(`the column ${name} has another length`)
    return vector
  }

  function kind(name: string, vector: Vector, wanted: string): void {
    const type = String(vector.type)
    if (type !== wanted) throw new Error(`the column ${name} is ${type}, not ${wanted}`)
  }

  return {
    rows,
    names: table.schema.fields.map((field) => field.name),
    metadata: table.schema.metadata,
    numbers(name) {
      const vector = column(name)
      kind(name, vector, 'Float64')
      const out = new Float64Array(rows)
      if (vector.nullCount === 0) {
        out.set(vector.toArray() as Float64Array)
      } else {
        for (let i = 0; i < rows; i++) out[i] = (vector.get(i) as number | null) ?? Number.NaN
      }
      return out
    },
    texts(name) {
      const vector = column(name)
      kind(name, vector, 'Utf8')
      const out = new Array<string>(rows)
      for (let i = 0; i < rows; i++) out[i] = (vector.get(i) as string | null) ?? ''
      return out
    },
    flags(name) {
      const vector = column(name)
      kind(name, vector, 'Bool')
      const out = new Uint8Array(rows)
      for (let i = 0; i < rows; i++) out[i] = vector.get(i) === true ? 1 : 0
      return out
    },
  }
}
