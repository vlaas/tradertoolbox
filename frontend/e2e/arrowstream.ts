// Columns as one Arrow IPC stream, written as the backend writes its bulk snapshots (`s3t.arrow`,
// `ipc_stream`): one record batch, float64, text and bool columns in their order, the metadata on
// the schema. For tests only: the app reads such a stream and never writes one.
//
// It is the Arrow library's own writer, so a test on these bytes says that the app reads what
// this library writes. That the app reads what pyarrow writes is seen in the browser suite, on the
// backend's route (`chain.spec.ts`).
import { Bool, Schema, Table, tableToIPC, Utf8, type Vector, vectorFromArray } from 'apache-arrow'

export type Column = Float64Array | readonly string[] | readonly boolean[]

export function ipcStream(
  columns: Readonly<Record<string, Column>>,
  metadata: Readonly<Record<string, string>>,
): Uint8Array {
  const vectors: Record<string, Vector> = {}
  for (const [name, values] of Object.entries(columns)) {
    if (values instanceof Float64Array) {
      vectors[name] = vectorFromArray(values) // a Float64Array is a float64 column
    } else if (typeof values[0] === 'boolean') {
      vectors[name] = vectorFromArray(values as boolean[], new Bool())
    } else {
      vectors[name] = vectorFromArray(values as string[], new Utf8())
    }
  }
  const table = new Table(vectors)
  const schema = new Schema(table.schema.fields, new Map(Object.entries(metadata)))
  return tableToIPC(new Table(schema, table.batches), 'stream')
}
