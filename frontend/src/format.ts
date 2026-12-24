export const categories = ['Glioma', 'Meningioma', 'No Tumor', 'Pituitary']
export const pct = (v: number, digits = 1) =>
  v == null ? 'Not evaluated' : (100 * v).toFixed(digits) + '%'
export const shortId = (id: string) => id.slice(0, 8).toUpperCase()
