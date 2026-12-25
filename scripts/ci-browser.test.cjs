const { test } = require('node:test')
const assert = require('node:assert/strict')
const { requireProjects } = require('./ci-browser.cjs')

test('a missing or empty browser project blocks acceptance', () => {
  const projects = ['demo', 'ws-delivery', 'integration']
  const counts = { demo: 4, 'ws-delivery': 2, integration: 1 }
  requireProjects(counts, projects)
  for (const name of projects) {
    const incomplete = { ...counts }
    delete incomplete[name]
    assert.throws(() => requireProjects(incomplete, projects), /Missing required project/)
    assert.throws(() => requireProjects({ ...counts, [name]: 0 }, projects), /Missing required project/)
  }
  assert.throws(() => requireProjects({}, ['mock-api']), /Missing required project/)
})
