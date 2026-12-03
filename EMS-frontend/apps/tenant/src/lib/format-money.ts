/** Format kobo/naira amounts for Paper Brutalism money surfaces (JetBrains Mono). */
export function formatNaira(amount: number): string {
  const formatted = new Intl.NumberFormat("en-NG", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(Math.abs(amount));
  // Discount lines are negative: "−₦15,000.00", not "₦-15,000.00".
  return amount < 0 ? `−₦${formatted}` : `₦${formatted}`;
}
