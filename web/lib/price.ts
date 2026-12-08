/** Prices are whole shekels (the seed converts a price band to ILS), shown as "₪108". */
export function formatPrice(price: number): string {
  return `₪${Math.round(price)}`;
}
