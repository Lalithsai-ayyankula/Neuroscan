export default function ProbabilityChart({ probabilities }: { probabilities: Record<string, number> }) {
  return (
    <div className="chart">
      {Object.entries(probabilities)
        .sort((a, b) => b[1] - a[1])
        .map(([name, p]) => (
          <div key={name} className="bar">
            {name}
            <strong>{(p * 100).toFixed(1)}%</strong>
            <meter aria-label={name} max={1} value={p} />
          </div>
        ))}
    </div>
  )
}
