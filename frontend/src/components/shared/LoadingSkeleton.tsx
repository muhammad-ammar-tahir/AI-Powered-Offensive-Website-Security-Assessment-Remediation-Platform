import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'

interface LoadingSkeletonProps {
  variant: 'table-row' | 'card'
  count?: number
  columns?: number
  className?: string
}

export function LoadingSkeleton({
  variant,
  count = 4,
  columns = 5,
  className,
}: LoadingSkeletonProps) {
  if (variant === 'card') {
    return (
      <div className={cn('grid gap-5 sm:grid-cols-2 lg:grid-cols-4', className)}>
        {Array.from({ length: count }).map((_, idx) => (
          <div key={idx} className="rounded-xl border border-[#1e293b] bg-[#0f172a] p-5">
            <Skeleton className="h-4 w-24 bg-[#162033]" />
            <Skeleton className="mt-3 h-8 w-16 bg-[#162033]" />
            <Skeleton className="mt-3 h-3 w-32 bg-[#162033]" />
          </div>
        ))}
      </div>
    )
  }

  return (
    <div
      className={cn(
        'divide-y divide-[#1e293b] rounded-xl border border-[#1e293b] bg-[#0f172a]',
        className,
      )}
    >
      {Array.from({ length: count }).map((_, rowIdx) => (
        <div key={rowIdx} className="flex items-center gap-4 px-4 py-3.5">
          {Array.from({ length: columns }).map((__, colIdx) => (
            <Skeleton
              key={colIdx}
              className={cn(
                'h-4 bg-[#162033]',
                colIdx === 0 ? 'w-20' : colIdx === 1 ? 'flex-1' : 'w-24',
              )}
            />
          ))}
        </div>
      ))}
    </div>
  )
}
