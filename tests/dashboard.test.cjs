// Offline smoke tests for the existing inline dashboard. No browser or packages.
const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const html = fs.readFileSync(path.join(__dirname, '../pilot/index.html'), 'utf8')
const script = html.split('<script>')[1].split('</script>')[0]

function dashboard() {
  const main = {}
  const context = vm.createContext({
    document: {getElementById: () => ({}), querySelector: () => main},
    location: {protocol: 'file:'}
  })
  vm.runInContext(script, context)
  return {main, load: context.load, data: JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures/baseline.json'), 'utf8'))}
}

test('original replay loads and extra output keys are rejected', () => {
  const {main, load, data} = dashboard()
  load(data, true)
  assert.match(main.innerHTML, /Imported replay/)
  data.rows[0].raw[0].extra = 1
  assert.throws(() => load(data, true), /Choose an 8-pair/)
})

test('both flip cards use the same valid cases', () => {
  const {main, load, data} = dashboard()
  data.rows[0].masked[0] = null
  load(data)
  assert.match(main.innerHTML, /Decision flips<\/p><div class=big>1 \/ 7</)
  assert.match(main.innerHTML, /Flips after masking<\/p><div class=big>0 \/ 7</)
})

test('no comparable pairs displays N/A for both flip rates', () => {
  const {main, load, data} = dashboard()
  for (const row of data.rows) row.raw = [null, null]
  load(data)
  assert.equal(main.innerHTML.match(/class=big>N\/A</g).length, 2)
})
