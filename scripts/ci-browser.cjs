// List every configured project. Execute only explicitly offline projects.
const { execFileSync } = require('node:child_process')
const assert = require('node:assert/strict')
function inventory(report) {
  const counts = {}
  function visit(suite) {
    for (const spec of suite.specs || []) {
      for (const test of spec.tests) {
        assert.equal(test.expectedStatus, 'passed', 'Unexpected skip or expected failure')
        counts[test.projectName] = (counts[test.projectName] || 0) + 1
      }
    }
    for (const child of suite.suites || []) visit(child)
  }
  visit(report)
  return counts
}
function requireProjects(counts, names) {
  for (const name of names) assert.ok(counts[name] > 0, 'Missing required project ' + name)
  assert.deepEqual(Object.keys(counts).sort(), [...names].sort())
}
module.exports = { requireProjects }
if (require.main === module) {
  const [project, config] = process.argv.slice(2)
  assert.ok(['demo', 'ws-delivery', 'mock-api'].includes(project))
  function run(...args) {
    try {
      return JSON.parse(execFileSync('node_modules/.bin/playwright',
        ['test', '--config', config, '--reporter=json', '--forbid-only', ...args],
        { stdio: 'pipe', timeout: 300000, maxBuffer: 16 << 20 }))
    } catch (error) {
      let report
      try { report = JSON.parse(error.stdout) } catch { /* e.g. timeout */ }
      function failed(suite) {
        for (const spec of suite.specs || []) {
          if (spec.ok === false && /^[\w./-]+$/.test(spec.file)) {
            console.error('FAIL', spec.file, spec.line)
            for (const test of spec.tests) {
              for (const result of test.results) {
                for (const error of result.errors || []) {
                  const lines = error.stack?.match(/\b[\w-]+\.spec\.ts:\d+:\d+/g)
                  if (lines) console.error(lines.join(' '))
                }
              }
            }
          }
        }
        for (const child of suite.suites || []) failed(child)
      }
      if (report) failed(report)
      throw Error('Playwright failed for ' + project + ' (raw browser output suppressed)')
    }
  }
  const counts = inventory(run('--list'))
  console.log('Discovered', counts)
  requireProjects(counts, project === 'mock-api' ? [project] : ['demo', 'ws-delivery', 'integration'])
  const result = run('--workers=1', '--project', project)
  assert.deepEqual(inventory(result), { [project]: counts[project] })
  assert.equal(result.stats.expected, counts[project])
  assert.equal(result.stats.skipped + result.stats.flaky + result.stats.unexpected, 0)
  console.log(project, result.stats.expected, 'passed, 0 skipped')
}
