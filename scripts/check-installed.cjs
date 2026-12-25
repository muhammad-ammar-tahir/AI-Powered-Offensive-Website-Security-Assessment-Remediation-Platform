const expected = require(process.cwd() + '/package-lock.json').packages
const installed = require(process.cwd() + '/node_modules/.package-lock.json').packages
for (const [path, entry] of Object.entries(expected)) {
  if (path && !entry.optional && !installed[path]) throw Error('Missing locked dependency')
}
for (const [path, entry] of Object.entries(installed)) {
  if (entry.version !== expected[path]?.version || entry.integrity !== expected[path]?.integrity)
    throw Error('Installed dependency differs from lock')
}
console.log('Lock metadata matched', Object.keys(installed).length)
