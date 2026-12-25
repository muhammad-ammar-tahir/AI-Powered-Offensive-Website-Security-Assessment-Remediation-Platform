import { renderToStaticMarkup } from 'react-dom/server'
import { it, expect } from 'vitest'

import { EvidencePreview } from './EvidencePreview'

it('escapes the full preview and highlighted fragments as text', () => {
  const payload = '<img src="x" onerror="alert(1)">'
  for (const highlight of [undefined, payload]) {
    const html = renderToStaticMarkup(
      <EvidencePreview content={'<script> & ' + payload} payload={highlight} />,
    )
    expect(html).toContain('&lt;script&gt; &amp;')
    expect(html).toContain('&lt;img src=&quot;x&quot;')
    expect(html).not.toMatch(/<(img|script)/)
    expect(html.includes('<mark')).toBe(!!highlight)
  }
})
