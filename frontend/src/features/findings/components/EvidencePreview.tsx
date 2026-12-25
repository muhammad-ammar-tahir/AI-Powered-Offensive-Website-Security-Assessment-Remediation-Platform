export function EvidencePreview({ content, payload }: { content: string; payload?: string }) {
  if (!payload) return content
  const idx = content.indexOf(payload)
  if (idx === -1) return content
  const before = content.slice(0, idx)
  const after = content.slice(idx + payload.length)
  return (
    <>
      {before}
      <mark className="rounded bg-[#fbbf24]/25 px-1 text-[#fbbf24]">{payload}</mark>
      {after}
    </>
  )
}
