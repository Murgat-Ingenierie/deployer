const FORMAT = new Intl.NumberFormat('fr-FR', { style: 'currency', currency: 'EUR' })

export const euros = (centimes: number): string => FORMAT.format(centimes / 100)
