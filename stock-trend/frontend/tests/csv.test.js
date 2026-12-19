import test from 'node:test'
import assert from 'node:assert/strict'
import { csvText } from '../src/lib/csv.js'
test('spreadsheet import preserves blanks, escaping, and negative numbers', () => {
  assert.equal(csvText([[null, -1.25, '=1', 'a"b,c']]), `,-1.25,"'=1","a""b,c"`)
})
