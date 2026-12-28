import { Pie, PieChart, ResponsiveContainer } from 'recharts'

export default function SeverityChart({
  chartData,
}: {
  chartData: { name: string; count: number; fill: string }[]
}) {
  return (
    <ResponsiveContainer width="100%" height="100%">
      <PieChart accessibilityLayer={false}>
        <Pie
          data={chartData}
          dataKey="count"
          innerRadius="75%"
          outerRadius="98%"
          startAngle={90}
          endAngle={-270}
          paddingAngle={3}
          stroke="none"
          isAnimationActive={false}
        />
      </PieChart>
    </ResponsiveContainer>
  )
}
