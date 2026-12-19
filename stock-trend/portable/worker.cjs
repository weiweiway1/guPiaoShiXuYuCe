const fs = require('node:fs')
const model = JSON.parse(fs.readFileSync(__dirname + '/model.json', 'utf8'))
process.on('message', ({ seq, queries }) => {
  try {
    const data = queries.map(({ id, rows }) => predict(model, rows, 60, +id))
    process.send({ seq, data })
  } catch (e) {
    process.send({ seq, error: e.message })
  }
})
process.send({ ready: true })
process.on('disconnect', () => process.exit(0))
