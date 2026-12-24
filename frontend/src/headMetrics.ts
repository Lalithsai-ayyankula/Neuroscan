import snapshot from './headComparison.json'

export function summarize(matrix: number[][]) {
  const classes = snapshot.classes
  const sum = (v: number[]) => v.reduce((a, b) => a + b, 0)
  const divide = (a: number, b: number) => b ? a / b : 0
  const support = matrix.map(sum)
  const count = sum(support)
  const correct = sum(matrix.map((row,i) => row[i]))
  const normal = classes.indexOf('notumor')
  const missed = sum(matrix.map(row => row[normal])) - matrix[normal][normal]
  const alarms = support[normal] - matrix[normal][normal]
  const stats = matrix.map((row,i) => {
    const predicted = sum(matrix.map(r => r[i]))
    return {
      precision: divide(row[i], predicted),
      recall: divide(row[i], support[i]),
      f1: divide(2 * row[i], predicted + support[i]),
    }
  })
  const macro = (key: keyof typeof stats[number]) => sum(stats.map(s => s[key])) / classes.length
  return {
    classes, correct, missed, alarms, test_sample_count: count,
    confusion_matrix: matrix, accuracy: divide(correct,count),
    binary_abnormality: {accuracy: divide(count - missed - alarms,count)},
    precision_macro: macro('precision'), recall_macro: macro('recall'), f1_macro: macro('f1'),
    per_class: Object.fromEntries(classes.map((k,i) => [k,stats[i]])),
  }
}

export const original = summarize(snapshot.original.matrix)
export const candidate = summarize(snapshot.candidate.matrix)
export function matchesComparison(metrics: typeof original) {
  return metrics.test_sample_count === original.test_sample_count &&
    JSON.stringify(metrics.classes) === JSON.stringify(original.classes) &&
    JSON.stringify(metrics.confusion_matrix) === JSON.stringify(original.confusion_matrix)
}
